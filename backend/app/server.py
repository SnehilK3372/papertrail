"""PaperTrail web API + UI server.

    PYTHONPATH=backend uvicorn app.server:app --port 8000      (or: make serve)

Design
  * ONE background worker thread owns every write (processing, human actions, reset), so the PO ledger
    is always consistent - the same "one at a time" rule as the CLI.
  * The browser follows a run live over Server-Sent Events. The SSE stream is just another subscriber
    to the append-only event log; opening a finished run replays its events from the database.
  * The built React UI (frontend/dist) is served from the same origin - one process, one port.
"""
from __future__ import annotations

import asyncio
import json
import queue
import shutil
import threading
import time
from concurrent.futures import Future
from contextlib import asynccontextmanager
from pathlib import Path

import pymupdf
from fastapi import Body, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image

from app import views
from app.config import DATA, PAGES_DIR, POLICY_PATH, ROOT, UPLOAD_DIR, env, load_env
from app.llm.client import configured_providers
from app.pipeline.runner import create_run, process, resolve
from app.pipeline.simulate import EDITABLE, apply_to_file, get_dotted, simulate, with_changes
from app.policy import active_policy_path, load_policy, restore_default_policy
from app.store import events
from app.store.db import connect, loads, reset

load_env()
DIST = ROOT / "frontend" / "dist"


# ---------------------------------------------------------------- single writer

class Worker:
    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self.thread = threading.Thread(target=self._loop, name="papertrail-worker", daemon=True)
        self.busy = 0

    def start(self):
        if not self.thread.is_alive():
            self.thread.start()

    def _loop(self):
        conn = connect()
        while True:
            fn, args, kwargs, fut = self.q.get()
            if not fut.set_running_or_notify_cancel():
                continue
            try:
                fut.set_result(fn(conn, *args, **kwargs))
            except BaseException as exc:  # noqa: BLE001 - surfaced to the caller via the future
                fut.set_exception(exc)
            finally:
                self.busy -= 1

    def submit(self, fn, *args, **kwargs) -> Future:
        fut: Future = Future()
        self.busy += 1
        self.q.put((fn, args, kwargs, fut))
        return fut


worker = Worker()


def _job_process(conn, run_id: int, path: str, source: str, reader: str | None = None):
    return process(path, conn=conn, policy=load_policy(), run_id=run_id, source=source, actor="system", reader=reader)


def _reader_choice(reader: str | None) -> str | None:
    """The reader a person picked in the UI: 'llm' (AI) or 'offline' (built-in: layout rules + Tesseract OCR).
    None or 'auto' keeps the server default (READER in the environment)."""
    if reader in (None, "", "auto"):
        return None
    if reader not in ("llm", "offline"):
        raise HTTPException(400, "reader must be 'llm', 'offline' or 'auto'")
    if reader == "llm" and not configured_providers():
        raise HTTPException(400, "No AI key is configured on this server, so only the built-in reader is available")
    return reader


def _job_reset(conn):
    reset(conn)
    restore_default_policy()     # a reset also drops policy edits saved from the UI
    if PAGES_DIR.exists():
        shutil.rmtree(PAGES_DIR)
    manifest = json.loads((DATA / "manifest.json").read_text())
    events.publish_system({"type": "reset", "summary": "Demo reset: reloading master data and history"})
    for item in manifest["seed"]:
        run_id = create_run(conn, ROOT / item["file"], source="seed", is_seed=True)
        process(ROOT / item["file"], conn=conn, policy=load_policy(), run_id=run_id, source="seed", is_seed=True)
    events.publish_system({"type": "reset-done", "summary": "Demo reset complete"})
    return {"seed_runs": len(manifest["seed"])}


def _job_resolve(conn, run_id, action, actor, po, comment):
    return resolve(run_id, action, actor=actor, po=po, comment=comment, conn=conn, policy=load_policy())


def _job_simulate(conn, changes):
    return simulate(conn, with_changes(changes))


# ---------------------------------------------------------------- SSE fan-out

class Broadcaster:
    def __init__(self):
        self.clients: set = set()
        self.lock = threading.Lock()

    def publish(self, event: dict):
        with self.lock:
            clients = list(self.clients)
        for loop, q, run_id in clients:
            if run_id is None or event.get("run_id") == run_id:
                loop.call_soon_threadsafe(q.put_nowait, event)

    def add(self, client):
        with self.lock:
            self.clients.add(client)

    def remove(self, client):
        with self.lock:
            self.clients.discard(client)


broadcaster = Broadcaster()


@asynccontextmanager
async def lifespan(app: FastAPI):
    conn = connect()           # create / migrate the schema
    empty = conn.execute("SELECT COUNT(*) FROM vendors").fetchone()[0] == 0
    conn.close()
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    unsubscribe = events.subscribe(broadcaster.publish)
    worker.start()
    if empty and env("AUTO_SEED", "1") == "1":   # cold start: load master data + history, ready to demo
        worker.submit(_job_reset)
    yield
    unsubscribe()


app = FastAPI(title="PaperTrail", lifespan=lifespan)


def db():
    return connect()


def _sse(data: dict, event: str | None = None) -> str:
    head = f"event: {event}\n" if event else ""
    return f"{head}data: {json.dumps(data, default=str)}\n\n"


async def _stream(request: Request, run_id: int | None, follow: bool = True):
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()
    client = (loop, q, run_id)
    broadcaster.add(client)

    async def gen():
        try:
            last_seq = 0
            if run_id is not None:
                conn = db()
                rows = conn.execute("SELECT * FROM run_events WHERE run_id=? ORDER BY seq", (run_id,)).fetchall()
                conn.close()
                for r in rows:
                    last_seq = r["seq"]
                    yield _sse({"run_id": run_id, "seq": r["seq"], "ts": r["ts"], "stage": r["stage"], "type": r["type"],
                                "status": r["status"], "summary": r["summary"], "payload": loads(r["payload"]),
                                "replay": True})
            yield _sse({"ok": True}, event="ready")
            while follow:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if run_id is not None and ev.get("seq", 0) <= last_seq:
                    continue
                yield _sse(ev)
        finally:
            broadcaster.remove(client)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------- API

@app.get("/api/health")
def health():
    conn = db()
    n = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
    conn.close()
    providers = [f"{p.name}/{','.join(getattr(p, 'models', [p.model]))}" for p in configured_providers()]
    mode = env("READER", "auto")
    effective = "llm" if (mode == "auto" and providers) or mode == "llm" else mode if mode != "auto" else "offline"
    people = [{"name": k, "title": v.get("title", ""), "roles": v.get("roles", [])} for k, v in load_policy().people.items()]
    return {"ok": True, "runs": n, "reader": effective, "providers": providers, "ai_available": bool(providers),
            "people": people,
            "policy_version": load_policy().version, "worker_busy": worker.busy}


@app.get("/api/stream")
async def stream_all(request: Request):
    return await _stream(request, None)


@app.get("/api/runs")
def list_runs():
    conn = db()
    try:
        return views.runs_list(conn)
    finally:
        conn.close()


@app.get("/api/runs/{run_id}")
def get_run(run_id: int):
    conn = db()
    try:
        detail = views.run_detail(conn, run_id)
    finally:
        conn.close()
    if detail is None:
        raise HTTPException(404, f"No run #{run_id}")
    return detail


@app.get("/api/runs/{run_id}/stream")
async def stream_run(run_id: int, request: Request, follow: bool = True):
    """Replay the run's events, then follow live ones. follow=false: replay only, then close."""
    return await _stream(request, run_id, follow)


@app.get("/api/runs/{run_id}/pages/{n}")
def page_image(run_id: int, n: int, w: int = 1200, original: bool = False):
    """Page n as JPEG, w pixels wide. Scans use the de-skewed copy (OCR coordinates refer to it)
    unless original=true."""
    conn = db()
    run = conn.execute("SELECT file_path FROM runs WHERE id=?", (run_id,)).fetchone()
    ext = conn.execute("SELECT pages FROM extractions WHERE run_id=?", (run_id,)).fetchone()
    conn.close()
    if not run:
        raise HTTPException(404, "No such run")
    w = max(300, min(int(w), 2000))
    pages = loads(ext["pages"]) if ext and ext["pages"] else []
    page = next((p for p in pages if p["n"] == n), None)
    PAGES_DIR.mkdir(parents=True, exist_ok=True)
    deskewed = bool(page and page.get("image") and not original)
    cache = PAGES_DIR / f"run{run_id}_p{n}_w{w}_{'deskew' if deskewed else 'orig'}.jpg"
    if not cache.exists():
        if deskewed:
            img = Image.open(PAGES_DIR / page["image"]).convert("RGB")
            img = img.resize((w, round(img.height * w / img.width)), Image.LANCZOS)
        else:
            path = Path(run["file_path"])
            if not path.exists():
                raise HTTPException(404, "Source PDF is no longer on disk")
            with pymupdf.open(path) as doc:
                if n < 1 or n > doc.page_count:
                    raise HTTPException(404, "No such page")
                pg = doc[n - 1]
                zoom = w / pg.rect.width
                pix = pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        img.save(cache, "JPEG", quality=86)
    return FileResponse(cache, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


@app.get("/api/runs/{run_id}/file")
def run_file(run_id: int):
    conn = db()
    run = conn.execute("SELECT file_path, file_name FROM runs WHERE id=?", (run_id,)).fetchone()
    conn.close()
    if not run or not Path(run["file_path"]).exists():
        raise HTTPException(404, "File not found")
    return FileResponse(run["file_path"], media_type="application/pdf", filename=run["file_name"])


MAX_FILES = int(env("MAX_UPLOAD_FILES", "10"))
MAX_MB = float(env("MAX_UPLOAD_MB", "15"))
MAX_QUEUE = int(env("MAX_QUEUE", "40"))
MAX_PAGES = int(env("MAX_UPLOAD_PAGES", "5"))


@app.post("/api/runs")
async def upload(files: list[UploadFile] = File(...), reader: str | None = None):
    reader = _reader_choice(reader)
    if len(files) > MAX_FILES:
        raise HTTPException(400, f"Upload at most {MAX_FILES} invoices at a time")
    if worker.busy + len(files) > MAX_QUEUE:
        raise HTTPException(429, "The queue is full right now. Try again in a minute")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    blobs = []
    for f in files:
        name = Path(f.filename or "invoice.pdf").name[:120]
        data = await f.read(int(MAX_MB * 1024 * 1024) + 1)
        if len(data) > MAX_MB * 1024 * 1024:
            raise HTTPException(413, f"{name} is larger than {MAX_MB:g} MB")
        if not data.startswith(b"%PDF"):
            raise HTTPException(400, f"{name} is not a PDF")
        try:
            with pymupdf.open(stream=data, filetype="pdf") as doc:
                pages = doc.page_count
        except Exception:  # noqa: BLE001 - any parse failure means we can't process it
            raise HTTPException(400, f"{name} could not be opened as a PDF")
        if pages > MAX_PAGES:
            raise HTTPException(400, f"{name} has {pages} pages; invoices up to {MAX_PAGES} pages are supported")
        blobs.append((name, data))
    created = []
    conn = db()
    try:
        for name, data in blobs:
            dest = UPLOAD_DIR / f"{int(time.time() * 1000)}_{name}"
            dest.write_bytes(data)
            run_id = create_run(conn, dest, source="upload", display_name=name)
            worker.submit(_job_process, run_id, str(dest), "upload", reader)
            created.append({"id": run_id, "file": name})
    finally:
        conn.close()
    return created


@app.get("/api/demo")
def demo():
    conn = db()
    try:
        return views.demo_list(conn)
    finally:
        conn.close()


def _queue_demo(conn, ids: list[str], reader: str | None = None) -> list[dict]:
    created = []
    for demo_id in ids:
        path = DATA / "invoices" / f"{demo_id}.pdf"
        if not path.exists():
            raise HTTPException(404, f"No demo invoice {demo_id}")
        run_id = create_run(conn, path, source="demo")
        worker.submit(_job_process, run_id, str(path), "demo", reader)
        created.append({"id": run_id, "file": path.name})
    return created


@app.post("/api/demo/{demo_id}/run")
def run_demo(demo_id: str, reader: str | None = None):
    reader = _reader_choice(reader)
    conn = db()
    try:
        return _queue_demo(conn, [demo_id], reader)[0]
    finally:
        conn.close()


@app.post("/api/demo/run-all")
def run_all_demo(reader: str | None = None):
    reader = _reader_choice(reader)
    manifest = json.loads((DATA / "manifest.json").read_text())
    conn = db()
    try:
        return _queue_demo(conn, [i["id"] for i in manifest["corpus"]], reader)
    finally:
        conn.close()


@app.post("/api/runs/{run_id}/actions")
def act(run_id: int, body: dict = Body(...)):
    action = body.get("action")
    if action not in ("confirm-po", "approve", "reject", "request-info"):
        raise HTTPException(400, "Unknown action")
    comment = (body.get("comment") or "").strip() or None
    conn = db()
    run = conn.execute("SELECT decision FROM runs WHERE id=?", (run_id,)).fetchone()
    conn.close()
    if not run:
        raise HTTPException(404, f"No run #{run_id}")
    if run["decision"] == "ON_HOLD" and action in ("approve", "reject") and not comment:
        raise HTTPException(400, "Say what was checked before releasing or rejecting a hold")
    actor = body.get("actor") or "Meera"
    if action != "request-info":
        policy = load_policy()
        conn = db()
        owner = conn.execute("SELECT owner FROM decisions WHERE run_id=?", (run_id,)).fetchone()
        conn.close()
        owner = owner["owner"] if owner else None
        if not policy.may_act(actor, owner):
            role = policy.required_role(owner)
            who = ", ".join(policy.people_with(role)) or "nobody"
            raise HTTPException(403, f"Only the {role} can act on this invoice ({who}). {actor} can't.")
    fut = worker.submit(_job_resolve, run_id, action, actor, body.get("po"), comment)
    try:
        return fut.result(timeout=60)
    except ValueError as exc:
        raise HTTPException(409, str(exc))


@app.get("/api/dashboard")
def dashboard():
    conn = db()
    try:
        return views.dashboard(conn)
    finally:
        conn.close()


@app.get("/api/policy")
def policy():
    p = load_policy()
    settings = []
    for key, (label, cast) in EDITABLE.items():
        value = get_dotted(p.raw, key)
        item = {"key": key, "label": label, "value": value, "type": "choice" if cast is str else "number"}
        if key == "matching.inferred_po":
            item["options"] = [{"value": "review", "label": "Always ask a person"},
                               {"value": "auto", "label": "Trust high scores"}]
        settings.append(item)
    return {"version": p.version, "text": p.path.read_text(), "settings": settings,
            "edited": active_policy_path() != POLICY_PATH}


@app.post("/api/policy/simulate")
def policy_simulate(body: dict = Body(...)):
    try:
        return worker.submit(_job_simulate, body.get("changes") or {}).result(timeout=120)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/policy/apply")
def policy_apply(body: dict = Body(...)):
    changes = body.get("changes") or {}
    if not changes:
        raise HTTPException(400, "Nothing to apply")
    try:
        version = apply_to_file(changes)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    events.publish_system({"type": "policy", "summary": f"Policy updated to {version}"})
    return {"version": version}


@app.post("/api/reset")
def demo_reset():
    return worker.submit(_job_reset).result(timeout=300)


# ---------------------------------------------------------------- UI

if (DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path.startswith("api/"):
        return JSONResponse({"detail": "Not found"}, status_code=404)
    target = (DIST / path).resolve()
    if path and target.is_file() and target.is_relative_to(DIST.resolve()):   # never serve files outside the UI build
        return FileResponse(target)
    index = DIST / "index.html"
    if index.exists():   # never cached, so a deploy shows up on the next page load (assets are content-hashed)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return Response("UI not built. Run: make ui   (API is at /api/health)", media_type="text/plain")

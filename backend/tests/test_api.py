"""Web API: the same pipeline behind HTTP, the single-writer worker, live events, policy what-if."""
import json
import shutil
import time

import pytest
from fastapi.testclient import TestClient

from app.config import POLICY_PATH
from app.pipeline.simulate import apply_to_file, simulate, with_changes
from app.policy import load_policy
from app.store import db as dbmod


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("api")
    mp = pytest.MonkeyPatch()
    mp.setattr(dbmod, "DB_PATH", tmp / "api.db")
    mp.setenv("READER", "offline")
    mp.setenv("AUTO_SEED", "0")
    from app import server
    mp.setattr(server, "PAGES_DIR", tmp / "pages")
    mp.setattr(server, "UPLOAD_DIR", tmp / "uploads")
    with TestClient(server.app) as c:
        assert c.post("/api/reset").json() == {"seed_runs": 8}
        queued = c.post("/api/demo/run-all").json()
        assert len(queued) == 12
        deadline = time.time() + 120
        while time.time() < deadline:
            runs = c.get("/api/runs").json()
            if all(r["status"] in ("done", "error") for r in runs):
                break
            time.sleep(0.3)
        yield c
    mp.undo()


def by_file(client, name):
    return next(r for r in client.get("/api/runs").json() if r["file"] == name)


def test_health_reports_reader_and_policy(client):
    h = client.get("/api/health").json()
    assert h["ok"] and h["reader"] == "offline" and h["policy_version"]


def test_demo_runs_reach_expected_decisions(client):
    expected = {"01_happy_apex.pdf": "APPROVED", "06_ergoform_c.pdf": "REJECTED", "07_lakshmi_scan.pdf": "NEEDS_REVIEW",
                "08_brightclean_oct_resend.pdf": "REJECTED", "09_apex_newbank.pdf": "ON_HOLD"}
    for name, decision in expected.items():
        assert by_file(client, name)["decision"] == decision


def test_run_detail_has_evidence_boxes_and_actions(client):
    run = by_file(client, "07_lakshmi_scan.pdf")
    d = client.get(f"/api/runs/{run['id']}").json()
    total = next(f for f in d["extraction"]["fields"] if f["key"] == "total")
    assert total["status"] == "verified" and total["box"]["x1"] > total["box"]["x0"]
    assert d["extraction"]["pages"][0]["kind"] == "scan"
    assert d["available_actions"][0] == {**d["available_actions"][0], "action": "confirm-po", "po": "PO-2026-1077"}
    assert [s["key"] for s in d["stages"]][:2] == ["intake", "read"]


def test_page_image_is_served(client):
    run = by_file(client, "01_happy_apex.pdf")
    r = client.get(f"/api/runs/{run['id']}/pages/1?w=600")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and len(r.content) > 10_000


def test_hold_needs_a_comment_before_release(client):
    run = by_file(client, "09_apex_newbank.pdf")
    r = client.post(f"/api/runs/{run['id']}/actions", json={"action": "approve"})
    assert r.status_code == 400 and "what was checked" in r.json()["detail"]


def test_confirm_po_over_http(client):
    run = by_file(client, "07_lakshmi_scan.pdf")
    r = client.post(f"/api/runs/{run['id']}/actions", json={"action": "confirm-po", "po": "PO-2026-1077", "actor": "Meera"})
    assert r.status_code == 200 and r.json()["decision"] == "APPROVED"
    again = client.post(f"/api/runs/{run['id']}/actions", json={"action": "approve"})
    assert again.status_code == 409   # already decided


def test_event_stream_replays_history(client):
    run = by_file(client, "01_happy_apex.pdf")
    events = []
    with client.stream("GET", f"/api/runs/{run['id']}/stream?follow=false") as r:
        for line in r.iter_lines():
            if line.startswith("event: ready"):
                break
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    stages = [e["stage"] for e in events if e["type"] == "completed"]
    assert stages[:8] == ["intake", "read", "understand", "validate", "match", "risk", "decide", "act"]


def test_dashboard_numbers_add_up(client):
    d = client.get("/api/dashboard").json()
    assert sum(d["mix"].values()) == d["processed"] == 20
    assert d["open"]["count"] == len(d["queue"])
    assert {s["label"] for s in d["stopped"]["by"]} >= {"Duplicates", "Over-billing", "Bank-detail changes"}


def test_policy_what_if_over_http(client):
    r = client.post("/api/policy/simulate", json={"changes": {"tolerances.price_variance.auto_pct": 0.5}}).json()
    changed = [x["file"] for x in r["rows"] if x["changed"]]
    assert changed == ["02_happy_nimbus.pdf"]
    bad = client.post("/api/policy/simulate", json={"changes": {"buyer.gstin": "x"}})
    assert bad.status_code == 400


def test_upload_rejects_non_pdf(client):
    r = client.post("/api/runs", files={"files": ("notes.txt", b"hello", "text/plain")})
    assert r.status_code == 400


def test_upload_limits(client):
    many = [("files", (f"a{i}.pdf", b"%PDF-1.4", "application/pdf")) for i in range(11)]
    assert client.post("/api/runs", files=many).status_code == 400
    broken = client.post("/api/runs", files={"files": ("x.pdf", b"%PDF-1.4 not really a pdf", "application/pdf")})
    assert broken.status_code == 400 and "could not be opened" in broken.json()["detail"]


def test_only_the_finance_controller_can_release_a_bank_hold(client):
    run = by_file(client, "09_apex_newbank.pdf")
    assert client.get(f"/api/runs/{run['id']}").json()["who_can_act"] == {"role": "Finance controller", "people": ["Arjun"]}
    body = {"action": "approve", "comment": "Called the vendor on the number on file"}
    denied = client.post(f"/api/runs/{run['id']}/actions", json=body | {"actor": "Meera"})
    assert denied.status_code == 403 and "Finance controller" in denied.json()["detail"]
    ok = client.post(f"/api/runs/{run['id']}/actions", json=body | {"actor": "Arjun"})
    assert ok.status_code == 200 and ok.json()["decision"] == "APPROVED"
    queued = next(q for q in client.get("/api/dashboard").json()["payment_queue"] if q["run_id"] == run["id"])
    assert queued["due_date"]          # a human approval gets a due date from the vendor's terms too


def test_ui_route_never_serves_files_outside_the_build(client):
    r = client.get("/..%2f..%2fREADME.md")
    assert not r.text.startswith("# PaperTrail")


def test_reader_can_be_chosen_per_run(client):
    assert client.get("/api/health").json()["ai_available"] is False
    no_key = client.post("/api/demo/01_happy_apex/run?reader=llm")
    assert no_key.status_code == 400 and "No AI key" in no_key.json()["detail"]
    assert client.post("/api/demo/01_happy_apex/run?reader=magic").status_code == 400
    ok = client.post("/api/demo/01_happy_apex/run?reader=offline")
    assert ok.status_code == 200
    deadline = time.time() + 30
    while time.time() < deadline and client.get(f"/api/runs/{ok.json()['id']}").json()["run"]["status"] not in ("done", "error"):
        time.sleep(0.2)
    assert client.get(f"/api/runs/{ok.json()['id']}").json()["run"]["status"] == "done"


def test_saved_policy_lives_in_the_data_folder_and_reset_restores_it(client):
    from app import policy as pol
    r = client.post("/api/policy/apply", json={"changes": {"tolerances.price_variance.auto_pct": 0.5}})
    assert r.status_code == 200 and pol.ACTIVE_POLICY_PATH.exists()
    assert client.get("/api/policy").json()["edited"] is True
    assert "auto_pct: 1.0" in POLICY_PATH.read_text()          # the shipped policy is never modified
    assert client.post("/api/reset").json() == {"seed_runs": 8}
    assert not pol.ACTIVE_POLICY_PATH.exists() and client.get("/api/policy").json()["edited"] is False


# ---- simulator and policy file, without HTTP

def test_replay_with_unchanged_policy_reproduces_history(world):
    conn, _ = world
    assert simulate(conn, with_changes({}))["changed"] == 0


def test_trusting_inferred_pos_makes_the_human_step_unnecessary(world):
    conn, _ = world
    r = simulate(conn, with_changes({"matching.inferred_po": "auto"}))
    row = next(x for x in r["rows"] if x["file"] == "07_lakshmi_scan.pdf")
    assert row["after"] == "APPROVED" and any("no longer needed" in h for h in row["human"])
    assert r["touchless_after"] > r["touchless_before"]


def test_simulation_never_touches_the_real_database(world):
    conn, _ = world
    before = conn.execute("SELECT COUNT(*) FROM run_events").fetchone()[0]
    simulate(conn, with_changes({"tolerances.price_variance.review_pct": 1}))
    assert conn.execute("SELECT COUNT(*) FROM run_events").fetchone()[0] == before


def test_apply_to_file_keeps_comments_and_bumps_version(tmp_path):
    copy = tmp_path / "policy.yaml"
    shutil.copy(POLICY_PATH, copy)
    old = load_policy(copy)
    new_version = apply_to_file({"tolerances.price_variance.auto_pct": 0.5, "matching.inferred_po": "auto"}, copy)
    p = load_policy(copy)
    assert p.raw["tolerances"]["price_variance"]["auto_pct"] == 0.5 and p.raw["matching"]["inferred_po"] == "auto"
    assert new_version == p.version != old.version
    assert "# <= 1% AND <= auto_abs_inr" in copy.read_text()   # comments survive

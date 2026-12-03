import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import DATA  # noqa: E402
from app.policy import load_policy  # noqa: E402
from app.store.db import connect, reset  # noqa: E402


def invoice(name: str) -> Path:
    hits = list((DATA / "invoices").glob(f"{name}*.pdf")) + list((DATA / "seed_history").glob(f"{name}*.pdf"))
    assert hits, name
    return hits[0]


@pytest.fixture(autouse=True, scope="session")
def _shipped_policy_only(tmp_path_factory):
    """Tests always run against the shipped policy, never a copy edited in the local data folder."""
    from app import policy as pol
    mp = pytest.MonkeyPatch()
    mp.setattr(pol, "ACTIVE_POLICY_PATH", tmp_path_factory.mktemp("policy") / "policy.yaml")
    yield
    mp.undo()


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPERTRAIL_VAR", str(tmp_path))
    monkeypatch.setenv("READER", "offline")
    conn = connect(tmp_path / "test.db")
    reset(conn)
    yield conn
    conn.close()


@pytest.fixture
def policy():
    return load_policy()


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """Seed history + the 12 demo invoices processed in order (offline reader), like the live demo."""
    from app.pipeline.runner import process, resolve

    tmp = tmp_path_factory.mktemp("world")
    conn = connect(tmp / "world.db")
    reset(conn)
    manifest = json.loads((DATA / "manifest.json").read_text())
    results = {}
    for group in ("seed", "corpus"):
        for item in manifest[group]:
            r = process(ROOT / item["file"], conn=conn, reader="offline", is_seed=group == "seed")
            results[item["id"]] = r
            if item.get("human"):
                h = item["human"]
                results[item["id"] + ":after"] = resolve(r["run_id"], h["action"], actor="test", po=h["po"], conn=conn)
    yield conn, results
    conn.close()

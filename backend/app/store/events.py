"""Append-only event log. The CLI and the live run view (SSE) are both subscribers.

Every stage emits: started -> (progress)* -> completed | failed.
"""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from typing import Callable

from app.store.db import dumps

Subscriber = Callable[[dict], None]
_subscribers: list[Subscriber] = []
_lock = threading.Lock()
_local = threading.local()


class muted:
    """Context manager: events are still written to the (simulation) database but not broadcast,
    so a policy what-if replay never shows up in anyone's live view."""

    def __enter__(self):
        _local.muted = getattr(_local, "muted", 0) + 1

    def __exit__(self, *exc):
        _local.muted -= 1


def subscribe(fn: Subscriber) -> Callable[[], None]:
    with _lock:
        _subscribers.append(fn)

    def unsubscribe():
        with _lock:
            if fn in _subscribers:
                _subscribers.remove(fn)

    return unsubscribe


def publish_system(event: dict) -> None:
    """Broadcast a non-run event (demo reset, policy change) to live views."""
    event = {"run_id": None, "stage": "system", **event}
    with _lock:
        subs = list(_subscribers)
    for fn in subs:
        try:
            fn(event)
        except Exception:
            pass


class EventLog:
    def __init__(self, conn: sqlite3.Connection, run_id: int):
        self.conn = conn
        self.run_id = run_id
        row = conn.execute("SELECT COALESCE(MAX(seq), 0) AS s FROM run_events WHERE run_id=?", (run_id,)).fetchone()
        self.seq = row["s"]

    def emit(self, stage: str, type_: str, status: str | None = None, summary: str = "", payload=None) -> dict:
        self.seq += 1
        event = {
            "run_id": self.run_id, "seq": self.seq, "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "stage": stage, "type": type_, "status": status, "summary": summary, "payload": payload,
        }
        self.conn.execute(
            "INSERT INTO run_events (run_id, seq, ts, stage, type, status, summary, payload) VALUES (?,?,?,?,?,?,?,?)",
            (self.run_id, self.seq, event["ts"], stage, type_, status, summary, dumps(payload) if payload else None),
        )
        if getattr(_local, "muted", 0):
            return event
        with _lock:
            subs = list(_subscribers)
        for fn in subs:
            try:
                fn(event)
            except Exception:  # a broken subscriber must never break a run
                pass
        return event

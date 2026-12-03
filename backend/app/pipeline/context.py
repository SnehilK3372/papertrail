"""Shared state for one run through the pipeline."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from app.models import InvoiceExtraction, NormInvoice
from app.policy import Policy
from app.store.events import EventLog
from app.store.master import PO

STAGES = [
    ("intake", "Intake"),
    ("read", "Read"),
    ("understand", "Understand"),
    ("validate", "Validate"),
    ("match", "Match"),
    ("risk", "Risk & duplicates"),
    ("decide", "Decide"),
    ("act", "Act"),
]
STAGE_TITLES = dict(STAGES)


@dataclass
class Check:
    code: str
    stage: str
    status: str                 # pass | warn | fail | skip
    title: str
    message: str
    evidence: dict = field(default_factory=dict)
    note: bool = False          # a pass worth mentioning (e.g. variance inside tolerance)


@dataclass
class MatchResult:
    po: PO | None = None
    how: str = "none"           # explicit | inferred | confirmed | none
    score: float | None = None
    candidates: list[dict] = field(default_factory=list)
    pairs: list[dict] = field(default_factory=list)       # direct invoice-line -> PO-line matches
    bundles: list[dict] = field(default_factory=list)     # invoice line -> several PO lines
    unmatched: list[int] = field(default_factory=list)    # invoice line indexes
    allocations: list[dict] = field(default_factory=list)  # what this invoice bills, per PO line

    def as_dict(self) -> dict:
        return {
            "po_no": self.po.po_no if self.po else None, "how": self.how, "score": self.score,
            "candidates": self.candidates, "pairs": self.pairs, "bundles": self.bundles,
            "unmatched": self.unmatched, "allocations": self.allocations,
        }


@dataclass
class RunContext:
    conn: sqlite3.Connection
    run_id: int
    path: Path
    policy: Policy
    events: EventLog
    options: dict = field(default_factory=dict)
    sha256: str | None = None
    read_path: str | None = None          # digital | scan
    reader: str | None = None             # llm:<provider>/<model> | offline | oracle
    extraction: InvoiceExtraction | None = None
    verification: dict = field(default_factory=dict)
    inv: NormInvoice | None = None
    vendor: dict | None = None
    match: MatchResult = field(default_factory=MatchResult)
    checks: list[Check] = field(default_factory=list)
    decision: dict = field(default_factory=dict)
    llm_tokens: int = 0
    halted: bool = False                  # set by intake when the exact file was seen before

    def add(self, check: Check) -> Check:
        self.checks.append(check)
        return check

    def stage_checks(self, stage: str) -> list[Check]:
        return [c for c in self.checks if c.stage == stage]

    def check(self, code: str) -> Check | None:
        return next((c for c in self.checks if c.code == code), None)

"""Load and query the AP policy (policy.yaml)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

import yaml

from app.config import POLICY_PATH, VAR

# The shipped policy is POLICY_PATH (in the code). Edits saved from the UI go to a copy in the data folder, so they
# persist across restarts and code updates without changing tracked files. Reset demo deletes the copy.
ACTIVE_POLICY_PATH = VAR / "policy.yaml"

DECISION_ORDER = ["APPROVED", "NEEDS_REVIEW", "ON_HOLD", "REJECTED"]  # worst last


@dataclass
class Policy:
    raw: dict
    path: Path

    @property
    def version(self) -> str:
        return str(self.raw["policy_version"])

    @property
    def buyer_gstin(self) -> str:
        return self.raw["buyer"]["gstin"]

    @property
    def buyer_state(self) -> str:
        return str(self.raw["buyer"]["state_code"])

    def dec(self, *keys) -> Decimal:
        node = self.raw
        for k in keys:
            node = node[k]
        return Decimal(str(node))

    def get(self, *keys, default=None):
        node = self.raw
        for k in keys:
            if not isinstance(node, dict) or k not in node:
                return default
            node = node[k]
        return node

    def gst_slabs(self, on: date | None) -> list[Decimal]:
        slabs = sorted(self.raw["gst"]["slabs"], key=lambda s: s["from"], reverse=True)
        for s in slabs:
            if on is None or on >= date.fromisoformat(str(s["from"])):
                return [Decimal(str(r)) for r in s["rates"]]
        return [Decimal(str(r)) for r in slabs[-1]["rates"]]

    @property
    def people(self) -> dict:
        return self.raw.get("people") or {}

    @staticmethod
    def required_role(owner: str | None) -> str:
        """The role that may act on a decision owned by `owner`. Waits on outsiders are released by the AP team."""
        owner = (owner or "").split(" → ")[0].strip()
        return "AP team" if owner in ("", "Vendor", "Warehouse / receiving", "AP team", "Payment run") else owner

    def may_act(self, actor: str, owner: str | None) -> bool:
        if not self.people:          # no people configured: anyone may act
            return True
        roles = (self.people.get(actor) or {}).get("roles", [])
        return self.required_role(owner) in roles

    def people_with(self, role: str) -> list[str]:
        return [name for name, p in self.people.items() if role in (p.get("roles") or [])]

    def outcome_on_fail(self, code: str) -> str:
        rules = self.raw["decision_rules"]
        return rules.get("on_fail", {}).get(code, rules.get("default_on_fail", "ON_HOLD"))


def active_policy_path() -> Path:
    return ACTIVE_POLICY_PATH if ACTIVE_POLICY_PATH.exists() else POLICY_PATH


def restore_default_policy() -> None:
    ACTIVE_POLICY_PATH.unlink(missing_ok=True)


def load_policy(path: Path | None = None) -> Policy:
    path = path or active_policy_path()
    return Policy(raw=yaml.safe_load(path.read_text()), path=path)


def worst(decisions: list[str]) -> str:
    return max(decisions, key=DECISION_ORDER.index) if decisions else "APPROVED"

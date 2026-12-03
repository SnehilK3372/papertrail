"""Stage 7 Decide: a pure function of (checks, policy) -> decision.

Each failing check maps to an outcome via policy.yaml (decision_rules); any WARN means NEEDS_REVIEW.
The worst outcome wins: REJECTED > ON_HOLD > NEEDS_REVIEW > APPROVED.
Reasons are templated from the checks - deterministic and auditable. No LLM is involved.
"""
from __future__ import annotations

from app.money import inr
from app.pipeline.context import Check, RunContext
from app.policy import Policy, worst

# When several checks lead to the same outcome, the first in this list explains the decision.
PRIORITY = ["SYS-01", "DUP-01", "DUP-02", "DUP-03", "DOC-02", "VEN-02", "PO-05", "SVC-02", "RSK-01", "VEN-01",
            "VEN-03", "DOC-01", "PO-01", "PO-02", "GRN-01", "SVC-01", "PO-04", "PO-03", "DOC-05", "DOC-03",
            "DOC-04", "TAX-01", "TAX-02", "TAX-03", "POL-01"]

# code -> (owner, next action, release condition)
ACTIONS = {
    "SYS-01": ("AP team", "Process this invoice by hand - the automation hit an error", None),
    "DUP-01": ("AP team", "Discard: this exact file was already processed", None),
    "DUP-02": ("AP team → vendor", "Do not pay. Tell the vendor this invoice was already received", None),
    "DUP-03": ("AP team → vendor", "Do not pay. Ask the vendor whether this is a re-send of the earlier invoice", None),
    "DOC-02": ("AP team → vendor", "Nothing to pay. If goods/services were supplied, ask for a tax invoice", None),
    "VEN-02": ("Procurement", "Do not pay a blocked vendor; escalate to procurement", None),
    "PO-05": ("AP team → vendor", "Return the invoice: it bills beyond the PO. If extra goods were genuinely "
                                  "supplied, procurement must raise a new PO and the vendor re-invoice against it", None),
    "SVC-02": ("AP team → vendor", "Do not pay: this service period is already billed", None),
    "RSK-01": ("Finance controller", "Call the vendor on the phone number in the vendor master (not the one on the "
                                     "invoice) to confirm the bank change", "Bank change confirmed by call-back AND "
                                     "vendor master updated by a second person (maker-checker)"),
    "VEN-01": ("Procurement", "Onboard the vendor (KYC, GSTIN, bank verification) before payment",
               "Vendor approved in the vendor master"),
    "VEN-03": ("AP reviewer", "Check the GSTIN on the invoice against the vendor master", None),
    "DOC-01": ("Vendor", "Ask the vendor for a corrected invoice with the missing details", "Corrected invoice received"),
    "PO-01": ("AP reviewer", "Confirm the suggested PO, or pick another", None),
    "PO-02": ("Procurement", "Check the PO: it is closed or belongs to another vendor", "Valid open PO linked"),
    "GRN-01": ("Warehouse / receiving", "Confirm receipt of the remaining goods, or ask the vendor for a credit note",
               "GRN covers the billed quantity"),
    "SVC-01": ("Vendor", "Ask the vendor to state the service period on the invoice", "Corrected invoice received"),
    "PO-04": ("AP reviewer", "Accept the price variance or query it with procurement", None),
    "PO-03": ("AP reviewer", "Review the invoice lines that are not on the PO", None),
    "DOC-05": ("AP reviewer", "Verify the highlighted values against the PDF", None),
    "DOC-03": ("AP reviewer", "Check the line arithmetic; ask the vendor to correct it if wrong", None),
    "DOC-04": ("AP reviewer", "Check the totals; ask the vendor to correct them if wrong", None),
    "TAX-01": ("AP reviewer", "Wrong GST type for this supply - ask the vendor for a corrected invoice", None),
    "TAX-02": ("AP reviewer", "GST rate is not a legal slab - ask the vendor", None),
    "TAX-03": ("AP reviewer", "Tax amount doesn't match base × rate - ask the vendor", None),
    "POL-01": ("Finance manager", "Approve: invoice is above the auto-approval limit", None),
}
HOLD_ACTIONS = {
    "PO-01": ("Procurement", "Find or raise the PO this invoice belongs to", "PO linked to the invoice"),
    "PO-04": ("Procurement", "Price is above the PO beyond tolerance: get a revised invoice or credit note, or "
                             "amend the PO", "Revised invoice or PO amendment"),
}


def outcome(check: Check, policy: Policy) -> str | None:
    if check.status == "fail":
        return policy.outcome_on_fail(check.code)
    if check.status == "warn":
        return "NEEDS_REVIEW"
    return None


def decide(checks: list[Check], policy: Policy) -> dict:
    outcomes = [(c, outcome(c, policy)) for c in checks]
    flagged = [(c, o) for c, o in outcomes if o]
    decision = worst([o for _, o in flagged])
    reasons = sorted(flagged, key=lambda co: (-["APPROVED", "NEEDS_REVIEW", "ON_HOLD", "REJECTED"].index(co[1]),
                                              PRIORITY.index(co[0].code) if co[0].code in PRIORITY else 99))
    notes = [c for c in checks if c.status == "pass" and c.note]
    if decision == "APPROVED":
        n = sum(1 for c in checks if c.status == "pass")
        headline = f"All {n} checks passed" + (f", with {len(notes)} note{'s' if len(notes) > 1 else ''}" if notes else "")
        owner, action, release, primary = "Payment run", "Queued for payment", None, None
    else:
        primary_check = reasons[0][0]
        primary = primary_check.code
        headline = primary_check.message
        owner, action, release = (HOLD_ACTIONS.get(primary) if decision == "ON_HOLD" and primary in HOLD_ACTIONS
                                  else ACTIONS.get(primary, ("AP reviewer", "Review", None)))
    return {
        "decision": decision, "primary_code": primary, "headline": headline,
        "reasons": [{"code": c.code, "status": c.status, "outcome": o, "title": c.title, "text": c.message}
                    for c, o in reasons],
        "notes": [{"code": c.code, "title": c.title, "text": c.message} for c in notes],
        "owner": owner, "next_action": action, "release_condition": release,
        "policy_version": policy.version,
    }


def run(ctx: RunContext) -> str:
    inv, pol = ctx.inv, ctx.policy
    limit = pol.dec("approvals", "auto_approve_limit_inr")
    if inv and inv.total is not None and inv.doc_type == "invoice":
        over = inv.total > limit
        ctx.add(Check("POL-01", "decide", "warn" if over else "pass", "Auto-approval limit",
                      f"{inr(inv.total)} is above the {inr(limit, 0)} auto-approval limit - a manager must approve"
                      if over else f"{inr(inv.total)} is within the {inr(limit, 0)} auto-approval limit"))
    ctx.decision = decide(ctx.checks, pol)
    d = ctx.decision
    return f"{d['decision'].replace('_', ' ')} - {d['headline']}"

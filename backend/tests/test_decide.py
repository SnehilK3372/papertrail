from app.pipeline.context import Check
from app.pipeline.decide import decide


def c(code, status, msg="m"):
    return Check(code, "x", status, code, msg)


def test_all_pass_is_approved(policy):
    d = decide([c("DOC-01", "pass"), c("PO-01", "pass")], policy)
    assert d["decision"] == "APPROVED" and d["primary_code"] is None


def test_warn_means_review(policy):
    assert decide([c("PO-01", "warn")], policy)["decision"] == "NEEDS_REVIEW"


def test_worst_outcome_wins(policy):
    d = decide([c("PO-01", "warn"), c("GRN-01", "fail"), c("PO-05", "fail", "over")], policy)
    assert d["decision"] == "REJECTED" and d["primary_code"] == "PO-05"
    assert [r["code"] for r in d["reasons"]] == ["PO-05", "GRN-01", "PO-01"]


def test_fail_mapped_by_policy(policy):
    assert decide([c("DOC-03", "fail")], policy)["decision"] == "NEEDS_REVIEW"   # policy maps maths errors to review
    assert decide([c("RSK-01", "fail")], policy)["decision"] == "ON_HOLD"        # default on fail
    assert decide([c("DUP-02", "fail")], policy)["decision"] == "REJECTED"


def test_policy_change_changes_decision_not_code(policy):
    policy.raw["decision_rules"]["on_fail"]["DOC-03"] = "ON_HOLD"
    assert decide([c("DOC-03", "fail")], policy)["decision"] == "ON_HOLD"


def test_hold_has_owner_and_release_condition(policy):
    d = decide([c("RSK-01", "fail")], policy)
    assert d["owner"] == "Finance controller" and "maker-checker" in d["release_condition"]


def test_skips_and_notes_do_not_affect_decision(policy):
    note = Check("PO-04", "x", "pass", "Prices", "0.8% inside band", note=True)
    d = decide([c("GRN-01", "skip"), note], policy)
    assert d["decision"] == "APPROVED" and d["notes"][0]["code"] == "PO-04"

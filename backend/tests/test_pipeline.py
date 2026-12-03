"""End-to-end behaviour on the demo corpus (offline reader)."""
import json
from decimal import Decimal as D

import pytest

from app.config import EXPECTED_DIR
from app.models import InvoiceExtraction
from app.pipeline import runner, stage_read
from app.pipeline.runner import process, resolve
from app.rules import gstin
from app.store import ledger, master
from conftest import invoice

EXPECTED = {
    "01_happy_apex": ("APPROVED", None), "02_happy_nimbus": ("APPROVED", None),
    "03_brightclean_nov": ("APPROVED", None), "04_ergoform_a": ("APPROVED", None),
    "05_ergoform_b": ("APPROVED", None), "06_ergoform_c": ("REJECTED", "PO-05"),
    "07_lakshmi_scan": ("NEEDS_REVIEW", "PO-01"), "08_brightclean_oct_resend": ("REJECTED", "DUP-02"),
    "09_apex_newbank": ("ON_HOLD", "RSK-01"), "10_nimbus_no_number": ("ON_HOLD", "DOC-01"),
    "11_apex_short_receipt": ("ON_HOLD", "GRN-01"), "12_ergoform_quotation": ("REJECTED", "DOC-02"),
}


@pytest.mark.parametrize("name", EXPECTED)
def test_demo_decisions(world, name):
    _, results = world
    decision, primary = EXPECTED[name]
    assert results[name]["decision"] == decision
    assert results[name]["primary_code"] == primary


def test_ec1_po_ledger_after_split_billing(world):
    conn, results = world
    po = master.po(conn, "PO-2026-1042")
    rows = {r["line_no"]: r for r in ledger.po_summary(conn, po)}
    assert rows[1]["consumed"] == 100 and rows[1]["remaining"] == 0     # 60 + 40 chairs
    assert rows[2]["consumed"] == 1                                       # installation, via the bundle
    assert rows[3]["remaining"] == 1                                      # warranty still open
    assert any("PO lines 1 + 2" in r["text"] for r in results["05_ergoform_b"]["notes"])


def test_ec2_human_confirm_approves_and_consumes(world):
    conn, results = world
    assert results["07_lakshmi_scan:after"]["decision"] == "APPROVED"
    po = master.po(conn, "PO-2026-1077")
    assert ledger.po_summary(conn, po)[0]["consumed"] == 1000
    acts = conn.execute("SELECT * FROM human_actions WHERE action='confirm-po'").fetchall()
    assert acts and acts[0]["detail"] == "PO-2026-1077"


def test_ec3_recurring_is_not_a_duplicate_but_resend_is(world):
    _, results = world
    nov = results["03_brightclean_nov"]
    assert nov["decision"] == "APPROVED" and any(n["code"] == "DUP-03" for n in nov["notes"])
    codes = {r["code"] for r in results["08_brightclean_oct_resend"]["reasons"]}
    assert {"DUP-02", "DUP-03", "SVC-02"} <= codes   # caught three independent ways


def test_ec4_bank_change_never_reaches_payment(world):
    conn, results = world
    run_id = results["09_apex_newbank"]["run_id"]
    assert conn.execute("SELECT COUNT(*) FROM payment_queue WHERE run_id=?", (run_id,)).fetchone()[0] == 0
    assert results["09_apex_newbank"]["email"]["kind"] == "internal"   # call-back task, not a reply to the vendor


def test_payment_queue_always_uses_master_bank_account(world):
    conn, _ = world
    for row in conn.execute("SELECT q.bank_account_last4, v.bank_account FROM payment_queue q JOIN vendors v USING (vendor_id)"):
        assert row["bank_account"].endswith(row["bank_account_last4"])


def test_exact_same_file_is_rejected(db):
    process(invoice("01_happy_apex"), conn=db)
    again = process(invoice("01_happy_apex"), conn=db)
    assert again["decision"] == "REJECTED" and again["primary_code"] == "DUP-01"


def test_stricter_policy_changes_the_decision(db, policy):
    """Configuration, not code: tighten the auto band and the 0.8% variance needs review."""
    policy.raw["tolerances"]["price_variance"]["auto_pct"] = 0.5
    r = process(invoice("02_happy_nimbus"), conn=db, policy=policy)
    assert r["decision"] == "NEEDS_REVIEW" and r["primary_code"] == "PO-04"
    assert r["policy_version"] == policy.version


def test_inferred_po_can_be_trusted_by_policy(db, policy):
    policy.raw["matching"]["inferred_po"] = "auto"
    r = process(invoice("07_lakshmi_scan"), conn=db, policy=policy)
    assert r["decision"] == "APPROVED" and r["po"] == "PO-2026-1077"


def test_reject_releases_reservation(db):
    r = process(invoice("11_apex_short_receipt"), conn=db)
    assert ledger.billed_qty(db, "PO-2026-1068", 1) == D(50)            # reserved while on hold
    resolve(r["run_id"], "reject", actor="test", conn=db)
    assert ledger.billed_qty(db, "PO-2026-1068", 1) == D(0)


def test_errors_fail_closed(db, monkeypatch):
    def boom(ctx):
        raise RuntimeError("simulated crash")
    stages = [(k, boom if k == "match" else f) for k, f in runner.STAGE_FUNCS]
    monkeypatch.setattr(runner, "STAGE_FUNCS", stages)
    r = process(invoice("01_happy_apex"), conn=db)
    assert r["decision"] == "ON_HOLD" and r["primary_code"] == "SYS-01"
    assert db.execute("SELECT COUNT(*) FROM payment_queue").fetchone()[0] == 0
    assert db.execute("SELECT status FROM runs WHERE id=?", (r["run_id"],)).fetchone()[0] == "error"


def _oracle_with(monkeypatch, name, **changes):
    """Feed the pipeline a modified reading of a real PDF, to test rules not covered by the demo corpus."""
    truth = json.loads((EXPECTED_DIR / f"{name}.json").read_text())["truth"]
    truth.update(changes)
    monkeypatch.setattr(stage_read.oracle_reader, "read", lambda src: InvoiceExtraction.model_validate(truth))


def test_wrong_gst_type_needs_review(db, monkeypatch):
    _oracle_with(monkeypatch, "01_happy_apex", cgst=None, sgst=None, igst="11538.00")   # IGST on a same-state supply
    r = process(invoice("01_happy_apex"), conn=db, reader="oracle")
    assert r["decision"] == "NEEDS_REVIEW" and r["primary_code"] == "TAX-01"


def test_blocked_vendor_is_rejected(db, monkeypatch):
    _oracle_with(monkeypatch, "01_happy_apex", vendor_gstin=gstin.make("07", "AAKCZ8890B"),
                 vendor_name="Zenith Print House Pvt. Ltd.")
    r = process(invoice("01_happy_apex"), conn=db, reader="oracle")
    assert r["decision"] == "REJECTED" and r["primary_code"] == "VEN-02"


def test_unknown_vendor_is_held_for_onboarding(db, monkeypatch):
    _oracle_with(monkeypatch, "01_happy_apex", vendor_gstin=gstin.make("29", "AAACX1234P"),
                 vendor_name="Unknown Traders")
    r = process(invoice("01_happy_apex"), conn=db, reader="oracle")
    assert r["decision"] == "ON_HOLD" and r["primary_code"] == "VEN-01" and r["owner"] == "Procurement"


def test_every_stage_emits_events(db):
    r = process(invoice("01_happy_apex"), conn=db)
    stages = [row["stage"] for row in db.execute(
        "SELECT stage FROM run_events WHERE run_id=? AND type='completed'", (r["run_id"],))]
    assert stages == ["intake", "read", "understand", "validate", "match", "risk", "decide", "act", "run"]

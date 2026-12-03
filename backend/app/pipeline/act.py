"""Stage 8 Act: do what the decision says.

APPROVED     -> payment queue (stand-in for ERP posting) + PO ledger 'consumed'
NEEDS_REVIEW -> exception queue + PO ledger 'reserved' (so a second invoice can't claim the same balance)
ON_HOLD      -> hold with owner + release condition + PO ledger 'reserved'
REJECTED     -> nothing on the ledger; vendor email drafted
Emails are DRAFTED for a human to send - never sent automatically.
"""
from __future__ import annotations

from datetime import timedelta

from app.money import inr
from app.pipeline.context import RunContext
from app.store import ledger
from app.store.db import dumps


def draft_email(ctx: RunContext) -> dict | None:
    d, inv, v = ctx.decision, ctx.inv, ctx.vendor or {}
    code = d.get("primary_code")
    no = inv.invoice_number if inv and inv.invoice_number else "(no number)"
    name = v.get("legal_name") or (inv.vendor_name if inv else "Vendor")
    to = v.get("email", "")
    sign = "\n\nRegards,\nAccounts Payable\nKestrel Home Pvt. Ltd."
    reason = d.get("headline", "")
    if code in ("DUP-01", "SYS-01"):
        return None
    if d["decision"] == "APPROVED" and ctx.match and ctx.match.how == "confirmed":
        return {"kind": "vendor", "to": to, "subject": f"Invoice {no} processed - please quote our PO number",
                "body": f"Dear {name},\n\nThank you - invoice {no} has been matched to our purchase order "
                        f"{ctx.match.po.po_no} and approved for payment. To help us pay you faster, please quote "
                        f"our PO number on future invoices." + sign}
    if d["decision"] == "REJECTED":
        body = {
            "DOC-02": f"Dear {name},\n\nWe received your document {no}. It is a quotation, not a tax invoice, so "
                      f"there is nothing for us to pay. If you have supplied goods or services against one of our "
                      f"purchase orders, please send a tax invoice quoting the PO number.",
            "PO-05": f"Dear {name},\n\nWe are unable to accept invoice {no}: {reason}\n\nIf additional goods were "
                     f"supplied at our request, our procurement team will raise a new purchase order; please "
                     f"re-invoice against it. Otherwise, please cancel this invoice.",
        }.get(code, f"Dear {name},\n\nWe will not be processing invoice {no}: {reason}\n\nIf you believe this is "
                    f"a new, separate invoice, please reply with the details.")
        subject = (f"Your quotation {no} - not an invoice" if code == "DOC-02" else f"Invoice {no} - not accepted")
        return {"kind": "vendor", "to": to, "subject": subject, "body": body + sign}
    if d["decision"] == "ON_HOLD":
        if code == "DOC-01":
            missing = ", ".join(next(c.evidence.get("missing", []) for c in ctx.checks if c.code == "DOC-01"))
            return {"kind": "vendor", "to": to, "subject": "Your invoice is missing required details",
                    "body": f"Dear {name},\n\nWe received your invoice dated "
                            f"{inv.invoice_date.strftime('%d %b %Y') if inv.invoice_date else '(undated)'} for "
                            f"{inr(inv.total)}. It is missing: {missing.replace('_', ' ')}. Please send a corrected "
                            f"tax invoice so we can process payment." + sign}
        if code == "RSK-01":
            ev = next(c.evidence for c in ctx.checks if c.code == "RSK-01")
            return {"kind": "internal", "to": "Finance controller", "subject": f"Verify bank change - {name}",
                    "body": f"Invoice {no} from {name} asks for payment to a NEW account {ev['invoice_account']} "
                            f"({ev['invoice_ifsc']}). Master has {ev['master_account']} ({ev['master_ifsc']}).\n\n"
                            f"1. Call the vendor on the number ON FILE: {ev['phone_on_file']} (do not use contact "
                            f"details from the invoice or the email it came with).\n2. If confirmed, a second person "
                            f"updates the vendor master (maker-checker).\n3. Release the hold. Until then, do not pay."}
        if code == "GRN-01":
            return {"kind": "internal", "to": "Warehouse / receiving", "subject": f"Receipt check - {no} ({name})",
                    "body": f"{reason}\n\nPlease confirm whether the remaining goods have arrived and record a GRN, "
                            f"or tell AP so we can request a credit note."}
    return None


def run(ctx: RunContext) -> str:
    d = ctx.decision
    conn, run_id = ctx.conn, ctx.run_id
    allocations = ctx.match.allocations if ctx.match else []
    ledger.clear(conn, run_id)
    actions = []
    if d["decision"] == "APPROVED":
        ledger.write(conn, run_id, allocations, "consumed")
        inv, v = ctx.inv, ctx.vendor
        due = inv.invoice_date + timedelta(days=int(v["payment_terms_days"])) if inv.invoice_date else None
        conn.execute(
            "INSERT INTO payment_queue (run_id, vendor_id, vendor_name, invoice_number, amount, due_date, "
            "bank_account_last4, queued_at) VALUES (?,?,?,?,?,?,?,?)",
            (run_id, v["vendor_id"], v["legal_name"], inv.invoice_number, str(inv.total),
             due.isoformat() if due else None, v["bank_account"][-4:], ledger.now()))
        actions.append(f"queued {inr(inv.total)} for payment" + (f" (due {due:%d %b})" if due else ""))
        if allocations:
            actions.append(f"PO ledger: {len(allocations)} line(s) consumed")
    elif d["decision"] in ("NEEDS_REVIEW", "ON_HOLD"):
        ledger.write(conn, run_id, allocations, "reserved")
        actions.append(f"sent to {d['owner']}")
        if allocations:
            actions.append(f"PO ledger: {len(allocations)} line(s) reserved")
    else:
        actions.append("nothing posted")
    email = draft_email(ctx)
    if email:
        actions.append(f"{'vendor email' if email['kind'] == 'vendor' else 'internal task'} drafted")
    conn.execute(
        "INSERT OR REPLACE INTO decisions (run_id, decision, primary_code, headline, reasons, owner, next_action, "
        "release_condition, policy_version, email_draft, match, decided_by, decided_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (run_id, d["decision"], d["primary_code"], d["headline"], dumps({"reasons": d["reasons"], "notes": d["notes"]}),
         d["owner"], d["next_action"], d["release_condition"], d["policy_version"], dumps(email) if email else None,
         dumps(ctx.match.as_dict()) if ctx.match else None, ctx.options.get("actor", "system"), ledger.now()))
    d["email"] = email
    return " · ".join(actions)

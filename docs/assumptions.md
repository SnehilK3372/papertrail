# Assumptions log

The brief says: treat ambiguity as part of the exercise — make an assumption, note it, move on.
These are the ones to point at during the live pitch.

| # | Assumption | Where it lives |
|---|---|---|
| A1 | The buyer is one legal entity, Kestrel Home Pvt. Ltd., registered in Karnataka (state code 29). Place of supply is Karnataka. | `policy.yaml → buyer` |
| A2 | Goods are 3-way matched (PO + GRN + invoice). Services billed by period are 2-way matched, and the service period must be on the invoice. A warranty billed up front needs no receipt. | `po_lines.csv → receipt` |
| A3 | Price tolerance per line: ≤ 1% **and** ≤ ₹2,000 → auto-pass with a note; ≤ 5% → review; above → hold. Cheaper than the PO always passes. | `policy.yaml → tolerances` |
| A4 | Invoices above ₹5,00,000 need a manager even when every check passes. | `policy.yaml → approvals` |
| A5 | An invoice is approved or held as a whole — no partial approvals. | design |
| A6 | Bank details on an invoice are a **signal**, never an **update**. Payment always uses the vendor master. A change needs a call-back on the number on file by the Finance controller, and the vendor master is then updated by a second person outside this system (maker-checker). | `RSK-01`, payment queue |
| A7 | INR only; one invoice per PDF; single-page invoices in the demo set. | scope |
| A8 | The vendor master, PO register and GRN log are CSV snapshots standing in for an ERP. | `data/master/` |
| A9 | "Approved" means *queued for payment*. Nothing ever moves money. | Act stage |
| A10 | Ambiguous numeric dates are DD/MM (Indian convention). | `rules/dates.py` |
| A11 | GST rates on the synthetic invoices are illustrative. The system checks that a rate is a legal slab **for the invoice date** (0/5/18/40% from 22 Sep 2025) and that the maths is right — it does not check HSN → rate classification. | `policy.yaml → gst` |
| A12 | An inferred PO always goes to a human by default (a wrong match silently consumes another PO's budget). Set `inferred_po: auto` to trust high scores. | `policy.yaml → matching` |
| A13 | "No PO, no pay": billing beyond what is left on a PO is rejected; procurement must raise a new PO and the vendor re-invoice. | `PO-05` |
| A14 | Duplicate checks compare against invoices that were not themselves rejected. | `risk.py` |
| A15 | Pending invoices (review / hold) **reserve** PO balance, so two pending invoices can't both claim it; rejection releases it. | `store/ledger.py` |
| A16 | All companies, GSTINs, people and bank accounts are fictional; data dated Aug–Nov 2026 (FY 2026-27). | `generator/spec.py` |
| A17 | Three demo users and no login: Meera (AP clerk), Arjun (Finance controller) and Priya (Procurement). Roles come from the policy file; a real deployment would map single sign-on groups to them. | `policy.yaml → people` |
| A18 | The public demo is one shared workspace. Anyone with the link can run invoices, act on them or reset the demo; reset also restores the shipped policy. | `docs/deploy.md` |

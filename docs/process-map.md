# Process map — AP invoice processing (the SOP)

Written the way an AP lead would sign it off. Stage names and check codes are the same here, in the
code (`backend/app/pipeline/`), in the CLI output and in the web UI.

**Goal:** every vendor invoice ends in exactly one of four decisions, with the reason, the owner and the next step.
**Input:** one invoice PDF (digital or scanned). **Reference data:** vendor master, PO register, GRN log (`data/master/`).
**Policy:** `backend/app/policy/policy.yaml` — the only place tolerances, limits and outcomes are configured.

## The steps

| # | Stage | What happens | Checks |
|---|---|---|---|
| 1 | **Intake** | Fingerprint the file (SHA-256). If this exact file was seen before, stop and point to the earlier run. | `DUP-01` |
| 2 | **Read** | Text layer? → *digital path* (exact words with positions). No text layer → *scan path* (300 dpi, de-skew, shadow flattening, table-rule removal, OCR). An LLM (or the built-in reader) turns the page into fields + line items, each with evidence. Every value is then checked against the document's own text. If the maths doesn't add up, the LLM gets **one** targeted re-read. | — |
| 3 | **Understand** | Money → exact decimals; dates (DD/MM); canonical invoice number; vendor by GSTIN, then by name; GST-inclusive prices → pre-tax. | — |
| 4 | **Validate** | Is it a tax invoice? Required fields? Line maths, totals, GST type, legal rate slab, tax amount. Are critical values verified? | `DOC-01..05`, `TAX-01..03` |
| 5 | **Match** | Find the PO (quoted, or inferred and scored). Match lines (Hungarian algorithm), explain bundled lines (subset-sum), check price tolerance, PO balance (ledger) and receipts (GRN for goods, service period for services). | `PO-01..05`, `GRN-01`, `SVC-01..02` |
| 6 | **Risk & duplicates** | Vendor known and approved; GSTIN valid and matches; bank details match the master; duplicate number (canonical); lookalike (amount + lines + period/date). | `VEN-01..03`, `RSK-01`, `DUP-02..03` |
| 7 | **Decide** | Auto-approval limit. Then: each failing check → outcome from policy; any warning → review; **worst wins**. | `POL-01` |
| 8 | **Act** | Approved → payment queue + PO ledger *consumed*. Review/hold → owner's queue + ledger *reserved*. Rejected → nothing posted. Vendor emails / internal tasks are **drafted, never sent**. | — |

```mermaid
flowchart TD
    A["Invoice PDF"] --> B["1 · Intake<br/>fingerprint file"]
    B -- "seen before" --> J
    B --> C{"Text layer?"}
    C -- "yes" --> D["2a · Digital read"]
    C -- "no" --> E["2b · Scan read<br/>de-skew + OCR"]
    D --> F["3 · Understand"]
    E --> F
    F --> G["4 · Validate"]
    G --> H["5 · Match<br/>PO, lines, bundles, ledger, GRN"]
    H --> I["6 · Risk and duplicates"]
    I --> J["7 · Decide<br/>policy.yaml, worst wins"]
    J --> K1["APPROVED"]
    J --> K2["NEEDS REVIEW"]
    J --> K3["ON HOLD"]
    J --> K4["REJECTED"]
    K2 -- "human confirms / overrides" --> J
```

## The four decisions

| Decision | Meaning | Ledger | Who acts |
|---|---|---|---|
| ✅ APPROVED | Every check passed (or passed inside tolerance) | consumed | nobody — payment queue |
| 🟡 NEEDS REVIEW | Probably fine; a judgment call is needed. The system pre-fills its recommendation | reserved | AP reviewer / approver |
| 🟠 ON HOLD | Blocked until something specific happens — always has an **owner** and a **release condition** | reserved | warehouse / procurement / vendor / finance controller |
| 🔴 REJECTED | Must not be paid | nothing | AP → vendor (email drafted) |

"Fail closed": any processing error ends ON HOLD (`SYS-01`) for a human — never in the payment queue.

## Check catalogue

| Code | Check | If it fails |
|---|---|---|
| DUP-01 | Same file seen before | REJECTED |
| DOC-01 | Invoice number, date, vendor, total present | ON HOLD → vendor |
| DOC-02 | Document is a tax invoice (not a quotation / proforma / statement) | REJECTED |
| DOC-03 | Each line: qty × rate = amount | NEEDS REVIEW |
| DOC-04 | Lines + tax = total | NEEDS REVIEW |
| DOC-05 | Critical values found in the document text | (warn) NEEDS REVIEW |
| TAX-01 | Same state → CGST+SGST; different states → IGST | NEEDS REVIEW |
| TAX-02 | Rate is a legal GST slab for the invoice date | NEEDS REVIEW |
| TAX-03 | Tax = taxable value × rate | NEEDS REVIEW |
| PO-01 | PO identified (inferred → warn → NEEDS REVIEW) | ON HOLD → procurement |
| PO-02 | PO open and issued to this vendor | ON HOLD |
| PO-03 | Every invoice line maps to the PO (bundles explained) | NEEDS REVIEW |
| PO-04 | Price within tolerance (auto band → note; review band → warn) | ON HOLD |
| PO-05 | Quantity within what is **left** on the PO | REJECTED |
| GRN-01 | Billed ≤ received − already billed (goods) | ON HOLD → warehouse |
| SVC-01 | Service period stated (services) | ON HOLD → vendor |
| SVC-02 | Service period not billed before | REJECTED |
| VEN-01 | Vendor in the vendor master | ON HOLD → procurement |
| VEN-02 | Vendor approved (not blocked) | REJECTED |
| VEN-03 | GSTIN valid and matches master (same PAN, other state → warn) | ON HOLD |
| RSK-01 | Bank details on the invoice match the master | ON HOLD → finance controller |
| DUP-02 | Same vendor + same canonical invoice number | REJECTED |
| DUP-03 | Lookalike: amount ±0.5%, ≥90% same lines, same service period (services) / within 60 days (goods) | REJECTED |
| POL-01 | Total within the auto-approval limit | (warn) NEEDS REVIEW → manager |

Outcomes come from `decision_rules` in `policy.yaml`; changing them changes decisions without touching code.

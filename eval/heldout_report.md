# Held-out evaluation: unseen invoice layouts

12 invoices from 4 fictional vendors in 4 layouts that the built-in reader was not developed against (books, freelance, letterhead, stacked); 4 are phone scans. They use wording such as "Invoice #", "Ref:", "Dt.", "Document No." (label above the value), "P.O.#", the PO quoted inside a sentence, "Net Payable" and "Amount due". Made by `generator/make_heldout.py`; scored by `eval/run_heldout.py` with the same field rules as `eval/report.md`.

A wrong field is either **missed** (the reader returned nothing, so the invoice goes to a person) or **wrong** (the reader returned a value the PDF doesn't print).

| Reader | Field accuracy | Missed | Wrong value | Time |
|---|---|---|---|---|
| offline | **168/234 (72%)** | 59 | 7 | 7.8 s |

For comparison, the offline reader scores 390/390 (100%) on the four layouts it was built for (`eval/report.md`).

**History.** First run, before any reader change (commit 5ee1ccd): offline reader 167/234 fields (71%), 59 missed, 8 wrong values. Since then, one reader change was prompted by this set: an IFSC is now taken from a line labelled "IFSC" / "IFS Code" first, because the bare pattern also matched the word PHOTOGRAPHY in a line item. Numbers above include that fix, so they are no longer a fully clean held-out measurement. The next reader change made because of this set needs a fresh held-out set.

## Reader: offline

### By layout

| Layout | Invoices | Field accuracy |
|---|---|---|
| books | 3 | 41/57 (72%) |
| freelance | 3 | 46/57 (81%) |
| letterhead | 3 | 42/60 (70%) |
| stacked | 3 | 39/60 (65%) |
| *all digital* | 8 | 119/159 (75%) |
| *all scan* | 4 | 49/75 (65%) |

### By field

| Field | Correct | Missed | Wrong value |
|---|---|---|---|
| doc_type | 12/12 (100%) | 0 | 0 |
| vendor_gstin | 12/12 (100%) | 0 | 0 |
| invoice_number | 0/12 (0%) | 12 | 0 |
| invoice_date | 6/12 (50%) | 6 | 0 |
| po_reference | 2/12 (17%) | 10 | 0 |
| tax_inclusive | 12/12 (100%) | 0 | 0 |
| subtotal | 6/12 (50%) | 6 | 0 |
| cgst | 9/12 (75%) | 3 | 0 |
| sgst | 9/12 (75%) | 3 | 0 |
| igst | 12/12 (100%) | 0 | 0 |
| total | 3/12 (25%) | 9 | 0 |
| bank_account | 9/12 (75%) | 3 | 0 |
| bank_ifsc | 11/12 (92%) | 0 | 1 |
| service_period | 9/12 (75%) | 3 | 0 |
| line_count | 5/12 (42%) | 1 | 6 |
| line quantity | 17/18 (94%) | 1 | 0 |
| line unit_price | 17/18 (94%) | 1 | 0 |
| line amount | 17/18 (94%) | 1 | 0 |

### By invoice

| Invoice | Layout | Path | Fields | Missed | Wrong value |
|---|---|---|---|---|---|
| H01_books_licence | books | digital | 17/21 | invoice_number, po_reference, cgst, sgst | - |
| H02_books_seats | books | digital | 14/18 | invoice_number, po_reference, cgst, sgst | - |
| H03_books_support_scan | books | scan | 10/18 | invoice_number, cgst, sgst, service_period, line_count, line1.quantity, line1.unit_price, line1.amount | - |
| H04_letter_waterproofing | letterhead | digital | 15/21 | invoice_number, invoice_date, po_reference, subtotal, total | line_count |
| H05_letter_painting_incl | letterhead | digital | 12/18 | invoice_number, invoice_date, po_reference, subtotal, total | line_count |
| H06_letter_plumbing_scan | letterhead | scan | 15/21 | invoice_number, invoice_date, po_reference, subtotal, total | line_count |
| H07_grid_instruments | stacked | digital | 17/24 | invoice_number, invoice_date, po_reference, subtotal, total, bank_account | line_count |
| H08_grid_amc | stacked | digital | 11/18 | invoice_number, invoice_date, po_reference, subtotal, total, bank_account | line_count |
| H09_grid_meter_scan | stacked | scan | 11/18 | invoice_number, invoice_date, po_reference, subtotal, total, bank_account | line_count |
| H10_agency_shoot | freelance | digital | 17/21 | invoice_number, po_reference, total, service_period | - |
| H11_agency_social | freelance | digital | 16/18 | invoice_number, total | - |
| H12_agency_reel_scan | freelance | scan | 13/18 | invoice_number, po_reference, total, service_period | bank_ifsc |

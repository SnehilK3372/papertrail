# PaperTrail evaluation

Each reader replays the full history from a clean database: 8 seed invoices, then the 12 demo invoices in order (with the human confirm on #07). Ground truth comes from the generator, so every label is exact.

*Fields* counts every header field plus every cell of every line item (description, quantity, unit price, amount...), so one invoice contributes 18 to 24. The app's routing slip reports header fields and lines separately (for example 10/10 fields and 3/3 lines). Readers: *offline* is the built-in reader (layout rules + OCR, no AI); *oracle* reads the ground truth, to test the decision logic alone; *llm* runs when a key is set.

| Reader | Field accuracy | Demo decisions | All decisions (incl. seed) | Time |
|---|---|---|---|---|
| offline | 390/390 (100.0%) | **12/12** | 20/20 | 8.5 s |
| oracle | 390/390 (100.0%) | **12/12** | 20/20 | 7.6 s |

## Reader: offline

| # | Scenario | Path | Fields | Expected | Got | After human | ✓ |
|---|---|---|---|---|---|---|---|
| 01_happy_apex | Clean digital PDF, explicit PO, intra-state (CGST+SGST) | digital | 24/24 | APPROVED | APPROVED |  | ✅ |
| 02_happy_nimbus | Inter-state (IGST), laptop priced 0.8% above PO - inside the auto tolerance | digital | 21/21 | APPROVED | APPROVED |  | ✅ |
| 03_brightclean_nov | Monthly service, same amount as October - recurring, not a duplicate | digital | 18/18 | APPROVED | APPROVED |  | ✅ |
| 04_ergoform_a | EC1 part A: 60 of 100 chairs | digital | 18/18 | APPROVED | APPROVED |  | ✅ |
| 05_ergoform_b | EC1 part B: one bundled line = remaining chairs + installation (subset-sum) | digital | 18/18 | APPROVED | APPROVED |  | ✅ |
| 06_ergoform_c | EC1 part C: 15 more chairs - beyond the PO and beyond what was received | digital | 18/18 | REJECTED (PO-05) | REJECTED (PO-05) |  | ✅ |
| 07_lakshmi_scan | EC2: phone scan, prices include GST, no PO number - PO must be inferred | scan | 24/24 | NEEDS_REVIEW (PO-01) | NEEDS_REVIEW (PO-01) | APPROVED | ✅ |
| 08_brightclean_oct_resend | EC3: October invoice re-sent with a new number format and date | digital | 18/18 | REJECTED (DUP-02) | REJECTED (DUP-02) |  | ✅ |
| 09_apex_newbank | EC4: perfect PO + GRN match, but bank account differs from vendor master | digital | 21/21 | ON_HOLD (RSK-01) | ON_HOLD (RSK-01) |  | ✅ |
| 10_nimbus_no_number | No invoice number on the document | digital | 18/18 | ON_HOLD (DOC-01) | ON_HOLD (DOC-01) |  | ✅ |
| 11_apex_short_receipt | Billed 50, only 40 received | digital | 18/18 | ON_HOLD (GRN-01) | ON_HOLD (GRN-01) |  | ✅ |
| 12_ergoform_quotation | A quotation sent instead of an invoice | digital | 21/21 | REJECTED (DOC-02) | REJECTED (DOC-02) |  | ✅ |

## Reader: oracle

| # | Scenario | Path | Fields | Expected | Got | After human | ✓ |
|---|---|---|---|---|---|---|---|
| 01_happy_apex | Clean digital PDF, explicit PO, intra-state (CGST+SGST) | digital | 24/24 | APPROVED | APPROVED |  | ✅ |
| 02_happy_nimbus | Inter-state (IGST), laptop priced 0.8% above PO - inside the auto tolerance | digital | 21/21 | APPROVED | APPROVED |  | ✅ |
| 03_brightclean_nov | Monthly service, same amount as October - recurring, not a duplicate | digital | 18/18 | APPROVED | APPROVED |  | ✅ |
| 04_ergoform_a | EC1 part A: 60 of 100 chairs | digital | 18/18 | APPROVED | APPROVED |  | ✅ |
| 05_ergoform_b | EC1 part B: one bundled line = remaining chairs + installation (subset-sum) | digital | 18/18 | APPROVED | APPROVED |  | ✅ |
| 06_ergoform_c | EC1 part C: 15 more chairs - beyond the PO and beyond what was received | digital | 18/18 | REJECTED (PO-05) | REJECTED (PO-05) |  | ✅ |
| 07_lakshmi_scan | EC2: phone scan, prices include GST, no PO number - PO must be inferred | scan | 24/24 | NEEDS_REVIEW (PO-01) | NEEDS_REVIEW (PO-01) | APPROVED | ✅ |
| 08_brightclean_oct_resend | EC3: October invoice re-sent with a new number format and date | digital | 18/18 | REJECTED (DUP-02) | REJECTED (DUP-02) |  | ✅ |
| 09_apex_newbank | EC4: perfect PO + GRN match, but bank account differs from vendor master | digital | 21/21 | ON_HOLD (RSK-01) | ON_HOLD (RSK-01) |  | ✅ |
| 10_nimbus_no_number | No invoice number on the document | digital | 18/18 | ON_HOLD (DOC-01) | ON_HOLD (DOC-01) |  | ✅ |
| 11_apex_short_receipt | Billed 50, only 40 received | digital | 18/18 | ON_HOLD (GRN-01) | ON_HOLD (GRN-01) |  | ✅ |
| 12_ergoform_quotation | A quotation sent instead of an invoice | digital | 21/21 | REJECTED (DOC-02) | REJECTED (DOC-02) |  | ✅ |

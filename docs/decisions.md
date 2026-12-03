# Design decisions (short log)

**1. The AI reads; it never decides.** The LLM turns a messy document into structured data. A versioned
policy file and plain code make the decision. Finance needs the same answer every time, an audit trail,
and rules a controller can read and change. The decision engine is a pure function of
`(checks, policy)`, so it is unit-tested and can be replayed under a different policy.

**2. Check every number twice.** (a) The maths: lines → subtotal → tax → total must reconcile on the
printed values. (b) The source: every value must be found in the document's own text (pdfplumber for
digital PDFs, Tesseract for scans). The model's self-reported confidence is never used. A made-up value
fails (b) and is flagged, as tested in `test_llm.py`.

**3. One targeted LLM re-read, then stop.** If the maths fails, the model gets the *specific*
discrepancy back once. If it still fails, either the vendor or the reading is wrong, and a human looks.
There is no retry loop that could "fix" numbers until they fit.

**4. A built-in (offline, no-AI) reader as well as an LLM.** Layout rules over words-with-positions: a label's value
to the right or below, table rows parsed right-to-left, checksum-guided OCR repair. It keeps the
system running when no API key is set or the API is down. It is also the regression baseline for
the eval. It was built against these four layouts, so its score here is not a claim about unseen vendors —
that is the LLM reader's job.

**5. Hungarian algorithm for lines, subset-sum for bundles.** One-to-one optimal assignment avoids greedy
mistakes when descriptions are similar ("3-ply box 18x12x12" vs "3-ply box 12x10x8"). A pair counts only if
prices are within 20% or descriptions are near-identical. That rule stops a bundled ₹2,85,000 line
from being forced onto the ₹6,500 chair line. The subset-sum search then finds which open PO lines it
covers. Two valid combinations make the bundle ambiguous, and a human decides.

**6. A PO ledger with reserve / consume / release.** Split billing is only visible across invoices.
Pending invoices reserve balance (like a two-phase commit), approvals consume it, and rejections release it.
Invoices are processed one at a time, so the ledger is always consistent. At scale this becomes a lock per PO.

**7. Duplicates are rules, not a score.** Rules are easy to explain and test. They are: the same file,
then the same canonical number (`INV/26-27/0087` = `INV-87`), then a lookalike (same amount and
lines, plus the same service period or a date within 60 days). The service period is what stops
false alarms on recurring monthly invoices with identical amounts.

**8. Fail closed.** Any exception → `SYS-01` → ON HOLD for a human. Errors never reach the payment queue.

**9. Everything is an event.** Each stage emits started/completed events to an append-only log. The CLI,
the live run view and the audit trail are all views of that one log.

**10. Reasons are templated, not generated.** Each check writes its own plain-English message with the
real numbers. The decision headline is the message of the most important failing check. LLM text is
not used anywhere in the decision path.

**11. Python + SQLite.** I also know Java/Spring Boot, but the PDF, OCR and LLM tooling is stronger in Python. SQLite
gives zero ops and a reset in seconds. Postgres is the production path.

**12. Synthetic data with exact ground truth.** The generator renders every invoice from structured data,
so labels are free and exact. That makes `make eval` a real measurement, not a guess.

**13. One writer, many readers.** The web server sends every write (processing, human actions, reset, policy
replay) through a single worker thread. Reads use their own connections. That keeps the PO ledger correct
without locks scattered through the code. At scale it becomes a queue with a lock per PO.

**14. Live view = event log + SSE.** The browser subscribes to the same append-only log the CLI prints, so there is
no second source of truth. A digital invoice finishes in about 100 ms, often before the page connects, so a run that
started in the last few seconds has its real events revealed about 0.3 s apart. The stage durations shown are the real
ones, and nothing is shown before its stage has reported.

**15. Policy changes are tested before they're made.** The what-if simulator replays the whole history on an in-memory
copy of the database, reusing the stored readings, so it costs milliseconds and no LLM calls. Human actions are replayed
too, and the simulator reports when a new policy would make one unnecessary. Saving writes a copy of `policy.yaml` to the data
folder, keeping its comments, and bumps the version; the shipped file is never modified, and **Reset demo** goes back to
it. Every decision records the version it was made under.

**16. Evidence is located, not just quoted.** Verification also returns the box where each value sits on the page
(PDF points). Scans are highlighted on the de-skewed copy that OCR actually read, never on the tilted original.

**17. Segregation of duties, from the policy file.** Each decision has an owner role ("AP reviewer", "Finance
controller", "Finance manager"...). `policy.yaml → people` says who holds which role, and the API refuses an action
from anyone else (HTTP 403), so the AP clerk who processes invoices can't release a bank-detail hold or sign off above
the approval limit. Holds waiting on a vendor or the warehouse are released by the AP team once the answer arrives.
There is no login in the demo; the user switch stands in for single sign-on groups.

**18. Persistent storage is one folder.** The database, uploads, page images, AI cache and saved policy edits all live
under `PAPERTRAIL_VAR`. On the server that is `/var/lib/papertrail`, outside the code, so updates never touch it, and
`app.cli backup` uses SQLite's online backup so a copy can be taken while the app runs. SQLite is enough because one
writer does all the writes; Postgres becomes worth it when there is more than one worker.

**19. Safe to put on the internet.** Uploads are checked (PDF only, size, page count, files per request, queue length),
the UI route can't serve files outside the build, and `LLM_MAX_CALLS_PER_DAY` caps paid AI reads; past it, reads fall
back to the built-in reader rather than failing.

**20. The reader is a choice, and the AI never blocks the queue.** The top bar lets a person pick the AI reader or the
built-in reader (layout rules + Tesseract OCR) for new invoices, and each run records which one read it. AI calls give
up after 20 seconds (`LLM_TIMEOUT_S`), retry once when the provider says it is busy (429/503/529), then try the next
model in `GEMINI_MODEL` (a comma-separated list), then the next provider, and finally fall back to the built-in reader.
Because one worker processes invoices in order, a hung AI call would otherwise hold up every invoice behind it.

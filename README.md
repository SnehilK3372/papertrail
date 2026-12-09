# PaperTrail

**An accounts-payable agent that shows its work.** Drop in a vendor invoice, a clean PDF or a phone scan, and watch
PaperTrail read it, check its own reading, find the purchase order and goods receipt, apply the company's AP policy,
and stamp one of four decisions. Every reason traces back to a highlighted spot on the document.

> **AI reads. Rules decide. People handle the exceptions.**

Built for the Zamp AI Solutions Analyst challenge (PS-1: invoice processing, from PDF to decision).

**Live demo: https://54-234-213-104.sslip.io** (AWS EC2). It's one shared workspace, so you may see other visitors'
runs; **Reset demo** on the Invoices page puts it back to the start.

[![CI](https://github.com/SnehilK3372/papertrail/actions/workflows/ci.yml/badge.svg)](https://github.com/SnehilK3372/papertrail/actions/workflows/ci.yml)

![A phone-scanned invoice with no PO number: the evidence is highlighted on the straightened scan, the PO is inferred with scores, and Meera confirms it](docs/screenshots/run-scan-review.png)

| ✅ Approved | 🟡 Needs review | 🟠 On hold | 🔴 Rejected |
|---|---|---|---|
| Safe to pay; queued for payment | Probably fine; a person makes the call, with the recommendation pre-filled | Blocked until something specific happens; named owner and release condition | Must not be paid; vendor email drafted |

---

## Run it

```bash
# system packages: tesseract (OCR) and pango (only for regenerating test PDFs)
#   macOS: brew install tesseract pango      Ubuntu: sudo apt install tesseract-ocr libpango-1.0-0 libpangoft2-1.0-0
make setup        # creates .venv and installs the Python dependencies into it
make serve        # http://localhost:8000 (first start loads the demo history by itself)
```

Or, with Docker: `docker compose up --build`, then open http://localhost:8000.

**On a server:** [docs/deploy.md](docs/deploy.md) puts it on an AWS EC2 instance with HTTPS in one script
(`sudo bash deploy/ec2-setup.sh`). That's how the live demo runs.

**On Windows**, use WSL2 (Ubuntu):

```bash
sudo apt update && sudo apt install -y python3-venv tesseract-ocr make
cp -r /mnt/c/Users/<you>/path/to/papertrail ~/papertrail && cd ~/papertrail
make setup && make serve        # then open http://localhost:8000 in your Windows browser
```

Run it from your WSL home folder, not from `/mnt/c` and not from OneDrive. There it's much faster, OneDrive won't try to
sync the virtual environment and database, and SQLite works reliably (its write-ahead log can misbehave on the
Windows drive mount).

The built UI ships in `frontend/dist`, so Node is only needed to change it (`make ui`, or `make dev` for hot reload).
No API key is needed: without one, PaperTrail uses its built-in reader (layout rules + OCR, no AI; the UI's top bar says *Built-in reader (no AI key)*). To read with an LLM, copy `.env.example`
to `.env` and add `ANTHROPIC_API_KEY` and/or `GEMINI_API_KEY`. The first configured provider is the primary and the other is the fallback.

**In the app:** the *Invoices* page has the twelve demo invoices. Click **Run** on one and you're taken to its live view.
Recording the demo? Follow **[docs/demo-script.md](docs/demo-script.md)**: pre-flight, a timed 5-minute script, the live run order, and fallbacks.

Other commands: `make test` (103 tests), `make eval` (accuracy report), `make eval-heldout` (accuracy on unseen layouts),
`make robustness` (scan stress test),
`make demo` (the whole corpus in the terminal), `make backup` (copy of the database) and `python -m app.cli --help`.

---

## The app

| | |
|---|---|
| ![Approved invoice](docs/screenshots/run-approved.png) | ![Bank-detail hold](docs/screenshots/run-bank-hold.png) |
| **Live run view.** The routing slip ticks through 8 stages as the server streams them. Every value that was read is highlighted on the page; hovering a field shows where it came from. The decision lands as a stamp. | **The reason is on the page.** This invoice matches its PO and receipt perfectly, but asks for payment to a new account. The account is outlined on the document. Releasing the hold needs a written note of what was checked. |
| ![Dashboard](docs/screenshots/dashboard.png) | ![Policy what-if](docs/screenshots/policy-what-if.png) |
| **Dashboard.** Share approved with no one touching it, value kept from being paid, the queue of invoices waiting on a person (who has each and what they must do), why invoices stopped, PO balances, payment queue. | **Policy what-if.** Edit a tolerance, or pick one of three presets, and replay the whole history under it in about 40 ms, reusing stored readings. See exactly which decisions change, then save it as a new policy version. |

---

## How it works

| # | Stage | What happens |
|---|---|---|
| 1 | **Intake** | Fingerprint the file. The exact same file a second time is rejected (`DUP-01`). |
| 2 | **Read** | **Text layer → digital path.** No text layer → **scan path**: de-skew, flatten shadows, remove table rules, OCR. The LLM (or the built-in reader) extracts fields and lines with evidence. **Every value is then checked against the document's own text.** If the maths fails, there's one targeted re-read. |
| 3 | **Understand** | Exact decimals, DD/MM dates, canonical invoice numbers, vendor by GSTIN then name, GST-inclusive → pre-tax. |
| 4 | **Validate** | Tax invoice? Required fields, line maths, totals, GST type (CGST+SGST vs IGST), legal rate slab for the date, tax amount. |
| 5 | **Match** | PO quoted, or **inferred and scored**. Lines matched with the **Hungarian algorithm**; bundled lines explained by **subset-sum**; price tolerance; **PO ledger** balance; **GRN** (goods) or **service period** (services). |
| 6 | **Risk & duplicates** | Vendor known and approved, GSTIN checksum and match, **bank details vs master**, duplicate number (canonical), lookalike (amount + lines + period). |
| 7 | **Decide** | A pure function of the checks and `policy.yaml`. Each failing check maps to an outcome; the worst wins. |
| 8 | **Act** | Payment queue / exception queue / hold. The PO ledger is consumed or reserved. Emails are **drafted, never sent**. |

**Under the hood:**

```
Browser (React) ──REST──▶ FastAPI ──▶ one worker thread (every write: runs, human actions, reset)
       ▲                     │                 │
       └──── SSE ◀── append-only event log ◀───┘   SQLite: master data · runs · events · checks · PO ledger · audit
```

* **One writer.** A single worker processes invoices one at a time, so the PO ledger is always consistent.
* **Everything is an event.** The live view, the audit trail and the CLI are all views of the same append-only log.
  Opening a finished run replays it.
* **Fail closed.** Any error puts the invoice ON HOLD for a person (`SYS-01`). Errors never reach the payment queue.
* **Persistent storage.** Everything that changes lives in one data folder (`var/` locally, `/var/lib/papertrail` on
  the server, a volume in Docker): the SQLite database, uploaded PDFs, page images, the AI cache and saved policy
  edits. It survives restarts and code updates; `make backup` takes a consistent copy while the app runs.
* **Who can do what.** Each open invoice has an owner role, and only people with that role can act on it. The demo has
  three users and no login; switch between them at the top right. Meera (AP clerk) confirms POs and approves price
  variances. Only Arjun (Finance controller) can release a bank-detail hold or sign off an invoice above the
  approval limit. Every action and its note go into the audit trail.

Full SOP and check catalogue: **[docs/process-map.md](docs/process-map.md)** · design choices: **[docs/decisions.md](docs/decisions.md)**.

### Where AI is used, and where it deliberately isn't

| Step | AI? | Why |
|---|---|---|
| Read the document into fields and lines | **Yes** (Claude or Gemini, forced JSON schema), or the built-in reader: pick with **Reader** in the top bar | Vendor layouts vary without end. The built-in reader (layout rules + Tesseract OCR) needs no key or network, and is the automatic fallback when the AI is busy, slow or unavailable |
| Check that each value is really on the page | No | The model's own confidence isn't evidence |
| Arithmetic, tax, tolerances, ledger, duplicates, **the decision** | **No** | Must be exact, repeatable, auditable, and editable by finance |
| Reasons and email drafts | No (templated from the checks) | Deterministic; no invented facts |

---

## Edge cases

| # | Scenario | What's different | Decision |
|---|---|---|---|
| **EC1** | **One PO, many invoices.** 100 chairs + installation + warranty. A bills 60 chairs; B bills one **bundled line**, "balance chairs with installation", ₹2,85,000; C bills 15 more chairs. | A PO **ledger** tracks billing across invoices. **Subset-sum** finds B = 40 × chair + installation and leaves the warranty open. C exceeds the PO and the receipts. | A ✅ · B ✅ · C 🔴 |
| **EC2** | **Messy scan, no PO number.** Phone scan (skewed, shadowed), prices **include GST**, no PO quoted. | Scan path; GST-inclusive → pre-tax; open POs **scored** (0.98 vs 0.44). An inferred PO needs a person; one click confirms. | 🟡 → confirm → ✅ |
| **EC3** | **Same amount every month: duplicate or not?** ₹1,18,000 housekeeping every month. November arrives; then October is re-sent as `INV-87`. | Canonical numbers (`INV/26-27/0087` = `INV-87`) and **service periods** tell a recurring invoice from a re-send. | Nov ✅ · re-send 🔴 (caught 3 ways) |
| **EC4** | **The perfect invoice with the wrong bank account.** | Everything is green except `RSK-01`. The system never pays to bank details taken from an invoice. The hold goes to the Finance controller, who must call back on the number on file and write down what was checked; the AP clerk can't release it. | 🟠 |

Also handled: price variance inside tolerance · missing invoice number · short receipt · quotation instead of invoice ·
wrong GST type · blocked or unknown vendor · same file uploaded twice · processing errors.

---

## Results

| Measure | Result |
|---|---|
| Demo decisions, built-in reader (`make eval`) | **12/12**, and 20/20 including the history |
| Field accuracy, built-in reader | 390/390 |
| Field accuracy on **unseen layouts**, built-in reader (`make eval-heldout`) | 168/234 (72%) on 12 invoices from 4 new vendors and layouts, 4 of them scans. Of the 66 misses, 59 are blanks and 7 are wrong values ([report](eval/heldout_report.md)) |
| Unseen re-scans of the phone-scan invoice (`make robustness`) | 20/20 read correctly; de-skew recovers the exact angle |
| Automated tests (`make test`, also run by CI on every push) | 103 passing: rules, matching, decisions, pipeline, LLM path (mocked API), web API, roles, upload limits, simulator |
| Time per invoice (built-in reader) | ~0.1 s digital, ~3 s scan |
| LLM reader | Not part of the published numbers. Run `make eval` with a key in `.env`: it scores the LLM reader the same way, side by side |

**Unseen layouts.** The built-in reader was written against the four demo layouts, so its 100% there says little
about new vendors. The held-out set measures that gap: 12 invoices in four layouts it never saw score 72% of fields.
Most misses are blanks: an invoice number under "Invoice #" or "Ref:", a total under "Net Payable" or "Amount due".
A blank stops the invoice for a person. The 7 wrong values are totals rows read as extra line items (6 invoices)
and one OCR misread of a bank IFSC, which the bank-detail check then holds. This gap is why the LLM reader is the
default when a key is set. To score the LLM reader on the same set, run `make eval-heldout` with a key in `.env`.

---

## Repo layout

```
backend/app/
  server.py, views.py   web API: single-writer worker, SSE, page images, dashboard, policy what-if
  read/                 source.py (text layer / OCR), offline_reader.py, llm_reader.py, verify.py (evidence + boxes)
  llm/                  provider-agnostic client (Anthropic + Gemini, fallback, cache), prompt, JSON schema
  pipeline/             stages, runner (events, fail-closed, human actions), simulate.py (policy replay)
  matching/             Hungarian line matching, subset-sum bundles, PO inference
  rules/  store/  policy/policy.yaml  cli.py
backend/tests/          103 tests
frontend/               React + Vite + Tailwind (src/), built UI (dist/)
generator/              the synthetic world (spec.py), PDF + scan generation, ground truth; heldout_spec.py + templates/heldout/
data/                   master CSVs, 12 demo + 8 history invoices, expected/ ground truth, heldout/ (12 unseen-layout invoices)
eval/                   run_eval.py, report.md, run_heldout.py, heldout_report.md
docs/                   process-map.md, assumptions.md, decisions.md, deploy.md, demo-script.md, screenshots/
deploy/                 ec2-setup.sh (Ubuntu + systemd + Caddy HTTPS), update.sh
.github/workflows/      CI: tests, eval, UI build, Docker image smoke test
Dockerfile, docker-compose.yml, Makefile
```

## Limitations and next steps

* Not handled yet: multi-page line tables, handwriting, credit notes and netting, multi-currency, multi-invoice PDFs.
* The built-in reader misses labels it wasn't written for, and reads totals rows such as "Gross Value" or "Net Amount"
  as extra line items ([held-out report](eval/heldout_report.md)). Fixing those against the held-out set would make it
  no longer held out, so a fix needs a fresh set.
* Demo users have no login; a real deployment would put single sign-on in front and map its groups to the roles in
  `policy.yaml`.
* Next: ERP connectors instead of CSVs, email intake, a learning loop from reviewers' corrections (vendor aliases,
  per-vendor reading hints), e-invoice IRN/QR verification, GSTR-2B reconciliation, TDS, and tax rule packs for other countries.

## How I built this

I built PaperTrail with Claude Code as the implementer. I set the problem and the rules the design follows: the AI
only reads the document; deterministic, tested rules make every decision; nothing is paid to bank details taken from
an invoice; every decision shows the evidence it used. I also chose the edge cases it had to handle and deployed it.
The design choices and their reasons are in [docs/decisions.md](docs/decisions.md). Commits made with Claude carry a
`Co-Authored-By` line.

All companies, GSTINs, people and bank accounts in this repo are fictional.

Licensed under the Apache License 2.0 (see `LICENSE`).

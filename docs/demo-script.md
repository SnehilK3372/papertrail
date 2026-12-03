# PaperTrail — demo script

The recording guide for the 5-minute video and the live interview. Bold words are the exact labels on screen.

## Setup

The app runs inside WSL from your Linux home folder and opens at http://localhost:8000. A built copy of the UI ships with it, so you do not need Node.

1. Open the Ubuntu (WSL) terminal.
2. Get the code into your Linux home folder (not `/mnt/c`), for example:

```bash
git clone <repo-url> ~/papertrail
```

3. Start it, and leave this terminal open:

```bash
cd ~/papertrail
make serve
```

4. Open http://localhost:8000 in Chrome. The first run installs packages into `.venv` (2 to 3 minutes). An empty database fills itself with demo history.

**Live link.** The submitted version runs on an AWS EC2 server (set up with `deploy/ec2-setup.sh`, see [deploy.md](deploy.md)). You can record on it too: click **Reset demo** twice first, because everyone with the link shares the same data. In the pre-run command below, set `BASE` to the live link.

**Optional: switch on the AI reader.** Without a key, PaperTrail reads invoices with its built-in reader: layout rules plus OCR, no AI. With a key, Claude (or Gemini) reads them, and every value is still checked against the page.

```bash
cp .env.example .env
nano .env        # set ANTHROPIC_API_KEY=...  (or GEMINI_API_KEY=...)
```

Stop the server with Ctrl+C and run `make serve` again. Once all 12 demo invoices have run with the key, you can set `REPLAY_EXTRACTION=1` in `.env`. The recording then reuses those reads and never waits on the network.

**Which reader is on?** The top-right corner of every page tells you:

| Top bar says | What it means |
| --- | --- |
| AI reader: Claude | A key was found. Claude reads; Gemini is the backup if you set both keys |
| Built-in reader (no AI key) | No key. Layout rules and OCR read the invoice |
| Server not reachable | `make serve` is not running, or it crashed. Check the terminal |

Step 2 (Read) on each invoice's routing slip says the same, for example: Built-in reader (layout rules + OCR, no AI), 10/10 fields checked against the page. With a key it reads AI reader (Claude).

## Pre-flight, 10 minutes before recording

The video needs a fresh demo with two invoices left unrun: number 1 (clean) and number 7 (phone scan) run live on camera. Everything else is pre-run so the lists and the dashboard look busy.

- [ ] `make serve` is running and http://localhost:8000 loads. The top bar shows the reader you want, and the user switch at the top right says Meera, AP clerk.
- [ ] On the Invoices page, click **Reset demo**, then click it again to confirm. Only the 8 history invoices remain.
- [ ] In a second WSL terminal, pre-run the other ten demo invoices (takes about 10 seconds):

```bash
BASE=http://localhost:8000      # or your live link, e.g. https://13-234-56-78.sslip.io
for id in 02_happy_nimbus 03_brightclean_nov 04_ergoform_a 05_ergoform_b 06_ergoform_c 08_brightclean_oct_resend 09_apex_newbank 10_nimbus_no_number 11_apex_short_receipt 12_ergoform_quotation; do curl -s -X POST $BASE/api/demo/$id/run > /dev/null; done
```

- [ ] Refresh the Invoices page. The demo panel's progress bar shows 10 of 12 run, with gaps at 1 and 7.
- [ ] Open run 09_apex_newbank once, so you know where its row is.
- [ ] Chrome: zoom 100%, window maximised, bookmarks bar hidden, notifications off. Close other tabs.
- [ ] Have a file window open at the repo's `data/seed_history` folder (live interview only).
- [ ] Recorder set to 1080p, microphone checked.

**Retakes.** A demo invoice cannot run twice: the second run is rejected as an exact duplicate file. Before each retake, click Reset demo twice and paste the pre-run command again.

## The 5-minute video

Seven scenes, about 650 spoken words. Read the quoted lines aloud; the plain lines are what your hands do.

### 0:00–0:25 Open on the Invoices page

- Start on **Invoices**. Rest the mouse on the reader pill in the top bar.

> "Hi, I'm [your name]. This is PaperTrail, an accounts-payable agent for a mid-sized Indian company. Today an AP clerk opens every invoice, finds the PO, checks the goods arrived, checks the GST, watches for duplicates and fraud, and keys it into the ERP. PaperTrail does it in about a second, or a few seconds for a phone scan. It's built on one rule: AI reads, rules decide, people handle the exceptions."

### 0:25–1:20 A clean invoice, run live

- In **Demo invoices**, click **Run** next to 1, **A clean invoice**. The run page opens and the routing slip starts ticking.

> "Every invoice goes through eight stages, and the routing slip fills in as they happen. Intake fingerprints the file, so the same PDF can never be paid twice. Read pulls out every field, and each value has to be found on the page itself. These yellow highlights are that proof. Match finds the PO it quotes, matches all three lines and confirms the goods arrived: a three-way match."

- The stamp lands on the page: **APPROVED**.

> "Approved. All 22 checks passed, it's queued for payment, and the panel shows which version of the policy made the call."

- Scroll to **What was read**. Hover the invoice number row, then the total row. Each lights up in violet on the page.

> "Hover any value and it shows exactly where it came from."

### 1:20–2:35 A phone photo, run live

- Click **Invoices** in the breadcrumb. Click **Run** next to 7, **Phone photo, no PO number**.

> "Now a hard one: a skewed phone photo of a paper invoice from a small supplier. There's no text layer, so it's straightened and read with OCR, which takes about three seconds. Prices include GST, so they're converted back to pre-tax. And there's no PO number. Instead of guessing, it scores this vendor's open POs on items, quantities and prices: 0.98 for the best match, 0.44 for the next."

- Point at the **NEEDS REVIEW** stamp and the three **Confirm** buttons with their scores.

> "An inferred PO always goes to a person, because a wrong match quietly eats another PO's budget."

- Click **Confirm PO-2026-1077 0.98**.

> "I confirm it as Meera, our AP clerk. The later stages re-run with her answer, it's approved, and the audit trail records who did it."

- Open the **Email draft** tab.

> "It also drafts a polite note asking the supplier to quote our PO next time."

### 2:35–3:20 New bank details: the fraud case

- Click **Invoices**, then the **09_apex_newbank.pdf** row.

> "This one looks perfect: right PO, goods received, maths correct. But it asks to be paid into a new bank account, and changed bank details are one of the most common AP frauds. So it's on hold with the finance controller, and the next step is spelled out: call the vendor on the number we already have, not the one on the invoice."

- Point at the violet boxes around the bank details, then at the grey note under the decision where the buttons would be: Meera can't act on this one.

> "And Meera, the AP clerk, can't release it. Only the finance controller can, and only with a written note of what was checked. Payment always goes to the account in the vendor master, never the one printed on an invoice."

### 3:20–3:50 Every other exception, in one sentence each

- Click **Invoices**. Click the filter **Rejected**, then **Waiting on a person**, running the mouse down the **Why** column.

> "Every exception says why in one sentence. October's invoice sent again with a new number format: INV-87 is the same as INV/26-27/0087, so it's rejected. Fifteen chairs billed beyond what the PO allows: rejected. Billed for 50, only 40 received: sent to the warehouse. A quotation sent instead of an invoice. Each has an owner and a drafted email."

### 3:50–4:30 Dashboard and the policy what-if

- Click **Dashboard**. Point at the dark green tile, then **Waiting on a person**.

> "This is the AP manager's view: over four lakh rupees kept from being paid, and every open item with its owner and next step."

- Click **Policy**. Click the card **Trust high-scoring inferred POs**.

> "Every rule lives in one policy file, not in the code. Before changing one, you replay history under the edit. Trusting high-scoring inferred POs leaves every decision the same, but the phone photo would no longer need a person. The replay takes about 50 milliseconds and touches nothing real."

### 4:30–5:00 Close

- Stay on the Policy page, or click **Invoices**.

> "Under the hood: Python and FastAPI, a React front end, Claude or Gemini to read with a built-in OCR reader as the fallback, and plain rules for every decision. On the test set it gets all 12 demo decisions and all 390 fields right, with 97 automated tests that run on every push. AI reads, rules decide, people handle the exceptions. Thanks for watching."

With the AI reader on, the PO scores in scene 3 can differ slightly from 0.98 and 0.44. Read whatever the screen shows.

## Live interview: 12 minutes

Start from a reset demo with nothing pre-run, then click **Run** on each demo invoice in order, so every case happens in front of them. Each click opens the run; click **Invoices** in the breadcrumb to come back. Short on time? Skip 2, 3, 10 and 12.

| Minute | On screen | The point to make |
| --- | --- | --- |
| 0–1 | Invoices page, reader pill in the top bar | AI reads, rules decide, people handle the exceptions. The pill shows whether Claude or the built-in reader is reading. |
| 1–2 | Run 1, **A clean invoice** | Eight stages. Every value is found on the page (highlights). 22 checks pass; the policy version is on the decision. |
| 2–3 | Run 2, **Laptop priced a little above the PO** | Approved with a note: +0.80% is inside the 1% auto band. That band is a line in policy.yaml, not code. |
| 3–4 | Run 3, **Same amount as last month** | Same amount and lines as October, but a different service period, so it is recurring, not a duplicate. |
| 4–6 | Runs 4, 5, 6, **Chairs, deliveries 1 to 3** | 4 bills 60 of 100 chairs. 5 is one bundled line; subset-sum finds it equals the 40 chairs left plus installation. 6 bills 15 more: beyond the PO, rejected, vendor email drafted. Open the **PO match** tab. |
| 6–7.5 | Run 7, **Phone photo, no PO number** | OCR on a straightened copy, GST-inclusive prices converted, PO inferred at 0.98 vs 0.44. Confirm it; open **Audit trail** to show who did what. |
| 7.5–8 | Run 8, **October's invoice, sent again** | INV-87 and INV/26-27/0087 both normalise to INV87, and the service month was already paid: rejected. |
| 8–9 | Run 9, **New bank details** | On hold, and Meera can't touch it. Switch to Arjun, Finance controller at the top right, type a note in **What did you check?**, then **Release and approve**. The note lands in the audit trail. Switch back to Meera. |
| 9–10 | Runs 10, 11, 12 | No invoice number: held, vendor email drafted (**Email draft** tab). Billed 50, received 40: task for the warehouse. A quotation: rejected, nothing to pay. |
| 10–10.5 | Drag `S01_apex_aug.pdf` from `data\seed_history` onto the tray | The exact same file as an August invoice: caught by its fingerprint and rejected in milliseconds; every other stage is skipped. |
| 10.5–11.5 | **Dashboard**, then **Policy** → **Manager sign-off above ₹1 lakh** | Money kept from being paid, open items by owner. The what-if: 7 of 21 decisions would change and touchless approvals drop from 57% to 24%, replayed in about 40 ms. |
| 11.5–12 | README or `eval/report.md` | 12/12 decisions, 390/390 fields, 97 tests, CI on every push. Offer the trade-offs in `docs/decisions.md`. |

These figures come from a rehearsal of exactly this order with the built-in reader: run 7 confirmed, run 9 released and the August file dropped before you open Dashboard. Releasing run 9 takes it out of the money kept from being paid, so the dark green tile reads about ₹2.33 L here, not the ₹4.03 L of the video.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| Top bar says **Server not reachable** | The server stopped. In WSL: `cd ~/papertrail && make serve`, then refresh Chrome |
| A demo invoice comes out **Rejected**: "This exact file was already processed" | It ran before. Click **Reset demo** twice, then paste the pre-run command again |
| No buttons on an open invoice, just a grey note | That invoice belongs to another role. Switch user at the top right (Arjun for bank holds and approvals above the limit) |
| `make serve` says the address is already in use | An old server is still running. Run `pkill -f uvicorn`, then `make serve` |
| http://localhost:8000 won't open from Windows | In WSL run `PYTHONPATH=backend .venv/bin/python -m uvicorn app.server:app --host 0.0.0.0 --port 8000`, then open `http://<IP>:8000`, where the IP comes from `hostname -I` |
| The live link doesn't load | SSH in, then `sudo systemctl status papertrail` and `journalctl -u papertrail -n 50`. `sudo systemctl restart papertrail` fixes most things |
| The live link shows someone else's runs | It's a shared demo. Click **Reset demo** twice before you start |
| The page looks like the old design after copying new files | Hard refresh: Ctrl+Shift+R |
| The routing slip stops moving mid-run | Refresh. The run lives on the server, so the page picks up where it is |
| The phone photo takes a few seconds on Read | Normal: OCR takes about 3 seconds. Keep talking through it |
| Slip shows "AI reader unavailable → built-in reader" | The key, quota or daily cap stopped the AI call and the run fell back on its own. That fallback is a feature. Check the key afterwards |
| AI reads are slow on camera | Run all 12 once with the key, set `REPLAY_EXTRACTION=1`, restart. Later runs reuse the cached reads |
| No yellow highlights on the page | The **Highlights** box above the page is unticked, or you are looking at **Show the original scan** |
| A what-if result is on screen and you want another | Click **Undo edits**; the three preset cards come back |

## Likely questions

**Why not let the LLM make the decision?** Money decisions must be consistent, explainable and testable. The LLM only reads. The decision comes from rules in `policy.yaml`, versioned on every decision, and replayable in the what-if.

**How do you stop the model inventing values?** Every value it returns must be found in the document's own text, with its position; that is where the highlights come from. Unverified critical fields send the invoice to review. If totals don't add up, the model gets one targeted re-read.

**What if the AI provider is down or slow?** Claude first, Gemini as backup, then the built-in reader, all automatic. Reads are cached by file fingerprint, so the same file is never paid for twice.

**How is a duplicate caught?** Four ways: the exact file fingerprint, the invoice number normalised per vendor (INV-87 equals INV/26-27/0087), an amount-and-lines look-alike within a time window, and for services, a month that was already billed.

**How do partial deliveries work?** Lines are paired with PO lines by an optimal assignment (Hungarian algorithm). A bundled line is solved as subset-sum against what is left on the PO. A PO ledger reserves, consumes and releases quantities, so a balance is never counted twice.

**What about fraud?** New bank details hold the invoice for a call-back on the number already on file, and only the Finance controller can release it, with a written note; the AP clerk can't. The vendor master is then changed by a second person (maker-checker). Payment always goes to the vendor-master account. GSTINs are checked against the master, including the check digit.

**How accurate is it, honestly?** 12/12 decisions and 390/390 fields on this test set with the built-in reader, which was tuned to these four layouts. For unseen layouts the AI reader carries the load, and `make eval` measures it the same way.

**How would this go live at a real company?** Read from the AP inbox or SFTP; pull POs, receipts and the vendor master from the ERP (Tally, SAP, Zoho); write approved invoices back. Run in shadow mode first beside the team, then widen the auto-approve bands using the what-if.

**How does it scale?** Each stage is a pure function over one invoice. Today one SQLite writer handles it; at volume, Postgres plus a job queue with parallel workers, and the reader calls run concurrently.

**What would you build next?** ERP connectors, a vendor portal for corrected invoices, credit notes and multi-page invoices, and approval chains by amount and cost centre.

## Numbers and phrases to have ready

| Number | What it is |
| --- | --- |
| 12/12 | Demo decisions correct (20/20 including the 8 history invoices) |
| 390/390 | Fields read correctly across the test set, built-in reader |
| 97 | Automated tests, all passing, run by CI on every push |
| 8 | Pipeline stages: Intake, Read, Understand, Validate, Match, Risk & duplicates, Decide, Act |
| 22 | Checks a clean invoice passes |
| ~0.1 s / ~3 s | Time per digital invoice / per phone scan |
| 0.98 vs 0.44 | Inferred PO score for the phone photo: best vs next best |
| 1% / ₹2,000 | Auto-approve band for price over the PO, per line |
| ₹4.03 L | Kept from being paid in the video state: over-billing, a duplicate, a bank change |
| ~50 ms | Replaying all history under an edited policy |

Phrases worth repeating:

- "AI reads, rules decide, people handle the exceptions."
- "Every value is found on the page, or it doesn't count."
- "No PO, no pay."
- "We always pay the account in the vendor master, never the one printed on the invoice."
- "Change the policy, not the code, and see the effect before you save it."

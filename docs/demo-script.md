# PaperTrail — demo script

How to put PaperTrail live, rehearse, and record the 5-minute video, plus the run order for a live interview.
Bullets are what your hands do; quoted lines are what you say. **Bold** words are the exact labels on screen.

## At a glance

1. **Put it live** on an Ubuntu server: [deploy.md](deploy.md) (about 15 minutes, once). Live now at https://54-234-213-104.sslip.io.
2. **Rehearse** the video script once on the live link.
3. **Pre-flight** right before recording (below).
4. **Record** the 5-minute video.
5. **Submit** the live link, the video link and the GitHub link.

The live link is a shared demo: anyone who opens it sees the same invoices. **Reset demo** on the Invoices page puts
everything back to the start. Demo users are switched at the top right: Meera (AP clerk, the default) and Arjun
(Finance controller).

To run it on a laptop instead (WSL on Windows): `git clone https://github.com/SnehilK3372/papertrail.git ~/papertrail
&& cd ~/papertrail && make serve`, then open http://localhost:8000.

## Before you record (10 minutes)

The video runs two invoices live, number 1 (clean) and number 7 (phone photo). The other ten are run beforehand so the
lists and the dashboard look like a working week.

- [ ] Open the live link. The top right says **Meera, AP clerk**; switch to her if not.
- [ ] Pick the reader with **Reader** in the top bar: **AI (Gemini)** if it answers quickly today (run one invoice to
  check), otherwise **Built-in (Tesseract)**. The published accuracy numbers are for the built-in reader.
- [ ] On the Invoices page, click **Reset demo**, then click it again to confirm. Only the 8 history invoices remain.
- [ ] In a terminal, run the other ten (about 15 seconds):

```bash
BASE=https://54-234-213-104.sslip.io      # or http://localhost:8000 for a laptop copy
READER=offline                            # or llm, to match the Reader you picked
for id in 02_happy_nimbus 03_brightclean_nov 04_ergoform_a 05_ergoform_b 06_ergoform_c 08_brightclean_oct_resend 09_apex_newbank 10_nimbus_no_number 11_apex_short_receipt 12_ergoform_quotation; do curl -s -X POST "$BASE/api/demo/$id/run?reader=$READER" > /dev/null; done
```

- [ ] Refresh the page. The bar in the **Demo invoices** panel shows 10 of 12 run, with gaps at 1 and 7.
- [ ] Chrome: zoom 100%, window maximised, bookmarks bar hidden, other tabs closed, notifications off.
- [ ] Recorder at 1080p, microphone tested, script open on a second screen.

**Retakes.** A demo invoice can only run once; a second run is rejected as a duplicate file. Before every retake,
repeat the Reset demo and pre-run steps.

## The 5-minute video

Seven scenes, about 650 spoken words.

### 0:00–0:25 · Open

- Start on **Invoices**. Rest the mouse on **Reader** in the top bar.

> "Hi, I'm [your name]. This is PaperTrail, an accounts-payable agent, running live on AWS. Today an AP clerk opens every vendor invoice, finds the PO, checks the goods arrived, checks the GST, watches for duplicates and fraud, and keys it into the ERP. PaperTrail does that in about a second, or a few seconds for a phone scan. Up here I choose who reads the invoice: an AI model, or a built-in reader with Tesseract OCR that needs no network at all. It's built on one rule: AI reads, rules decide, people handle the exceptions."

### 0:25–1:20 · A clean invoice, run live

- In **Demo invoices**, click **Run** next to 1, **A clean invoice**. The run page opens and the routing slip starts ticking.

> "Every invoice goes through eight stages, and the routing slip fills in as they happen. Intake fingerprints the file, so the same PDF can never be paid twice. Read pulls out every field, and each value has to be found on the page itself; these yellow highlights are that proof. Match finds the PO it quotes, matches every line and confirms the goods arrived: a three-way match."

- The stamp lands on the page: **APPROVED**.

> "Approved: all 22 checks passed, it's queued for payment, and the panel shows which version of the policy made the call."

- Scroll to **What was read**. Hover the invoice number row, then the total row; each lights up in violet on the page.

> "Hover any value and it shows exactly where on the page it came from."

### 1:20–2:35 · A phone photo with no PO number, run live

- Click **Invoices** in the breadcrumb, then **Run** next to 7, **Phone photo, no PO number**.

> "Now a hard one: a skewed phone photo of a paper invoice from a small supplier. There's no text layer, so the page is straightened and read with OCR, which takes about three seconds. Prices include GST, so they're converted back to pre-tax. And there's no PO number. Instead of guessing, it scores this vendor's open POs on items, quantities and prices: 0.98 for the best match, 0.44 for the next."

- Point at the **NEEDS REVIEW** stamp and the **Confirm** buttons with their scores.

> "An inferred PO always goes to a person, because a wrong match quietly eats another PO's budget."

- Click **Confirm PO-2026-1077 0.98**.

> "Meera, our AP clerk, confirms it. The later stages re-run with her answer, it's approved, and the audit trail records who did it."

- Open the **Email draft** tab.

> "It also drafts a polite note asking the supplier to quote our PO next time. Drafted, never sent."

### 2:35–3:20 · New bank details: the fraud case

- Click **Invoices**, then the **09_apex_newbank.pdf** row.

> "This one looks perfect: right PO, goods received, maths correct. But it asks to be paid into a new bank account, and changed bank details are one of the most common AP frauds. So it's on hold with the finance controller, and the next step is spelled out: call the vendor on the number we already have, not the one on the invoice."

- Point at the violet boxes around the bank details, then at the grey note where the buttons would be.

> "And Meera can't release it. Only the finance controller can, with a written note of what was checked. Either way, payment goes to the account in the vendor master, never the one printed on an invoice."

### 3:20–3:50 · Every other exception, in one sentence each

- Click **Invoices**. Click the filter **Rejected**, then **Waiting on a person**, running the mouse down the **Why** column.

> "Every exception says why in one sentence. October's invoice sent again with a new number format: INV-87 is the same as INV/26-27/0087, so it's rejected. Fifteen chairs billed beyond what the PO allows: rejected. Billed for 50, only 40 received: sent to the warehouse. A quotation sent instead of an invoice: nothing to pay. Each one has an owner and a drafted email."

### 3:50–4:30 · Dashboard and the policy what-if

- Click **Dashboard**. Point at the dark green tile, then **Waiting on a person**.

> "This is the AP manager's view: over four lakh rupees kept from being paid, and every open item with its owner and next step."

- Click **Policy**, then the card **Trust high-scoring inferred POs**.

> "Every rule lives in one policy file, not in the code. Before changing a rule, you replay history under the edit. Trusting high-scoring inferred POs keeps every decision the same, but the phone photo would no longer need a person. The replay takes about 50 milliseconds and touches nothing real."

### 4:30–5:00 · Close

- Click **Invoices**.

> "Under the hood: Python and FastAPI, a React front end, Claude or Gemini to read with a built-in OCR reader as the fallback, and plain rules for every decision. On the test set it gets all 12 demo decisions and all 390 fields right, with 100 automated tests that run on every push. The link and the code are in my submission. AI reads, rules decide, people handle the exceptions. Thanks for watching."

With the AI reader on, the PO scores in the phone-photo scene can differ slightly from 0.98 and 0.44. Read whatever
the screen shows.

## Live interview (12 minutes)

Click **Reset demo** twice, pre-run nothing, and click **Run** on each demo invoice in order so every case happens in
front of them. Each click opens the run; click **Invoices** in the breadcrumb to come back. Short on time? Skip 2, 3,
10 and 12.

| Minute | On screen | The point to make |
| --- | --- | --- |
| 0–1 | Invoices page, **Reader** toggle and user switch in the top bar | AI reads, rules decide, people handle the exceptions. Reader picks AI or built-in OCR for new invoices; each run is tagged with the reader that read it. The switch shows who is acting. |
| 1–2 | Run 1, **A clean invoice** | Eight stages; every value found on the page (highlights); 22 checks pass; the policy version is on the decision. |
| 2–3 | Run 2, **Laptop priced a little above the PO** | Approved with a note: +0.80% is inside the 1% auto band, which is one line in `policy.yaml`. |
| 3–4 | Run 3, **Same amount as last month** | Same amount and lines as October but a different service month, so it's recurring, not a duplicate. |
| 4–6 | Runs 4, 5, 6, **Chairs, deliveries 1 to 3** | 4 bills 60 of 100 chairs. 5 is one bundled line; subset-sum shows it equals the 40 chairs left plus installation. 6 bills 15 more: beyond the PO, rejected, vendor email drafted. Open the **PO match** tab. |
| 6–7.5 | Run 7, **Phone photo, no PO number** | OCR on a straightened copy, GST-inclusive prices converted, PO inferred at 0.98 vs 0.44. Confirm it, then open **Audit trail**. |
| 7.5–8 | Run 8, **October's invoice, sent again** | INV-87 and INV/26-27/0087 both normalise to INV87, and that month was already paid: rejected. |
| 8–9 | Run 9, **New bank details** | On hold, and Meera can't touch it. Switch to **Arjun, Finance controller**, type a note in **What did you check?**, click **Release and approve**. The note lands in the audit trail. Switch back to Meera. |
| 9–10 | Runs 10, 11, 12 | No invoice number: held, vendor email drafted (**Email draft** tab). Billed 50, received 40: sent to the warehouse. A quotation: rejected, nothing to pay. |
| 10–10.5 | Drag `data/seed_history/S01_apex_aug.pdf` onto the drop area | The exact file of an August invoice: caught by its fingerprint and rejected in milliseconds, every other stage skipped. |
| 10.5–11.5 | **Dashboard**, then **Policy** → **Manager sign-off above ₹1 lakh** | Money kept from being paid, open items by owner. The what-if: 7 of 21 decisions would change and touchless approvals drop from 57% to 24%, replayed in about 40 ms. Click **Undo edits** afterwards. |
| 11.5–12 | GitHub repo: README, green CI badge, `eval/report.md` | 12/12 decisions, 390/390 fields, 100 tests, CI on every push. Trade-offs are in `docs/decisions.md`. |

The what-if figures come from a rehearsal of exactly this order. Releasing run 9 removes it from the money kept from
being paid, so the dark green tile reads about ₹2.33 L here, not the ₹4.03 L of the video.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| SSH says `Permission denied (publickey, gssapi-...)` | That server is Amazon Linux. Relaunch it as Ubuntu ([deploy.md](deploy.md)) and log in as `ubuntu` |
| SSH says `UNPROTECTED PRIVATE KEY FILE` | On WSL the key is on the Windows drive. Copy it to `~/.ssh` and `chmod 400` it |
| SSH says `REMOTE HOST IDENTIFICATION HAS CHANGED` | New server, same address. Run `ssh-keygen -R <ip>`, then log in again |
| The live link doesn't load | `sudo systemctl status papertrail`, then `journalctl -u papertrail -n 50`. `sudo systemctl restart papertrail` fixes most things |
| The link shows a certificate warning | Wait a minute after setup, then refresh. If it persists: `sudo systemctl restart caddy`, and check ports 80 and 443 are open |
| Top bar says **Server not reachable** | The app stopped. On the server: `sudo systemctl restart papertrail` (laptop: `make serve`) |
| A demo invoice comes out **Rejected**: "This exact file was already processed" | It ran before. Reset demo twice, then pre-run again |
| No buttons on an open invoice, just a grey note | It belongs to another role. Switch user at the top right (Arjun for bank holds and invoices above the approval limit) |
| Someone else's runs are on the live link | It's a shared demo. Reset demo twice before you start |
| The phone photo takes a few seconds on Read | Normal: OCR takes about 3 seconds. Keep talking |
| Slip says "AI reader unavailable (... 503 ... high demand) → built-in reader" | The AI model was busy or slow; PaperTrail retried, tried a second model, then fell back to the built-in reader by itself. Call it out as a feature, or switch **Reader** to **Built-in (Tesseract)** for the rest of the take |
| No yellow highlights on the page | The **Highlights** box is unticked, or **Show the original scan** is on |
| The page looks out of date | Hard refresh: Ctrl+Shift+R |
| A what-if result is showing and you want another | Click **Undo edits**; the preset cards come back |

## Likely questions

**Why not let the LLM make the decision?** Money decisions must be consistent, explainable and testable. The LLM only
reads. The decision comes from rules in `policy.yaml`, the version is stamped on every decision, and history can be
replayed under a changed policy.

**How do you stop the model inventing values?** Every value it returns must be found in the document's own text, with
its position; that's where the highlights come from. Unverified critical fields send the invoice to review. If the
totals don't add up, the model gets one targeted re-read, and that's it.

**What if the AI provider is down, slow or wrong?** Each call gives up after 20 seconds and retries once if the
provider is busy, then tries a second Gemini model, then the other provider, then the built-in reader, all
automatic. A reply that doesn't fit the schema also falls back. A person can also pick the built-in reader outright.
Reads are cached by file fingerprint, and paid reads are capped per day.

**How is a duplicate caught?** Four ways: the exact file fingerprint, the invoice number normalised per vendor (INV-87
equals INV/26-27/0087), an amount-and-lines look-alike within a time window, and for services, a month that was
already billed.

**How do partial deliveries work?** Invoice lines are paired with PO lines by optimal assignment (the Hungarian
algorithm). A bundled line is solved as subset-sum against what's left on the PO. A PO ledger reserves, consumes and
releases quantities, so a balance is never counted twice.

**What about fraud and approvals?** New bank details hold the invoice. Only the Finance controller can release it,
with a written note; the AP clerk can't, and the server enforces that, not just the screen. Payment always goes to
the vendor-master account. Invoices above the approval limit need the Finance manager. GSTINs are checked against the
master, including the check digit.

**Where does the data live, and is it persistent?** One data folder: SQLite database, uploaded PDFs, page images, AI
cache and saved policy edits. On the server it's `/var/lib/papertrail`, outside the code, so restarts and updates
don't touch it, and updates take a backup first.

**How accurate is it, honestly?** 12/12 decisions and 390/390 fields on this test set with the built-in reader, which
was tuned to these four layouts. Unseen layouts are the AI reader's job, and `make eval` scores it the same way.

**How would this go live at a real company?** Read from the AP inbox or SFTP; pull POs, receipts and the vendor master
from the ERP (Tally, SAP, Zoho); write approved invoices back; single sign-on mapped to the roles. Run in shadow mode
beside the team first, then widen the auto-approve bands using the what-if.

**How does it scale?** Each stage is a pure function over one invoice. Today one writer thread keeps the PO ledger
consistent on SQLite; at volume, Postgres, a job queue with parallel workers, and a lock per PO.

**What would you build next?** ERP connectors, a vendor portal for corrected invoices, credit notes and multi-page
invoices, and approval chains by amount and cost centre.

## Numbers and phrases to have ready

| Number | What it is |
| --- | --- |
| 12/12 | Demo decisions correct (20/20 including the 8 history invoices) |
| 390/390 | Fields read correctly across the test set, built-in reader |
| 100 | Automated tests, all passing, run by CI on every push |
| 8 | Stages: Intake, Read, Understand, Validate, Match, Risk & duplicates, Decide, Act |
| 22 | Checks a clean invoice passes |
| ~0.1 s / ~3 s | Time per digital invoice / per phone scan |
| 0.98 vs 0.44 | Inferred PO score for the phone photo: best vs next best |
| 1% and ₹2,000 | Auto-approve band for a price above the PO, per line |
| ₹4.03 L | Kept from being paid in the video: over-billing, a duplicate, a bank change |
| ~50 ms | Replaying all history under an edited policy |

Phrases worth repeating:

- "AI reads, rules decide, people handle the exceptions."
- "Every value is found on the page, or it doesn't count."
- "No PO, no pay."
- "We always pay the account in the vendor master, never the one printed on the invoice."
- "Change the policy, not the code, and see the effect before you save it."

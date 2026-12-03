# Deploying PaperTrail (AWS EC2)

One small Ubuntu server runs the whole app: the API, the single writer worker and the built UI, behind Caddy for
HTTPS. Setup is one script and takes about 10 minutes.

## What you get

| Piece | Where it lives |
| --- | --- |
| App code | `/opt/papertrail` (copied from your clone, read-only to the service) |
| **Persistent data** | `/var/lib/papertrail`: SQLite database, uploaded PDFs, page images, AI cache, saved policy edits, backups |
| Settings and API keys | `/etc/papertrail.env` |
| Service | `systemd` unit `papertrail`, restarts on failure and on reboot |
| HTTPS | Caddy, with a free Let's Encrypt certificate for `<public-ip>.sslip.io` or your own domain |

The data folder lives outside the code, so updating the code never touches it, and it survives restarts and reboots
on the instance's EBS disk.

## 1. Launch the instance (AWS console)

1. **EC2 → Launch instance.** Name it `papertrail`.
2. **Image:** **Ubuntu Server 24.04 LTS** (x86_64). Not Amazon Linux: the script uses Ubuntu's `apt`, and Amazon
   Linux has neither `git` installed nor Tesseract in its standard packages.
3. **Type:** `t3.small` (2 GB). It is on the free-plan list for accounts opened after 15 July 2025. `t3.micro` (1 GB)
   works too; the script adds a swap file.
4. **Key pair:** create one and download the `.pem` file.
5. **Network:** allow **SSH (22)** from *My IP*, and **HTTP (80)** and **HTTPS (443)** from anywhere.
6. **Storage:** 16 GB gp3.
7. Launch. Then **Elastic IPs → Allocate → Associate** it with the instance, so the address (and the link) never
   changes when the instance restarts.

## 2. Install

From WSL (or macOS/Linux), keep the key in your home folder with owner-only permissions; on WSL, permissions set on
a file under `/mnt/c` don't stick, and SSH refuses the key.

```bash
mkdir -p ~/.ssh && cp /mnt/c/Users/<you>/Downloads/papertrail.pem ~/.ssh/ && chmod 400 ~/.ssh/papertrail.pem
ssh -i ~/.ssh/papertrail.pem ubuntu@<elastic-ip>
```

The user is `ubuntu`. Then, on the server:

```bash
git clone https://github.com/SnehilK3372/papertrail.git && cd papertrail
sudo bash deploy/ec2-setup.sh
```

It ends by printing the live link, for example `https://13-234-56-78.sslip.io`. Open it; the first HTTPS request can
take about 30 seconds while the certificate is issued. The demo history loads by itself on first start.

Own domain instead: point an `A` record at the Elastic IP, then `sudo DOMAIN=ap.example.com bash deploy/ec2-setup.sh`.

## 3. Optional: the AI reader

```bash
sudo nano /etc/papertrail.env       # set ANTHROPIC_API_KEY=... and/or GEMINI_API_KEY=...
sudo systemctl restart papertrail
```

`LLM_MAX_CALLS_PER_DAY` (200 by default here) caps paid reads, because anyone with the link can upload. Past the cap,
reads fall back to the built-in reader and the routing slip says so. Cached reads are free and don't count.

## Running it

| Task | Command |
| --- | --- |
| Logs | `journalctl -u papertrail -f` |
| Restart | `sudo systemctl restart papertrail` |
| Update to the latest commit | `cd ~/papertrail && sudo bash deploy/update.sh` (backs up the database first) |
| Backup now | `sudo -u papertrail env PYTHONPATH=/opt/papertrail/backend PAPERTRAIL_VAR=/var/lib/papertrail /opt/papertrail/.venv/bin/python -m app.cli backup` |
| Wipe the demo | the **Reset demo** button, or `POST /api/reset` |

## Things to know

* **One process on purpose.** A single worker thread owns every write, so the PO ledger stays consistent. Don't add
  uvicorn workers; scale by moving to Postgres and a job queue (see `docs/decisions.md`).
* **Shared demo.** Everyone with the link sees the same data. **Reset demo** restores it, including the shipped policy.
* **Upload limits.** 10 files per upload, 15 MB and 5 pages per file, and a cap on the queue. All in `/etc/papertrail.env`.
* **Cost.** An instance, its disk and a public IPv4 address are billed by the hour (against free-plan credits if you
  have them). Stop or terminate the instance after the review, and release the Elastic IP.

## Docker instead

The same app ships as an image: `docker compose up --build -d` serves it on port 8000, with `./var` mounted as the
persistent data folder. Put Caddy or a load balancer in front for HTTPS.

## SSH errors

| Error | Cause and fix |
| --- | --- |
| `Permission denied (publickey,gssapi-keyex,gssapi-with-mic)` | The instance is Amazon Linux (its user is `ec2-user`). Relaunch it as Ubuntu |
| `Permission denied (publickey)` | Wrong user or wrong key. The user is `ubuntu`; the key must be the key pair named on the instance |
| `UNPROTECTED PRIVATE KEY FILE` | Key readable by others. Copy it to `~/.ssh` and `chmod 400` it |
| `REMOTE HOST IDENTIFICATION HAS CHANGED` | A new instance took over the address. `ssh-keygen -R <elastic-ip>`, then connect again |

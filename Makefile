# PaperTrail. Every Python target uses a project-local virtual environment (.venv), created on first use,
# so nothing is installed into the system Python (Ubuntu/WSL refuse that: "externally-managed-environment").
# Use another interpreter with:  make serve PY=python3

PYTHON ?= python3
VENV ?= .venv
PY ?= $(VENV)/bin/python
DEPS := $(VENV)/.installed
export PYTHONPATH := backend
export PYTHONWARNINGS := ignore
CLI := $(PY) -m app.cli
HOST ?= 127.0.0.1
PORT ?= 8000

.PHONY: setup data heldout reset demo eval eval-heldout test robustness clean serve ui dev docker backup

$(VENV)/bin/python:
	@$(PYTHON) -m venv $(VENV) || { echo; echo "Could not create $(VENV). On Ubuntu / WSL run:  sudo apt install -y python3-venv"; exit 1; }

$(DEPS): requirements.txt | $(VENV)/bin/python
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -r requirements.txt
	@touch $@

setup: $(DEPS)    ## create .venv and install Python dependencies (tesseract + pango: see requirements.txt)

data: $(DEPS)     ## regenerate master CSVs, invoice PDFs and ground truth from generator/spec.py
	$(PY) generator/make_data.py

reset: $(DEPS)    ## fresh database + master data + seed history
	$(CLI) reset

demo: reset       ## run the 12 demo invoices in order, with the human confirm on #07
	$(CLI) run data/invoices/0[1-7]*.pdf
	$(CLI) resolve latest confirm-po --po PO-2026-1077 --by Meera
	$(CLI) run data/invoices/0[89]*.pdf data/invoices/1*.pdf
	$(CLI) runs

eval: $(DEPS)     ## offline + oracle (+ llm if a key is set) -> eval/report.md
	$(PY) eval/run_eval.py --all

heldout: $(DEPS)  ## regenerate the 12 held-out invoices (unseen layouts) from generator/heldout_spec.py
	$(PY) generator/make_heldout.py

eval-heldout: $(DEPS) ## field accuracy on unseen layouts: offline (+ llm if a key is set) -> eval/heldout_report.md
	$(PY) eval/run_heldout.py

test: $(DEPS)
	$(PY) -m pytest backend/tests -q

robustness: $(DEPS) ## re-scan invoice 07 twenty different ways and measure the scan path
	$(PY) generator/scan_robustness.py --n 20

serve: $(DEPS)    ## web app on http://localhost:8000 (seeds the demo history on first start); HOST=0.0.0.0 to expose it
	$(PY) -m uvicorn app.server:app --host $(HOST) --port $(PORT)

ui:               ## rebuild the React UI into frontend/dist (needs Node 20+; a built copy is already included)
	cd frontend && npm ci && npm run build

dev:              ## UI with hot reload on :5173 (run `make serve` in another terminal)
	cd frontend && npm run dev

backup: $(DEPS)   ## consistent copy of the database into var/backups (safe while the server runs)
	$(CLI) backup

docker:           ## same app in a container: http://localhost:8000
	docker compose up --build

clean:            ## remove runtime state (database, uploads, page images, caches, saved policy edits); keeps .venv
	rm -rf var .pytest_cache

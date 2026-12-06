# intake-lab

A local prototype that turns a batch of messy financial documents (text receipts, photos, PDFs, bank statement excerpts, forwarded emails) into structured, reviewable bookkeeping records.

A vision-language model reads each document once and reports what is printed, field by field, including what it could not read. Deterministic Python then checks every value against independent evidence, runs the arithmetic, derives what can be derived, routes each record to clean, review or exception, and looks across the batch for records that may be the same money. A person resolves what is uncertain; every change is recorded.

Start with `docs/ARCHITECTURE.md`. Results are in `experiments/reports/E01-case-approach-comparison.md`. Limits are in `docs/LIMITATIONS.md`. The state of the work and the open decisions are in `OVERNIGHT_REPORT.md`.

## Set up

Needs Python 3.12, Tesseract 5 (`brew install tesseract`), and network access to PyPI for the first install.

```bash
./scripts/bootstrap.sh            # creates .venv from the hashed requirements.lock
.venv/bin/python -m pytest -q     # full test suite
```

## Run the application

```bash
.venv/bin/python -m intake_engine.api serve     # http://127.0.0.1:8000
```

- **Synthetic demonstration (no key, no cost):** choose the synthetic demonstration on the start page. The real pipeline runs on generated documents with recorded model responses. The page is labelled as a synthetic demonstration throughout.
- **Live processing:** copy `.env.example` to `.env`, set `OPENROUTER_API_KEY`, restart, and upload documents together as one batch. The default model costs about two cents per document. Paid calls stop at the spend cap (`INTAKE_SPEND_CAP_USD`, default 10.00, cumulative).

In the page a reviewer is asked the open questions in order (batch currency, dates that read two ways, records with a problem of their own, possible matches, then approvals) and can set any of them aside. A reviewer can: see each field beside the original document, with the source line marked where a position is recorded; compare both original documents side by side on a possible match; tell observed, derived, ambiguous, unreadable, absent and corrected values apart; read every check with its expected and observed values; see why a record was routed to review; review proposed links between documents and bank lines, with their warnings; confirm or reject a link; correct a value with a reason; read the full history; declare a batch currency (before the first review action); export JSON and CSV. A row with an undecided link cannot be approved.

Settings are listed in `docs/DEPLOYMENT.md`.

## Run the experiments

```bash
# synthetic set, five input arrangements, low-cost model (about 5 cents)
.venv/bin/python -m experiments.harness run --dataset data/synthetic/smoke-v1 --exp my-run \
    --arms A,B,N,H,R --model openai/gpt-6-luna --temperature none --price-in 0.10 --price-out 0.50
.venv/bin/python -m experiments.harness score --dataset data/synthetic/smoke-v1 --exp my-run

.venv/bin/python -m experiments.harness key      # provider key status and ledger total; never prints the key
```

Scoring re-runs verification and reconciliation from stored extractions, so a rule change can be re-scored without new model calls.

## Layout

| Path | What it holds |
|---|---|
| `intake_engine/schema.py` | The data contract: source, evidence, extraction, verification, reconciliation and review |
| `intake_engine/ingest.py`, `store.py` | Files to pages and text; content-addressed local store |
| `intake_engine/evidence.py` | Native text and OCR spans |
| `intake_engine/backends/` | Prompt, strict schema, mapping, adapters |
| `intake_engine/llm.py` | OpenRouter client, spend ledger, record and replay |
| `intake_engine/verify.py`, `route.py` | Support, checks, derivation, routing |
| `intake_engine/reconcile.py`, `review.py`, `export.py` | Links, worksheet, review events, JSON and CSV |
| `intake_engine/pipeline.py` | One document and one batch through all of it |
| `intake_engine/api.py`, `web/` | Local application |
| `eval/` | Labels, deterministic scorer, synthetic generator |
| `experiments/` | Harness, ledger, reports |
| `data/synthetic/smoke-v1/` | Generated documents and labels |
| `data/synthetic/smoke-v1-replay/` | Recorded model responses for the synthetic demonstration |
| `docs/` | Architecture, limitations, deployment, interview guide |

Project records: `SPEC.md` (charter; §0 is the current scope), `DECISIONS.md`, `LEARNINGS.md`, `TASKS.md`, `STATUS.md`, `PROMPTS.md`, `AGENTS.md`.

## Data rules

- Everything tracked in this repository is synthetic. Real documents, their labels and raw model outputs live in git-ignored directories (`sample_docs/`, `private/`, `var/`).
- No secrets in the repository. `.env.example` lists variable names only.
- Live requests go to one provider with zero-retention and no-training routing required.
- The repository is published on GitHub by the owner's decision (D085). The application itself is not deployed. See `docs/DEPLOYMENT.md` before changing that.
- Changing the lockfile: edit `pyproject.toml`, then `.venv/bin/uv pip compile pyproject.toml --extra dev --generate-hashes --python-version 3.12 -o requirements.lock`.

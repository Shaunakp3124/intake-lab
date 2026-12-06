# intake-lab

Research prototype for evidence-driven financial document intake. Read `SPEC.md`, `AGENTS.md` and `DECISIONS.md` first. Current state is in `STATUS.md`.

**Status: gate G0 (foundation).** There is a draft data contract, contract tests and an evaluation protocol draft. There is no extraction, no model calls and no experiment result. No architecture has been selected.

## Set up

Needs Python 3.12 and network access to PyPI.

```bash
./scripts/bootstrap.sh          # creates .venv from requirements.lock
.venv/bin/python -m pytest      # contract and scorer tests
```

## What runs today

```bash
.venv/bin/intake --version
.venv/bin/intake schema --out /tmp/schemas
.venv/bin/intake validate extraction_result contracts/v0.1/examples/extraction_result.receipt_unreadable_total.json
.venv/bin/python scripts/export_contracts.py   # regenerate contracts/v0.1 after a schema change
```

## Layout

| Path | What it holds |
|---|---|
| `intake_engine/schema.py` | The data contract (five single-writer layers) |
| `intake_engine/extract.py` | Draft adapter protocol |
| `contracts/v0.1/` | Exported JSON Schemas and synthetic example payloads |
| `eval/` | Evaluation protocol, label schema and scorer (owned by the evaluator) |
| `experiments/` | Registry, proposals and reports |
| `tests/` | Contract and scorer tests |

## Data rules

- Everything in this repository is synthetic. Real documents, labels and caches never go in tracked files.
- No secrets in the repository. `.env.example` lists variable names only.
- Changing the lockfile: edit `pyproject.toml`, then `.venv/bin/uv pip compile pyproject.toml --extra dev --generate-hashes --python-version 3.12 -o requirements.lock` (after `pip install uv` in the virtualenv). Shared dependency changes need approval.

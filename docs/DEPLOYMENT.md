# Running and deploying

## Local (what was built and tested)

Requirements: macOS or Linux, Python 3.12, Tesseract 5 with English data (`brew install tesseract` on macOS, `apt-get install tesseract-ocr` on Debian or Ubuntu), network access to PyPI for the first setup.

```bash
./scripts/bootstrap.sh                       # creates .venv from requirements.lock (hashed)
.venv/bin/python -m pytest -q                # the full test suite
.venv/bin/python -m intake_engine.api serve  # http://127.0.0.1:8000
```

**Synthetic demonstration, no key needed:** open the page and choose the synthetic demonstration. It runs the real pipeline on the generated documents in `data/synthetic/smoke-v1/documents` using recorded model responses.

**Live processing:** put an OpenRouter key in `.env` as `OPENROUTER_API_KEY=...` (see `.env.example`). The file is git-ignored. Then upload documents in the page.

Settings (environment variables, with defaults):

| Variable | Default | Meaning |
|---|---|---|
| `INTAKE_MODEL` | `openai/gpt-6.2-sol` | Extraction model. `openai/gpt-6.1-terra` and `openai/gpt-6-luna` cost less; see the measured trade-off in `docs/ARCHITECTURE.md` |
| `INTAKE_ARM` | `R` | Input arrangement |
| `INTAKE_DATA_DIR` | `var` | Uploaded batches and review state |
| `INTAKE_SPEND_CAP_USD` | `10.00` | Hard stop for paid calls, cumulative across the ledger |
| `INTAKE_LEDGER` | `experiments/ledger.jsonl` | Spend ledger |
| `INTAKE_WORKERS` | `4` | Documents processed at once |

Data leaves the machine only in live mode, only to OpenRouter, with zero-retention and no-training routing required on every request.

## External deployment (not done; needs the owner's approval)

Nothing has been deployed. Before any deployment outside the local machine:

1. **Approval and data policy.** The case documents, their labels and raw outputs must not be included. A public deployment should offer synthetic demonstration mode only.
2. **Authentication.** The application has none. Put it behind an authenticating proxy or add accounts before exposing it.
3. **Secrets.** Provide the key through the host's secret store, never in the image or the repository. Set a provider-side spending limit as well as the ledger cap.
4. **Storage.** `INTAKE_DATA_DIR` holds uploaded financial documents. Use an encrypted volume with a retention rule.
5. **Container.** A small image is enough: Python 3.12 slim, `tesseract-ocr`, `pip install --require-hashes -r requirements.lock`, then `python -m intake_engine.api serve --host 0.0.0.0 --port 8000` behind TLS.
6. **Recorded responses.** Re-record the synthetic demonstration on the deployment image if page rendering differs (`python -m intake_engine.api record-demo`, a few cents).

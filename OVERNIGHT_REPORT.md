# Overnight report

Written by the coordinator (Claude Fable 5.2 in T3 Code) at the end of the autonomous session of 2026-12-05. Every number here comes from a run recorded in this repository or in the git-ignored private directories. Case document content is not reproduced.

## 1. Executive summary

- **The prototype works end to end.** One command starts a local application. A reviewer uploads the six case documents together, the selected pipeline processes them, and the page shows every field beside its source, each check, each flag, the proposed relationships between documents and bank lines, and the history of every change. The reviewer can correct values, confirm or reject relationships, approve rows, and download JSON and CSV.
- **Extraction on the six documents:** the selected configuration (GPT-6.2 Sol, routed input, prompt 0.4.0) got 40, 40, 39, 40, 39 and 40 of 40 required fields right in six scored runs (the last four under the final prompt), against labels written by an independent agent. The two misses were a blurred date reported unreadable and a merchant name read with a space the label does not have; neither is a wrong amount. It costs about $0.09 to $0.13 for the batch.
- **Reconciliation on the six documents:** all three relationships an independent reviewer expected were proposed, each with its warnings. The system confirmed none of them itself. Every record kept its own row. Possible double counting is flagged.
- **This is a development result on six documents, not a benchmark.** The prompt and the rules were changed after reading failures on these same documents. There is no holdout and none is claimed.
- **Spend:** $1.86 of the $10.00 cap by the ledger; $1.73 by the provider's own figure when last read.
- **Two independent reviews, one correction round each:** nine findings on the financial path and six on the application layer. All fifteen are fixed and their tests kept as regressions (section 7).
- Nothing was pushed, deployed or submitted.

## 2. What was built

| Part | Where | What it does |
|---|---|---|
| Data contract v0.1.0 | `intake_engine/schema.py` | Five layers, each written once: source, evidence, extraction, verification, reconciliation and review |
| Ingest and store | `ingest.py`, `store.py` | Text, email, PDF and image files to pages and text; content-addressed local store |
| Evidence | `evidence.py` | Native PDF text spans; Tesseract OCR spans |
| Extraction | `backends/`, `llm.py` | One model call per document through OpenRouter with a strict JSON schema; every field carries a status (read, ambiguous, unreadable, absent, unknown); spend ledger with a hard cap; record and replay |
| Verification and routing | `verify.py`, `route.py` | Deterministic: support against evidence, exact decimal arithmetic, one derivation formula, routing to clean, review or exception; re-verification after a human correction |
| Reconciliation | `reconcile.py` | Deterministic: proposes one-to-one payment links across the batch with scored features and warnings; never confirms |
| Review and export | `review.py`, `export.py` | Append-only human events with revision checks; JSON with lineage; CSV worksheet |
| Application | `api.py`, `service.py`, `web/` | Local FastAPI service and a no-build browser page |
| Evaluation | `eval/`, `experiments/` | Labels, deterministic scorer, synthetic generator, experiment harness |
| Tests | `tests/` | 715 tests, all synthetic data |
| Documents | `README.md`, `docs/ARCHITECTURE.md`, `docs/LIMITATIONS.md`, `docs/DEPLOYMENT.md`, `docs/INTERVIEW_GUIDE.md`, `experiments/reports/E01-case-approach-comparison.md` | Run commands, architecture decision summary, known limitations, deployment instructions, interview preparation, results |

The reviewer can do each thing the scope asks for:

| Requirement | Status |
|---|---|
| Upload all six documents together | Done; run live through the application |
| Process through the selected pipeline | Done |
| Structured fields beside the source document | Done |
| Tell observed, derived, unreadable and absent values apart | Done; also ambiguous, assumed (declared currency) and human-corrected |
| Arithmetic verification and exception flags | Done |
| Discover and review cross-document relationships | Done; three of three expected relationships proposed with warnings |
| Possible double counting and unresolved discrepancies | Done; flagged on both rows of every undecided link, and such rows cannot be approved |
| Correct uncertain values with revision history | Done; a correction re-verifies the document |
| Export JSON and CSV | Done |

## 3. Agents used and contributions

Each worker ran in its own Git worktree with a fixed list of files. The coordinator checked every diff against that list, ran the suite, and merged. Reports are in the child threads; outcomes are in `PROMPTS.md`.

| Agent | Tasks | Result |
|---|---|---|
| Claude Fable 5.2 (coordinator) | Contract, briefs, pipeline, experiment harness, all experiment runs and failure reading, prompt changes, integration, fixes for review findings, documents | On `main` |
| Claude Opus 5.5 | Extraction adapters; verifier and router; verifier correction; reconciler correction; API and reviewer page; re-verification after correction | Six branches merged |
| Claude Sonnet 5.5 | Ingest, store and model client; evidence producers; reconciliation, review and export | Three branches merged |
| Codex, `gpt-6.2-sol` | Evaluation protocol and scorer (three rounds); synthetic generator; labels for the six case documents; independent review of the financial path (nine findings) | Merged; all nine findings fixed |
| Gemini, `gemini-4-hydrogen` | Review of the contract; review and re-check of the scorer; independent challenge of the case labels; independent review of the application (six findings) | Done; all six findings fixed |

Separation that was kept: the worker that wrote the extraction prompt and adapters never saw the case documents or their labels; the labels were written by a different vendor's model than the one that built extraction; reviewers received code and a bar for findings, not conclusions. Separation that was not kept: the coordinator added four generic clarifications to the prompt after reading failures on the case documents (D068, D073). That is why the case results are development results.

Two delegations failed and are recorded as such: an early evaluator run (provider error before any file was written; restarted) and the first application review (Codex's provider refused the brief for its security wording; the review was given to Gemini instead).

## 4. Experiments and measured results

Full tables: `experiments/reports/E01-case-approach-comparison.md`.

**Six case documents, required fields correct out of 40** (10 records; labels by an independent agent):

| Model | Images only | OCR text only | Native text or OCR, no images | Images plus text | Routed (selected) |
|---|---|---|---|---|---|
| Mistral Small (first prompt) | 10 | 23 | 23 | 27 | not run |
| GPT-6 Luna | 35 to 36 | 32 to 33 | 29 to 32 | 36 to 37 | 35 to 37 |
| GPT-6.1 Terra | 38 | not run | not run | 37 | 37 to 38 |
| GPT-6.2 Sol | not run | not run | not run | not run | 40, 40, 39, 40, 39, 40 |

- All 106 scored fields, Sol, six runs: 102 to 105.
- Cost for the batch: Luna under one cent; Terra $0.06 to $0.08; Sol $0.09 to $0.13. Median extraction time per document with Sol: 17 to 18 seconds.
- Routing, Sol, ten records: with no declared currency nine are exceptions, because no bank line or receipt prints one. With a declared currency the verifier routes six or seven clean and three to exception (receipts with an ambiguous or unreadable date). No check failed in any run. In two of the six runs the invoice routed clean with its printed amount reported as both total and amount due, which the scorer counts as one wrongly accepted record (section 10, item 9).
- Reconciliation, all six runs: three links proposed, all three expected; none confirmed by the system; ten rows for ten records.
- Through the application (one live run, not scored): acceptance check passed; after one date correction, one confirmed link, one rejected link and five approvals, five rows were posting-eligible, two waited on the third link, two were exceptions.

**Synthetic set, eleven generated files, 19 records** (reported separately): every arrangement scored 75 or 76 of 76 required fields. It is at ceiling and does not separate the approaches. With Sol: 15 of 17 eligible records routed clean, none wrongly accepted, the two expected links proposed, the same-amount decoy not linked.

**What the sample cannot show:** accuracy on unseen documents; differences between the three image-based arrangements, which are smaller than run-to-run variation; reviewer time.

## 5. Approaches rejected and reasons

| Approach | Reason |
|---|---|
| OCR text only into the model | Measured worse. On a blurred photograph the OCR produced wrong digits and the model reported them as legible amounts |
| Native PDF text with no page image | Measured worse. The bank table's single date column was given the wrong role; one row was lost in one run |
| Mistral Small | 10 to 27 of 40; reported a computed total as read; assigned a currency that is not printed |
| GPT-6 Luna as the default | Misread a blurred subtotal as legible in three of three runs, once consistently enough that the line-sum check passed |
| Two Gemini models and Claude Haiku 5.5 | Refused the strict schema. Not evaluated further |
| A model with no zero-retention endpoint | Excluded by the data rule |
| Local models, image preprocessing, document-intelligence services, a cheap-then-strong cascade | No observed failure called for them once the stronger model was tried |
| Automatic confirmation of links | A wrong automatic link hides a transaction; a missed one leaves two rows a person can merge |
| A hard date window for links | Every true relationship in the case batch falls outside a one-week window |
| The 50 to 60 document benchmark and the sealed holdout | Cancelled by the owner (D065) |

## 6. Selected architecture and evidence

One model call per document reads what is printed; deterministic code verifies, derives, routes and reconciles; a person decides. Details: `docs/ARCHITECTURE.md`; decisions D070 and D071.

- **Input:** a file with a text layer goes to the model as page images plus its native text; an image-only file goes as page images alone. OCR is never shown to the model. It is given to the verifier, so agreement is independent corroboration.
- **Model:** GPT-6.2 Sol. Evidence: 39 to 40 of 40 in six runs against 37 to 38 (Terra, four runs) and 35 to 37 (Luna, three runs) on the same inputs.
- **Honest weight of the evidence:** the choice of model is supported by a consistent gap across repeats. The choice among the three image-based arrangements is not; routed input was chosen for cost, for exact text evidence on digital files and for keeping OCR independent, which is a design argument.

## 7. Test results and known failures

| Check | Result |
|---|---|
| `.venv/bin/python -m pytest` on `main` | 715 passed |
| `ruff check .`, `ruff format --check .` | Clean |
| Fresh clone, `./scripts/bootstrap.sh`, full suite (run before the last five tests were added) | Bootstrap exit 0; 710 passed |
| Fresh clone, no key: start the application, run the synthetic demonstration | 11 documents, 19 rows, 2 proposed links, corrupt PDF reported as a source error; live processing correctly reported unavailable |
| Six case documents, live, through the application | Processed; acceptance check on the stored state: all pass |
| Scripted reviewer walk-through on that batch | Currency declared; date corrected and document re-verified; approval with an undecided link refused; link confirmed; link rejected; five approvals; stale event refused; both exports downloaded |
| Replay of recorded responses | Ledger unchanged |

**Independent review of the financial path (Codex):** nine findings delivered as failing tests, three blocking. All nine are fixed; the tests are kept in `tests/test_review_findings.py`. One of the nine was a defect the coordinator had introduced the same evening (L021).

**Independent review of the application (Gemini):** six findings, five as failing tests and one with browser steps. The reviewer drove the real page in headless Chrome on the synthetic demonstration and also checked the API. All six are fixed:

| # | Finding | Class |
|---|---|---|
| 1 | An ambiguous currency symbol settled by the declared batch currency still showed "No single value" in the document view, while the worksheet and CSV used the declared code | Blocking: the page disagreed with the export |
| 2 | A paid invoice printing a total and a 0.00 balance showed 0.00 on its link card beside the bank amount | Blocking: misstated amount on the page |
| 3 | A state-changing request carrying another site's `Origin` was accepted | Blocking: safety |
| 4 | A batch interrupted between saving its state and being marked ready looked ready and then refused every edit | Non-blocking |
| 5 | A corrected line amount was shown as typed (`016.70`) while the export held the normalised value | Non-blocking |
| 6 | Statement-level fields did not open the detail panel | Non-blocking; fixed and checked by the coordinator in headless Chrome on the demonstration and on the case batch, no console errors |

Found sound by the reviewer: missing client header refused; unexpected host refused; unknown and out-of-folder IDs return 404; stale revisions refused and logged; the demonstration makes no live call; worksheet and CSV agree through link confirmation and correction. Not checked by the reviewer: a live multi-file upload from the browser's start page (no key in its worktree) and exhausting the spend cap against the real provider. The cap itself is covered by unit tests with a fake client.

The first attempt at this review (Codex) was refused by its provider's content filter and produced nothing.

**Known failures and gaps:**

- No test currently fails.
- The page was driven in headless Chrome by its builder (fake model client), by the independent reviewer (synthetic demonstration) and briefly by the coordinator (demonstration and the case batch). The live upload was done through the API, not through the page's upload form. No person has clicked through it yet. Please do (section 9).
- The application run on the case documents was not scored against the labels; the six scored runs used the experiment harness with the same pipeline.

## 8. Actual API expenditure

| Model | Calls | Ledger cost |
|---|---|---|
| `openai/gpt-6.2-sol` | 64 | $1.066 |
| `openai/gpt-6.1-terra` | 46 | $0.489 |
| `openai/gpt-6-luna` | 160 | $0.173 |
| `mistralai/mistral-small-2603` | 26 | $0.128 |
| Refused or no endpoint (one Gemini probe, thirteen Qwen attempts) | 14 | $0.000 |
| **Ledger total** | 310 | **$1.856 of $10.00** |

The provider reported $1.728 of usage on the key when last read, a minute after the final run. The ledger is higher mainly because one timed-out call is booked at its full $0.10 reservation; earlier in the evening, with no recent calls, the two figures differed by exactly that amount ($1.582 against $1.485). The remaining $0.03 is most likely the provider's reporting delay; this was not verified. A few schema probes made before the ledger existed cost under one cent and are included in the provider's figure. The key's own limit and remaining credit were read from the provider's key-information endpoint before any paid call; the key was never printed or logged. No coding-agent work used this key.

## 9. Exact commands to launch the application

```bash
cd /Users/shaunakpandey/Documents/intake-lab

# first time only (needs Python 3.12 and Tesseract 5: brew install tesseract)
./scripts/bootstrap.sh
.venv/bin/python -m pytest -q                      # 715 passed

# start
.venv/bin/python -m intake_engine.api serve        # http://127.0.0.1:8000
```

- **Synthetic demonstration, no key, no cost:** open the page and choose the synthetic demonstration.
- **The six case documents:** the key is already in `.env`. Open the page, select all six files from `sample_docs/` together, upload. About 30 seconds and about ten cents. Declare the batch currency before the first review action; it cannot be changed afterwards.
- The batch processed tonight is stored under `var/` and appears in the page's batch list, with tonight's scripted review actions in its history.
- Experiments: `.venv/bin/python -m experiments.harness key` shows key status and the ledger total without printing the key. Run and score commands are in `README.md`.

## 10. Remaining blockers and limitations

Nothing blocks running the prototype. The full list is `docs/LIMITATIONS.md`. The ones that matter most for the case study:

1. **Six documents.** No claim about accuracy on other documents can be made from this work.
2. **No measurement of reviewer time**, which is the product's actual claim.
3. **Without a declared currency almost every record is an exception.** None of the bank lines or receipts prints one.
4. **A single wrong date on a document with one date** is caught by no check unless a bank line disagrees.
5. **Reconciliation proposes one relation only:** one bank debit paying one receipt or invoice for the same amount. No splits, partial payments, refunds or duplicates.
6. **The reviewer cannot add a record, create a link the system did not propose, or correct statement-level fields.** The contract does not carry them yet.
7. **One provider, one model family.** Several other models could not be evaluated.
8. **Single user, local, no authentication.** Not ready to be exposed on a network.
9. **One label question changes one number:** in two of six runs the invoice was routed clean with its printed amount reported as both total and amount due; the scorer counts that as one wrongly accepted record because the label holds that no total is printed. The amount is correct.

## 11. Decisions I need from you

| # | Decision | My recommendation |
|---|---|---|
| 1 | The six open label questions in `private/case-v1/LABEL_REVIEW.md` | Answer them; about fifteen minutes. They change one or two reported counts, not the architecture |
| 2 | Should the application ask for the batch currency at upload? | Yes. It is the largest single reducer of exceptions and is recorded as your declaration, not as an observation |
| 3 | Default model: Sol at about two cents per document, or a cheaper one | Keep Sol. The cheaper model misread amounts on the photographs |
| 4 | May the case documents appear in a screen recording or screenshots for the submission? | Your call under the case rules. The synthetic demonstration exists so that nothing confidential has to be shown |
| 5 | Push to a private GitHub repository, or deploy a synthetic-only demonstration? | Neither was done. A private repository is low risk, since the tracked files are synthetic only; a deployment needs authentication first (`docs/DEPLOYMENT.md`) |
| 6 | Spend more of the remaining budget ($8.14) on a second provider or on documents beyond the six? | Only if the case study needs the comparison. More repeats on the same six documents would add little now |
| 7 | Next contract version: add-record, reviewer-created links, statement-level corrections | Worth doing only if the prototype will be shown to a bookkeeper |

## 12. Recommended next steps toward submission

1. Start the application and review the six-document batch yourself, once, with a timer. That gives the first real observation of review effort and will surface usability problems no agent can see.
2. Answer the label questions (decision 1) and rerun the scorer; update the two affected counts in the results report.
3. Read `docs/INTERVIEW_GUIDE.md` and `docs/ARCHITECTURE.md`; check every figure you plan to quote against `experiments/reports/E01-case-approach-comparison.md`.
4. If the case study needs commercial evidence (customers, willingness to pay, time saved), collect it. None exists in this repository and none was invented.
5. Write the recommendation from sections 4 to 6 and 10: what the prototype shows, what it does not, and what a pilot would have to measure.
6. Decide on repository visibility and any demonstration (decisions 4 and 5) before sharing anything.

# E01 — Extraction approaches on the six case documents, with a synthetic cross-check

Date: 2026-12-05. Coordinator-run; scored with the evaluator's deterministic scorer (`eval.score`, protocol v0.1.0, evidence-neutral policy). All numbers are from actual runs. Raw outputs for the case documents are under `private/runs/` and are not in Git; this report gives counts only.

## What this is and is not

- **Sample.** Six case documents (10 labelled records, 40 required fields, 106 scored fields) and eleven synthetic files (19 records, 76 required fields). This is a development comparison on a very small sample.
- **Not a holdout.** The prompt and the deterministic rules were changed after reading failures on these same documents. No result here predicts accuracy on unseen documents.
- **Labels.** Case labels were written by an independent agent (Codex) and challenged by another (Gemini): no demonstrated label error, twelve convention differences. Six label questions remain open for the owner.
- **Variation.** The GPT-6 models accept no temperature. Repeats of one configuration differ by one to two required fields.

## Arms

| Arm | Model is given |
|---|---|
| A | Page images only |
| B | OCR text only (Tesseract 5.5.5) |
| C | Page images plus OCR spans |
| N | Native text where the file has it, OCR otherwise; no images |
| H | Page images plus native-or-OCR spans |
| R | Page images plus native text where the file has a text layer; page images alone otherwise |

One prompt, one schema and one model per comparison. Only the inputs differ.

## Case documents: required fields correct, out of 40

| Model | Prompt | A | B | C | N | H | R |
|---|---|---|---|---|---|---|---|
| Mistral Small 2603 | 0.1.0 | 10 | 23 | 27 | 23 | — | — |
| GPT-6 Luna | 0.1.0 | 36 | 33 | 34 | 29 | 37 | — |
| GPT-6 Luna, run 1 | 0.2.0 | 36 | 32 | — | 32 | 36 | 35 |
| GPT-6 Luna, run 2 | 0.2.0 | 36 | — | — | — | 36 | 37 |
| GPT-6 Luna, run 3 | 0.2.0 | 35 | — | — | — | 36 | 36 |
| GPT-6.1 Terra, run 1 | 0.2.0 | 38 | — | — | — | 37 | 38 |
| GPT-6.1 Terra, runs 2 and 3 | 0.2.0 | — | — | — | — | — | 37, 38 |
| GPT-6.1 Terra | 0.3.0 | — | — | — | — | — | 37 |
| GPT-6.2 Sol, runs 1 and 2 | 0.3.0 | — | — | — | — | — | 40, 40 |

Mistral Small, arm A: five of ten records omitted because the image-only bank statement call timed out at 120 seconds. No other run omitted or added a record. No run reported a source failure that was not one.

## Case documents: other measures, routed arm

| Model (prompt) | All fields /106 | Correct abstentions /61 | Cost, six documents | Extraction time per document, median / max |
|---|---|---|---|---|
| GPT-6 Luna (0.2.0), three runs | 96, 97, 98 | 56, 56, 56 | $0.0065 to $0.0067 | 8 to 9 s / 12 to 21 s |
| GPT-6.1 Terra (0.2.0), three runs | 101, 100, 101 | 57, 57, 57 | $0.055 to $0.080 | 18 to 21 s / 26 to 31 s |
| GPT-6.2 Sol (0.3.0), two runs | 105, 103 | 60, 59 | $0.092 to $0.116 | 17 to 18 s / 20 to 21 s |

## What the failures were

Read from every mismatch, not from the totals.

| Class | Seen with | Material? |
|---|---|---|
| Wrong amounts read as legible from OCR text of a blurred photograph (three amounts on one receipt) | Text-only arms B and N | Yes |
| Bank table read from native text alone: the single date column given the wrong role; one row lost in one run | N, and the first form of R | Yes |
| A blurred subtotal misread as legible, three of three repeats; once with a line item misread to match, so the line-sum check passed | Luna, image arms | Yes |
| A blurred date read three different ways in three repeats, twice as legible | Luna | Yes |
| The same blurred date reported unreadable although a person can read it | Terra | No wrong value; an avoidable review |
| A total that is not legible reported as read (computed) | Mistral Small, arms A, C, N | Yes |
| Currency given where none is printed; ambiguous numeric dates resolved to one reading | Mistral Small | Yes |
| A deposit printed with a leading plus sign and a thousands comma returned in printed form; the mapper marked normalization failed | Terra, once | Fixed in the mapper, with a regression test |
| Status conventions where label and prediction both lead to review: unknown against unreadable or absent on an illegible region; an invoice's payment state; an invoice total that is also its amount due; merchant spacing | All models; for Sol the only remaining mismatches (one to three optional fields per run) | No |

## Synthetic smoke set (reported separately; prompt 0.4.0)

Eleven generated files: receipts, invoices, a two-page bank statement, an email in two forms, a degraded photo, a letter with no records and a corrupt PDF.

| Model | Arm | Required /76 | All fields /194 | Omitted /19 | Extra | Cost |
|---|---|---|---|---|---|---|
| GPT-6 Luna | A | 76 | 194 | 0 | 0 | $0.011 |
| GPT-6 Luna | B | 75 | 193 | 0 | 0 | $0.008 |
| GPT-6 Luna | N | 75 | 193 | 0 | 0 | $0.007 |
| GPT-6 Luna | H | 76 | 194 | 0 | 0 | $0.011 |
| GPT-6 Luna | R | 76 | 194 | 0 | 0 | $0.008 |
| GPT-6.2 Sol | R | 76 | 192 | 0 | 0 | $0.207 |

The synthetic set is at ceiling for every arm and does not separate the approaches. Clean generated documents are much easier than the case photographs. The corrupt PDF was reported as a typed source error in every run and the letter produced no records.

With prompt 0.3.0 the model copied the statement's currency onto each bank line; the scorer counted eight clean-routed bank lines as wrongly accepted. Prompt 0.4.0 removed the copying. The eight still count as wrongly accepted for a naming reason only: the verifier and the synthetic labels use different identifiers for the same "currency from the statement header" assumption. See the routing section.

## Routing and reconciliation

Filled in after the verifier and reconciler correction round; see the end of this file.

## Decisions taken from this

Recorded in `DECISIONS.md` D067 to D073: routed arm R; default model GPT-6.2 Sol; text-only arms rejected; verifier and reconciler corrected once from real output.

## Reproduce

```bash
# case documents (needs sample_docs/, private/case-v1/ and an OpenRouter key in .env)
.venv/bin/python -m experiments.harness run --dataset private/case-v1 --exp <name> --arms R \
    --model openai/gpt-6.2-sol --temperature none --price-in 2.0 --price-out 10.0 --reserve 0.30
.venv/bin/python -m experiments.harness score --dataset private/case-v1 --exp <name>

# synthetic set
.venv/bin/python -m experiments.harness run --dataset data/synthetic/smoke-v1 --exp <name> --arms A,B,N,H,R \
    --model openai/gpt-6-luna --temperature none --price-in 0.10 --price-out 0.50
.venv/bin/python -m experiments.harness score --dataset data/synthetic/smoke-v1 --exp <name>
```

Scoring re-runs verification and reconciliation from the stored extractions, so rule changes can be re-scored without new model calls.

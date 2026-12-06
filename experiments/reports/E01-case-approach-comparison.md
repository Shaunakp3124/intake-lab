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
| GPT-6.2 Sol | 0.4.0 | — | — | — | — | — | 39 |

Mistral Small, arm A: five of ten records omitted because the image-only bank statement call timed out at 120 seconds. No other run omitted or added a record. No run reported a source failure that was not one.

## Case documents: other measures, routed arm

| Model (prompt) | All fields /106 | Correct abstentions /61 | Cost, six documents | Extraction time per document, median / max |
|---|---|---|---|---|
| GPT-6 Luna (0.2.0), three runs | 96, 97, 98 | 56, 56, 56 | $0.0065 to $0.0067 | 8 to 9 s / 12 to 21 s |
| GPT-6.1 Terra (0.2.0), three runs | 101, 100, 101 | 57, 57, 57 | $0.055 to $0.080 | 18 to 21 s / 26 to 31 s |
| GPT-6.2 Sol (0.3.0 twice, 0.4.0 once) | 105, 103, 102 | 60, 59, 58 | $0.092 to $0.130 | 17 to 18 s / 20 to 25 s |

## What the failures were

Read from every mismatch, not from the totals.

| Class | Seen with | Material? |
|---|---|---|
| Wrong amounts read as legible from OCR text of a blurred photograph (three amounts on one receipt) | Text-only arms B and N | Yes |
| Bank table read from native text alone: the single date column given the wrong role; one row lost in one run | N, and the first form of R | Yes |
| A blurred subtotal misread as legible, three of three repeats; once with a line item misread to match, so the line-sum check passed | Luna, image arms | Yes |
| A blurred date read three different ways in three repeats, twice as legible | Luna | Yes |
| The same blurred date reported unreadable although a person can read it | Terra in every run; Sol in one run of three (and read correctly in the other two) | No wrong value; an avoidable review |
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

Verifier rules 0.2.0 and reconciliation policy 0.2.0, after one correction round each (plus two coordinator fixes with regression tests: an unprinted currency no longer hides a candidate link; an invoice stated only as an amount due can be matched). Re-scored from the stored extractions with no new model calls.

**Case batch, GPT-6.2 Sol, routed arm, three runs. Ten records.**

| | No declared currency | Reviewer declares the batch currency |
|---|---|---|
| Routed clean | 0, 0, 1 | 6, 6, 7 |
| Routed review | 1, 1, 0 | 1, 1, 0 |
| Routed exception | 9, 9, 9 | 3, 3, 3 |
| Checks passed / unverifiable / not applicable | 27–28 / 7–9 / 15–16 | 37–38 / 2–4 / 15–16 |
| Checks failed | 0 | 0 |

No document in the batch prints a currency on the bank lines or the receipts, so without a declaration almost every record is an exception for that reason alone. With the declaration, the five bank lines and the emailed receipt route clean. The three records that remain exceptions are the three receipts whose numeric date has two readings or cannot be read; one of them also has an unreadable total, which the verifier derives from the subtotal and the printed tax under the stated assumption that no other adjustment is printed, labels as derived, and does not route clean. Strict and evidence-neutral routing gave the same routes on this batch.

The one eligible label is the invoice. In two runs it routed to review because the total check could not run (the model reported an amount due and no total, as the label does). In one run the model reported the same printed amount as both total and amount due, the check passed, and the invoice routed clean; the scorer counts that as one wrongly accepted record because the label holds that no total is printed. The amount is correct. This is the open label question on the invoice's amount role.

**Reconciliation on the case batch (all three runs):**

| Expected by the independent reviewer | Result |
|---|---|
| Three relationships to surface as candidates with warnings | All three proposed, each with its warnings: document date ambiguous (gap shown for each reading); bank date before the document date; gap beyond the normal window; attribution unresolved; currency not printed |
| No link confirmed by the system | None |
| Every record keeps its own row | 10 entries for 10 records |
| Cash receipt and the receipt with the unreadable total stand alone | No link proposed for either |
| Deposit and bank fee stand alone | No link proposed |
| Possible double counting visible | Flag on both rows of every proposed link |
| Unreadable total derivable from subtotal and tax | Derived, labelled derived, routed to exception with the other open fields |

Before the correction round the reconciler proposed no link on this batch.

**Synthetic set, GPT-6.2 Sol, routed arm, 19 records (17 eligible):** 15 routed clean, none wrongly accepted, none sent to review unnecessarily; two links proposed, the two the labels expect, and none for the same-amount decoy.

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

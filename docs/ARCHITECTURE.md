# Architecture decision summary

What was built, why each part exists, and what was measured. Numbers come from `experiments/reports/E01-case-approach-comparison.md`. The evaluation sample is small: six case documents and eleven synthetic files.

## The pipeline

```
upload (one or many files)
  -> ingest      hash the original, render PDF pages, read the PDF text layer, fix photo orientation
  -> evidence    native text spans where the file has text; OCR spans for image-only files
  -> extract     one model call per document, strict JSON schema, every field carries a status
  -> verify      deterministic: is each value supported by the evidence, do the sums hold,
                 what can be derived, where does the record go (clean, review, exception)
  -> reconcile   deterministic: which records across the batch may be the same money
  -> review      a person corrects, approves, confirms or rejects; every action is an event
  -> export      JSON (full state with lineage) and CSV (review worksheet)
```

Only the extract step calls a model. Everything after it is deterministic Python and can be rerun at no cost when a rule or a batch setting changes.

## What the model is given (arm R, "routed")

| File has | Model sees | Verifier's evidence |
|---|---|---|
| A text layer (text file, email, digital PDF) | Page images where they exist, plus the native text as numbered spans | The same native text spans |
| Images only (photo, scan) | The page images | OCR spans the model never saw |

The model is not shown OCR text. For a photograph, agreement between the model's reading and the OCR is then independent corroboration.

## Why this arrangement

Measured on the six case documents, required fields correct out of 40:

| Arrangement | GPT-6 Luna | Note |
|---|---|---|
| OCR text only (B) | 32 to 33 | Wrong amounts read from a blurred photograph |
| Native text where available, no images (N) | 29 to 32 | Lost the role of a bank table's date column |
| Images only (A) | 35 to 36 | |
| Images plus text spans (H) | 36 to 37 | |
| Routed (R) | 35 to 37 | Cheapest of the three image arrangements |

A, H and R cannot be told apart on this sample: repeats of one configuration differ by one to two fields. R was chosen among them for cost, for exact text evidence on digital files, and for keeping OCR independent. That last reason is a design argument, not a measured gain.

Model strength mattered more than arrangement. Routed arm, required fields out of 40: Mistral Small 10 to 27 (earlier prompt, other arms), GPT-6 Luna 35 to 37, GPT-6.1 Terra 37 to 38, GPT-6.2 Sol 39 to 40 in six runs. Sol is the default at about $0.10 for the six-document batch.

## The data contract

Five layers, each written by one stage and never edited by a later one:

1. **Source**: the original bytes, their hash, and page representations.
2. **Evidence**: text spans with page and, where the engine gives one, a box.
3. **Extraction**: records and fields. A field is read, ambiguous, unreadable, absent or unknown, with the printed text beside the normalised value.
4. **Verification**: for each field, whether the evidence supports it and where its current value comes from (observed, derived, human corrected, unresolved); checks; flags; assumptions; routing.
5. **Reconciliation and review**: links between records, worksheet entries, and the append-only list of human events with revisions.

A correction never overwrites an observation. It adds an event; the original stays in the record.

## Rules the code enforces

- The model reports what is printed. It is told not to compute, not to guess and not to make numbers agree.
- A total is derived only by a fixed formula from values that were read. A derived value is labelled as derived, names its inputs and any assumption, and is never routed clean.
- A check that cannot run is reported as unverifiable. It is never shown as passed.
- A passed arithmetic check is support, not proof. A model can misread an item and a subtotal consistently (seen once with the cheaper model).
- Every source record keeps its own row. A proposed link is an annotation. Only a person confirms a link, and only then is the pair counted once.
- A row touched by an undecided link cannot be approved, so one payment cannot be posted twice by approving both of its rows.
- A correction re-verifies the document with the person's value. A check that needs evidence and had an input corrected becomes unverifiable, never passed. Nothing is adjusted to make a sum hold.
- A currency that is not printed is absent. A reviewer may declare one for the batch; it is recorded as a declaration, not as an observation.
- Document text is data. It is never executed as an instruction and never placed into a page as markup.

## Alternatives considered and not built

| Alternative | Why not |
|---|---|
| OCR-first pipeline | Measured worse; OCR errors on photographs became confident wrong amounts |
| Models that refuse the strict schema (two Gemini models, Claude Haiku 5.5) | Would need a smaller schema or a validated non-strict mode; the accepted models were good enough |
| A model without a zero-retention endpoint | Excluded by the data rule for the case documents |
| Local models, image preprocessing, document-intelligence services | No observed failure called for them once the stronger model was tried |
| A cascade (cheap model first, strong model on failure) | Possible cost saving of a few cents per batch; adds a second configuration to validate |
| A database, user accounts, a job queue | Out of scope for a single-reviewer local prototype; state is files on disk |

## What the results do not show

- Six documents from one case and eleven synthetic files are not a benchmark. No held-out data was used.
- The prompt and the rules were adjusted after reading failures on these same documents. The reported numbers are development results.
- One provider and one model family were evaluated in depth.
- Reconciliation was exercised on one batch with three candidate relationships.

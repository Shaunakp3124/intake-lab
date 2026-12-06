# Known limitations and deferred issues

Stated plainly so that nothing here is discovered by a reviewer first.

## Evidence

- **Small sample.** Six case documents and eleven synthetic files. No held-out data. The prompt and rules were adjusted after reading failures on the same documents. Accuracy on new documents is unmeasured.
- **Few repeats.** Six scored runs of the selected configuration on the case documents (required fields 39 to 40 of 40; four of the six under the final prompt), plus one unscored run through the application. The models accept no temperature setting; results vary between runs.
- **Open label questions.** Six questions about label conventions are waiting for the owner (`private/case-v1/LABEL_REVIEW.md`). One of them (whether the invoice prints a total as well as an amount due) decides whether one run counts a wrongly accepted record.
- **One provider, one model family** evaluated in depth. Two Gemini models and Claude Haiku 5.5 refuse the strict schema; one model has no zero-retention endpoint. None of these was evaluated.
- **Review effort was not measured.** The product claim is reduced effort to a trustworthy record; only extraction correctness, routing and link surfacing were measured.

## Extraction

- A blurred date that a person can read was reported unreadable in one of six runs of the default model, and in every run of the mid-cost model. It goes to review; the reviewer types it.
- With the low-cost model, a blurred amount was misread as legible in three of three runs, once consistently enough for the line-sum check to pass. Do not use the low-cost setting for photographs without review.
- One model call per document, no automatic retry. A timeout or provider error leaves the document in the batch with a typed error and no records.
- Email headers of `.eml` files are not sent to the model; the body is. Email attachments are not unpacked.
- Multi-page PDFs are supported up to the ingest limits; very long statements were not tested.
- Handwriting, non-English documents, non-Latin scripts and currencies other than those printed as ISO codes were not tested.

## Verification

- A passed arithmetic check is support, not proof.
- A wrong date on a document with a single date cannot be caught by any check unless a bank line disagrees.
- For image-only files the verifier's evidence is Tesseract OCR. On blurred or skewed photographs it often cannot find the model's value, and the field is then reported as model-reported, not anchored.
- An invoice that states an amount due and no total routes to review: the total check cannot run. An alternative check (line items sum to the amount due when nothing is shown as paid) is not implemented.
- Derivation is limited to one formula: total from subtotal plus printed adjustments, or from line items plus printed adjustments.
- Date order (day first or month first) can be settled only by a statement period. There is no stored batch-level date-order setting: the reviewer chooses each ambiguous date, or applies one order to every open one in a single step, and each choice is recorded as that reviewer's correction.

- After a human correction the document is re-verified without re-reading evidence. A check that needs evidence and had an input corrected is reported unverifiable, so a corrected total routes to review at best. A date-order or missing-year flag is not rebuilt for a field that only becomes material after a correction.

## Reconciliation

- Only one relation is proposed: a bank debit paying a receipt or an invoice, one to one, same amount. Not handled: split payments, partial payments, several invoices paid at once, refunds, deposits against sales invoices, duplicates of the same document, transfers between accounts.
- Thresholds (merchant overlap 0.6, normal window 0 to 7 days, outer limit 45 days) are untuned defaults.
- Two same-amount charges at one merchant within 45 days make both links ambiguous. This is the conservative outcome.
- Whose expense a payment is (the bookkeeper's client, an employee, the bookkeeper) is reported as unresolved. It is never inferred.

## Application

- Single user, local machine, files on disk. No accounts, no concurrent reviewers, no database.
- The batch currency can be declared only before the first review action.
- A reviewer cannot add a record, create a link the system did not propose, or correct statement-level fields or the document type. "Unreadable" and "absent" marks on a correction are stored as a prefix of the reason, because the contract has no field for them.
- The page was exercised in headless Chrome by its builder and by an independent reviewer on synthetic data, and in the final QA sprint the six case documents were uploaded through the page's upload form three times (`FINAL_QA_REPORT.md`). Every review action there was a simulated decision by the builder. No person has been timed using it.
- Source marks are only as good as the recorded evidence: exact character spans for text files, line boxes for PDFs. On photographs the reader's quotes carry no position; a quote is placed on a scanned line only when one line is a clear best match, drawn dashed and labelled approximate, and otherwise quoted as text. On a badly blurred photo most values have no mark.
- "Decide later" is remembered in the reviewer's browser only. Another browser shows the item as an ordinary open question.
- The screen's queue logic has two automated tests (run through Node when it is installed); everything else in the page is covered only by the browser walkthroughs.
- The reader's payment state varies between runs on wording that names a charge and no payment. Reconciliation now treats such a "paid" as unknown (D084), by a short word list that has been checked on the case and synthetic documents only.
- A batch processed before a rule change keeps its stored result; rules are not re-applied to existing batches until a review event touches them.
- No direct export to accounting software; the CSV is a review worksheet.
- Synthetic demonstration mode replays recorded model responses keyed by a hash of the exact request, including rendered page images. On a machine that renders PDF pages differently, a recording may not be found; the application says so.
- Not hardened for exposure to a network. It binds to the local interface.

## Project state

- Local Git repository only; nothing pushed, nothing deployed.
- The earlier plans for a 50 to 60 document benchmark and a sealed holdout were cancelled by the owner (D065).
- Scorer does not score line items, adjustments or evidence grounding.
- Spend ledger books a timed-out call at its full reservation, so it overstates actual charges.

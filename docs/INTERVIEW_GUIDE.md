# Interview preparation guide

The decisions most likely to be questioned, the reasoning behind each, and the honest weak points. Figures are from `experiments/reports/E01-case-approach-comparison.md`; check them against that file before quoting.

## The one-paragraph version

The prototype turns a batch of messy financial documents into structured records a bookkeeper can trust. A vision-language model reads each document once and reports what is printed, field by field, including what it could not read. Deterministic code then checks each value against independent evidence, runs the arithmetic, derives what can be derived, routes each record to clean, review or exception, and looks across the batch for records that may be the same money. A person resolves what is uncertain; every change is recorded. The model does perception. Code does accounting. A person decides.

## Decisions and trade-offs

**1. Why not OCR first, then a language model?**
It was measured and it lost. On the blurred photographs, OCR produced wrong digits and the model, seeing only text, reported them as legible amounts. Text-only arrangements got 29 to 33 of 40 required fields; arrangements with the page image got 35 to 37 with the same model. Trade-off: without OCR in the prompt, the model's citations for photographs are quotes, not boxes. OCR is kept for the verifier, where a disagreement is useful.

**2. Why not just send the image to the model and stop?**
Because a correct-looking JSON is not a trustworthy record. The cheaper model misread a blurred subtotal as legible in three of three runs. The model alone cannot say which of its values are supported, cannot be trusted to do arithmetic, and sees one document at a time, so it cannot see that a receipt and a bank line are the same purchase.

**3. Why is the arithmetic in Python and not in the prompt?**
A model asked to make numbers balance will make them balance. The prompt says the opposite: report what is printed, never compute. Checks are exact decimal arithmetic with a recorded formula. Weak point worth volunteering: a passed check is support, not proof. Once, the cheaper model misread a line item and the subtotal consistently, and the sum check passed.

**4. Why does every field have a status instead of a confidence score?**
Model confidence scores were not available in a calibrated form, and a number invites a threshold nobody can justify on six documents. Statuses are things a reviewer can act on: read, ambiguous (with the candidate readings), unreadable, absent, unknown. Trade-off: no ranking of review work by risk.

**5. Why is a missing currency "absent" and not "USD"?**
None of the bank lines print a currency. Inferring one is usually right and occasionally a material error. The reviewer can declare a currency for the batch; it is stored as an owner declaration and shown differently from an observed value. Cost: without the declaration, almost every record goes to review.

**6. Why are ambiguous dates left ambiguous?**
A date such as 03/04/2026 has two readings. The system keeps both and lets the reviewer choose. On a bank statement, the printed statement period can settle it, and then the code uses it. The reconciler shows the gap for each reading without choosing one.

**7. Why does reconciliation only propose?**
A wrong automatic link hides a real transaction; a missed link leaves two rows that a person can merge. The second error is cheaper. So every record keeps its own row, a link is an annotation with its evidence and warnings, and only a person's confirmation counts a pair once. Date distance is scored and flagged rather than used as a cut-off, because in the case batch every true relationship breaks a one-week window (a payment before the invoice date, a charge posting ten days later).

**8. Why this model?**
Three models from one family were compared on the same inputs. Required fields correct out of 40: Luna 35 to 37 (three runs), Terra 37 to 38 (four runs), Sol 39 to 40 (six runs). Sol costs about ten cents for the six-document batch. Review time, not inference, is the cost that matters at this scale, so the more accurate model is the default and the cheaper ones are settings. Weak points: one provider, few repeats, and several other models were excluded because they refused the strict schema or had no zero-retention endpoint.

**9. Why a strict JSON schema?**
The response either parses into the contract or the call fails loudly. No repair step, no partial guesses. Cost: it limited model choice before quality was measured.

**10. Why files on disk and no database?**
One reviewer, one machine, batches of a few documents. The review state is one JSON document plus an append-only event list. It is easy to inspect and to export. It would not survive concurrent reviewers.

**11. How was it evaluated, and what is the evidence worth?**
An independent agent labelled the six documents; another challenged the labels. A deterministic scorer compared predictions with labels. The sample is six documents and the prompt was adjusted after reading failures on them, so the numbers are development results, not a forecast of accuracy on new documents. No holdout was used; none is claimed.

**12. How were AI coding agents used?**
A coordinator model wrote the contract, the briefs and the integration code and merged the work. Separate agents, each in its own Git worktree with a fixed list of files, built the dataset, ingest, OCR, the adapters, the verifier, the reconciler and the UI. The worker that wrote the extraction prompt never saw the case documents; the coordinator later added four generic clarifications after reading failures on them. Labels were written by a different vendor's model than the one that built extraction. Each task got one independent review and one correction round. Worth volunteering: the independent review of the financial path found nine real defects, three of them serious, and one had been introduced by the coordinator's own fix that evening with a passing test beside it. Builders' tests did not find them; a reviewer who had not written the code did.

**13. What happens after a person corrects a value?**
The document is verified again with the person's value. Checks that need only values are recomputed; a check that needs evidence and had an input corrected is reported as unverifiable, not passed. A correction that breaks a sum fails the check; nothing else is adjusted to make it hold. A corrected record can become clean and still needs an approval. Trade-off: a corrected total can never be better than "review", because its role can no longer be confirmed from the page.

**14. Why can a row with an undecided link not be approved?**
Because approving both rows of one payment counts it twice. The cost is visible in the numbers: with a declared currency the verifier routes six or seven of ten case records clean, but only two rows are clean before review, and six wait on three link decisions. For this batch the reviewer's work is mostly deciding relationships.

## Questions to expect, with short answers

- *What happens with a document it has never seen?* It is read under the same generic prompt and rules. Nothing is keyed to a vendor or layout. Accuracy on new documents is unmeasured.
- *What if the model is wrong and confident?* Support against independent evidence, arithmetic, and cross-document comparison each catch some of it. A single wrong date on a receipt with one date is caught by none of them unless a bank line disagrees.
- *What would you do with more time?* A larger labelled set from real bookkeepers; a held-out set; calibrated review priority; a second provider; reviewer-time measurement, which is the actual product metric.
- *What is the unit cost?* About 1.7 cents per document for inference with the default model, measured on six documents. Review time was not measured.
- *Is the data safe?* Documents go to one provider under zero-retention and no-training routing. Originals, labels and raw outputs are kept out of Git. Nothing is deployed outside the local machine.

## Things not to claim

- That accuracy is "100%" or "40 of 40" in general. It is 39 or 40 of 40 required fields on six documents, in six runs, against labels with open convention questions.
- That the system reconciles automatically. It proposes; a person confirms.
- That customers or bookkeepers were interviewed, or that there is commercial evidence. There is none in this repository.
- That there is a holdout or a benchmark.

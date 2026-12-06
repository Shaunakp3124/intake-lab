# Final QA report: end-to-end product walkthrough and refinement

Branch `final-product-qa`, 6 December 2026. Nothing pushed, nothing deployed.
Case results are given as counts only (D062). Screenshots hold case content and stay in the git-ignored `var/` folder.

Every review action below was a **simulated reviewer decision made by the builder**, not an accounting conclusion. No person was timed; nothing here measures bookkeeper time saved.

## 1. What was actually tested in the browser

Headless Chrome (system Chrome driven over its debugging port), viewports 1440×900 and 1280×720. All uploads went through the page's own file chooser and "Read N files" button; no batch was created through the API.

| Run | Instance | What it was for |
|---|---|---|
| Live A (before any change) | isolated instance, port 8011, live model calls | The "before" walkthrough: all 19 areas of the brief on the original screens |
| Replay A | scratch instance, port 8012, stored responses, no spend | Iterating on the rewritten screens: every question type, corrections, withdrawals, rejection, exports |
| Synthetic demonstration | port 8012, recorded responses | Same screens on different documents (11 files, 19 records, 4 questions), to check nothing is tuned to one batch |
| Damaged file | port 8012 | A batch whose only file cannot be opened |
| Live B | port 8011, live | First post-fix live run; it exposed two more defects (section 3, items 17 and 18) |
| Replay C | port 8012, stored responses | Re-check of the payment rule on the stored "paid" reading |
| **Live C (final)** | port 8011, live, final code | The final integrated walkthrough |

The owner's own server on port 8000 was identified as this application and left untouched.

Live C, step by step (6 files, 10 records, 6 questions listed in order on the results screen):

1. Home, file chooser, staged list, batch named, currency left blank, "Read 6 files". Ready in well under a minute (36 seconds measured on Live B).
2. Batch currency: declared once for the 9 records that print none. The screen stays on the answered question with Next.
3. Dates that read two ways: 2 on this run (3 on the other runs; the third date came back unreadable this time). Month first applied to both in one step, recorded as two corrections.
4. The blurred photo receipt: total calculated, date unreadable. Approval was blocked with the reason and an "Enter the date" button; the date was entered by hand; the record was then marked **Needs info** and left unapproved.
5. Three possible matches, each shown as the two original documents side by side: two confirmed and both records approved; the third (date gap outside the usual window, payer not established) was **set aside with "Decide later" and left open**.
6. Three clean records approved together.
7. Worksheet, Files, History, export dialog, both downloads.
8. Reload on a deep link, return from the home page, same screens at 1280×720.

End state of Live C: 7 of 10 records approved, 1 waiting on information, 2 held by the one undecided match. Worksheet: 8 lines. Console errors: 0. Failed or 4xx/5xx requests: 0.

Worksheet against exports (Live C): the CSV has 8 rows, the same 8 lines as the screen; amounts, approval state and match state agree row by row; the two uncounted rows carry no cash amount in the CSV and are flagged; money-out and money-in sums of the CSV equal the two totals on screen. The JSON holds 6 documents and 11 applied events, 0 refused. History lists 12 entries (the 11 events plus the currency declaration).

Not exercised: a second human reviewer on the same batch; `.eml` upload of a case document (none exists; the demonstration has one); very large batches; real Safari or Firefox; touch screens; screen readers.

## 2. Live versus replay

- **Live model calls:** three browser uploads of the six case documents (Live A, B, C), 18 calls.
- **Replay, no spend:** Replay A and C (stored responses from the application's own cache), the synthetic demonstration, the damaged file, and all automated tests.
- Every decision, correction, withdrawal and export was a real request to the running application. Nothing was mocked in the browser.

## 3. Problems found

Financial correctness and workflow blockers first.

| # | Problem | Fixed |
|---|---|---|
| 1 | Matches were asked before the dates they depend on. Choosing the date afterwards silently withdrew the confirmed match and asked it again, with no explanation | Yes |
| 2 | A record with two open questions (unreadable total and ambiguous date) only ever showed one of them | Yes |
| 3 | The "decisions left" count did not match what was actually open | Yes |
| 4 | Match-card wording: rejecting an invoice match read as if it created two payments; amounts were labelled as paid without evidence; date warnings were vague | Yes |
| 5 | Match cards showed re-typeset "snippets" that looked like source evidence (owner feedback) | Yes |
| 6 | The worksheet hid the amount of documents with no payment shown and called them payment records | Yes |
| 7 | Export dialog claimed accounting-package import that was never tested | Yes |
| 8 | A batch with only an unreadable file said clean records were approved and showed "Ready to review" on the home page | Yes |
| 9 | 63 console errors on every load: inline handlers blocked by the page's own script policy | Yes |
| 10 | The primary "Continue" button did not always lead to the next open task; there was no way to leave a question open without being stuck on it | Yes |
| 11 | Currency was a half-batch, half-record question that could be asked repeatedly | Yes |
| 12 | Only the total, the date order and the currency could be corrected; a misread name or reference could only be rejected | Yes |
| 13 | Sources were small, could not be zoomed, and photos had no marks at all | Yes |
| 14 | A document flagged for containing instructions aimed at the software said only "check before approving", with no reason | Yes |
| 15 | Text receipts were told to "compare with the picture"; hard-coded "invoice" eyebrow; initials from punctuation; default batch name in UTC; clipping at 1280×720 | Yes |
| 16 | A record parked as "needs info" still counted as a decision left | Yes |
| 17 | **Live B:** the reader returned "paid" for a document whose wording names a charge and no payment (it returned "unknown" for the same file on other runs). The document was then counted as money out beside its own bank line | Yes, D084 |
| 18 | **Live C:** an unreadable required date left "Approve" enabled and gave no way to enter it | Yes |

## 4. Changes made

Visual identity kept (type, colour, cards, layout grid). No redesign.

**Review queue (D080, D081).** Questions in dependency order: batch currency, dates that read two ways (grouped, each chosen by the reviewer or one order applied to all open ones), records with a question of their own, matches in statement order, approvals. One item per match. A match cannot be confirmed while a date on either record is open. "Decide later" moves an item to the end and keeps blocking what depends on it; "Needs info" lists the record under "Waiting on information". The count, the rail and the Next button come from one queue.

**Original documents instead of snippets (D082).** Match cards and record panes show the stored page image or text. Amounts stay above each document. Yellow marks matching evidence, an orange outline marks a conflict; selecting a fact brings its evidence into view on both documents and dims the rest. Zoom, scroll, and an expanded side-by-side view. Text files: exact character spans. PDFs: recorded line boxes. Photos: a reader quote is placed on a scanned line only when one line is a clear best match, drawn dashed and labelled approximate; otherwise the quote is shown as text with "no position recorded". A hand-corrected value says its mark shows the original reading.

**Financial wording.** Relation-specific questions and consequences on every match card (same purchase / paid this invoice / is its payment); facts grouped as matches, conflicts, unknown; an unpaid invoice is never described as money out; calculated totals stay labelled calculated on the card, the worksheet and the export.

**Paid means paid (D084, backend).** `reconcile.payment_established`: a document counts as paid only when a person said so, a payment method, card, tender or change was read, or the cited wording states a payment. Otherwise it is listed, not counted, flagged `PAYMENT_NOT_ESTABLISHED`, and its bank line is still offered. Extraction and field verdicts are unchanged.

**Other backend change.** `service.approximate_quote_locations` (view only): the approximate photo positions above.

**Corrections (D083).** Any read amount, date or text value can be corrected from its row; the screen warns before saving when that will withdraw a confirmed match, and History says so afterwards. A missing required value has a direct "Enter the …" button and blocks approval with the reason.

**Smaller.** Staged upload with optional name and currency; results screen lists the questions in order; worksheet rows open their record; honest export copy; no inline handlers; favicon; the runtime gained handler attributes and a partial include; the stale duplicate `web/src/app/template.html` was removed.

Approval, verification and reconciliation restrictions were not relaxed. Two were tightened (items 17 and 18).

## 5. Before and after screenshots

`var/screenshots/final-qa/before/` (40 files, Live A) and `var/screenshots/final-qa/after/` (47 files: `f*` and `g*` from Live C, `replay-*` from the replay runs). Useful pairs:

| Topic | Before | After |
|---|---|---|
| Results and first question | `a05-proc-done`, `a06-review-first` | `f04-results`, `f05-currency` |
| Match card | `a07-match-receipt-match`, `a08-match-invoice-match` | `f13-match-receipt`, `f14-match-focus-conflict`, `f15-match-invoice`, `f16-expanded` |
| Date chosen after a match | `a23-…-date-after-match`, `a25-…-rematch` | `f07-dates`, `replay-b42-match-withdrawn` |
| Unreadable total | `a09-blurred-receipt`, `a16-…-total-highlight` | `f09-unreadable-total-and-date`, `f10-enter-date` |
| Leaving an item open | `a26-folio-match-left-open`, `a27-continue-when-one-open` | `f17-match-folio`, `f18-ready`, `f12-needs-info` |
| Worksheet | `a29-worksheet` | `f20-worksheet`; `liveB-d20-worksheet-before-paid-rule` shows item 17 |
| Export | `a27-export-dialog` | `f23-export`, `f24-export-ready` |
| Damaged file | `a35-damaged-result`, `a36-damaged-review` | `replay-c07-damaged-result`, `replay-c08-home-two-batches` |
| 1280×720 | `a38-1280x720-match`, `a39-1280x720-sheet` | `g01-match-1280` … `g04-waiting-1280` |

## 6. Test results

- `.venv/bin/python -m pytest`: **735 passed**, 0 failed, 0 skipped (715 before the sprint).
- `ruff check .`: clean. `node --check` on the three scripts: clean.
- New: `tests/test_final_qa.py` (20 tests) and `tests/web_queue_harness.js`. They cover approximate photo positions (unique match placed; ties, look-alikes on another page, short quotes and shared numbers not placed), the payment rule (4 not-paid wordings, 5 established cases), no inline handlers, no import claims, and, through Node running the screen's own queue code, currency-first ordering, one question per match, deferral and parking. The two queue tests skip if Node is absent.

## 7. Inference spend

| | Calls | Cost |
|---|---|---|
| Live A | 6 | $0.088 |
| Live B | 6 | $0.147 |
| Live C | 6 | $0.094 |
| **This sprint** | **18** | **$0.329** (limit $0.75) |

Cumulative ledger total: $2.41 of the $10.00 cap. The brief allowed for two live uploads; a third was run because Live B exposed the payment defect and the fix needed a fresh live validation. The ledger also holds 12 calls ($0.225) from two batches earlier the same morning, already uncommitted when this session began; they are not part of this sprint. With them the day's total would be $0.55.

## 8. Launch

```bash
cd intake-lab
.venv/bin/python -m intake_engine.api serve        # http://127.0.0.1:8000
```

- The server already running on port 8000 predates the Python changes (`reconcile.py`, `service.py`). **Restart it** to get the payment rule and photo positions; the page files are served fresh without a restart.
- Synthetic demonstration: "Open the synthetic demonstration" on the home page; no key, no cost.
- Case documents: "Choose files", select all six from `sample_docs/`, "Read 6 files" (under a minute, about ten cents).
- The QA batches ("Final QA walkthrough 1", "QA damaged file", "Final QA live B", "Final QA live C") are in the batch list with their simulated decisions. The first and Live B were processed before the payment rule and keep their stored results.

## 9. Remaining limitations

- Reader variance between live runs of the same files: the photo date was two-way on two runs and unreadable on one; a merchant name was spaced differently; the payment reading flipped (now neutralised by D084). The screens handled each, but counts in section 1 are for Live C only.
- Photo marks are approximate or absent; on the blurred photo most values have no position.
- "Decide later" lives in one browser.
- The page logic has two automated tests; the rest rests on these walkthroughs.
- Batches processed before a rule change keep their stored result.
- Single user, local machine; unchanged from `docs/LIMITATIONS.md`.

## 10. For the owner's judgment

1. **Payment wording (D084).** Is the word list right (paid, payment, received, settled, tendered)? A charge with a named card or method still counts as paid; a bare "charged" does not. This changes what counts as cash, so it should be your call.
2. **Blocking approval on a missing required date.** Stricter than before. The alternative is to allow approval with the gap flagged.
3. **Applying one date order to all open dates.** It is the reviewer's explicit choice and is recorded per date, but it is one click for several records.
4. **"Decide later" as a browser-only note** rather than a recorded event.
5. **Approximate photo marks.** Thresholds (similarity 0.7, margin 0.15) were set by inspection on two photos; you may prefer no marks at all on photos.
6. **Ledger.** The commit includes `experiments/ledger.jsonl` with the 12 pre-session rows as well as this sprint's 18.
7. The six open label questions in `private/case-v1/LABEL_REVIEW.md` are unchanged.

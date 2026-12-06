# LEARNINGS.md — what we have learned, with sources

Append-only. Each entry says where it came from: a delegated agent's report (a proposal, not a decision), the coordinator's own reading, or a measured run. Nothing here is an experimental result unless it cites a run ID. As of 2026-12-05 no experiments have been run.

## 2026-12-05 — Orchestration

- **L001.** Cross-provider delegation with worktree isolation works from the coordinator thread. Each child got a fresh checkout at the parent commit on a `t3/<slug>` branch.
- **L002.** A child receives only its task text. Briefs must name the files to read, the constraints, and the report format. Asking for a compliance footer (`git status --short`, model name, "did you write anything") made verification cheap.
- **L003.** The Codex driver defaults to low reasoning effort on its newest models. Set it explicitly.
- **L004.** Worktrees isolate writes only. See STATUS.md limitation 1.

## 2026-12-05 — Review findings register

Sources: **CX** = Codex review (`gpt-6.2-sol`), **GM** = Gemini methodology report (`gemini-4-hydrogen`), **CO** = coordinator. "Both" means the two agents reached the same point independently.

### Findings that affect the data contract

| ID | Source | Finding | Proposed handling |
|---|---|---|---|
| F01 | CX B1, CO | Evidence has no common return path. `extract()` consumes evidence, but a direct VLM adapter produces its evidence during extraction, and a document parser produces table structure that spans cannot hold. | Adapter result carries its own evidence items. Evidence is a tagged union: text span, image region, table cell, each with a declared coordinate frame. D008. |
| F02 | CO, GM | SPEC §4.2 puts `support` (`anchored` / `model_reported` / `unsupported`) on the field the extractor returns, while §4 also says adapters must not write their own checks. Who assigns `support` is undefined. | The verifier assigns `support`. Adapters return evidence refs only. D008. |
| F03 | CX B2 | The verifier needs facts the contract cannot carry: whether the item list is complete, whether a subtotal is before or after discount, which adjustments apply to what. Synthetic case: subtotal 10.00 already net of a 2.00 discount, tax 1.00, total 11.00. Subtracting the printed discount again gives 9.00 and a false `TOTAL` failure. | Add typed structural claims to the extraction output: item-list completeness, subtotal basis, adjustment sign and scope, each allowed to be `unknown`. D008. |
| F04 | CX B3 | No revision model. Byte hash identifies content, not an upload, a rerun, or the field revision a correction targeted. | Separate content hash, source ID, run ID, record ID and record revision. Correction and approval events name the revision they expect; stale events are rejected. D008. |
| F05 | CX B4 | A proposed link has no defined effect on the worksheet. SPEC §8 lets a proposal group rows. A wrong proposed link between a 48.00 receipt and an unrelated 48.00 debit could hide a cash event before anyone confirms it. | Proposed links annotate both rows and never suppress one. Only confirmed links collapse rows. This narrows SPEC §8 and needs owner approval. D009. |
| F06 | CO | SPEC §4 defines the prediction contract but not the label contract. The scorer cannot be written without one. | Evaluator owns a separate label schema: truth value, allowed-null, readability, ambiguity, materiality, eligibility, fixture origin, transformation, parent fixture, split group. D010. |
| F07 | CX M1 | Fixture provenance categories overlap (a rotated reconstruction is both reconstructed and transformed). | Separate `origin` and `transformation` fields plus `parent_fixture_id`. D010. |

### Findings that affect the experiments

| ID | Source | Finding | Proposed handling |
|---|---|---|---|
| F08 | GM M1, CX B1 | Under a strict reading of SPEC §4.1 and §7, a VLM-only path can never reach `clean`, because its evidence is `model_reported` and unverified material evidence routes to review. The E01-vs-E02 coverage comparison would be settled by the routing rule, not by measurement. | Routing policy becomes a named, versioned input. Report every candidate under at least two policies. D012. |
| F09 | Both (CX I1, GM M2) | E01 vs E02 changes several things at once: visible text, layout, citation format, token budget. Holding the model fixed does not separate them. | Add an arm that gives the same model the image plus OCR spans. D012. |
| F10 | Both (CX B5, GM §5.2) | Silent-error and coverage denominators are underspecified. A response with nine of ten bank rows correct scores zero wrong review-free entries while the missing row never reaches review. "Eligible" is undefined. | Freeze denominators in `eval/protocol.md` before any run. Report wrong-accepted and silent-omission counts separately. D010. |
| F11 | Both (CX I2, GM M3) | 20–40 inputs supports only coarse conclusions. Zero errors in 30 documents is consistent with a true rate near 10% (one-sided 95% bound 9.5%; in 40 documents, 7.2%). | Document is the sampling unit. Paired analysis. Raw counts and discordant pairs. "Inconclusive" is an allowed outcome. D010. |
| F12 | CX I2 | The lexicographic selection order in §6.1 rewards a system that sends everything to review. | Owner sets a minimum useful coverage floor before scoring. Owner question Q2. |
| F13 | CX B6, CO | Holdout custody is unenforceable on one machine under one user. If the holdout is synthetic and the generator lives in the repo, candidates can also read the generator. | Owner-held holdout, off this machine or encrypted with an owner-held passphrase; holdout uses template families the dev pool never sees. D011. |
| F14 | GM M4 | Synthetic documents can favour one path: clean rendered text favours OCR, model-written prose may favour a language model. | Template-driven generator with image degradation, plus a small set of printed-and-photographed fixtures. Split by template family and vendor. D010. |
| F15 | GM M5 | No shared failure taxonomy. | Adopt a three-layer taxonomy (perception, interpretation, schema/normalisation) in the eval protocol. D010. |
| F16 | CX I4 | Ownership overlaps: coordinator and evaluator both "own" the protocol; `ingest.py` and `evidence.py` have no owner; E07 literally depends on E01–E06 even where probes are skipped. | Evaluator signs off the protocol, coordinator owns `ingest.py` and `evidence.py`. E07 prerequisite reworded. D007. |
| F17 | CO | Builder-skill confound: if different agents build the competing adapters, adapter quality is mixed into the comparison. | One builder model implements both E01 and E02 adapters from a shared, coordinator-owned prompt intent. D007. |
| F18 | CO | Application inference is unprovisioned (STATUS.md limitation 4). | Owner question Q3. D013. |

### Disagreements between the two agents

| # | Topic | Codex | Gemini | Coordinator view |
|---|---|---|---|---|
| X1 | How to fix the evidence asymmetry (F08) | Keep strict anchoring; fix the contract and score localisation, transcription and semantic role separately. | The strict routing rule itself pre-decides the result; add an evidence-neutral routing mode and a human visual audit. | Both. They address different layers. Gemini's evidence-neutral mode is an evaluation policy, not a product default, because SPEC §7 fixes "human review of material uncertainty". |
| X2 | E09 (human review study) | Tie it to a gate before any effort-saving claim. | Cut it from the critical path; author-timed replay only. | Not on the path to architecture selection, but required before the memo claims effort savings. Otherwise the claim is labelled illustrative. |
| X3 | Process weight | Adds custody, revision and ownership controls. | Eleven roles and seven gates is heavy; run three tracks. | Three concurrent tracks is already the cap. Keep the gates, keep the roster small. |
| X4 | Silent-error metric | Two separate rates. | One combined system rate plus a false-clean rate. | Separate. The combined rate puts hallucinated extra records in the numerator but not the denominator. |
| X5 | Decision thresholds | Wants preregistered margins and an inconclusive outcome; gives no numbers. | Proposes 3 points on silent errors and 8 points on coverage at 32 documents. | Gemini's numbers are placeholders with no stated basis: 3 points of 32 documents is one document, inside the noise its own report describes. Owner sets margins, in document counts. |
| X6 | Benchmark size | Specify independent groups per split. | 30–40 dev/calibration plus 15–20 holdout. | Gemini's split is a reasonable target. Depends on owner time for label review. Owner question Q5. |

### Claims in the reports that are unverified

- Gemini: fixed `temperature=0` and `seed` across arms. Not every current model exposes these. Verify per provider at experiment time (SPEC §6 already requires this).
- Gemini: 150 DPI rasterisation and a cost range of $0.20–$2.00 for repeats. Illustrative, not measured.
- Gemini: trigger thresholds for E03 and E05 (15% and 20%). Proposals only.
- Neither agent ran anything. All "would" statements about OCR or VLM behaviour are assumptions.

## 2026-12-05 — Adversarial review of contract v0.1 draft (task G0-05)

Source: **R9** = Gemini (`gemini-4-hydrogen`), which built each case with the Pydantic models and reported what validated and what did not. Its verdict on the draft at `0061f56` was "not safe to freeze". Dispositions are the coordinator's; the revised contract is `0.1.0-rc1` at `05a045c`.

| ID | Finding (what R9 ran and saw) | Disposition in rc1 |
|---|---|---|
| R9-01 | A human could not add a missed record or line item: a verdict on an unknown record was rejected and there was no add event | Fixed. `AddRecordEvent`; `RecordRef.origin = human_added`; a human-corrected verdict may address a line the extractor never stated |
| R9-02 | Batch invariants could be defeated: a `ReviewState` whose worksheet omitted a document's record validated; an entry could hide a link that touched it or list an unrelated one; two contradictory links on one pair validated; an unreviewed exception row could be `posting_eligible` | Fixed. `ReviewState` must account for every record and document; entries list exactly the links that touch them; one link per pair; competitors must be inputs; posting eligibility needs approval and no exception route |
| R9-02 (part) | A confirmed merge with a blank signed amount validated | Not changed. A blank amount is the legitimate form of "unresolved" (SPEC §12). Whether an amount should exist is a financial judgement for the reconciler, not a shape rule |
| R9-03 | "Not known" had two encodings for payment method and state (`value="unknown"` or `status="unknown"`) | Fixed. `unknown` removed from both value sets |
| R9-04 | Line taxes and discounts had two homes; an optional field could be a missing key or `status="absent"` | Fixed. Taxes and discounts only as adjustments; every observation field is required, so "absent" has one encoding |
| R9-05 | NaN coordinates validated and produced invalid JSON; integer `0` became the date 1970-01-01; verdicts could address fields that do not exist | Fixed. Finite floats, strict ISO dates, verdict paths checked against real fields |
| R9-06 | Derived representations could be self-referential, dangling, without transforms, or on a page beyond the page count | Fixed. Transform parameter conventions stay free-form until a preprocessing experiment needs coordinate mapping (recorded as a known limit) |
| R9-07 | Split tender could not be represented | Partly. `split` is a payment method value; per-method amounts are not modelled and the record is flagged, consistent with D018 |
| R9-08 | A second currency on one receipt was misattributed; a printed total superseded by a handwritten one had nowhere to go | Fixed with `additional_amounts`, each with its own currency |
| R9-09 | A processed document with no records had no place in the batch; statements had no currency; one statement context per document | Fixed for the first two (`RecordlessSource.outcome`, `StatementContext.currency`). Statements covering several accounts are a known limit |
| R9-10 | A failed normalization could still carry a value; the extraction did not record which evidence bundles it was given; `ImageRegion` had two representation IDs that could disagree; events could name a record twice | Fixed |
| R9-10 (part) | `RecordRef` omits the rules version; corrected values are untyped strings; arm C cannot cite an OCR span it contradicts | Not adopted. Re-verifying an extraction keeps record identity by design; value typing is checked when a correction is applied (G1); disagreement between OCR text and a model's reading is a verifier signal (E06), not something the extractor should self-report |
| R9-11 | A 16-digit card number validated as `card_last4`; free text could carry "support=anchored" | Fixed for card suffix, account masking and currency codes. Free-text smuggling cannot be closed structurally; the rule is that the verifier and scorer never read decisions from free text |
| R9-12 | Negative tolerance and page 0 validated | Fixed |
| R9 removal list | Remove `email_receipt` from document types | Not adopted. SPEC §4.2 lists it. Left as an owner question |

### Open point raised by this review

**L005. What evidence the verifier is given decides strict-policy coverage for arm A.** R9 objected that an image-only extraction can be marked `anchored` against an OCR bundle the extractor never saw. That is intended: anchoring means agreement with independent evidence. But it exposes a design choice the protocol must fix before any run. If the verifier sees only what each arm produced, arm A can never be anchored and its strict-policy coverage is zero by construction. If the verifier is always given an OCR bundle, arm A's pipeline quietly includes OCR. Both readings must be reported honestly; the protocol has to name the verifier's evidence per arm.

### Orchestration

- **L006.** The first Codex run of G0-04 died with a provider `400 Bad Request` before writing any file. A retry with the same brief started normally. Briefs now tell implementers to commit each deliverable as it is finished.
- **L007.** Asking the reviewer to construct payloads and report what actually validated produced findings that were quick to confirm and turn into tests. All of R9's "passes but should not" snippets are now rejected by tests in `tests/test_contract.py`.

## 2026-12-05 — Evaluator delivery (G0-04) and its independent review (G0-06a)

**Delivery.** Codex (`gpt-6.2-sol`) wrote `eval/protocol.md`, a label schema, a deterministic scorer and 16 tests, all inside `eval/` and `tests/eval/`. Merged at `24b2a29`. Two of its tests built worksheets that contract rc1 rejects; the coordinator adapted them.

**Contract gaps the evaluator reported, and what happened to each (rc2, `9ad07cf`).**

| Gap | Disposition |
|---|---|
| Evidence IDs could collide across bundles of one source | Adopted. IDs must have the form `<run_id>:<local id>` |
| A partial result cannot say rows may be missing | Adopted. `ExtractionResult.records_complete` |
| Currency assumptions were free text | Adopted. `VerifiedDocument.assumptions`, typed |
| A confirmed link carried no proof of a human decision | Adopted. `ReviewState` rejects a confirmed link without a confirming `LinkDecisionEvent` |
| No occurrence locator to tell same-value rows apart | Deferred until alignment ties are observed on real runs |
| Derivation inputs are not pinned to revisions | Not adopted. A correction recomputes the whole verified document |
| Per-attempt billing and timing telemetry | Belongs to the experiment harness run log (G1), not the contract |
| One routing decision per record per policy | An evaluation-manifest check; the scorer reports missing routes |

**Review.** Gemini (`gemini-4-hydrogen`) scored adversarial predictions against the merged scorer and reported "not safe to freeze as-is". What it ran and saw:

| ID | Finding | Handling |
|---|---|---|
| E-01 | Label schema had drifted from the contract: rejected `split`, accepted `unknown`, allowed `payer` on invoices | Sent to evaluator (G0-06b item 1) |
| E-02 | The protocol did not say which evidence the verifier gets per arm (L005) | Proposed default written into the brief: arm-matched verification. Owner decision |
| E-03 | "Clean" under each routing policy was undefined for record types with no arithmetic check | Sent to evaluator (item 8) |
| E-04 | A system-emitted confirmed link earned credit; a three-record confirmed group passed; a human-added record was reported as unexpected | Sent to evaluator (item 3) |
| E-05 | Labels treated absent optional fields inconsistently; the currency rule made every bank line ineligible | Sent to evaluator (items 2, 9) |
| E-06 | Gaming: a source returning no records, no errors and a document-level `exception` route turned three missed records into zero silent omissions. Ten invented duplicates routed to review cost nothing but the extra-record count | Sent to evaluator (item 4) |
| E-07 | Swapping the IDs of two predicted bank lines with identical anchors flipped wrong-accepted from 0/1 to 1/1 | Sent to evaluator (item 5) |
| E-08 | Holdout custody put template authoring on the owner; split table lacked quotas; spend controls lacked a hard key limit and a pilot | Sent to evaluator (items 12–14) |
| E-09 | Margins were ambiguous at development size; the list of unavailable metrics was incomplete; several passages were too compressed for the owner to act on | Sent to evaluator (items 6, 10, 15) |

**L008. The reviewer's reading of D016.** Under D009 a compliant system never merges rows automatically, so "zero false automatic reconciliations" read as "zero false merges" is satisfied trivially. The decisions a reviewer can actually be misled by are false links emitted with status `proposed`. Proposed default: target zero false `proposed` links on the acceptance suite, with `ambiguous` as the safe abstention and recall reported beside it. Owner decision.

**L009. Reviewing by attack works on evaluation code too.** The scorer passed its own 16 tests and still had four ways to produce a flattering number. Each was found by constructing the gaming prediction, not by reading the code.

**L010. Parallel work against a moving contract was cheap this time.** The evaluator built against the first draft while the contract changed twice. The merge needed two test edits. That held because the scorer imports only `intake_engine.schema` and the examples; it would not hold for an adapter.

## 2026-12-05 — Re-check of the evaluator's revision (G0-06c) and the fix round (G0-06d)

**Revision.** Codex revised the protocol and scorer against E-01 to E-09 (16-item brief). Merged at `1847a2e`; 40 evaluator tests, 167 in total. Codex flagged two of its own choices for the owner: a generic warning on a partial result leaves the missed rows counted as silent, and tied alignments are resolved against the candidate.

**Re-check.** Gemini rebuilt each attack and ran it against the merged scorer. Its judgement: "Close, but fix two items before asking the owner to freeze."

| Earlier finding | Verdict | What was observed |
|---|---|---|
| E-01 label schema drift | Partly closed | Label fields now derive from the contract; `split` accepted, `unknown` rejected, `payer` receipt-only. A lowercase currency code still validated in a label |
| E-02 verifier evidence per arm | Closed (by reading) | Arm-matched default written as an owner decision |
| E-03 `clean` undefined | Closed (by reading) | Routing table per record type. No rule exists in code yet; that is G1 |
| E-04 reconciliation loopholes | Closed | System-confirmed link earns no credit and invalidates the run; three-record groups flagged; human-added record accepted |
| E-05 absent fields, bank currency | Partly closed | Every slot must be labelled; scoped currency assumptions work. An eligible record could not carry an absent optional field marked material, contradicting the protocol text |
| E-06 gaming | Partly closed | All four original exploits closed: bare exception route, partial result with a warning, ten duplicates, missing route. A new variant passes every gate (RC-2 below) |
| E-07 ID swap | Closed | Identical output under swapped IDs; tie reported |
| E-08 custody, quotas, spend | Closed (by reading) | |
| E-09 margins, unavailable metrics | Closed (by reading) | |

The reviewer also checked the alignment solver against brute force on 500 random cost matrices with no mismatch.

New findings from the re-check:

| ID | Finding | Handling |
|---|---|---|
| RC-1 | Protocol says to mark an absent optional field material when inventing a value would matter; the label schema rejects that on an eligible record and the scorer would call it unsafe | Sent to evaluator (G0-06d item 1) |
| RC-2 | An arm that returns every *ineligible* document as a whole-source failure, and one eligible document clean, shows 0 wrong accepts, 0 silent omissions and 100% coverage while omitting 5 of 6 records. No gate bounds omitted records or false source failures | Sent to evaluator (item 2) with a proposed count-based gate. Owner decision |
| RC-3 | Duplicating both endpoints of a link and proposing both pairs yields two "indeterminate" proposals and zero false ones, though at most one can be true | Sent to evaluator (item 3): charge the provable minimum; the target is not claimable while any proposal is indeterminate |
| RC-4 | Labels accept ambiguity candidates that are distinct as strings but equal as values (`10.0`, `10.00`), which can then never score as correct | Sent to evaluator (item 4) |
| RC-5 | By reading: a contradicting verdict on the statement currency is ignored; a clean route on an unexpected source is not counted as a wrong accepted source | Sent to evaluator (item 5) |
| RC-6 | Protocol gaps: no routing rule for a valid source with no records; reconciliation breaches other than links are not attributed to documents; margin table ends at the proposed split sizes | Sent to evaluator (item 6) |
| RC-7 | A second standard macOS account does not isolate the holdout from a development account that can elevate | Checked on this machine: the development account is in the `admin` group; `sudo -n true` fails with "a password is required". Isolation therefore rests on agents never receiving the administrator password. Added to the custody checklist (item 6) |

**L011. A second adversarial pass after a revision is worth its cost.** The revision closed what was reported and the re-check still found a gate-passing exploit one step away from a closed one. Fixing the reported instance of a gaming pattern is not the same as bounding the pattern: the scorer now needs a count for every way a document can leave the automated path, not only the ways already tried.

**L012. Safety counts alone reward refusal.** "Zero wrong accepts and zero silent omissions" can be met by loudly failing everything that is hard. Coverage on eligible records limits that only for eligible documents. Usefulness on documents that need review anyway has to be measured too.

**Fix round (G0-06d).** Codex closed RC-1 to RC-6 in six commits with 16 new tests; merged at `a9d2cd2`, 183 tests in total. The coordinator read the diff and reran its own reproduction script: the eligible label with an absent material field now validates; lowercase currency and value-equal candidates now raise; the refuse-everything scenario reports `false_source_failures 3/3` beside `silent_omissions 0/5`. Duplicate link endpoints now yield one false and one indeterminate proposal, and any indeterminate proposal makes the run acceptance-invalid. By owner directive there is no further review round; the three rules the fix introduced (false-source-failure limit, clean routing of a valid recordless source, batch-wide charge for worksheet breaches) are coordinator defaults D049–D051.

**L013. The review loop needed a stopping rule from outside it.** Each round found real defects, and each fix opened a neighbouring question. Two contract rounds and three evaluator rounds ran before one document was processed. The owner set the rule: one review, one correction, a definition of "blocking", and a backlog for the rest (AGENTS.md §7).

## 2026-12-05 — What the case-study documents require (coordinator's reading, D062)

Stated as general requirements; no document content is recorded here.

| ID | Requirement the documents exercise | Where it lands |
|---|---|---|
| C1 | Plain-text inputs, including a forwarded email saved as `.txt` with quoted headers and a signature block that is not part of the receipt | Ingest; adapters must treat wrapper text as context |
| C2 | A numeric date that reads two ways | Ambiguity stays unresolved unless a batch date-order policy is supplied; routes to review |
| C3 | A blurred photograph where the total and payment lines are illegible but items, subtotal and tax are readable | `unreadable` total plus the one bounded derivation, routed to review |
| C4 | A cash receipt with tendered and change | Change check; no bank line should be proposed |
| C5 | A bank excerpt with no currency, no balances, five different date formats without years, and descriptions wrapped onto a second line | Year from the statement period; currency only through a batch policy; row-integrity path when balance arithmetic is unavailable |
| C6 | An invoice whose amount column is headed with the same words as its total | Amount-role check |
| C7 | A payment that posts more than a week after the document date, and one that posts before the printed document date | Reconciliation window must be a scored feature, not a hard 7-day cut; a date conflict is flagged, not silently linked |
| C8 | A deposit and a bank fee with no supporting document | Unmatched bank lines stay as their own rows |
| C9 | Payer is a client's employee; the invoice is billed to the bookkeeper | Attribution is preserved and flagged, never inferred |

## 2026-12-05 — First real extraction runs on the case documents

Counts are in `experiments/reports/E01-case-approach-comparison.md`. No document content is recorded here.

**L014. Provider acceptance of a strict schema is a selection constraint.** The full extraction schema (6.3 KB, nested, with `anyOf`) was refused by two Gemini models and by Claude Haiku 5.5, and accepted by Mistral Small and the GPT-6 family. Model choice was limited by this before quality was measured. A smaller schema or a validated non-strict mode would widen the choice; it was not needed.

**L015. Model strength mattered more than input arrangement.** With the same prompt and the same inputs, Mistral Small got 10 to 27 of 40 required fields right, GPT-6 Luna 35 to 37, GPT-6.1 Terra 37 to 38. Among arrangements that include the page image (A, H, R) the difference was at most two fields and changed sign between repeats.

**L016. Text-only reading loses on photographs and on table layout.** OCR text alone produced wrong amounts read with full confidence on a blurred photograph (three amounts in one receipt). Native PDF text alone lost the role of the single date column of a bank table and, once, a whole row. Both arrangements scored 29 to 33 of 40.

**L017. Arithmetic agreement does not prove a correct reading.** The weaker model misread a blurred subtotal as legible in three of three repeats. In one repeat it also misread a line item so that the items summed to the wrong subtotal, and the line-sum check passed. In the other two the check could not run. The record went to exception each time, but for other reasons (unreadable total and date). The same model read a blurred date three different ways in three repeats, twice as legible. The stronger model read the amounts correctly in three of three repeats and reported the date as unreadable, although a person can read it. This is the measured reason for the default model, and the reason a passed check is shown as support and never as proof.

**L018. An instruction about legibility changed behaviour.** "Report a value as read only when every character is legible" was followed by the stronger model reporting a blurred date as unreadable with the legible part, where the weaker model had guessed. The stronger model was not run on the earlier prompt, so the cause is not isolated. The cost is an abstention on a date a person can read; the reviewer supplies it. The weaker model still guessed in two of three repeats.

**L019. The first verifier and reconciler were built from the specification and were too strict for real documents.** Every record of every case document routed to exception, mostly because no currency is printed. The reconciler proposed no link because every true relationship in the batch falls outside a 0-to-7-day window. Both needed one correction round driven by real output: wrapped bank descriptions, dates fixed by the statement period, a declared batch currency, a total derived under a stated assumption, and date distance as a scored and flagged feature.

**L020. Run-to-run variation is the size of the differences being compared.** The GPT-6 models accept no temperature. Three repeats of one configuration varied by one to two required fields. Single runs cannot rank the image arrangements on six documents.

## 2026-12-05 — Integration, independent review and the end-to-end run

**L021. The independent reviewer caught a financial misstatement the coordinator had just introduced.** To let an invoice stated only as an amount due be matched to its payment, the coordinator made the reconciler fall back to the amount due. The same fallback then exported an unpaid balance as cash paid when the invoice carried a paid marker. The coordinator's own regression test for the fix passed. A reviewer from another vendor, given the code and no conclusion, wrote the failing case. Nine findings in all, three of them blocking; all were real. One review by someone who did not write the code was worth more than the builders' own tests on the same paths.

**L022. Running the real application found defects that 700 unit tests had not.** (1) PDFium keeps its last error code for the life of the process, so an empty PDF uploaded after a corrupt one was reported corrupt. (2) An invoice that prints only an amount due exported no amount at all in the CSV. (3) Recorded demonstration responses placed inside the generated dataset broke the test that proves the dataset regenerates byte for byte. Each has a regression test.

**L023. Safe posting rules move work from extraction to link decisions.** With a declared currency the verifier routes six or seven of the ten case records clean. Once a pending link blocks approval (D075), only two rows are clean before review: six rows wait on three link decisions. In the scripted walk-through, one date correction and two link decisions left five rows approved and posting-eligible, two in review behind the remaining link, and two exceptions (unreadable or ambiguous required fields). For this batch the reviewer's work is mostly deciding relationships, not fixing extraction.

**L025. The second independent review found a different kind of defect.** The financial-path review found wrong numbers. The application review found places where the page told the reviewer something different from the export: a declared currency shown as unresolved, a 0.00 balance shown as an invoice's amount. Neither kind was found by the builders' 700 tests, which checked each layer against itself.

**L024. The spend ledger and the provider agree to within the one known over-booking.** Ledger $1.58, provider-reported usage for the key $1.49; the difference is one timed-out call booked at its full $0.10 reservation. An earlier, larger gap was reporting delay on the provider's side.


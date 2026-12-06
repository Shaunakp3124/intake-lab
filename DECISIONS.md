# DECISIONS.md

Append dated decisions with ID, status (proposed/accepted/rejected/superseded), owner, context, alternatives, evidence/run IDs, consequences and review trigger. Never erase prior decisions. The following are proposed initial defaults from the blueprint, not experimental findings or human signoffs.

| ID | Proposal | Status | Review trigger |
|---|---|---|---|
| D001 | Stable Python contract; separate perception, interpretation, verification and disposition logically | Proposed | G0 owner review |
| D002 | Compete direct VLM with OCR+semantic extraction; local and document parser probes gated | Proposed | G2 measured comparison |
| D003 | Source records immutable; separate provisional cash review projection; no auto-post | Proposed | G0 contract review |
| D004 | Private data handling, independent evaluator, sealed holdout, live/replay labels | Proposed | G0 data policy signoff |
| D005 | Default architecture not selected | Open | G3 evidence-based selection |
| D006 | Initial candidate customer segments not selected | Open | Commercial evidence and owner judgment |

## New decision template
ID / date / owner / status:
Context and question:
Alternatives (including simplest baseline):
Supporting evidence (run IDs, links, limitations):
Decision and reason:
Trade-offs and implications:
Review trigger / reversibility:
Human approval:

## 2026-12-05 — Proposals from the G0 kickoff (coordinator; all awaiting owner approval)

Sources and reasoning are in `LEARNINGS.md` (finding IDs in brackets). None of these is an experimental finding. None selects an extraction architecture.

| ID | Proposal | Status | Alternatives considered | Review trigger |
|---|---|---|---|---|
| D007 | Roster and ownership as in `TASKS.md` §1–§4: Claude coordinates and owns the contract, `ingest.py` and `evidence.py`; Codex evaluates and signs off the protocol; Gemini reviews adversarially; one builder model writes all competing adapters; at most three concurrent workers [F16, F17] | Proposed | Single-provider team; a different builder per adapter | G0 owner review |
| D008 | Contract v0.1 uses five single-writer layers (`TASKS.md` §5): evidence as a tagged union returned by perception or by the adapter; `support` assigned by the verifier, not the extractor; structural claims (completeness, subtotal basis, adjustment scope) in the extraction output; separate content, source, run, record and revision identity [F01–F04] | Proposed | SPEC §4 as written, with `support` on the extractor's field | Contract freeze (G0-07) |
| D009 | A proposed link never hides a worksheet row. Only a confirmed link collapses rows. This narrows SPEC §8, which allows a proposal to group rows [F05] | Proposed | SPEC §8 as written: provisional grouping on proposal, reversible | Contract freeze (G0-07) |
| D010 | Evaluation protocol v0.1 defines, before any run: a separate label schema; fixture `origin`, `transformation` and `parent_fixture_id`; wrong-accepted and silent-omission counts reported separately over stated denominators; a definition of "eligible"; document as the sampling unit with paired analysis and raw counts; "inconclusive" as an allowed outcome; a three-layer failure taxonomy; a template-driven synthetic generator with image degradation [F06, F07, F10, F11, F14, F15] | Proposed | SPEC §10 as written | Protocol freeze (G0-07) |
| D011 | Holdout is owner-held: off this machine, or encrypted with a passphrase only the owner has, and built from template families the dev pool never uses. Agents share one OS user, so prompt-level isolation is not relied on [F13] | Proposed | Separate macOS user for the evaluator; Docker-isolated candidate runs | G0 data-policy signoff |
| D012 | The E01-versus-E02 comparison is preregistered with three paired arms (image → model; OCR spans → same model; image plus OCR spans → same model) and is scored under at least two named routing policies (strict anchoring and evidence-neutral). Evidence-neutral is an evaluation policy only, not a product default [F08, F09] | Proposed | Two arms under strict anchoring only, as SPEC §6 reads | Preregistration of E01/E02 (G1) |
| D013 | No application inference until the owner names a provider and a spend cap. G0 needs none [F18] | Proposed | — | Before G1 |
| D014 | Project Python is 3.12 in a project virtualenv with a lockfile. System Python 3.9 is not used. Tooling installs (`uv` or `pip-tools`, `ruff`, `pytest`, `pydantic`) happen at G0-02 after approval | Proposed | Stay on system 3.9.6 with user-site packages | G0-02 |
| D015 | E09 (human review study) is off the path to architecture selection but is required before any effort-saving claim in the memo; without it the claim is labelled illustrative | Proposed | Cut E09; or gate architecture selection on E09 | G3 |

## 2026-12-05 — Owner decisions at the G0 approval checkpoint

Human approval: project owner, 2026-12-05, in the coordinator thread. D007–D015 were approved "in substance, as described in the consolidated report". Provisions of D007–D015 that went beyond that report are listed under "Not yet owner-confirmed" and stay Proposed until the contract and protocol freeze checkpoint.

| ID | Decision | Status |
|---|---|---|
| D007 | Roster and ownership as proposed. Owner amendment: one builder for competing adapters is accepted on condition of independent cross-provider review of each adapter | Accepted with amendment |
| D008 | Five single-writer contract layers; verifier assigns `support`; revision and correction history | Accepted in substance; final text at contract freeze |
| D009 | Proposed links never suppress source records or worksheet rows before confirmation. SPEC §8 is narrowed accordingly | Accepted |
| D010 | Frozen evaluation protocol with an independent scorer; omissions counted; evidence quality scored separately from extraction accuracy | Accepted in substance; final text at protocol freeze |
| D011 | Holdout inaccessible to builders by a custody procedure that does not rely on worktree boundaries | Accepted in principle; procedure to be approved at freeze |
| D012 | Three-arm extraction comparison (A direct VLM on images; B OCR text and spans into the same model; C images plus OCR text and spans into the same model), scored under strict provenance-aware routing and an evidence-neutral evaluation policy. Control model version, instructions, schema, retry policy and generation settings; record unavoidable differences in information content, tokens and cost | Accepted |
| D013 | No paid inference during G0 | Accepted; see D017 |
| D014 | Python 3.12 project environment with a lockfile; project-scoped development dependencies may be installed | Accepted |
| D015 | Evidence required before any labour-saving claim | Accepted |
| D016 | Evaluation priorities: zero observed material silent errors and zero observed false automatic reconciliations as research targets; missing transactions and omitted required fields count; review-free coverage of at least 50% as a provisional product hypothesis; safety and coverage reported jointly; practical-equivalence margins preregistered in counts with explicit denominators; no real-world error-rate claims from small samples | Accepted |
| D017 | OpenRouter is the initial application inference provider. Initial cap $10. Owner provisions a separate, limited application key when needed. Actual cost is tracked; exceeding the cap needs approval | Accepted |
| D018 | Reconciliation scope is conservative one-to-one matching. Split payments, partial payments, refunds, credits, currency ambiguity and cross-client attribution are preserved and flagged, never silently resolved | Accepted |
| D019 | Benchmark of roughly 50–60 synthetic documents from a parameterized generator with reproducible seeds and generated labels; development and holdout separated by underlying document and template family; owner audits a representative subset of labels and the critical cases; synthetic results are never presented as real-world performance | Accepted |
| D020 | Reviewer UI highlights regions only where reliable source coordinates exist; page plus quoted snippet is the fallback; coordinates are never fabricated | Accepted |
| D021 | Cloud application inference only on independently generated synthetic documents. No confidential case material or reconstruction is transmitted without explicit authorization | Accepted |
| D022 | Local models, Docling, preprocessing, disagreement detection and cascades are later hypotheses, not required components | Accepted |

### Not yet owner-confirmed (went beyond the consolidated report)

| From | Provision | Status |
|---|---|---|
| D007 | Coordinator owns `ingest.py` and `evidence.py`; evaluator has sign-off on the protocol; E07's prerequisite is reworded to "a viable single-strategy comparator plus a validated runtime trigger" | Proposed |
| D008 | Extraction output carries typed structural claims: item-list completeness, subtotal basis, adjustment effect and scope | Proposed |
| D008 | Identity is split five ways: content hash, source ID, run ID, record ID, record revision. Record IDs are not assumed stable across runs | Proposed |
| D010 | Label schema fields (`origin`, `transformation`, `parent_fixture_id`); three-layer failure taxonomy | Proposed |
| D011 | Holdout uses template families the development pool never sees | Proposed |

## 2026-12-05 — Owner directive: operating policy and provisional contracts

Human approval: project owner, 2026-12-05, in the coordinator thread.

| ID | Decision | Status |
|---|---|---|
| D046 | The G0 contract and evaluation protocol are provisional, versioned research infrastructure. Each is fixed within one comparative experiment and may be revised between experiments when findings justify it. A scoring change means a new scorer version and a rerun of affected comparisons | Accepted |
| D047 | Stopping conditions (AGENTS.md §7): one independent review and one targeted correction round per task by default; no reviews of reviews; findings labelled demonstrated or hypothetical; an issue blocks only if it prevents reliable initial experiments, corrupts financial data, invalidates benchmark comparisons or creates a genuine security risk; everything else goes to a deferred backlog; routine decisions are the coordinator's | Accepted |
| D048 | Next milestone: an actual document through a working extraction pipeline. Order after G0: small synthetic smoke set; direct VLM baseline; OCR-first path; image-plus-OCR path; first comparison with the existing scorer; inspection of actual failures. Expand the benchmark afterwards. No paid inference without authorization | Accepted |

## 2026-12-05 — Contract and protocol defaults at the G0 checkpoint

Under D047 routine decisions are the coordinator's. Rows marked **Default** are adopted provisionally and stay fixed within an experiment (D046); the owner can overrule any of them. Rows marked **Owner question** are in the checkpoint report. Nothing is tagged until the owner approves the checkpoint. Sources: `intake_engine/schema.py` (contract v0.1.0-rc2), `eval/protocol.md` (protocol v0.1.0-rc2 draft, section "Decisions for the owner"), and the review logs in `LEARNINGS.md`.

### Contract v0.1.0-rc2 — provisions that go beyond D008 as the owner approved it

| ID | Proposal | Alternative or consequence | Status |
|---|---|---|---|
| D023 | Freeze `intake_engine/schema.py` at rc2 as contract v0.1.0. Six top-level payloads: source document, evidence bundle, extraction result, verified document, reconciliation result, review state | Any later change follows AGENTS.md §5 and needs owner approval | Owner question 1 |
| D024 | The verified document embeds the extraction result unchanged and adds verdicts keyed by field path. The verifier never rewrites what the extractor said | A corrected copy of the record would lose what the extractor actually returned | Default |
| D025 | Each field is an observation with status `read`, `unreadable`, `absent` or `unknown`. Text that is readable but ambiguous keeps its raw text and candidate values and carries no chosen value | Forcing a value hides the ambiguity from review | Default |
| D026 | Every extraction result must state whether its record list is `complete`, `partial` or `unknown` | Without it a partial result looks the same as a complete one | Default |
| D027 | Assumptions the verifier applies (currency, date order, account scope) are typed, name their authority (`batch_policy`, `document_context`, `owner_instruction`) and list the records and fields they cover | Free-text assumptions cannot be scored or audited | Default |
| D028 | The worksheet is rejected by the contract itself when a record is missing from it, appears twice, or shares a row with another record without a confirmed link. A confirmed link is rejected unless the latest applied event for it is a human confirmation | Enforces D009 in the data, not only in the scorer | Default |
| D029 | A reviewer can add a record the system missed. Corrections, approvals and link decisions name the record revision they expect; a stale one is rejected and kept in the log | Extends D008's revision history | Default |
| D030 | Account identifiers are stored masked: a value with five or more consecutive digits is rejected; card numbers keep the last four digits only | Security provision; full account numbers never enter the pipeline's records | Default |
| D031 | `email_receipt` stays in the document-type list, as in SPEC §4.2. The reviewer proposed removing it because an email receipt is a receipt delivered by email | Removing it changes SPEC §4.2 and the benchmark strata | Default: keep it. Deferred |
| D032 | Accepted limits of v0.1: split tender is recorded as `split` without per-method amounts; one statement covers one account; a reviewer cannot correct the document type; coordinates are not mapped between an image and its derived variants | Each becomes a contract change request if experiments show it matters | Default |
| D033 | Four evaluator requests are not adopted in v0.1: source occurrence locators for same-value rows; revision-pinned derivation inputs; per-attempt telemetry in the document contract; routing completeness per policy in the contract. The evaluator accepted each with a stated workaround (`eval/protocol.md`, "Contract gaps") | Revisit the first if alignment ties appear in real runs | Default |

### Evaluation protocol v0.1.0-rc2 — the evaluator's eleven decisions, plus one

| ID | Proposal | Alternative or consequence | Status |
|---|---|---|---|
| D034 | **Verifier evidence per arm.** In the primary comparison the verifier sees only evidence produced inside that arm's pipeline. Arm A therefore has zero review-free coverage under `strict_anchor` by rule, and every report says "by rule" [L005] | Give arm A a separately produced OCR bundle at verification time, preregistered as a separate later condition | Default |
| D035 | **Routing rules for G1.** Freeze the per-record-type conditions for `clean` in the protocol's routing table. The two policies differ only in the independent-evidence requirement | A different check needs a new rule version before any run | Default |
| D036 | **Currency and attribution.** A bank line with no printed currency is eligible when the statement header or an owner-declared batch policy supplies one and the verifier applies it as a scoped typed assumption. Sales records need observed currency. Unknown account ownership blocks posting, not source approval | Extending assumed currency to sales, or requiring known ownership for approval, changes eligibility and quotas | Default |
| D037 | **Omissions.** A missed record counts as surfaced only when the source returns zero records, a typed error, a `partial` or `unknown` completeness claim and a document-level `exception` route. Records missing from a partially extracted source count as silent, even with a warning | Credit for a partial failure would need a notice that names what is missing, and a revised scorer | Default |
| D038 | **D016 acceptance rule.** Require zero wrong-accepted records and sources, zero silent omissions, zero rows suppressed without confirmation and zero system-created confirmations. Also target zero false `proposed` links, with proposal recall reported beside it [L008] | Gate only on the D009 invariants and report false proposals and recall as diagnostics | Default |
| D039 | **Margins and coverage.** Safety outcomes have zero tolerance in every split. Coverage discordance between two arms: 0 documents when 1–9 documents are eligible, 1 when 10 or more, 2 for a holdout of 16–18. Both arms need at least 50% safe automation coverage and at least 10 eligible records across 5 documents | Different counts must be frozen before results exist | Default |
| D040 | **Benchmark (expansion target).** Per the owner's 2026-12-05 directive the first experiments use a small development-only smoke set; this design is what the benchmark grows into. 60 primary documents: 12 clean receipts, 10 degraded receipt photographs, 10 invoices, 8 bank statements, 6 email receipts, 14 ambiguous or adversarial. Split 30 development, 12 calibration, 18 sealed holdout, with minimum quotas for eligible and ineligible records, multi-page documents, no-record documents, invalid sources and link batches with a decoy. The owner hand-checks every critical case and two ordinary documents per modality and split | A different size or audit capacity needs a new quota table | Default |
| D041 | **Holdout custody.** A second standard macOS account on this machine holds the holdout seed, private template pack, labels and source files, and runs the frozen candidate and scorer at G5. Only aggregate counts return | A separate owner machine if account isolation fails; otherwise encrypt, defer G5 and report the holdout run as pending | Owner question 3 |
| D042 | **Generator dependencies.** Python standard library, ReportLab (native PDFs), Pillow (raster edits), pypdfium2 (rasterisation), pinned with fonts after a licence check | A different toolchain means rechecking rendering and reproducibility | Default |
| D043 | **Paid trial plan (no spend until separately approved).** Owner-provisioned key with a provider-side hard limit. Allocation of the $10 cap: $4 development including a 2–3 document cost pilot, $2 calibration, $2 repeats, $2 reserve. No silent provider fallback, no hidden retries, no unattended loops | Reallocation or a different repeat count updates the run plan before any call | Owner question 2 |
| D044 | **Metric scope.** The scorer automates top-level field, record, routing and worksheet-structure metrics. Line items, adjustments, evidence grounding, check correctness, failure taxonomy and workflow metrics are named audits with defined denominators, listed as unavailable in every report until built | Narrow the acceptance claim if an audit cannot be done | Default |
| D045 | **Alignment ties.** When two predicted records could match the same labels equally well, the scorer picks the assignment least favourable to the candidate. A proposed link touching such a record earns no credit and is reported as indeterminate until adjudicated | Occurrence locators in the contract (see D033) would remove most ties | Default |

### Rules introduced by the G0-06d fix round

| ID | Default | Alternative | Status |
|---|---|---|---|
| D049 | **False source failures.** A whole-source failure on a document that was not built to fail is counted per arm, including timeouts. Limit per split: 0 when fewer than 10 such documents, 1 for 10 or more, 2 for a holdout of 16–18; the same counts bound paired discordance [RC-2, L012] | Report the count without a limit | Default |
| D050 | **Valid source with no records.** May be routed clean only after the verifier has checked the whole document for transactions; `strict_anchor` also needs independent evidence for every page | Always send to review | Default |
| D051 | **Worksheet breaches.** A structural accounting or suppression breach is charged to every document in the batch | Charge only the implicated documents when traceable | Default |

### Carried forward

The five provisions under "Not yet owner-confirmed" above are adopted as defaults under D047. D011's "template families the development pool never sees" is implemented by D040 and D041.

### Owner actions these proposals imply

| Action | Needed before |
|---|---|
| Create the second macOS account and confirm the development account cannot read its private directory (D041). This account is an administrator; `sudo` needs a password agents do not have, so agents must never be given it | Holdout generation (deferred, see owner question 3) |
| Look over the labels of the smoke set, about 10 documents (D040) | First scored run |
| Provision an OpenRouter key with a hard limit and approve the first paid call (D017, D043) | E00/E01 live runs in G1 |
| Decide on a private remote. SPEC §11 lists "private repo" as a G0 exit condition; the standing instruction is not to create a remote yet | G0 exit (task G0-11) |

### Owner questions at the G0 checkpoint

| # | Question | Coordinator's recommendation |
|---|---|---|
| 1 | Approve contract v0.1 and protocol v0.1 as provisional (D023, D046), tag them and open G1? | Yes |
| 2 | Paid inference (D017, D043): provision a hard-limited OpenRouter key and authorize a first pilot once the adapters pass replay tests? Any model preference? | Yes; pilot capped at $1 of the $10; coordinator proposes the model from the live catalogue for approval before the first call |
| 3 | Sealed holdout (D041): build it now or after the smoke comparison? | After. Until then every result is labelled development-only |
| 4 | Private remote: allow a private GitHub repository now, or stay local-only and waive that G0 exit condition? | Allow a private remote, or keep a local backup; all work is on one disk |

## 2026-12-05 — Owner approval of G0 and the autonomous execution mandate

Human approval: project owner, 2026-12-05, in the coordinator thread.

| ID | Decision | Status |
|---|---|---|
| D052 | G0 checkpoint at `990281c` approved. Contract and protocol are frozen provisionally as v0.1.0 (tags `contract-v0.1`, `protocol-v0.1`, `g0`). The G0 review cycle is closed | Accepted |
| D053 | Autonomous execution through G1–G6 without routine gate approvals. Coordinator resolves routine decisions, selects models and the architecture from evidence, and records consequential decisions here. 4–6 concurrent workers; implementation → tests → one independent review → targeted correction → acceptance. Deliverable: locally runnable tested prototype, experiment evidence, `OVERNIGHT_REPORT.md` | Accepted |
| D054 | Paid inference: $1 pilot approved; up to the $10 cumulative cap when justified. Models chosen by the coordinator from current catalogue capabilities and prices. The cap is self-imposed and holds regardless of institutional credit | Accepted |
| D055 | Sealed holdout is built after the smoke comparison. All earlier results are labelled development-only. A dataset agents can read is never called a sealed holdout | Accepted |
| D056 | Local-only for this session: no remote, no push; the private-repo G0 exit condition is waived temporarily. Frequent local commits | Accepted |
| D057 | Architecture comparison uses the evidence-neutral policy. Direct VLM is not rejected because strict routing gives it zero coverage by rule; provenance quality is reported separately. Line-item, evidence-grounding and check-correctness scoring are added after the first smoke comparison | Accepted |
| D058 | Hard boundaries: no confidential documents or reconstructions to cloud services; synthetic documents only; no administrator credentials; no credential reuse from coding agents; no secrets in Git; no external deployment; no purchases or limit increases; no fabricated results | Accepted |

Coordinator decisions under D053:

| ID | Decision | Evidence or reason |
|---|---|---|
| D059 | Application key verified through OpenRouter's key-information endpoint on 2026-12-05: valid, usage $0.00, key limit $160, effective workspace budget $20 per month, expires 2027-02-15. The provider limit is above the $10 cap, so the cap is enforced by the harness spend ledger (hard stop before a call that could exceed it) and cross-checked against provider-reported usage before and after each run. The key value, creator ID and workspace ID are not recorded anywhere in the repository | Endpoint response, key redacted |
| D060 | Dependencies added and locked: httpx, Pillow, pypdfium2, pytesseract, FastAPI, uvicorn, python-multipart, PyYAML; ReportLab in the dev extra for the synthetic generator. Tesseract 5.5.5 installed with Homebrew (English data only), no administrator rights used | 35 hashed packages in `requirements.lock`; bootstrap and 183 tests pass |
| D061 | Runtime interfaces fixed in `intake_engine/runtime.py` (model client, evidence producer) with one-writer module ownership, so that ingest, OCR, adapters, verifier and reconciler can be built in parallel | — |

## 2026-12-05 — Owner authorization: case-study sample documents

Human approval: project owner, 2026-12-05, in the coordinator thread.

| ID | Decision | Status |
|---|---|---|
| D062 | The six case-study sample documents in `sample_docs/` may be used for private prototype development and evaluation through the configured AI providers, as case-specific acceptance fixtures. This is an explicit exception to D021 for these six files only. Conditions: no hardcoding of their vendors, amounts, dates or layouts; no optimizing only for them; synthetic benchmark and separate holdout continue; case results are reported separately and never called an unseen holdout; the documents, raw results and derived artefacts stay out of Git and out of any public deployment; the $10 cap stands | Accepted |

Coordinator handling under D062: `sample_docs/` and `private/` are git-ignored. Case labels, predictions and reports live under `private/`. Committed reports give case results as counts only, without document content. The extraction builder is not shown the case documents or their labels.

## 2026-12-05 — Owner directives: case documents are the target; scope override

Human approval: project owner, 2026-12-05, in the coordinator thread.

| ID | Decision | Status |
|---|---|---|
| D063 | The six case documents are the primary documents the prototype is built to process, and one interconnected batch. Cross-document reconciliation is a core acceptance requirement. Expected answers stay separate from extraction prompts and application logic | Accepted |
| D064 | Priority moves from experimental infrastructure to implementation, experiments on the six documents and product completion. Compare four approaches on them (images; OCR text; images plus text evidence; native text where available). Other models or tools only when observed failures justify them | Accepted |
| D065 | Cancelled: the 50–60-document synthetic benchmark (D040) and the sealed-holdout infrastructure (D041, D055). Supersedes the "synthetic benchmark and separate holdout continue" condition in D062. The small sample is reported honestly; no dataset is called a holdout | Accepted |
| D066 | Tests are targeted regressions for actual bugs and material financial correctness issues. No new infrastructure unless necessary. `SPEC.md` §0 and `TASKS.md` §10 record the new scope | Accepted |

Coordinator decisions under D053 and D064:

| ID | Decision | Evidence or reason |
|---|---|---|
| D067 | Strict structured output with the full extraction schema is accepted by `mistralai/mistral-small-2603` and the OpenAI GPT-6 family, and rejected by Google Gemini 3.1 Flash Lite and 3.8 Flash ("invalid argument") and Anthropic Claude Haiku 5.5 ("compiled grammar is too large"). `qwen/qwen3.8-flash` has no zero-data-retention endpoint. Zero data retention and no-training routing stay required for the case documents, so Qwen is not used. No schema simplification or non-strict mode is built unless the accepted models prove inadequate | Probe calls, 2026-12-05 |
| D068 | Extraction prompt v0.2.0: four generic clarifications added by the coordinator after reading case failures (legibility rule for read values; visible label with illegible value is unreadable; one printed bank date is the posting date; where text evidence and the image differ, report the image). No document content is in the prompt. Results before and after are reported separately | Mismatch inspection of the first case runs |
| D069 | Arm R added: page images plus native text where the file has a text layer, page images alone otherwise; OCR is not shown to the model and is given to the verifier as independent evidence for image-only files | OCR-only arms read wrong amounts from the two photographs; text-only reading of the bank PDF confused date roles |
| D070 | **Architecture selected: routed input (arm R), deterministic verification, conservative reconciliation, human review.** A file with a text layer goes to the model as page images plus its native text spans; an image-only file goes as page images alone. OCR is not shown to the model; the verifier uses it as independent evidence for image-only files. Checks, derivation, routing and reconciliation are deterministic Python. Rejected: OCR text alone and native text alone (29 to 33 of 40 required fields against 35 to 38, with wrong amounts read from a photograph). Not distinguishable on this sample: images alone (A), images plus OCR or native spans (H) and R. R is chosen among those three because it costs least, gives exact text evidence for digital files, and keeps OCR independent of the model, so agreement between the two is corroboration and not an echo. That last reason is a design argument, not a measurement | `experiments/reports/E01-case-approach-comparison.md`; L015–L017 |
| D071 | **Default model `openai/gpt-6.2-sol`.** Routed arm, six case documents, required fields correct out of 40: Sol 40 and 40 (two runs, prompt v0.3.0); Terra 38, 37, 38, 37 (four runs); Luna 35, 37, 36 (three runs). Sol read both photographs as the labels do, including the date the other two missed. Cost for the six-document batch: Sol about $0.10, Terra about $0.06, Luna about $0.007; extraction takes 17 to 21 seconds per document for Sol and Terra. `openai/gpt-6.1-terra` is the mid-cost setting (no wrong amount, date or counterparty reported as read in four runs; abstains on a blurred date a person can read). `openai/gpt-6-luna` is the low-cost setting, with a measured risk: a blurred amount misread as legible in three of three repeats. Mistral Small rejected: 10 to 27 of 40, one computed total reported as read, one timeout. Models that refuse the schema or lack a zero-retention endpoint were not evaluated (D067). A stronger model was tried only because the two cheaper ones failed on the photographs | Same report |
| D072 | Case labels are used as written by the evaluator. Remaining mismatches of the selected configuration are status conventions where label and prediction both lead to review; they are reported by class and not adjudicated in the scorer. The six label questions for the owner stay open in `private/case-v1/LABEL_REVIEW.md` | Mismatch inspection |
| D073 | One correction round each for the verifier and the reconciler, from real output (L019). Prompt v0.3.0 adds that a month-and-year statement period covers the whole month; v0.4.0 that a statement-level currency is not copied onto each line (on the synthetic set the copied currency was scored as eight wrongly accepted bank lines). The mapper accepts two printed amount forms that have one reading | L019 |
| D074 | **A correction re-verifies the document** (rules `verify-0.3.0`, reconciliation policy `0.3.0`). The extraction is never changed. Checks that depend only on values are recomputed with the person's value; a check that needs evidence and had an input corrected becomes unverifiable, never passed. A derived total is recomputed and stays labelled derived; a total a person set is not overwritten. A fully corrected record with nothing unresolved and no failed check may route clean and still needs an approval before it is posting-eligible. A correction that breaks a sum fails the check and routes to exception; no other value is adjusted | Before this, a corrected record stayed an exception for ever and a stale check could stay passed (G1-06 report; review finding 04). Built by the P7 worker |
| D075 | **A row touched by a proposed or ambiguous link cannot be approved.** The approval is rejected with the link named; the row routes to review at best until the link is confirmed or rejected | Otherwise both rows of one payment could be approved and counted twice. Consequence, measured on the case batch with a declared currency: 2 rows clean, 5 review, 3 exception before any link decision |
| D076 | One independent review of the financial path (Codex, P6a) produced nine findings as failing tests. All nine are fixed in one round and the tests are kept as regressions (`tests/test_review_findings.py`): a confirm across two currencies is rejected; a printed debit or credit direction that contradicts the sign fails even when the running balance agrees; an amount due is never exported as cash paid; a stale check is recomputed after a correction; a rejected header currency is not exported as observed; a reference matches a bank narrative that drops its separators; source IDs come from file content, not upload order; a normalised amount that differs from the printed one is a normalisation failure; tendered and change on a card payment are not cash arithmetic | Three were blocking under AGENTS.md §7. Finding 03 was introduced by the coordinator's own fix the same evening (L021) |
| D077 | Application defaults: model `openai/gpt-6.2-sol`; source IDs from the content hash; recorded demonstration responses in `data/synthetic/smoke-v1-replay/`, beside the generated dataset and not inside it; the batch currency can be declared only before the first review action (the builder's choice, accepted: re-verifying later would silently invalidate recorded decisions) | Integration after the P5 merge |
| D078 | Three more scored repeats of the selected configuration under the final prompt ($0.27), so that the headline is a range over six runs and the final prompt has four runs instead of one. Result: 40, 39, 40 of 40; acceptance check passes on each | The limitation "few repeats" was the cheapest one to reduce (L020) |
| D079 | One independent review of the application layer (Gemini, P8b) produced six findings; all six are fixed in one round and the five tests kept (`tests/test_app_review_findings.py`): the document view shows a currency settled by the batch declaration; a link card shows the amount the payment is matched on; a state-changing request from another origin is refused; a batch is ready only when its status says so; a corrected line value is shown normalised; statement fields open the detail panel. No further review round (AGENTS.md §7) | Three were blocking: two showed the reviewer a value that differed from the export, one was a safety gap. The first attempt (Codex, P8) was refused by its provider's content filter and is recorded as failed |
| D080 | Review questions are asked in dependency order: the batch currency first (it can only be declared before the first decision, D077), then dates that read two ways (a date changes what a possible match looks like, and a correction withdraws a confirmed match), then records with a question of their own, then possible matches in statement order, then approvals. A date that reads two ways is asked once, grouped, and the reviewer chooses each reading or applies one order to all; nothing picks a reading for them. A match cannot be confirmed while a date on either record is still open | Final product walkthrough: matches were asked first, so answering the date afterwards silently withdrew the confirmation and the reviewer was asked again |
| D081 | "Decide later" is a note on the reviewer's own browser, not a review event: the item stays open, moves to the end of the queue and still blocks approval of what depends on it. "Needs info" stays the recorded decision; such a record is listed as waiting and is not counted as a decision left | A reviewer must be able to leave a genuinely unresolved item without being trapped on it, and without the system recording a decision that was not made |
| D082 | Match cards and record panes show the original document (page image or stored text), never a re-typeset summary. Marks come only from recorded evidence: character spans for text, line boxes for PDFs and scans. For a photo, a reader quote that has no geometry is placed on the scanned line that reads most like it only when that line is a clear, unique best match (similarity at least 0.7, margin 0.15, five or more characters, same page); the mark is then drawn dashed and labelled approximate. Anything else is quoted as text with "no position recorded" | Owner feedback: the formatted snippets looked like evidence. D020 still holds: no invented boxes, and a shared number alone never places a mark (`tests/test_final_qa.py`) |
| D083 | A reviewer can correct any read amount, date or text value from the record pane, not only the total, the date order and the currency. The server rule is unchanged (D074): the document is re-verified, and a confirmed match touching the record is withdrawn and asked again; the screen says so before saving and in History. Coded values (payment state and method) are not hand-editable | Walkthrough: a misread merchant or reference could only be rejected, not fixed |
| D084 | Reconciliation counts a document as paid only when payment is established: a person said so, a payment method, card, tender or change was read from it, or the wording cited for "paid" itself states a payment (paid, payment, received, settled, tendered). A "paid" reading that rests only on wording naming a charge or an amount is treated as payment state unknown: the row is listed, not counted as money out, flagged `PAYMENT_NOT_ESTABLISHED`, and its bank line is still offered as the possible payment. The extraction and the field verdict are unchanged; the rule is in `reconcile.payment_established` | Final walkthrough: across live runs of the same case document the reader returned "paid" on some and unknown on others for wording that names a charge only. On the "paid" runs the document was counted as money out beside its own bank line. Owner rule: an amount charged is not a payment unless payment is established. Owner question: is the wording list right, and should a charge with a named card count as paid (it does now) |
| D085 | The repository is published to a public GitHub repository: branches `main` and `final-product-qa` only. The git-ignored material stays local (case documents, labels, raw outputs, uploaded batches, screenshots, the write-up folder). Before the push every commit was searched for provider keys, for content of the case documents and for files under the ignored folders; none was found. The application is not deployed | Owner's instruction, 6 December 2026, choosing public over the private remote that SPEC §11 and TASKS had assumed. The case asks for a link to the prototype |

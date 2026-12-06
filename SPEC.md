# SPEC — Evidence-driven financial document intake
**Version 2.0 | Research and engineering charter | Status: approved-for-planning draft; architecture not selected**

This supersedes the earlier implementation-first plan. Every coding agent reads `AGENTS.md`, this file and the current decision log before working. The human project owner approves material changes, external data transfers, spending and release. Agent reports are proposals, not decisions. No experiments have been run by this specification.

## 0. Scope override (owner directive, 2026-12-05, D063–D066)

This section supersedes anything below that conflicts with it.

**Goal.** The best working prototype for processing the six supplied case documents into trustworthy, structured financial data. The six documents are one interconnected batch and are the primary acceptance fixtures. Cross-document reconciliation is a core acceptance requirement.

**Evidence.** Four approaches are compared on the six documents: page images alone, OCR text alone, images plus text evidence, and native text where the file has it. Other models, local models, preprocessing or document-intelligence services are tried only when an observed failure justifies it. The simplest effective architecture is selected from measured results. The sample is six documents; reports say so.

**Cancelled.** The 50–60-document synthetic benchmark (D040) and the sealed-holdout infrastructure (D041, D055). The synthetic smoke set stays as a regression and demonstration set. A handful of unfamiliar documents may be tried after the prototype works. No dataset is called a holdout.

**Reviewer can:** upload all six documents together; process them through the selected pipeline; inspect structured fields beside the source document; tell observed, derived, unreadable and absent values apart; inspect arithmetic checks and exception flags; review cross-document relationships, possible double counting and unresolved discrepancies; correct uncertain values with revision history; export JSON and CSV.

**Rules that stand.** No expected answers, sample vendor names, amounts, dates or document-specific parsing rules in code or prompts. Expected answers stay away from extraction prompts and application logic. Financial verification, derivation, reconciliation and routing are deterministic Python. The model is never asked to make numbers balance or fill in missing values. Every source record is preserved; a proposed link never suppresses a transaction. The case documents, their labels and raw outputs stay out of Git and out of any public deployment. The $10 spending cap, the confidentiality rules and the ban on external deployment without approval stand. Tests are targeted regressions for actual bugs and material financial correctness.

## 1. Mission and product boundary

Demonstrate that messy financial documents can be converted into structured, usable bookkeeping records with explicit evidence, uncertainty and review paths. Inputs: text receipts, forwarded receipt emails, native and scanned PDFs, photos, invoices and bank statement excerpts. One source document can contain zero, one or many records. A batch may contain multiple records referring to the same underlying economic activity.

The primary question is not which model extracts the most fields, but which system reduces the total effort required to produce trustworthy bookkeeping records without silently introducing material errors. Compare against a simple direct extraction baseline; treat the added value of verification, provenance and reconciliation as hypotheses to measure.

**Principle:** separate perception (what is visible), interpretation (what the content means), verification (what can be supported or contradicted), and disposition (what a human can safely use). These are logical responsibilities; one VLM may implement the first two. Do not require a physical stage unless it earns its place.

### Non-negotiable vs. open decisions

| Fixed for v2 | Open to experiment |
|---|---|
| Importable Python core, typed versioned contracts, no persistent service state required | OCR-first, direct VLM, local model, document parser, cascade or simpler winner |
| Source records remain intact; field evidence, missingness and derivations are explicit | OCR engine, document conversion library, model/provider, prompt, preprocessing, confidence signals |
| Deterministic business checks and conservative reconciliation; human review of material uncertainty | Thresholds, matching features, evidence granularity and review prioritization |
| Reproducible benchmark, independent evaluation, development/holdout separation | Hosting, performance optimization and optional integrations |
| JSON source records and review worksheet CSV; no actual posting by default | Additional verified accounting software export adapters |

No accounts, database, enterprise dashboard, tax logic, chart-of-accounts inference, multi-agent runtime, autonomous posting, blanket PII masking, or custom model training as default scope. Extensions need evidence and an approved decision. Agent orchestration is for development, not document processing. We are deliberately not assigning the prototype a calendar time limit; the original case submission still has its own external deadline. Maintain a runnable minimum version throughout, and use evidence gates and explicit spending/resource budgets rather than open-ended feature expansion.

## 2. Deliverables and success conditions

1. A locally runnable Python package + CLI that processes individual documents and batches; a minimal HTTP wrapper and reviewer interface.
2. Baseline and candidate extraction adapters with comparable outputs; an experiment harness with frozen manifests, run metadata, actual results, failure cases and reproducible evaluation commands.
3. A deterministic verification engine, derivation rules, batch reconciliation, review/correction events and JSON/CSV export. No unexplained value or silent destructive merge.
4. A selected architecture and a decision report documenting rejected alternatives, measured incremental gains, limitations, privacy implications and resource requirements.
5. A one-click or one-command demo with clearly marked live and cached replay modes, using authorized inputs; a two-page case recommendation plus appendix linking to the prototype, instructions and up to three high-leverage prompts with the author's own explanations.

Target acceptance is correct representation of source facts, useful review routing, clear handling of the difficult cases, and defensible empirical improvement over the baseline. A zero-error sample result is not a production accuracy guarantee. A system that flags everything is not a successful automation product. No performance or commercial claim before measurement.

## 3. Repo map and ownership boundaries

```text
AGENTS.md                 # mandatory agent rules and launch procedure
SPEC.md                   # this charter
DECISIONS.md              # append-only architecture decisions
PROMPTS.md                # prompt history + candidate appendix prompts (redacted)
README.md                 # install, run, test, replay, limits
pyproject.toml            # pinned/locked dependencies as appropriate
.env.example              # names only; no secrets
intake_engine/
  schema.py               # versioned canonical contracts (contract owner)
  ingest.py               # validated bytes, page rendering, text, identity
  evidence.py             # evidence index, references, validation
  extract.py              # adapter protocol, normalized errors
  backends/               # independent candidate adapters
  verify.py               # pure evidence/business checks + derivation
  reconcile.py            # pure candidate linking and review projection
  route.py                # explicit severity rules
  review.py               # immutable correction events and recomputation
  export.py               # canonical JSON + review CSV + optional adapters
  pipeline.py             # selected strategy, explicit policy and dependencies
  cli.py                  # minimal end-to-end entrypoint
api.py                    # thin optional HTTP wrapper
web/                      # single review page; no JS build by default
eval/
  protocol.md             # frozen metrics, labels policy, thresholds
  manifest.example.json   # non-sensitive fixture structure
  run.py                  # run candidates or replay saved predictions
  score.py                # independent evaluator
  mutations.py            # deterministic/adversarial tests
  synthetic/              # independently generated, non-confidential inputs
experiments/
  proposals/              # pre-run hypotheses and stop criteria
  reports/                # results, failure analysis, reproduction commands
  registry.yaml           # experiment IDs/status/dependencies
  EXPERIMENT_TEMPLATE.md
tests/                   # contract, unit, integration and regression tests
```

Sensitive source files, labels, raw responses, artifacts and caches live outside the tracked repo or in ignored directories with restricted access. Example fixtures use only safe synthetic data. Separate private experiment storage can contain content only when authorized. Never put raw case exhibits or exact case-derived reconstructions into a public artifact.

Python is the proposed common language, Pydantic the proposed contract implementation, FastAPI and plain HTML/JS proposed presentation tools. Choose dependency versions after a small compatibility test; alternatives require a reason, not preference. Use simple adapters, not a plugin framework. No need for two hosting services or a UI framework.

## 4. Data contract (freeze before parallel implementation)

Contract owner publishes JSON Schema, sample synthetic payloads, canonical IDs, serialization rules and contract tests. Separate extraction output from verified/derived output so model adapters cannot write their own checks or approval decisions. Version incompatible changes and migrate centrally.

### 4.1 Source and evidence

- `SourceDocument`: source ID, SHA-256 of original bytes, filename (safe display form), MIME/type, byte size, page count, received/processed UTC timestamps, original-reference handle. Page records describe native text, image representation, dimensions and transformations. Exact byte hash detects repeated uploads; it is not a semantic duplicate detector.
- `EvidenceSpan`: stable ID within source and perception run; page, text line/character offsets or original-page polygon/bounding box; exact transcribed text when available; producer (native text, OCR engine/version, human or VLM), raw engine confidence if actually supplied, representation ID and coordinate transform. Record what is missing. Native text and OCR tokens are not unquestionable ground truth. OCR token confidence measures transcription, not business meaning; never present it as calibrated field correctness.
- Text ingestion assigns line IDs; native PDF extraction retains page and layout/coordinates where feasible; OCR assigns span IDs and preserves original geometry. VLM-only paths may provide page/region and a model-reported quote, but it is `unconfirmed` until checked against independent evidence or human inspection. No invented exact coordinates. Preprocessing outputs are immutable derived representations, never replacements for original bytes.

### 4.2 Fields and records

Every material extracted value uses a typed `Field[T]`: value or null, observation status (`read`, `unreadable`, `absent`, `unknown`), evidence refs, raw text if present, evidence support (`anchored`, `model_reported`, `unsupported`, `not_applicable`), extractor ID and normalization metadata. `unknown` means cannot decide whether absent or unreadable. Model outputs only observation statuses. A separate resolved value records `observed`, `derived`, or `human_corrected`, plus origin refs/formula or correction event ID. Keep original observation, even when resolution changes. No numeric model self-confidence used as a probability; raw telemetry can be logged separately.

Example (synthetic, not a benchmark result):

```json
{"total": {"observation": {"value": null, "status": "unreadable", "evidence_refs": ["p1-r8"], "support": "model_reported"}, "resolution": {"value": "35.87", "origin": "derived", "formula_id": "subtotal_plus_tax", "input_field_ids": ["subtotal", "tax"]}}}
```

`DocumentResult`: source metadata; document type (`receipt`, `invoice`, `bank_statement`, `email_receipt`, `unknown`); email envelope/sender/recipient/subject when applicable, records[], run metadata, diagnostics and extraction errors. Do not strip the email wrapper before preserving source and entity context.

`SourceRecord`: stable ID, type (`receipt`, `invoice`, `bank_line`), merchant/payee, document/transaction date and original date text, due date, terms, document reference, line items (description, amount, optional quantity, unit price, tax/discount if applicable), subtotal, tax, discounts/fees/tips/shipping when explicitly represented, total, amount due vs amount paid if available, currency, payment method (`cash`, `card`, `transfer`, `other`, `unknown`), last4, tendered/change, bank description, signed bank amount and posting date, account ID, bill-to, guest/payer/sender/account owner when evidenced. Use type-specific required field sets and applicability definitions. Do not make missing optional fields count as extraction failures. Do not infer an account owner or client from a matching merchant or card suffix.

`CheckResult`: ID, applicability, status (`pass`, `fail`, `unverifiable`, `not_applicable`), inputs, observed/expected values, severity, explanation, rule/config version. `Flag`: code, severity (`info`, `review`, `blocking`), evidence, affected records/fields and actionable explanation. `MatchLink`: two source record IDs, evidence/features, score, competing candidates, policy version, status (`proposed`, `ambiguous`, `confirmed`, `rejected`). Algorithmic proposals are not human confirmations. `ReviewEntry`: projection ID, linked source IDs, signed amount, dates, account/entity if known, routing, review state and posting eligibility (false by default). `CorrectionEvent`: old/new value, reason, actor/session label, UTC timestamp, source/field IDs and policy version.

All money is `Decimal` from strings, serialized as decimal strings. USD cent tolerance configurable, starting at $0.01 for arithmetic, not for cross-currency comparison. No implicit currency conversions. ISO dates only when supported by explicit date or documented context; ambiguous dates remain flagged. Keep document date and posting date separate. Bank amounts signed; outflows negative in cash review projection. Document totals preserve their source meaning. Unknown values are null, not zero. Schema validators enforce shape and type, not financial consistency.

## 5. Core interfaces and runtime flow

```python
# Illustrative contracts; contract owner freezes actual signatures.
ingest(raw_bytes, metadata, policy) -> SourceDocument
perceive(source, config) -> EvidenceBundle
extract(source, evidence, config) -> ExtractionResult
verify(extraction, evidence, rules) -> VerifiedDocument
reconcile(verified_documents, rules) -> ReconciliationResult
apply_correction(state, correction_event, rules) -> ReviewState
export(review_state, format, policy) -> bytes
```

A direct VLM adapter can supply perception and interpretation together; no mandatory OCR call. The selected orchestrator invokes only required stages; batch reconciliation is separate from per-document extraction. Verification and reconciliation are pure functions (no network, no model calls, no clock-dependent decisions). Inject timestamps/IDs at boundaries. A failure on one source becomes a typed error, not a lost file or a failed entire batch. Idempotent source identity, stable tie-breaking for report order, and deterministic results for fixed extraction/config. Model calls are not promised deterministic; record settings and cache actual runs.

## 6. Research program — parallel candidates, sequential decisions

A proposal must precede each trial (see `experiments/EXPERIMENT_TEMPLATE.md`). Use common labels, adapters, eval metrics and test budget. Candidate agents may iterate on development inputs only. They do not see final holdout or edit scorer/labels. Evaluator owns comparisons. Do not introduce every conceivable tool at once.

| ID | Trial and hypothesis | Required comparison / decision |
|---|---|---|
| E00 | Minimal direct model baseline; one structured extraction call per source, no business verification | Run raw baseline and unchanged predictions through verifier. Establish incremental value of checks without changing model. Compare naive extract-and-append review rows with reconciled projection. |
| E01 | Native text + direct VLM for scans/photos is an economical baseline | Compare native text vs page image vs both on PDFs where layout matters. Use one provider/model first. |
| E02 | OCR-first evidence + same semantic model gives stronger traceability | Start with one CPU OCR engine (RapidOCR or Tesseract candidate); retain lines/boxes. Model cites IDs. Compare with E01 on same inputs, including raw visual support and errors. Try a second OCR engine only if failure analysis justifies it. |
| E03 | Document conversion library preserves useful layout beyond simple OCR | Trial Docling or comparable library against native PDF + OCR evidence. Measure actual layout, extraction effect, startup, memory, setup friction and provenance. Keep only if incremental value. |
| E04 | Fully local extraction may be viable for privacy-restricted use | Try generic local OCR + lightweight semantic parser/model, or local VLM if hardware permits. Test clean and mixed layouts. Rules must be generic, not exhibit-specific. Record hardware, peak RSS, cold/warm latency, failure/abstention, model license and actual offline test. |
| E05 | Preprocessing improves difficult photos | Paired raw vs contrast/deskew/rotation variants, one change at a time. Measure errors fixed AND introduced. Keep original and transformations; image quality heuristics are diagnostics, not confidence. |
| E06 | Evidence checks and cross-pass disagreement predict errors beyond arithmetic | Ablate source anchoring, OCR confidence and disagreement signals individually. Measure additional wrong accepts caught, correct entries unnecessarily reviewed, extra cost. Two agreeing models can still be wrong. |
| E07 | A selective cascade earns its complexity | Only after E01–E06: compare best single strategy to per-modality routing or fallback using signals observable at runtime. Tune trigger on dev/calibration only; assess same batch and actual total calls. Do not use oracle labels for routing. |
| E08 | Conservative reconciliation lowers double-entry risk without false links | Compare exact amount only, amount+merchant, then additional reference/date/card evidence; test ambiguity, unrelated same amount, many-to-one and ordering. Preserve source records. |
| E09 | Human review reduces end-to-end effort | Compare manual entry vs assisted review on counterbalanced independent batches; time correction, review, export and rework, score final errors. Author-only study is illustrative, not customer validation. |

E00/E01/E02 and deterministic engine are first priorities. E03/E04/E05 are bounded alternative probes, E06/E07 contingent on findings. E08/E09 test the system, not vendor choice. Additional models/providers, local PII redaction, trained parsers or accounting API integration require a proposal and observed unmet need. No need to run all variants if an option is infeasible; record evidence and why. Cloud tests only on data cleared for transfer; otherwise use independent synthetic inputs and mark evaluation gap. Verify current API/SDK/library capabilities, pricing, data policies and licenses at experiment time; none assumed validated here.

### 6.1 Candidate selection policy

Before scoring, owner/evaluator freeze relative priorities and budget in `eval/protocol.md`. Proposed default: (1) eliminate unacceptable failure/privacy behavior; (2) minimize material silent errors and false accepted matches; (3) maximize correct review-free eligibility subject to (2); (4) improve evidence coverage and review time; (5) favor lower cost, latency and complexity among practically similar options. Report a Pareto table rather than hiding trade-offs behind a composite score. Example prototype gate: no known material wrong accepted results or false confirmed links on the acceptance suite and selected calibration tests, all seeded blocking conditions routed appropriately, no data-policy violations. A failure yields repair or narrower supported scope, not moving goalposts. Final holdout is opened only after selection. If holdout fails, publish failure; any subsequent tuning needs a new untouched holdout. Zero observed errors on a small set does not prove zero risk. Owner can choose a narrower, safer mode if evidence is inconclusive. Do not demand a hybrid if a single path wins.

## 7. Deterministic verification and derivation

Run only applicable checks; report coverage and why each unavailable check could not run. Check for valid evidence refs and exact/normalized value compatibility with independent spans. Text equality cannot establish the correct semantic role. Unsupported required fields go to review or exception. No invented quote for derived fields.

- `LINE_SUM`: sum of appropriate complete items equals stated subtotal; compare to total only if the representation supports all-inclusive amounts, no unexplained tax/charges and completeness is established. Do not sum a total row as an item.
- `TOTAL`: subtotal + explicitly applicable taxes/fees/tips/shipping − discounts = stated total, with defined sign conventions. Do not assume absent components are zero unless document structure supports it; log assumption. Distinguish balance due vs total vs paid.
- `CASH_CHANGE`: cash tendered − change = paid total for cash-only cases. `QTY_PRICE`: quantity × unit price vs line amount, accounting for documented discounts/rounding. `DUE_DATE`: invoice date + unambiguous terms; not all terms are simple Net N. `TAX_RATE`: optional soft plausibility signal only; no universal rate cap. `DATE_CONTEXT`: statement period, explicit dates, ambiguous locale; no invented year or current-year default. Bank balance arithmetic only when complete excerpt and balances support it.
- Derive only allowed formulas with clear meaning and sufficiently supported inputs. Initial allowlist: unreadable grand total from observed subtotal and tax/explicit adjustments, supported by independent line sum when complete. A derived total never retroactively makes its own equation a verified pass; preserve original `unverifiable` and report lost redundancy. Never overwrite a contradictory observed value. No general solver or speculative missing line-item inference.
- Required fields depend on type (e.g. bank posting date, signed amount, description; receipt date/merchant/total; invoice date/vendor/amount due or total with semantics). Currency required or an explicit documented batch assumption. Unknown account attribution blocks accounting posting but not source extraction. Absence/unreadability/unknown of required fields treated explicitly.

Routing: `exception` for material failed checks, hard flags or required data unresolved; `review` for derived fields, material unverified evidence, insufficient verification, soft anomalies or uncertain matches; `clean` for supported required fields and no unresolved material flags, with relevant checks passed. Zero applicable arithmetic checks is not a pass; require explicit alternative evidence policy for types such as bank rows or route to review. Informational flags do not independently downgrade. `clean` means candidate for fast human approval, not proven correct or automatically posted. Routing and human approval are separate states. Every correction preserves original observation and recomputes downstream checks, matches and worksheet; invalidate affected prior approvals.

## 8. Batch reconciliation and accounting semantics

Document-level output is immutable evidence, not a ledger. Invoice obligation and bank payment are distinct facts. Build a separate provisional cash-basis review worksheet; preserve both facts and link them. Unpaid invoices and unknown-payment receipts are pending/unresolved rather than asserted cash movements. No chart-of-accounts or actual tax treatment inference. No automatic entity assignment or cross-client matching; partition by known account/client scope, and send unresolved ownership to review.

Initial candidate filter: compatible record types/direction/currency, exact amount, configurable date window (starting 14 days), not explicitly cash-paid; ambiguous/missing dates may be proposed but not accepted as clean. Amount alone never enough. Score supporting normalized merchant (RapidFuzz candidate), reference, date proximity and card suffix where both present; card last4 is weak evidence, not a unique ID. Merchant suffix stripping is generic and versioned. Reference comparison uses token boundaries/normalized IDs. No vendor-specific exceptions. Tune threshold and runner-up margin on development/calibration; require mutual-best/unique support at both endpoints or leave unresolved. Deterministic batch-level matching; no arbitrary tie choice, no dependence on input order. Start one-to-one; split payments, credits, refunds, transfers, multi-currency and partial payments go to review if unsupported. Preserve rejected candidates and reasons.

Flags include bank-before-document (not inherently impossible), long posting gap (starting >7 days, soft), unmatched noncash/unknown payment, cash no bank match expected (info), bank-only no supporting document (context-dependent), recognized bank fee (info when supported), entity attribution unclear, ambiguous link, duplicate exact source, unsupported accounting case. Review proposal may group matched source records into one provisional worksheet entry to avoid double-entry, but keep links reversible, exclude unresolved rows from any approved-only export, and distinguish proposed savings from confirmed avoidance. Do not assume a cash receipt belongs to a petty-cash account. Do not assume a deposit is revenue or a bill was paid merely from its amount.

## 9. Case acceptance and confidentiality

Keep confidential acceptance labels and document details in a private fixture manifest outside the tracked repository. Develop generic tests for inconsistent posting dates, invoice references, multi-row statements, cash change, noisy email, ambiguous attribution and unreadable amounts. Human owner validates exact acceptance labels privately. Do not hard-code expected row counts or links.

Mark each fixture original, reconstructed, synthetic or transformed; report separate results and distinguish reconstruction from source fidelity. Use independently created synthetic samples by default. No external transfer of confidential documents, labels or caches without owner authorization consistent with applicable restrictions. No public repo, no unlisted-as-private assumptions. Avoid full card/account numbers and secrets. Local-only mode must block outbound processing including fallback; model downloads are a separate setup step. Verify offline runs and disclose remaining security requirements. Bound file sizes/pages, validate content, sanitize HTML/filenames, treat document contents as untrusted data and never execute embedded content. Isolate temporary files, delete per policy. No live accounting writes.

## 10. Evaluation protocol

The evaluation lead owns a separate label store and scoring code. The human checks labels before candidate tuning. Previously examined fixtures are development/acceptance data, not independent test evidence. Collect representative independent documents or safe synthetic analogues: varying merchant, format, layout, tax/discount/tip, payment mode, multi-page PDFs, email noise, multiple bank rows, and deliberately unreadable fields. Label source facts and observable missingness separately from inferred or derived values. Record ambiguity and independent adjudication; never count an uncertain truth as a definite model error or success. Group by underlying document/transaction and vendor/template where feasible: all variants of a document and related batch sources stay in the same split. Use development for iteration, calibration for thresholds/selection, and a sealed holdout for final reporting. If only a handful of extra documents are available, report that limitation, not a broad performance claim. Aim initially for 20–40 independent inputs if practical, then expand coverage where findings are unstable; this is a planning target, not a fabricated dataset size.

### 10.1 Metrics and scoring

Define required fields, match tolerances, error materiality, evidence criteria and row alignment before comparison. Align predicted records to labeled records with a deterministic one-to-one scoring protocol independent of the tested reconciler; count missing, extra and duplicate records and line items, not only successfully returned fields. Required fields per type include explicit role semantics. Score readable-value exactness after frozen normalization, observation-status accuracy, correct derived value and labeling, and explicit unsupported assertions separately. Null is correct only where the label allows it. Never count a correct computed value as observed extraction success.

| Metric | Definition / denominator |
|---|---|
| Extraction accuracy | Correct labeled fields / scorable fields; per type, field and source origin; missing/extra records separately |
| Material silent errors | Wrong material values or missing/extra records that escape the relevant review/error pathway; report wrong review-free entries / all predicted review-free entries and count omitted source records not surfaced as a batch failure |
| Safe automation coverage | Correct review-free eligible records / all labeled eligible records (including missed records in denominator) |
| Review burden | Correct eligible records unnecessarily routed to review / all correct eligible records; flagged issues per record; distinguish truly ambiguous cases |
| Abstention | Correct unreadable/unknown detections, false reads of unreadable content, unnecessary abstentions |
| Evidence quality | Material read fields with independently supported value and correct semantic source / material read fields; audited localization separately from string agreement; derived lineage validity separately |
| Verification | Check availability and correctness, contradictions detected, false alarms; error classes checks cannot detect |
| Reconciliation | Correct proposed links / proposed links and / labeled linkable pairs; false or missed links; ambiguous/rejected counts; confirmed links separately if human review tested |
| Operational | Wall-clock latency by stage, cold/warm, median and range (p95 only with sufficient samples), peak RAM, actual calls/tokens, observed or calculated cost per document/page with pricing date and assumptions, error/timeout rates |
| Workflow | Time from source to acceptable output including review/correction/export, final correctness, number of edits; human-study setup and limitations |

Report raw counts and denominators, with percentages optional for sufficiently sized sets. Do not claim errors were prevented just because flags fired; compare labeled baseline mistakes with the flags that caught those mistakes. Do not compare a baseline with no routing to a selective system without reporting coverage. Baseline accepted-by-default assumption must be explicit. Distinguish potential duplicate amounts from confirmed double-entry avoided. Cost estimates include OCR/runtime/hosting assumptions and review labor, not just token fees. Cloud versus local privacy and setup burden are separate dimensions.

### 10.2 Reproducible runs

Freeze manifest IDs/hashes, split versions, scorer and rules commit, prompt hash, provider/model/version, decoding configuration, dependencies, hardware, policy, timestamp and run ID. Save raw prediction, normalized prediction, checks, usage, timings, failures and artifact references under access controls. Hash cache keys over source bytes + representation + model/config/prompt + schema version; mark live vs replay; no cache hits disguised as runtime measurements. Use same document bytes, schema and semantic prompt intent across comparable paths. For stochastic models, record seed if supported and repeat representative cases (e.g. three runs if budget permits); report variation rather than selecting best run. Disable hidden retries for first-pass accuracy; if testing production retries, log and charge every attempt. Report failures in denominators; don't drop failed calls. No benchmark tuning against the final holdout. Predeclare evaluation gate and what would change the decision in each trial.

### 10.3 Mutation and negative tests

Separate model tests (actual raw/altered documents) from pure verifier tests (structured mutations). Test single wrong digit, mismatched totals, coherent wrong subtotal/total that arithmetic may miss, wrong vendor with same amount, unsupported evidence pointer, missing required field, ambiguous locale, cash vs bank mismatch, duplicate byte hash, shuffled input order, unrelated identical-amount bank line, competing equal-score match, missing bank row, multi-page PDF, invalid/corrupted input, prompt injection inside email, service error, and correction invalidating a previous approval. Add independent adversarial cases from the red-team agent. Document expected nondetection as a limitation; do not force the verifier to catch impossible cases. Test both precision and false alarms. No adversarial transformation derived from final holdout may enter development.

## 11. Build and integration gates (no fixed calendar)

| Gate | Parallel work allowed | Exit condition |
|---|---|---|
| G0 — foundation | Coordinator + data/eval lead + contract owner | Private repo, policy, manifest/splits, benchmark rubric, schema/contract fixtures, CLI scaffold, dependency lock, owner-approved resource budget |
| G1 — baseline | Baseline agent; verifier and reconciliation agents work against frozen synthetic extraction fixtures | End-to-end single-doc JSON and batch baseline runs, raw baseline predictions saved, independent scorer smoke-tested |
| G2 — alternatives | OCR, direct VLM, local/document parser probes in isolated branches; evaluator compares | Candidate adapters pass contracts, comparable reports, negative results included, failure taxonomy and resource usage recorded |
| G3 — targeted improvement | Preprocessing/anchoring/disagreement/cascade only where justified; verification/reconciliation tests continue | Ablations show incremental value or rejection; calibration thresholds frozen; reviewer + owner select architecture |
| G4 — integrate | Integration/UI + core owners + red team | One selected default path, explicit optional modes, correction/recheck/reconcile/export, live and replay separated, integration tests and access controls |
| G5 — final evaluation | Independent evaluator runs sealed holdout; adversarial agent runs predeclared suite | Results reproducible, missed cases reported, blocking defects fixed only with fresh untouched holdout if retuning; known limitations documented |
| G6 — case delivery | Owner + business research agent + skeptical reviewer | Working reviewer demo, clean install/replay test, decision trace, no unsupported claims, two-page memo and appendix in author's voice |

Each gate ends with a runnable artifact and a checkpoint commit. Revisit a prior gate only for a documented question. At every gate ask: what is the simplest system that passes? Stop a branch when marginal benefit is unsupported, no new hypothesis exists, cost/resource budget is exhausted, or a hard constraint is violated. Maintain a baseline demo so an ambitious branch cannot destroy deliverability. No automatic promotion of a branch based on its author's own report. `AGENTS.md` specifies assignments and merge protocol.

## 12. Reviewer workflow and integration

Minimum UI: upload one or multiple authorized files, source preview (safe text/image), extracted fields with evidence/status and check explanations, batch proposed links with competing reasons, review/edit/approve with audit reason, export JSON and CSV. Show failed documents and unresolved rows. Distinguish raw model result, derived value, human correction, and confirmed link. Display known source vs approximate region honestly; do not promise clickable pixel highlighting for VLM-only outputs. Cached demo is labeled replay with original run metadata; never simulate live processing as measured. Single simple API service can serve static HTML; CLI works without UI. Optional local-only toggle if implemented and validated. No login system required in core; deployment access controls supplied at hosting boundary, or public demo uses safe synthetic data only. Live endpoint must have request limits and secrets server-side.

API proposed: `POST /v1/extract` returns one DocumentResult containing records[], `POST /v1/batch` returns document results + review projection, `POST /v1/review` takes explicit state and event and returns updated state; `GET /v1/demo` returns authorized replay fixture. Export JSON full lineage (restricted as needed), flat CSV for bookkeeper review, optionally approved-only export with clear semantics. CSV columns: entry ID, date and date type, document/posting dates, merchant/description, signed amount or blank if unresolved, currency, transaction kind, payment status, routing, review state, flags, source IDs, match IDs, and evidence handle. Escape formula-leading user strings in CSV and safely render HTML. Do not claim QuickBooks import compatibility until the exact product/version, transaction type, field mapping and import procedure are verified against current official documentation and tested using safe data. Bank import, bills, purchases and journals are distinct operations; don't synthesize debit/credit accounts or VendorRef IDs. Integration agent can propose a narrow adapter if useful; no live writes by default.

## 13. Commercial workstream (parallel, not an afterthought)

Commercial research should compare small bookkeeping firms, solo practitioners and larger firms with existing intake software. Treat segmentation, recurring pain, willingness to pay, switching friction and auditability as hypotheses to validate. Verify actual market analogues and primary-source counts, pricing and import facts. Use public information only; no confidential details in search queries.

Separate broad accounting-software spend from addressable intake spend and obtainable revenue scenario. Do not treat hypothetical adoption or pricing as established market evidence. Build sensitivity cases with supported assumptions; flag unknowns. Compare incremental review burden, deployment friction, price and sales cycle for alternative wedges. Use measured prototype data to inform a transparent per-customer ROI model (document volume × time saved × loaded labor cost, less subscription, setup and rework); author timing isn't customer validation. Highest-priority next test candidate: whether exception-aware intake reduces total manual/rework cost relative to actual incumbent workflow while retaining acceptable accuracy, enough to justify switching and payment. Choose target segment and success threshold in final recommendation with evidence; propose a pilot, not a fictitious pilot result.

Maintain a memo skeleton from G0 and revise after experiment decisions. Appendix contains working link, run/replay instructions, limitations, selected metrics and up to three actual high-leverage prompts with the author's own descriptions of how/where/why GenAI was used. Preserve PROMPTS.md from first agent launch. Final claims must trace to actual runs, source exhibits or explicitly labeled assumptions. User should personally understand and defend each key trade-off.

## 14. Definition of done and decision discipline

- Clean environment setup and contract tests pass; documented supported inputs, error handling and dependencies.
- Baseline and selected candidate reproducible; metrics include coverage, silent errors, failures, evidence quality, cost/latency and matching; no cherry-picked outputs.
- Source evidence, derivations, proposed links and correction events can be inspected; original facts not destroyed; export usable without proprietary runtime UI.
- Default architecture justified by comparison, not novelty; rejected options and remaining risks documented. No claim of fully local execution, enterprise security, accounting correctness or import readiness without corresponding proof.
- Demo safe to share, replay accessible, instructions tested; no confidential data leakage, no keys committed. Memo aligned with prompt and evidence.
- Owner signs off on architecture and final claims. Agents may propose changes at any point via DECISIONS.md; contract changes require impact review and explicit approval before downstream adoption. `AGENTS.md` is the operating procedure; `EXPERIMENT_TEMPLATE.md` defines the minimum trial record.

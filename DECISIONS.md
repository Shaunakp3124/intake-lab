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

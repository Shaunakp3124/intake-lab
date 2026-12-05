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

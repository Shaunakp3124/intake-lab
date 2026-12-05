# TASKS.md — roster, operating rules and task board

Maintained by the coordinator. **Everything in this file is a proposal until the owner approves D007–D015 in `DECISIONS.md`.** Status values: `proposed`, `ready`, `running`, `in review`, `done`, `blocked`.

## 1. Roster

Roles are standing definitions, not long-lived sessions. Every task is a fresh delegated child that receives a written work packet and nothing else. Continuity lives in this file, `STATUS.md`, `LEARNINGS.md`, `DECISIONS.md` and Git history.

| Role (AGENTS.md §2) | Provider / model | Responsibilities | Active from |
|---|---|---|---|
| R0 Coordinator, contract owner | Claude Fable 5.2 (this thread) | `schema.py`, `extract.py` interface, `ingest.py`, `evidence.py`, shared dependencies, task packets, merges, gate reports | G0 |
| R1 Evaluator, data steward | ChatGPT via Codex driver, `gpt-6.2-sol`, reasoning high | `eval/protocol.md`, label schema, scorer and scorer tests, dev-pool fixture generator, independent scoring | G0 |
| R9 Adversarial reviewer | Antigravity, `gemini-4-hydrogen`, thought level high | Read-only challenge of the contract, protocol and every candidate report; mutation and negative test proposals | G0 |
| R5/R6 Verification, reconciliation, export | Claude Opus 5.5 | `verify.py`, `route.py`, `review.py`, `reconcile.py`, `export.py` against frozen synthetic extraction fixtures | G1 |
| R2/R3 Candidate builder | Claude Sonnet 5.5, one model for every competing adapter | `backends/direct.py` (E00/E01), `backends/ocr_semantic.py` (E02) from one coordinator-owned prompt intent | G1 / G2 |
| R4, R7, R8, R10 | Unassigned | Local/parser probes, targeted experiments, UI, commercial research | When their gate opens |
| Reserve | Cursor (Composer 2.5, Grok 4.7, Gemini 4 Neon) | Second opinion when two reviewers disagree, or when a provider is unavailable | As needed |
| Not used | OpenCode / OpenRouter | Paid per call. Off until the owner approves a budget. | — |

Why this split:
- The scorer (Codex) and the verifier (Claude) are written by different providers, so one misreading of the spec is less likely to appear in both the system and its grader.
- The reviewer (Gemini) authored neither.
- One builder model writes all competing adapters, so adapter quality is not mixed into the OCR-versus-VLM comparison (F17).
- Model choices within each provider are a first pick, not a measured ranking. `gpt-6.2-sol` was chosen as the first model the provider lists.

Concurrency cap: three delegated workers at once.

## 2. Worktrees and branches

- `main` is the integration branch. Only the coordinator commits to it. Every gate ends with a tagged checkpoint commit (`g0`, `g1`, ...).
- Each delegated task that writes files runs with `isolation: "worktree"`. T3 creates the checkout under `~/.t3/worktrees/intake-lab/<id>` on an auto-named `t3/<slug>` branch at the parent commit. The task board records task ID → branch → base SHA. Renaming T3 branches to `exp/e02`-style names is untested, so the board is the source of truth.
- The coordinator commits shared files before delegating, because worktrees do not see uncommitted edits.
- A work packet lists the paths the child may write. Anything outside that list in its diff is a reason to reject the branch.
- Children never merge, push, or touch `main`. The coordinator merges with `--no-ff` in dependency order after review, then reruns the tests.
- Failed and rejected branches are kept, not deleted.
- No remote exists. Nothing is pushed until the owner creates a private remote and says so.

## 3. Handoffs

1. **Packet.** The coordinator writes the task row below plus a brief: goal, files to read, allowed write paths, inputs, acceptance test, resource cap, report format (AGENTS.md §6), and a compliance footer (model, `git status --short`, commit SHA).
2. **Work.** The child commits to its own branch and returns the report as its final message.
3. **Record.** The coordinator verifies the diff against the allowed paths, logs the run in `STATUS.md`, and files findings in `LEARNINGS.md`.
4. **Review.** A different provider reviews the branch read-only (section 4).
5. **Decision.** The coordinator proposes keep, refine or reject in `DECISIONS.md`. The owner approves anything that touches the contract, protocol, data policy, spend or architecture.
6. **Merge.** Coordinator only.

## 4. Independent evaluation and review

- No agent scores or approves its own work. Author and reviewer are always on different providers.
- Contract changes: drafted by R0, challenged by R9, checked for scorability by R1, approved by the owner.
- Evaluation protocol: drafted by R1, challenged by R9, checked against the contract by R0, approved by the owner. Candidate builders cannot edit `eval/`.
- Candidate experiments: the builder saves raw predictions; R1 scores them with the frozen scorer; R9 challenges the report. The builder's own numbers are not the result.
- Scorer tests must prove it penalises omitted records, extra records, false clean entries and false links before any candidate is scored.
- Holdout: never on this machine in readable form (D011). The owner runs or supervises the final scoring.
- When two reviewers disagree, the coordinator records both positions in `LEARNINGS.md` and takes the question to the owner rather than picking silently.

## 5. Proposed canonical data contract (v0.1 draft shape)

Five layers, each written by exactly one party. Detail is for task G0-03; reasons are in `LEARNINGS.md` F01–F07.

| Layer | Written by | Contents |
|---|---|---|
| 1. Source | `ingest` | `SourceDocument` (content SHA-256, source ID per upload, MIME, size, pages, timestamps injected at the boundary) and immutable `PageRepresentation`s (native text, rendered image, each derived variant with its transform chain) |
| 2. Evidence | `perceive`, and adapters that perceive while extracting | `EvidenceItem`, a tagged union of `text_span`, `image_region` and `table_cell`, each with producer, run ID, representation ID, coordinate frame, optional verbatim text and optional raw engine confidence |
| 3. Extraction | adapters only | `ExtractionResult`: records whose fields are `Observation[T]` (value or null, status `read`/`unreadable`/`absent`/`unknown`, evidence refs, raw text, extractor ID), plus structural claims (item-list completeness, subtotal basis, adjustment sign and scope, payment state), any evidence the adapter produced, run metadata, typed errors. No `support`, no checks, no routing, no probabilities. |
| 4. Verification | `verify`, `route` | Per-field `support` and `Resolution` (`observed`/`derived`/`human_corrected`, formula ID, input field revisions), `CheckResult[]`, `Flag[]`, routing computed under a named routing policy |
| 5. Batch and review | `reconcile`, `review`, `export` | `MatchLink` (relation kind, features, competing candidates, status), `ReviewEntry` projection, `CorrectionEvent` and `ApprovalEvent` that name the record revision they expect |

Cross-cutting rules:
- Identity: content hash, source ID, run ID, record ID and record revision are five different things.
- Proposed links never hide a worksheet row; only confirmed links collapse rows (D009).
- Money is `Decimal` serialised as a string. Dates are ISO only when supported. Unknown is null, never zero.
- Every payload carries `schema_version`. Canonical JSON (sorted keys, UTF-8) is the hashing form.
- JSON Schema is exported from the Pydantic models and checked in. Contract tests round-trip synthetic payloads for every layer.
- The label contract is a separate schema owned by R1 (D010).

## 6. G0 sequence

| ID | Task | Owner | Depends on | Output | Status |
|---|---|---|---|---|---|
| G0-00 | Owner approves or amends D007–D015 and answers Q1–Q6 | Owner | — | Decisions recorded | **blocked on owner** |
| G0-01 | Commit shared memory files; checkpoint | R0 | G0-00 | Base commit for all worktrees | proposed |
| G0-02 | Python 3.12 virtualenv, `pyproject.toml`, lockfile, `.env.example`, `ruff` and `pytest` config. Small compatibility test of pinned versions. | R0 | G0-01, D014 | `pytest` runs on an empty package | proposed |
| G0-03 | Contract v0.1 draft: `intake_engine/schema.py`, exported JSON Schema, synthetic payloads per layer, contract tests | R0 | G0-02, D008, D009 | Schema smoke test passes | proposed |
| G0-04 | Evaluation protocol v0.1: `eval/protocol.md`, label schema, metric denominators, failure taxonomy, split rules, scorer skeleton with penalty tests | R1 (worktree) | G0-03 draft, D010, D012 | Scorer tests pass on synthetic predictions | proposed |
| G0-05 | Adversarial review of contract v0.1: can it express a fixed list of hard synthetic cases without losing information? | R9 (read-only) | G0-03 draft | Findings report | proposed |
| G0-06 | Revise contract and protocol from G0-04 and G0-05; cross-check that every metric is computable from the contract | R0 with R1 | G0-04, G0-05 | Freeze proposal | proposed |
| G0-07 | Owner approves contract v0.1 and protocol v0.1; tag | Owner, R0 | G0-06 | Tag `contract-v0.1` | proposed |
| G0-08 | Dev-pool synthetic fixture generator design and a first handful of fixtures; manifest example | R1 (worktree) | G0-07, D011 | `eval/synthetic/` plus manifest | proposed |
| G0-09 | Holdout custody set up by the owner | Owner | D011 | Holdout exists somewhere agents cannot read | proposed |
| G0-10 | CLI scaffold (`intake validate`, `intake schema`), experiment registry, G1 work packets | R0 | G0-07 | Runnable CLI smoke test | proposed |
| G0-11 | G0 exit review against SPEC §11; tag `g0` | R0, owner | all above | Gate report | proposed |

G0-04 and G0-05 run in parallel (two workers). G0-08 and G0-10 run in parallel. Nothing in G0 calls a model for application inference.

## 7. Questions only the owner can answer

- **Q1. Data clearance.** Are any real case documents cleared for cloud model APIs, or is every cloud test synthetic-only? The default assumed here is synthetic-only.
- **Q2. Risk and usefulness thresholds.** What is the smallest review-free coverage worth having, and how many material silent errors on the acceptance suite are tolerable (the spec's example gate is zero)? How large a difference between two candidates is "practically similar"?
- **Q3. Application inference.** Which provider and which budget cap for E00–E02: OpenRouter, a direct provider API key, or local models only?
- **Q4. Link scenarios.** Which payment and link cases must the prototype support, and which may it send to review (split payments, refunds, partial payments)?
- **Q5. Benchmark size and your time.** Roughly 50–60 synthetic documents is the proposed target (30–40 dev/calibration, 15–20 holdout). Label review is your time. Is that realistic?
- **Q6. Evidence in the reviewer UI.** Is page plus quoted snippet acceptable, or is a highlighted region on the page required?

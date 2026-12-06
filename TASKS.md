# TASKS.md — roster, operating rules and task board

Maintained by the coordinator. The roster and rules in sections 1–4 were approved by the owner on 2026-12-05 (D007, with the amendment that every competing adapter gets an independent cross-provider review). Section 5 is superseded by `intake_engine/schema.py`. Status values: `proposed`, `ready`, `running`, `in review`, `done`, `blocked`.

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
- Published to a public GitHub repository on 2026-12-06 at the owner's instruction (D085). Before that date nothing was pushed.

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

**Kept as the original proposal. The current text is contract v0.1.0-rc2 in `intake_engine/schema.py`, with exported JSON Schema and examples in `contracts/v0.1/`.**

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

State at the contract and protocol freeze checkpoint, 2026-12-05. Branch names are T3's auto-generated ones.

| ID | Task | Owner | Output | Status |
|---|---|---|---|---|
| G0-00 | Owner decisions on D007–D015 and Q1–Q6 | Owner | D007–D022 in `DECISIONS.md` | done |
| G0-01 | Commit shared memory files | R0 | `34a8d4b` | done |
| G0-02 | Python 3.12 virtualenv, `pyproject.toml`, hashed lockfile, `scripts/bootstrap.sh`, `ruff` and `pytest` config | R0 | `0061f56`. Bootstrap and full test run repeated in a clean clone | done |
| G0-03 | Contract draft: `intake_engine/schema.py`, exported JSON Schema, 12 synthetic example payloads, contract tests | R0 | Draft `0061f56`, rc1 `05a045c`, rc2 `9ad07cf`. 127 contract tests | done; awaiting freeze (G0-07) |
| G0-04 | Evaluation protocol, label schema, scorer and scorer tests | R1, branch `t3/g0-04-eval-protocol-scorer-1` | Merged `24b2a29`. First run failed with a provider error and was restarted | done |
| G0-05 | Adversarial review of the contract draft | R9, read-only | 12 findings (R9-01 to R9-12), "not safe to freeze". Most fixed in rc1; the exceptions and reasons are in `LEARNINGS.md` | done |
| G0-06a | Independent review of the protocol and scorer | R9, read-only | 9 findings (E-01 to E-09), "not safe to freeze as-is" | done |
| G0-06b | Revision of the protocol and scorer against G0-06a | R1, branch `t3/g0-06b-eval-protocol-revision` | Merged `1847a2e`. 40 evaluator tests | done |
| G0-06c | Independent re-check of the G0-06b revision | R9, read-only | 6 of 9 earlier findings closed, 3 partly; RC-1 to RC-7 new | done |
| G0-06d | One targeted correction round for RC-1 to RC-7 | R1, branch `t3/g0-06d-eval-fix-round` | Merged `a9d2cd2`. 56 evaluator tests, 183 in total. Coordinator reran its reproductions | done |
| G0-07 | Owner approves the checkpoint; coordinator tags `contract-v0.1`, `protocol-v0.1` and `g0` | Owner, R0 | Provisional freeze (D046) | **waiting for owner — this checkpoint** |
| G0-08 to G0-11 | Replaced by the G1 plan in section 8 (owner directive D048). The 60-document generator, the sealed holdout and the private remote move to the backlog or to owner questions | — | — | superseded |

Nothing in G0 has called a model for application inference. Spend to date: $0.00.

## 7. Questions only the owner can answer

Q1–Q6 from the kickoff were answered on 2026-12-05 (D016–D021). The current owner questions are in the G0 checkpoint report and marked "Owner question" in `DECISIONS.md`.

## 8. G1 plan: first document through a working pipeline (D048)

Starts when the owner approves the G0 checkpoint. One review and one correction round per task (AGENTS.md §7). No paid call until the owner authorizes it.

| ID | Task | Owner | Depends on | Done when |
|---|---|---|---|---|
| G1-01 | Smoke dataset: about 10 synthetic documents (receipts, an invoice, a bank statement excerpt, one degraded photo, one ambiguous case) rendered to PDF and PNG with generated labels. Development only | R1 (Codex), worktree | checkpoint approval | Labels load in `eval.labels`; coordinator opens every rendered page |
| G1-02 | Ingest and model client: page rendering to `SourceDocument`, representation store, OpenRouter client with spend ledger, hard stop at the cap, record and replay cache, no hidden retries | R0 | checkpoint approval | Tests pass against a fake transport; a replay run makes zero network calls |
| G1-03 | OCR evidence producer: one local OCR engine producing an `EvidenceBundle` of text spans with boxes | R0 | G1-02 | Bundle validates; spans visible on a rendered overlay |
| G1-04 | Three adapters from one prompt intent: A images, B OCR text and spans, C both | R2/R3 (Claude Sonnet 5.5), worktree; reviewed by another provider | G1-02, G1-03 | Each returns a valid `ExtractionResult` from a recorded or fake response |
| G1-05 | Run harness: document × arm → raw response, `ExtractionResult`, pass-through `VerifiedDocument`, score report | R0 | G1-04 | `intake run --replay` reproduces a stored run |
| G1-06 | **Paid pilot (needs owner authorization and key):** 3 documents × 3 arms, then the full smoke set | R0 | G1-01, G1-05, owner | Actual cost recorded; outputs scored |
| G1-07 | Read the failures; write the first experiment report; propose what to change | R0, R1 scores | G1-06 | Report with counts and example failures |

G1-01, G1-02 and G1-03 are independent and run in parallel. The verifier and reconciler (R5/R6) start after G1-07 shows what the extractors actually return.

## 9. Deferred-issues backlog

Not blocking G1 under the definition in AGENTS.md §7. Revisit when an experiment shows the issue matters.

| Item | Class | Trigger to revisit |
|---|---|---|
| Routing-dependent metrics (wrong accepted, safe coverage) need a verifier; none exists | Important | After G1-07; R5 builds `verify.py` and `route.py` |
| Scorer does not score line items, adjustments, evidence grounding, check correctness or failure layers (20 metric groups reported as unavailable) | Important | When first results show which of them decide between arms |
| Sealed holdout and its custody (D041) | Cancelled (D065) | — |
| Full 60-document benchmark and quotas (D040) | Cancelled (D065) | — |
| No private remote; all work is on one disk | Important | Owner question |
| Adapter interface in `extract.py` has never been implemented against | Important | G1-04 will exercise it; change it then if needed |
| Tied alignments and indeterminate link proposals need human adjudication | Deferred | If ties appear in real runs; then consider occurrence locators (D033) |
| Split tender amounts per method; statements covering several accounts; correcting the document type; coordinate mapping for derived images (D032) | Deferred | A real document needs one |
| `email_receipt` as a separate document type (D031) | Deferred | Benchmark expansion |
| Per-attempt telemetry and routing completeness in the contract (D033) | Deferred | Harness run log covers them |
| Margin table for splits larger than 30/12/18; p95 latency; E09 review study | Deferred | Benchmark expansion or memo |

## 10. Current priorities (scope override, D063–D066)

Supersedes the remaining G1 plan in §8 and the benchmark and holdout items in §9.

| # | Task | Owner | State |
|---|---|---|---|
| P1 | Pipeline and harness; four approaches on the six case documents; read every failure | Coordinator | Done (`experiments/reports/E01-case-approach-comparison.md`) |
| P2 | Merge verifier and router (G1-05), reconciliation, review and export (G1-06) | Coordinator | Done |
| P3 | Verifier correction (P3a) and reconciler correction (P3b) from real output | Claude Opus workers | Done, merged |
| P4 | Select the architecture and model from measured results; record in `DECISIONS.md` | Coordinator | Done (D070, D071) |
| P5 | Batch API and reviewer UI: upload, process, fields beside source, checks and flags, relationships, corrections with history, JSON and CSV export, synthetic demo mode | Claude Opus worker | Done, merged `5c123e1` |
| P6 | Independent review, one correction each. Financial path (P6a, Codex): nine findings, all fixed. Application (P8b, Gemini; a first attempt with Codex was refused by its provider's content filter): six findings, all fixed | Reviewers | Done |
| P6b | Re-verify and re-route after a human correction; a pending link blocks posting (P7 worker). Found from the G1-06 report: a corrected record stayed an exception for ever | Claude Opus worker | Done, merged `2d17569` |
| P7 | End-to-end run on the six documents; targeted regression tests for real bugs | Coordinator | Done: live batch through the application, acceptance check passes, three bugs fixed with regression tests |
| P8 | Reports and delivery documents: results, architecture decision, limitations, run commands, interview guide, `OVERNIGHT_REPORT.md` | Coordinator | Done; `OVERNIGHT_REPORT.md` refreshed after the application review |

Backlog added from worker reports (not blocking the six-document prototype):

| Item | Class | Trigger to revisit |
|---|---|---|
| A reviewer cannot add a record to a source that extracted none, cannot create a link the system did not propose, and cannot correct statement-level fields or the document type (contract v0.1.0) | Important | Next contract version |
| `ReviewState` does not store source file names or the matching configuration | Deferred | Next contract version |
| Invoice stated as an amount due with no total: line items against the amount due is not checked | Important | A second invoice of that form |
| Recurring same-amount charges at one merchant become ambiguous under the 45-day outer limit | Deferred | A batch with recurring charges |
| The batch currency can be declared only before the first review action; changing it later would need the review events replayed on the re-verified state | Important | First reviewer who needs it |
| After a correction: a date-order or missing-year flag is not rebuilt without evidence; `route.py` reads the required invoice amount field from the original extraction; a corrected sales currency under a declared batch currency reports its currency check as unverifiable | Deferred | A reviewer hits one |
| The reviewer page was exercised in a headless browser with a fake model client (by its builder) and through the API with real responses (by the coordinator); nobody has timed a person using it | Important | Before any claim about review effort |
| English-only role and debit or credit keywords; decimal-comma amounts not recognised by the verifier | Deferred | A non-English or European document |


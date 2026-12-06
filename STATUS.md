# STATUS.md — current state of the project

Maintained by the coordinator. Updated at the end of every coordinator session. Facts only: what was run, what exists, what is blocked. Proposals live in `TASKS.md` and `DECISIONS.md`.

## Resume here (rewritten at every checkpoint)

**Mandate:** autonomous execution (D052–D058) under the scope override (D063–D066, `SPEC.md` §0). Goal: best working prototype for the six case documents, with results documented. Priorities: `TASKS.md` §10. Final report: `OVERNIGHT_REPORT.md`.

**State at 2026-12-05, about 21:00 local, commit `c651d61`:**

- Merged on `main`: synthetic smoke set, ingest and store, model client with spend ledger, OCR and native-text evidence, adapters, verifier and router, reconciliation, review, export. `intake_engine/pipeline.py` (single document and batch) and `experiments/harness.py` (run, score with re-verification and reconciliation). 603 tests pass.
- Selected (D070, D071): routed arm R with `openai/gpt-6.2-sol`. Prompt is v0.4.0.
- Case runs so far are under `private/runs/` (git-ignored). Counts: `DECISIONS.md` D071 and `LEARNINGS.md` L014–L020.

**Workers running (each in its own worktree; completion wakes the coordinator thread):**

| Task | Worker | Writes | Then |
|---|---|---|---|
| P3a verifier correction (five items) | Claude Opus 5.5 | `intake_engine/{verify,route}.py`, their tests | Path-check, merge, suite |
| P3b reconciler correction (date as scored feature, warnings, double counting) | Claude Opus 5.5 | `intake_engine/{reconcile,review,export}.py`, their tests | Path-check, merge, suite |
| P5 batch API and reviewer UI | Claude Opus 5.5 | `intake_engine/{api,service}.py`, `intake_engine/web/`, `tests/test_{api,service}.py` | Path-check, merge, set default model to Sol, package static files |

**Next steps, in order:**
1. Merge the three branches as they finish (scratchpad `merge.sh` pattern: allowed-path check, `--no-ff`, ruff, pytest).
2. Final runs with prompt v0.4.0 and the corrected verifier and reconciler: six case documents (arm R, Sol), synthetic smoke set. Score; check the three expected relationships in `private/case-v1/review/expected_findings.json` are surfaced with warnings and that no row is suppressed.
3. Record the synthetic demo responses (`python -m intake_engine.api record-demo`), start the app, upload the six documents, review, correct, export. Fix what breaks, with a regression test for each real bug.
4. One independent review of the integrated product (Codex or Gemini), one correction.
5. Write `experiments/reports/E01-case-approach-comparison.md` (counts only), README run commands, architecture summary, limitations, interview guide, `OVERNIGHT_REPORT.md` (12 sections in the mandate).

**Spend:** ledger $1.00 of $10.00 (`experiments/ledger.jsonl`). The ledger overstates: one timeout is booked at its full $0.10 reservation. Provider-reported usage was $0.50 when the ledger stood at $0.69. About $0.004 of schema probe calls were made outside the ledger.

**Do not:** push, add a remote, deploy, exceed the cap, put case content in Git, call any dataset a holdout, run `git stash` while an experiment is writing the ledger.

## Current gate

**G1 — first working extraction and controlled comparison.** G0 was approved by the owner on 2026-12-05. Contract v0.1.0-rc2 and evaluation protocol v0.1.0-rc2 exist as freeze candidates. Neither is frozen or tagged. There is no synthetic benchmark yet, no extraction adapter, no verifier, and no application inference has been run. No architecture has been selected. Spend: $0.00.

## Session log

### 2026-12-05 — G0 kickoff and orchestration smoke test (coordinator: Claude Fable 5.2 in T3 Code)

- Read SPEC.md, AGENTS.md, CLAUDE.md, DECISIONS.md, PROMPTS.md, START_HERE.md and experiments/EXPERIMENT_TEMPLATE.md in full.
- Inspected the environment (below).
- Delegated two read-only tasks to two different providers, each in its own Git worktree. Both completed and returned reports. Both worktrees and the main checkout were verified clean afterwards (`git status --short` empty, HEAD still `5328984`).
- Wrote `TASKS.md`, `STATUS.md`, `LEARNINGS.md`; appended proposed decisions D007–D015 to `DECISIONS.md` and three entries to `PROMPTS.md`. Nothing committed, nothing pushed.

| Run | Provider / model | Isolation | Branch | Outcome |
|---|---|---|---|---|
| Critical review of SPEC.md and AGENTS.md | ChatGPT (Codex driver) / `gpt-6.2-sol`, reasoning high | worktree | `t3/spec-agents-critical-review` | Completed. 6 blocking, 4 important, 1 minor finding. No files written. |
| Experiment-methodology proposals, OCR vs VLM | Antigravity / `gemini-4-hydrogen`, thought level high | worktree | `t3/ocr-vs-vlm-experiment-methodology` | Completed. 6 ranked proposals plus a draft E01-vs-E02 protocol. No files written. |

### 2026-12-05 — G0 foundation up to the freeze checkpoint (coordinator: Claude Fable 5.2 in T3 Code)

What exists on `main` (local only, no remote):

| Area | Files | Author |
|---|---|---|
| Environment | `pyproject.toml`, `requirements.lock` (16 hashed packages), `scripts/bootstrap.sh`, `.env.example` (names only) | Coordinator |
| Contract v0.1.0-rc2 | `intake_engine/schema.py`, `intake_engine/extract.py` (adapter interface draft), `intake_engine/cli.py`, `contracts/v0.1/schema/` (6 JSON Schemas), `contracts/v0.1/examples/` (12 payloads) | Coordinator |
| Contract tests | `tests/test_contract.py`, `tests/contract_examples.py` | Coordinator |
| Evaluation | `eval/protocol.md`, `eval/labels.py`, `eval/alignment.py`, `eval/metrics.py`, `eval/reconciliation.py`, `eval/score.py` | Evaluator (Codex) |
| Evaluation tests | `tests/eval/test_score.py`, `tests/eval/fixtures/` (5 hand-written label files) | Evaluator (Codex); two tests adapted by the coordinator at merge |
| Registry | `experiments/registry.yaml` (E00–E09, arms A/B/C, cap $10.00, spent $0.00, paid inference disabled) | Coordinator |

Test results observed at `a9d2cd2`:

| Command | Where | Result |
|---|---|---|
| `.venv/bin/python -m pytest` | main checkout | 183 passed |
| `.venv/bin/python -m pytest tests/test_contract.py` | main checkout | 127 passed |
| `.venv/bin/python -m pytest tests/eval` | main checkout | 56 passed |
| `./scripts/bootstrap.sh` then `.venv/bin/python -m pytest` | clean clone of `main` | bootstrap exit 0; 183 passed |
| `.venv/bin/ruff check .` and `.venv/bin/ruff format --check .` | main checkout | clean |
| `.venv/bin/python scripts/export_contracts.py` then `git status --short` | main checkout | no change: checked-in schemas and examples match the code |
| `intake validate extraction_result contracts/v0.1/examples/extraction_result.bank_three_lines.json` | clean clone | OK, exit 0 |

These tests exercise the contract and the scorer on hand-written synthetic payloads. They say nothing about extraction accuracy; no extractor exists.

Delegated runs:

| Task | Provider / model | Branch | Outcome |
|---|---|---|---|
| G0-05 contract review | Antigravity / `gemini-4-hydrogen` | read-only worktree | Completed. "Not safe to freeze"; 12 findings. Contract revised to rc1 |
| G0-04 evaluator | ChatGPT (Codex driver) / `gpt-6.2-sol` | `t3/g0-04-eval-protocol-scorer` | **Failed.** Provider returned `400 Bad Request` before any file was written |
| G0-04 evaluator, restarted | same | `t3/g0-04-eval-protocol-scorer-1` | Completed. Protocol, label schema, scorer, 16 tests. Merged `24b2a29` |
| G0-06a evaluator review | Antigravity / `gemini-4-hydrogen` | read-only worktree | Completed. "Not safe to freeze as-is"; 9 findings |
| G0-06b evaluator revision | ChatGPT (Codex driver) / `gpt-6.2-sol` | `t3/g0-06b-eval-protocol-revision` | Completed. 16-item brief; 40 tests. Merged `1847a2e` |
| G0-06c re-check of the revision | Antigravity / `gemini-4-hydrogen` | read-only worktree | Completed. 6 of 9 earlier findings closed, 3 partly closed; 3 new important and 3 minor findings (RC-1 to RC-7 in `LEARNINGS.md`). "Close, but fix two items before asking the owner to freeze" |
| G0-06d fix round | ChatGPT (Codex driver) / `gpt-6.2-sol` | `t3/g0-06d-eval-fix-round` | Completed. Six items, six commits, 16 new tests. Merged `a9d2cd2`. Coordinator read the diff and reran its own reproduction script: the label defects now raise, and the refuse-everything scenario reports 3 of 3 false source failures. No further review round (D047) |

Every merged branch was checked to touch only its allowed paths. `SPEC.md`, `AGENTS.md`, `START_HERE.md`, `CLAUDE.md` and `experiments/EXPERIMENT_TEMPLATE.md` are unchanged since the first commit.

## Environment (verified 2026-12-05)

| Item | Finding |
|---|---|
| Repo | Local checkout `intake-lab`, branch `main`, **no Git remote configured**. Nothing pushed |
| Machine | Apple M4, 10 cores, 24 GB RAM, about 124 GB free disk, macOS (Darwin 24.6) |
| Python | Project uses Homebrew `python3.12` (3.12.15) in `.venv`, installed from `requirements.lock` with hash checking: pydantic 2.14.4, pytest 8.4.2, ruff 0.17.6, jsonschema 4.26.0. System `python3` (3.9.6) is not used. |
| Not installed | Any OCR engine (Tesseract, RapidOCR), PDF libraries beyond Poppler, RapidFuzz, Docling, torch, Ollama, any model-provider SDK. The generator's proposed dependencies (ReportLab, Pillow, pypdfium2) are not installed and await approval (D042) |
| Installed helpers | Homebrew, Poppler (`pdftoppm` 25.06.0), Docker 29.3.1 (daemon running), Node/npm, `gh` |
| Secrets | No model-provider API keys in the shell environment. No `.env` file. |
| T3 delegation | Native `delegate_task` works, including cross-provider children and `isolation: "worktree"`. Worktrees land in `~/.t3/worktrees/intake-lab/<id>` on auto-named `t3/<slug>` branches at the parent commit. |
| Providers usable for delegation | ChatGPT via Codex driver (GPT-6.x models), Claude (Opus 5.5, Sonnet 5.5, Fable 5.2, Haiku 5.5), Cursor (Composer 2.5, Grok 4.7, Gemini 4 Neon, Claude models, more), Antigravity (Gemini 4 Hydrogen), OpenCode (OpenRouter catalogue, **paid, not used**) |
| Providers not usable | The second "Codex" instance (CLI binary not installed); one disabled Cursor instance; Grok, fx, Kiro, Muse, Pi (disabled) |

## Known limitations

1. **No read isolation.** Every delegated agent runs as the same macOS user with full file access. Worktrees separate edits, not reads. A sealed holdout cannot live anywhere this account can read (D011, D041).
2. **"Read-only" is by instruction.** Delegated children inherit full-access mode. Compliance is checked afterwards with `git status` and the branch diff, which cannot show reads or network calls.
3. **Uncommitted coordinator edits are invisible to worktree children.** Shared files are committed before delegation.
4. **Application inference is not provisioned.** No API key exists. No paid call has been made.
5. **No private remote.** SPEC §11 lists "private repo" as a G0 exit condition. Nothing has been pushed, by instruction.
6. **No benchmark data.** The only fixtures are five hand-written label files and twelve example payloads with invented hashes and no page images. The generator is designed in `eval/protocol.md` and not built.
7. **Much of the protocol is not automated.** The scorer covers top-level fields, record presence, routing and worksheet structure. Its report lists 20 metric groups as unavailable, including line items, evidence grounding, check correctness and the failure taxonomy (D044).
8. **The adapter interface is a draft.** `intake_engine/extract.py` has never been implemented against.
9. **The G0-06d fixes were verified by the coordinator, not by a second adversarial pass**, by owner directive (D047).

## Awaiting owner

Approval of the G0 checkpoint and answers to the owner questions in the checkpoint report (marked "Owner question" in `DECISIONS.md`). Then the G1 plan in `TASKS.md` §8 starts. Operating policy: AGENTS.md §7 (D047).

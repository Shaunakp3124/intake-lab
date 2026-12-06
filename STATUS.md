# STATUS.md — current state of the project

Maintained by the coordinator. Updated at the end of every coordinator session. Facts only: what was run, what exists, what is blocked. Proposals live in `TASKS.md` and `DECISIONS.md`.

## Resume here (rewritten at every checkpoint)

**Mandate:** autonomous execution (D052–D058) under the scope override (D063–D066, `SPEC.md` §0). Goal: best working prototype for the six case documents, with results documented. Priorities: `TASKS.md` §10. Final report: `OVERNIGHT_REPORT.md`.

**State at 2026-12-05, late evening local, after commit `2120bea`:**

- The prototype runs end to end. `python -m intake_engine.api serve` starts the local application; the synthetic demonstration replays recorded responses at no cost; a live batch needs `OPENROUTER_API_KEY` in `.env`.
- Merged on `main`: everything in the engine, the batch API and reviewer page (P5), re-verification after a correction (P7, rules `verify-0.3.0`, reconciliation policy `0.3.0`), and fixes for all nine findings of the independent financial-path review (`tests/test_review_findings.py`). 710 tests pass; ruff is clean.
- Selected (D070, D071): routed arm R with `openai/gpt-6.2-sol`, prompt v0.4.0. Six scored runs on the case documents: 40, 40, 39, 40, 39, 40 of 40 required fields (`private/runs/case-sol62-p3-r1`, `-r2`, `case-sol62-p4-r1` to `-r4`).
- The six case documents were processed through the application as one live batch ($0.087). The private acceptance check (`private/case-v1/check_batch.py --state`) passes on the application's stored state. A scripted reviewer walk-through (`private/app-run/walkthrough.py`) declared a currency, corrected an ambiguous date, confirmed one link, rejected one, approved five rows and downloaded both exports. Outputs are under `var/` and `private/app-run/` (git-ignored).
- Results: `experiments/reports/E01-case-approach-comparison.md`. Final report for the owner: `OVERNIGHT_REPORT.md`.

**Worker running:** P8b, independent review of the integrated application (Gemini, own worktree, no key, synthetic demo only). The first attempt (P8, Codex) failed at once: the provider's content filter refused the brief for its security-review wording; nothing was produced. It delivers failing tests in `tests/test_app_review_findings.py`. One correction round follows, by the coordinator.

**Next steps, in order:**
1. When P8 reports: cherry-pick its test file, fix what meets the blocking bar (AGENTS.md §7), record the rest in the backlog. No second review.
2. Refresh `OVERNIGHT_REPORT.md` sections 7 and 10 with the outcome.
3. Owner decisions listed in `OVERNIGHT_REPORT.md` section 11.

**Spend:** ledger $1.86 of $10.00 (`experiments/ledger.jsonl`); the provider reported $1.73 when last read. The ledger books one timed-out call at its full $0.10 reservation.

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

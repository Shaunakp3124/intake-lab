# STATUS.md — current state of the project

Maintained by the coordinator. Updated at the end of every coordinator session. Facts only: what was run, what exists, what is blocked. Proposals live in `TASKS.md` and `DECISIONS.md`.

## Current gate

**G0 — foundation. Not started.** Waiting on owner approval of the G0 plan (see "Awaiting owner" below). No code, schema, fixtures, experiments or application inference exist. No architecture has been selected.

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

## Environment (verified 2026-12-05)

| Item | Finding |
|---|---|
| Repo | Local checkout `intake-lab`, branch `main`, one commit `5328984`, **no Git remote configured** |
| Machine | Apple M4, 10 cores, 24 GB RAM, about 124 GB free disk, macOS (Darwin 24.6) |
| Python | System `python3` is 3.9.6 (Command Line Tools) with pydantic 2.11.7, pytest 8.4.1, numpy 1.26.4, pandas 2.2.0, Pillow 11.3.0, httpx 0.27.0 in the user site. Homebrew `python3.12` is 3.12.15 with `venv` but no third-party packages. |
| Not installed | `uv`, `ruff`, `mypy`, Tesseract, RapidOCR, PyMuPDF, pdfplumber, pypdf, RapidFuzz, Docling, torch, Ollama, any model-provider SDK (openai, anthropic, google-genai) |
| Installed helpers | Homebrew, Poppler (`pdftoppm` 25.06.0), Docker 29.3.1 (daemon running), Node/npm, `gh` |
| Secrets | No model-provider API keys in the shell environment. No `.env` file. |
| T3 delegation | Native `delegate_task` works, including cross-provider children and `isolation: "worktree"`. Worktrees land in `~/.t3/worktrees/intake-lab/<id>` on auto-named `t3/<slug>` branches at the parent commit. |
| Providers usable for delegation | ChatGPT via Codex driver (GPT-6.x models), Claude (Opus 5.5, Sonnet 5.5, Fable 5.2, Haiku 5.5), Cursor (Composer 2.5, Grok 4.7, Gemini 4 Neon, Claude models, more), Antigravity (Gemini 4 Hydrogen), OpenCode (OpenRouter catalogue, **paid, not used**) |
| Providers not usable | The second "Codex" instance (CLI binary not installed); one disabled Cursor instance; Grok, fx, Kiro, Muse, Pi (disabled) |

## Known limitations

1. **No read isolation.** Every delegated agent runs as the same macOS user with full file access. Worktrees separate edits, not reads. A sealed holdout cannot live anywhere this user account can read. See D011.
2. **"Read-only" is by instruction.** Delegated children inherit full-access mode. Compliance was checked after the fact with `git status`, which cannot show reads or network calls.
3. **Uncommitted coordinator edits are invisible to worktree children.** A child's worktree starts from the parent commit. Shared files must be committed before delegation.
4. **Application inference is not provisioned.** The connected subscriptions drive coding agents. Running E00 or any other extraction trial needs a model API key and an approved budget, or a local model. Neither exists yet.
5. **No private remote.** SPEC §11 lists "private repo" as a G0 exit condition. Nothing has been pushed, by instruction.
6. **No data.** There are no fixtures, labels or manifests, synthetic or otherwise.

## Awaiting owner

Approval or amendment of proposed decisions D007–D015 in `DECISIONS.md`, and answers to the owner questions at the end of `TASKS.md`. G0 work starts only after that.

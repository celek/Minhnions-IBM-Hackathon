# AGENTS.md

This file provides guidance to agents when working with code in this repository.

Bob Logbook: Python 3 **stdlib-only** CLI + Bob hook wrapper (`bob-log-hook.py`) + single-file `viewer.html`. No pip, no build, no linter config.
`bob_log.py` is only an entry point (name/location are referenced by users' settings and by the hook, do not move or rename it). Code is in `bob_logbook/`: `gitstore` (plumbing, no printing), `commands`, `export`, `server`, `configure`, `cli`. Dependencies point one way: `cli` -> others -> `gitstore`.

## Commands
- Run all tests: `python3 test_bob_log.py`
- Single test: `python3 -m unittest test_bob_log.TestBobLog.test_append_accumulates -v`
- Serve viewer: `python3 bob_log.py serve [--port N]` (default `localhost:4242`)
- `test-bob-log.sh` is STALE (targets a nonexistent `bob-log.sh` / old `add` command) — do not use or fix it as the test suite.

## Critical gotchas
- `.bob/` is gitignored, so `.bob/settings.json` (hook config, described in README) is local-only and not in the repo. `.bob/skills/bob-log/SKILL.md` is likewise untracked.
- Shadow branch `bob-context` is an orphan branch written ONLY via git plumbing (`hash-object` → `mktree` → `commit-tree` → `update-ref`). Never `git checkout` it or use worktrees; the working tree must stay untouched.
- All git calls go through `_git()` in `bob_logbook/gitstore.py` (adds `-c core.autocrlf=false`, binary stdin/stdout, decodes manually) and run in `gitstore.REPO_DIR` (set by `-C` / `$BOB_LOG_REPO`). In-process tests set `gitstore.REPO_DIR` to a temp repo, so a git call that bypasses `_git` would hit the real cwd repo. Import helpers with `from .gitstore import ...` inside the package; tests import `commands`, `gitstore`, `server` from `bob_logbook`.
- Any test that starts `serve` must pass `--no-open` or it opens a real browser tab.
- `_check_path()` enforces a flat layout: root files and `chat/<file>` only. No other subdirectories, no absolute paths, no `..`.
- Tests call `cmd_*` functions directly with `types.SimpleNamespace` args (see `_make_ns`), not via argparse. New subcommands need a `cmd_*`, a parser in `build_parser()` and an entry in `HANDLERS` (all in `bob_logbook/cli.py`).
- `configure` merges hooks into `<repo>/.bob/settings.json`: Bob's format is `{"hooks": {"<Event>": [{"hooks": [{"type": "command", "command": ...}]}]}}` (NOT a flat array); it never overwrites unparseable or unexpected files. The hook is idempotent by looking for `bob-log-hook.py` in existing commands. Hook opt-out of pushing is the `--no-push` argument on the hook command.
- `bob-log-hook.py` must NEVER print to stdout: `UserPromptSubmit` stdout is injected into the model context. Diagnostics go to stderr; failures exit 0 (fail open, never block Bob). Push of `bob-context` to origin is detached fire-and-forget.
- Chat entry format (`## Entry-NNN - <type>` + `**Key:**` lines + `---`) is parsed by regexes in `viewer.html`; changing `format_entry()` in the hook requires updating the viewer parser (`**Key:**` has the colon INSIDE the bold).
- Use `append`, never `write`, for `chat/*.md` (write overwrites).
- Author = `$USER` env var; log file is `chat/$USER.md`.
- `export-json` payload shape (`exported_at`, `branch`, `files`, `history`) is the contract with `viewer.html`.
- `CONTEXT.md` is append-only: add new entries at the bottom, mark changes `[SUPERSEDES entry-NNN]`.

## Style (observed)
- Python 3 with type hints on signatures, module/function docstrings, `_underscore` prefix for private helpers, `cmd_<name>` for subcommand handlers, constants UPPER_CASE (`BRANCH`).
- Errors: helpers raise `ValueError` (bad path) / `RuntimeError` (git failure); CLI prints `Error: ...` to stderr and exits non-zero.

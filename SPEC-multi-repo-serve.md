# SPEC: choosing the repo for `serve`, and serving multiple repos

Status: Option A, `stop`, T1, T2, T4, T5, T7 and T8 are implemented on branch `feat/repo-flag`. Still open: T3
(Bob team), T6 (global hooks) and the multi-repo server (Option B). Written after debugging "server shows nothing" on 2026-11-27.

## 0. To do (from the review of `START_HERE.md`)

Goal: a simple setup script that automates the four steps in `START_HERE.md`.

| # | Change | Decision / details | Status |
|---|---|---|---|
| T1 | `init` warns when the branch already exists | Warning on **stderr**, no changes made, **exit 0**. | done |
| T2 | `serve` opens the browser | **Default on, opt-out with `--no-open`.** Uses `webbrowser.open`; if no browser is available it prints the URL instead. | done |
| T3 | Can Bob reload hooks without a new session? | Owner is asking the Bob team. Docs say `/hooks` refreshes when settings change on disk but not that a running session starts firing new hooks. Test: edit `.bob/settings.json` mid-session, send a prompt, see if `chat/<you>.md` grows. `START_HERE.md` tells users to check `/hooks` first. | waiting on Bob team (START_HERE wording stays: check `/hooks`, else new session) |
| T4 | `configure` subcommand | `python3 bob_log.py -C YOUR_REPO configure [--no-push] [--serve]`. **Per-repo first** (writes `YOUR_REPO/.bob/settings.json`; global hooks are later, see T6). Steps: (1) `init` if the branch is missing; (2) **merge** our two hooks into the existing settings, never overwriting other settings, skipping any event that already has a hook running `bob-log-hook.py`; write a `.bak` first; if the file is not valid JSON, change nothing and print the snippet to add; (3) use the full path of the running Python and quote paths in the hook command; (4) check the folder is trusted (`~/.bob/trustedFolders.json`) and warn if not, never edit trust; (5) if the repo has an `origin`, check credentials with a non-interactive `git ls-remote` and warn that pushes will fail (suggest `--no-push`); (6) print the "run `/hooks`, else start a new session" instruction (T3); (7) **start the viewer only with `--serve` (opt-in)**. No GitHub token is needed or accepted; git uses its own credentials. | done |
| T5 | Hook push | **Default: push to `origin` if the repo has one** (unchanged). **Opt-out: add `--no-push` to the hook command** in `settings.json`. The setup script should offer the flag. | done |
| T6 | Global hooks (one config for every repo) | See "T6: how to do it" below. | to decide |
| T8 | Split `bob_log.py` into a package | See section 8. Pure refactor, no behaviour change, done before T4. | done |
| T7 | Docs | `START_HERE.md`, `COMMANDS.md`, `README.md`, `AGENTS.md` updated for T1, T2, T4, T5, T8. | done |

### T6: how to do it
No Bob source needed; the docs cover it. Put the same `hooks` block in the **global** settings file instead of
each repo's `.bob/settings.json`. Per the docs the global file is `~/.bob/settings/settings.json`
(the `settings/` folder is part of the path; this is not the `~/.bob/settings.json` file on this machine, so
confirm which one the installed Bob reads). Global hooks always run in every workspace, and they are not
subject to folder trust.

Why it works for us: Bob runs the hook with the project as its working directory, so `bob-log-hook.py` writes to
that project's `bob-context`, whichever repo it is.

Things to decide / handle if we go this way:
- It logs **every** repo you open in Bob, including ones you did not intend (work repos, other teams' repos), and with push on it would push there too. Probably make the hook skip repos that have no `bob-context` branch, so only repos you ran `init` in are logged.
- Then the setup script has two modes: per-repo (writes `YOUR_REPO/.bob/settings.json`) and global (merges into the global file once).
- If global and per-repo hooks both exist, the docs say they merge, so the hook would fire twice per event and log duplicate entries. The "check whether the hook already exists" logic must look at both files.

## 1. Problem

`python3 bob_log.py serve` only shows the `bob-context` branch of **the repo it was launched from**.
The hook (`bob-log-hook.py`) writes to the repo **Bob is working in**. When those differ
(hook in `bob-bench`, server started in `minhnions-ibm-hackathon`) the viewer is silently empty,
with no error. This is easy to hit: the script lives in one repo but is used from many.

## 2. Findings (from the code)

| # | Finding | Where |
|---|---|---|
| F1 | `_git()` never passes `cwd`, so every git call targets the process working directory. There is no way to point the CLI at another repo. | `bob_log.py` `_git()` |
| F2 | `serve` has only `--port`. Export, SSE polling (`git rev-parse bob-context`), history and `read` all use F1. One server = one repo, fixed at start. | `cmd_serve`, `_build_export_payload` |
| F3 | The hook is already correct per repo. Bob runs hooks with `cwd` = the project, so entries go to that project's `bob-context`. The payload also carries `cwd`, which the hook ignores. | `bob-log-hook.py` `main()` |
| F4 | `viewer.html` is single-repo by design. It calls `/api/export` and `/api/stream` with no repo parameter and expects one `{exported_at, branch, files, history}` object. | `viewer.html` ~L936-997 |
| F5 | `serve` never fetches. Teammates' pushed entries only appear after a manual `git fetch origin bob-context:bob-context`. | `cmd_serve` |
| F6 | The hook pushes `bob-context` to **that repo's** `origin` after every turn. With several repos this publishes prompts and responses to each repo's remote, including repos owned by other teams (e.g. `github.ibm.com/code-assistant/bob-bench`). | `_push_shadow_branch()` |
| F7 | Tests replace `bob_log._git` with a function that fixes `cwd` to a temp repo. Any change to repo selection must keep `_git` as the single patch point. | `test_bob_log.py` `setUp` |
| F8 | The server does not write anything, but it reads whatever repo it points at. A multi-repo server that accepts arbitrary paths from the browser would let any local web page read any repo's branch. | n/a (future risk) |

## 3. Options

### Option A: target one repo explicitly (smallest fix)
- Add a global `-C <path>` / `--repo <path>` flag (like `git -C`), and `BOB_LOG_REPO` env var; default is the current directory.
- Implementation shape: a module-level `REPO_DIR` set in `main()` and passed as `cwd=` inside `_git()` (keeps F7 intact). `serve` prints the resolved repo and branch SHA at startup.
- Also warn clearly when the branch is missing or has no `chat/` files.
- Solves: launching from anywhere. Does not solve: viewing several repos.

### Option B: one server, many repos (what you described)
- `serve --repo A --repo B ...` and/or a registry file `~/.bob-logbook/repos.json` (`[{id, path, name}]`).
- API:
  - `GET /api/repos` -> list of `{id, name, path, branch_sha, last_activity}`
  - `GET /api/repos/<id>/export` -> same payload as today
  - `GET /api/stream` -> SSE events `{"repo": "<id>"}` when that repo's `bob-context` SHA changes (loop over all repos once per second)
- Viewer: a repo switcher (dropdown or left rail) above the existing tabs. All current behaviour stays per repo. Optional "All repos" merged timeline, where each bubble gets a repo badge.
- Security: the browser sends only an `<id>` that exists in the registry. It never sends a path (F8).
- Auto-registration: the hook already receives `cwd` (F3). It could add its repo root (`git rev-parse --show-toplevel`) to the registry on each event, so new projects appear without configuration. This is the nicest user experience, but it means the hook writes outside the repo, so make it opt-in.

### Option C: one central log, tagged by repo
- The hook ignores `cwd` and always writes to a single fixed repo (e.g. the hackathon repo), adding a `**Repo:**` field to each entry.
- One server, one branch, one team view. Needs hook config for a fixed `BOB_LOG_REPO`, plus a format change that the viewer parser must follow.
- Trade-off: simple to view and share, but it mixes unrelated projects on one branch and every project's content goes to one remote.

## 4. Recommendation

1. Do **A** first. It is small, backward compatible, and fixes the failure we hit.
2. Then **B** with the registry and `/api/repos`, auto-registration opt-in. Option C only if the goal is a single shared team log rather than per-project logs.
3. Independently, make the hook's push **opt-in** (`BOB_LOG_PUSH=1` or a flag in settings), because of F6.

## 5. Open questions
- Should the "All repos" view exist, or is a per-repo switcher enough?
- One `chat/$USER.md` per repo (today) vs. a repo-tagged central file (Option C)?
- Should `serve` fetch from `origin` on an interval (F5), or leave it manual?
- Registry location and ownership (`~/.bob-logbook/` vs. inside each repo) and how stale entries are removed.
- Tests: add `repo`-aware tests while keeping the `_git` monkeypatch contract (F7).

## 6. Related corrections found during this investigation
- The README's hook JSON (flat array with `"event"`) is wrong. Bob requires `{"hooks": {"<Event>": [{"hooks": [{"type": "command", "command": "..."}]}]}}`. The README should be fixed.
- `.bob/` is gitignored, so each clone must create its own `settings.json` with absolute paths.

## 8. Modularising `bob_log.py` (proposal, T8)

### Where it stands
`bob_log.py` is 784 lines mixing four concerns: git plumbing (~200 lines), the CLI commands (~230), the HTTP
server with a ~60-line `Handler` class nested inside `cmd_serve` (~130) and argparse wiring (~130). `configure`
would add another ~150 lines (settings merge, trust check, credential check). Not unmanageable yet, but the new
code is a different concern again and the nested `Handler` is hard to test.

### Constraints found in the code (these shape the split)
| # | Constraint | Consequence |
|---|---|---|
| C1 | Users' settings and docs reference `LOGBOOK/bob_log.py` and `LOGBOOK/bob-log-hook.py` by path, and the hook runs `bob_log.py` by path (`BOB_LOG` in `bob-log-hook.py`). | Both file names stay at the repo root. `bob_log.py` becomes a ~10-line entry point; the code moves into a package next to it. Python puts the script's real directory on `sys.path` (symlinks resolved), so `import bob_logbook` works, including through the `bob-log` wrapper. |
| C2 | `serve` finds the viewer with `Path(__file__).parent / "viewer.html"`. | Keep `viewer.html` at the root and compute the path from the package (`parent.parent`), or move it into the package and update that line. |
| C3 | Tests replace `bob_log._git` with a patched function and call `bob_log.cmd_*`, `_read_blob`, `_list_tree`, `_check_path`, `_pidfile` directly. After a split, `from .gitstore import _git` in other modules would bind the old function and the patch would silently stop working. | Replace the 40-line `_git` patch in `setUp` with one line: set `gitstore.REPO_DIR = self.repo_dir`. `REPO_DIR` (added for `-C`) already does what the patch did. Other tests change only their import path. |
| C4 | `main()` sets `global REPO_DIR` from `-C` / `$BOB_LOG_REPO`. | Set it on the git module (`gitstore.REPO_DIR = ...`), and read it at call time inside `_git`. |

### Layout as implemented
Differs from the first proposal in two places: export code got its own `export.py`, and `Handler` stays nested
inside `cmd_serve` (moving it to the top level was left out to keep this a pure move).

### Proposed layout (original)
```
bob_log.py            entry point only: from bob_logbook.cli import main; main()
bob-log-hook.py       unchanged location and name
viewer.html           unchanged
bob_logbook/
  gitstore.py         BRANCH, REPO_DIR, _check_path, _git, blob/tree/commit plumbing   (~200 lines, no CLI)
  commands.py         init/read/write/append/commit/ls/export/delete/log/diff           (~230)
  server.py           export payload, serve (Handler as a top-level class), stop, pidfile (~200)
  configure.py        NEW: settings merge, trust and credential checks                 (~150)
  cli.py              build_parser, HANDLERS, main                                      (~130)
```
Dependencies point one way: `cli` -> `commands`/`server`/`configure` -> `gitstore`. No cycles.

### Alternatives
- **Minimal:** leave `bob_log.py` as is and put only `configure` in a new `configure.py` that imports from it. Least churn, but `bob_log.py` stays at 784 lines and keeps the nested handler and test patch.
- **Recommended:** the split above, as a separate commit with no behaviour change. Safety net: the existing 21 tests plus `python3 bob_log.py ...` smoke checks. Estimated 1-2 hours of mostly moving code. Risk is low because the CLI surface, file names and git branch format do not change.

### Decisions recorded
1. Per-repo hooks first, global later (T6).
2. `configure` is a subcommand of `bob_log.py`, reusing `-C` as "the repo to configure".
3. `--serve` is opt-in.


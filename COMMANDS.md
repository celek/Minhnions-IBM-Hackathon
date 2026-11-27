# bob_log.py command reference

```
python3 bob_log.py [-C PATH] <command> [args]
```

All commands operate on the `bob-context` shadow branch. Paths are relative to the branch root: root files
(`notes.md`) or `chat/<file>` only. Absolute paths, `..` and other subdirectories are rejected.

## Choosing the repo: `-C` / `--repo`

By default every command runs against the git repo in your **current directory**. Use `-C` to target another one,
so you don't need to `cd` first:

| How | Example |
|---|---|
| Flag (must come **before** the subcommand) | `python3 bob_log.py -C ~/code/my-project serve` |
| Environment variable | `BOB_LOG_REPO=~/code/my-project python3 bob_log.py serve` |
| Neither | uses the current directory |

The flag wins over the environment variable. `serve` prints the repo it resolved (`Repo: ...`) and warns if that
repo has no `bob-context` branch yet.

> The Bob hook (`bob-log-hook.py`) is not affected by `-C`. It writes to the repo Bob is running in.
> Start `serve` against that same repo to see the entries.

## Commands

| Command | What it does |
|---|---|
| `init` | Create the `bob-context` branch. If it already exists, prints a warning to stderr, changes nothing and exits 0. |
| `read <path>` | Print a file from the branch. |
| `write <path> <content>` | Create or overwrite a file. Do not use it for `chat/*.md`. |
| `append <path> <content>` | Append to a file, creating it if missing. Use this for logs. |
| `commit <message>` | Add a named commit on top of the current tree (usually unnecessary, every write already commits). |
| `ls [path]` | List files. Directories end in `/`. |
| `export <path> <dest>` | Copy one file from the branch to `dest` in your working tree (`dest` is relative to your current directory, not `-C`). |
| `export-json [dest.json]` | Dump all files, plus each file's last 20 revisions, as JSON for the viewer. Prints to stdout if `dest` is omitted. |
| `delete <path>` | Remove a file from the branch. History keeps the old version. |
| `log [path] [--since SHA]` | Commit history, optionally limited to a file or to commits after a SHA. |
| `diff <path>` | Unified diff between the last two commits that touched the file. |
| `serve [--port N] [--no-open]` | Start the live viewer at `http://localhost:4242` (default port 4242) and open it in your browser. Use `--no-open` to skip that. Stop it with Ctrl+C or `stop`. |
| `stop [--port N]` | Stop the `serve` running on that port (default 4242). Works from any terminal. |
| `configure [--no-push] [--serve] [--port N] [--no-open]` | Set up the repo selected with `-C` for logging: create `bob-context` if missing, merge the two hooks into `<repo>/.bob/settings.json` (keeps other settings, skips hooks already there, writes `settings.json.bak`), then check folder trust and `origin` access. `--no-push` makes the hook never push. `--serve` also starts the viewer (opt-in). No GitHub token is used. |

## Examples

```sh
# Look at another repo's log without leaving where you are
python3 bob_log.py -C ~/code/my-project ls chat

# Read your own chat log in that repo
python3 bob_log.py -C ~/code/my-project read chat/$USER.md

# Set up a repo for logging, without pushing, then start the viewer
python3 bob_log.py -C ~/code/my-project configure --no-push --serve

# Serve one repo on its own port (run one server per repo)
python3 bob_log.py -C ~/code/project-a serve --port 4242
python3 bob_log.py -C ~/code/project-b serve --port 4243

# Write a decision note, then see how it changed
python3 bob_log.py append decisions.md "## 2026-11-27 Use Python\n"
python3 bob_log.py diff decisions.md
```

## Notes
- `serve` reads the **local** `bob-context` branch only. To see teammates' pushed entries run
  `git fetch origin bob-context:bob-context` in that repo first.
- One server shows one repo. To watch several repos, run one server per repo on different ports.

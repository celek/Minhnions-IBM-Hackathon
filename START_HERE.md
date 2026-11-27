> [!NOTE]
> **Annotations present.** This file contains reviewer feedback.
> `==highlights==` flag text for discussion. `%%comments%%` are inline notes (hidden in preview, visible in source).
> `~~deletions~~` suggest removal. `> [!EDIT]` blocks are change requests.
> These markers are intentional — do not remove or "clean up" without asking the reviewer.

# Start here

Log your Bob sessions into **your own repo** and watch them live in a browser. Three steps.

Two paths used below. Replace them with yours:

- `LOGBOOK` = the folder where you cloned this repo, e.g. `~/tools/bob-logbook`
- `YOUR_REPO` = the repo you work on with Bob, e.g. `~/Documents/GitHub/my-project`

## 1. Clone this repo

```sh
git clone <this-repo-url> LOGBOOK
```

Clone it anywhere you like. It does not need to be inside YOUR_REPO.

You only need Python 3 and git. Nothing to install.

## 2. Configure YOUR repo

```sh
python3 LOGBOOK/bob_log.py -C YOUR_REPO configure
```

This one command:

1. creates the `bob-context` log branch in YOUR_REPO (warns and changes nothing if it already exists);
2. adds the two logging hooks to `YOUR_REPO/.bob/settings.json`. Other settings and hooks are kept, hooks that are
   already there are not duplicated, and the old file is saved as `settings.json.bak`;
3. checks that Bob trusts the folder (workspace hooks only run in trusted folders) and that git can reach `origin`.

It is safe to run again.

Then in Bob, run `/hooks` inside YOUR_REPO. You should see your two hooks listed. If they are not there,
start a **new Bob session** in YOUR_REPO. %% if I point you to the bob code - can you check if we can reaload the session programmatically ? %%

> **Pushing:** by default, after every Bob turn the hook pushes the log to that repo's `origin`
> (if it has one), so your prompts and responses end up on that remote. It uses your normal git credentials, no
> token is needed. To turn pushing off, configure with `--no-push`:
> `python3 LOGBOOK/bob_log.py -C YOUR_REPO configure --no-push`.

## 3. Start the viewer for YOUR repo

```sh
python3 LOGBOOK/bob_log.py -C YOUR_REPO serve
```

(or add `--serve` to the `configure` command to do steps 2 and 3 together.)

The first line it prints must say `Repo: YOUR_REPO`. If it names a different repo, you are looking at the wrong one.
Your browser opens <http://localhost:4242> automatically (add `--no-open` to prevent that). Send Bob a prompt in YOUR_REPO and it appears within a second.

Stop it with Ctrl+C, or from any terminal:

```sh
python3 LOGBOOK/bob_log.py stop
```

## Not working?

| Symptom | Check |
|---|---|
| Viewer is empty | The `Repo:` line when you started `serve` is not YOUR_REPO. Stop it and restart with `-C YOUR_REPO`. |
| No `chat/<you>.md` after a prompt | `/hooks` does not list the hooks (start a **new** Bob session), or `configure` warned that the folder is not trusted. |
| `configure` says `settings.json` is not valid JSON | It left the file alone and printed the block to add by hand. |
| Test the hook by hand | `echo '{"hook_event_name":"UserPromptSubmit","session_id":"t","prompt":"hi"}' \| python3 LOGBOOK/bob-log-hook.py --no-push` from inside YOUR_REPO, then `python3 LOGBOOK/bob_log.py -C YOUR_REPO read chat/$USER.md`. |
| Port 4242 busy | `python3 LOGBOOK/bob_log.py stop`, or use `serve --port 4243`. |

All commands: [`COMMANDS.md`](COMMANDS.md).

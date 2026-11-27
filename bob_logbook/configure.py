"""`configure`: set up a repo so Bob logs its sessions to the bob-context branch.

Steps: create the branch if missing, merge the logging hooks into
<repo>/.bob/settings.json (never overwriting other settings), then check the
things that commonly make hooks silently do nothing (folder trust, push
credentials). No GitHub token is involved: pushes use git's own credentials.
"""

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from .commands import cmd_init
from .gitstore import _git

HOOK_EVENTS = ("UserPromptSubmit", "Stop")
HOOK_SCRIPT = Path(__file__).resolve().parent.parent / "bob-log-hook.py"


def _trusted_folders_path() -> Path:
    return Path.home() / ".bob" / "trustedFolders.json"


def hook_command(no_push: bool) -> str:
    """Hook command line: full path of this Python and of the hook script, quoted."""
    cmd = f"{shlex.quote(sys.executable)} {shlex.quote(str(HOOK_SCRIPT))}"
    return cmd + (" --no-push" if no_push else "")


def _has_our_hook(groups: list) -> bool:
    """True if any hook in these event groups already runs bob-log-hook.py."""
    for group in groups:
        if not isinstance(group, dict):
            continue
        for hook in group.get("hooks", []):
            if isinstance(hook, dict) and HOOK_SCRIPT.name in str(hook.get("command", "")):
                return True
    return False


def merge_hooks(settings: dict, command: str) -> list:
    """Add our hook to each event in `settings` unless already present.

    Returns the list of events that were added. Raises ValueError if the
    existing structure is not what Bob expects (so we never clobber it).
    """
    hooks = settings.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("'hooks' in settings.json is not an object (expected {\"hooks\": {\"<Event>\": [...]}}).")
    added = []
    for event in HOOK_EVENTS:
        groups = hooks.setdefault(event, [])
        if not isinstance(groups, list):
            raise ValueError(f"hooks.{event} in settings.json is not a list.")
        if _has_our_hook(groups):
            continue
        groups.append({"hooks": [{"type": "command", "command": command}]})
        added.append(event)
    return added


def _snippet(command: str) -> str:
    block = {"hooks": {e: [{"hooks": [{"type": "command", "command": command}]}] for e in HOOK_EVENTS}}
    return json.dumps(block, indent=2)


def _write_settings(repo_root: Path, no_push: bool) -> None:
    settings_path = repo_root / ".bob" / "settings.json"
    command = hook_command(no_push)

    settings = {}
    if settings_path.exists():
        try:
            settings = json.loads(settings_path.read_text(encoding="utf-8") or "{}")
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"{settings_path} is not valid JSON ({exc}); left untouched. "
                f"Add this block yourself:\n{_snippet(command)}"
            )
        if not isinstance(settings, dict):
            raise RuntimeError(f"{settings_path} is not a JSON object; left untouched.")

    try:
        added = merge_hooks(settings, command)
    except ValueError as exc:
        raise RuntimeError(f"{exc} {settings_path} left untouched. Add this block yourself:\n{_snippet(command)}")

    if not added:
        print(f"OK: hooks already configured in {settings_path} (no changes).")
        return

    settings_path.parent.mkdir(parents=True, exist_ok=True)
    if settings_path.exists():
        backup = settings_path.with_name(settings_path.name + ".bak")
        shutil.copy2(settings_path, backup)
        print(f"Backed up existing settings to {backup}")
    settings_path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    print(f"OK: added {', '.join(added)} hook(s) to {settings_path}")
    print(f"    command: {command}")


def _check_trust(repo_root: Path) -> None:
    """Warn if Bob does not trust this folder (workspace hooks are skipped in untrusted folders)."""
    path = _trusted_folders_path()
    try:
        folders = json.loads(path.read_text(encoding="utf-8")).get("folders", {})
    except (OSError, ValueError):
        print(f"Note: could not read {path}; confirm Bob trusts {repo_root} (workspace hooks only run in trusted folders).")
        return
    real = repo_root.resolve()
    for folder in (real, *real.parents):
        status = folders.get(str(folder))
        if status == "TRUST_FOLDER":
            print(f"OK: Bob trusts {folder}.")
            return
        if status == "DONT_TRUST":
            print(f"Warning: Bob is set to NOT trust {folder}; the hooks will be skipped there.", file=sys.stderr)
            return
    print(
        f"Warning: {real} is not in Bob's trusted folders; workspace hooks are skipped until you trust it "
        f"(open the folder in Bob and accept the trust prompt).",
        file=sys.stderr,
    )


def _check_push(repo_root: Path, no_push: bool) -> None:
    """Explain what the hook's push will do, and check read access to origin without prompting."""
    if no_push:
        print("OK: --no-push set, nothing will be pushed.")
        return
    has_origin = _git("remote", "get-url", "origin", check=False)
    if has_origin.returncode != 0:
        print("OK: no 'origin' remote, so nothing will be pushed.")
        return
    url = has_origin.stdout.strip()
    try:
        res = subprocess.run(
            ["git", "ls-remote", "--heads", "origin"],
            cwd=repo_root, capture_output=True, text=True, timeout=15,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
    except subprocess.TimeoutExpired:
        print(f"Warning: timed out reaching {url}; hook pushes may fail. Re-run with --no-push to disable pushing.",
              file=sys.stderr)
        return
    if res.returncode == 0:
        print(f"Note: after every Bob turn the hook pushes bob-context to {url} "
              f"(your prompts and responses). Re-run with --no-push to disable.")
    else:
        print(f"Warning: cannot reach or authenticate to {url}; hook pushes will fail silently "
              f"(fix your git credentials, or re-run with --no-push).", file=sys.stderr)


def cmd_configure(args) -> None:
    """Configure the repo selected by -C (or the current directory) for logging."""
    if not HOOK_SCRIPT.exists():
        raise RuntimeError(f"Hook script not found at {HOOK_SCRIPT}.")
    repo_root = Path(_git("rev-parse", "--show-toplevel").stdout.strip())
    print(f"Configuring {repo_root}")

    cmd_init(args)
    _write_settings(repo_root, args.no_push)
    _check_trust(repo_root)
    _check_push(repo_root, args.no_push)

    print("\nNext: in Bob, open this folder and run /hooks. If the hooks are not listed, start a new Bob session.")
    if args.serve:
        from .server import cmd_serve
        print()
        cmd_serve(args)
    else:
        print(f"View the log: python3 {Path(sys.argv[0]).resolve()} -C {repo_root} serve")

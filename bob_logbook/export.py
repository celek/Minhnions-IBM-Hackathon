"""Export the whole branch (files + history) as JSON for the viewer."""

import json
import sys
from pathlib import Path
from .gitstore import (
    BRANCH,
    _git,
    _branch_exists,
    _read_blob,
)


# ---------------------------------------------------------------------------
# Export helpers (shared between cmd_export_json and cmd_serve)
# ---------------------------------------------------------------------------

def _file_history(path: str, limit: int = 20) -> list:
    """Return the last `limit` commits touching `path`, each with content at that revision."""
    result = _git(
        "log", BRANCH, f"--format=%H\t%ae\t%ai\t%s", f"-{limit}", "--", path,
        check=False,
    )
    commits = []
    for line in result.stdout.splitlines():
        parts = line.split("\t", 3)
        if len(parts) == 4:
            sha, author, date, msg = parts
            blob = _git("show", f"{sha}:{path}", check=False).stdout
            commits.append({"sha": sha[:8], "author": author, "date": date, "message": msg, "content": blob})
    return commits


def _build_export_payload() -> dict:
    """Build the full export dict (files + history) used by both cmd_export_json and cmd_serve."""
    import datetime
    if not _branch_exists():
        return {"exported_at": "", "branch": BRANCH, "files": {}, "history": {}}

    result = _git("ls-tree", "-r", "--name-only", BRANCH)
    paths = [p for p in result.stdout.splitlines() if p.strip()]
    files = {path: _read_blob(path) for path in paths}

    # Include per-file commit history so the viewer can show a "History" diff view
    history = {}
    for path in paths:
        commits = _file_history(path)
        if len(commits) >= 2:
            history[path] = commits

    exported_at = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"exported_at": exported_at, "branch": BRANCH, "files": files, "history": history}


def cmd_export_json(args) -> None:
    """Dump every file on bob-context to a JSON file for the HTML viewer.

    Output format:
        {
          "exported_at": "<ISO8601>",
          "branch": "bob-context",
          "files": { "<path>": "<content>", ... },
          "history": { "<path>": [ { sha, author, date, message, content }, ... ], ... }
        }
    """
    if not _branch_exists():
        print(f"Error: branch '{BRANCH}' does not exist. Run `bob-log init` first.", file=sys.stderr)
        sys.exit(1)

    payload_dict = _build_export_payload()
    payload = json.dumps(payload_dict, ensure_ascii=True, indent=2)

    if args.dest:
        dest = Path(args.dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(payload, encoding="utf-8")
        print(f"Exported {len(payload_dict['files'])} file(s) -> '{dest}'")
    else:
        sys.stdout.buffer.write((payload + "\n").encode("utf-8"))

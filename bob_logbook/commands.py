"""CLI commands that read and write files on the bob-context branch."""

import sys
from pathlib import Path, PurePosixPath
from .gitstore import (
    BRANCH,
    _check_path,
    _git,
    _branch_exists,
    _current_tree_sha,
    _current_commit_sha,
    _read_blob,
    _write_blob,
    _commit_tree,
    _list_tree,
)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_init(args) -> None:
    """Idempotently create the bob-context shadow branch."""
    if _branch_exists():
        print(f"Warning: branch '{BRANCH}' already exists — nothing to do.", file=sys.stderr)
        return

    # Create an empty tree
    empty_tree_sha = _git("mktree", input="").stdout.strip()

    # Create a README blob
    readme_content = "# Bob Logbook — AI Workspace\n"
    readme_sha = _git("hash-object", "-w", "--stdin", input=readme_content).stdout.strip()

    # Build a tree containing the README
    mktree_input = f"100644 blob {readme_sha}\tREADME.md\n"
    tree_sha = _git("mktree", input=mktree_input).stdout.strip()

    # Initial commit (no parent)
    commit_sha = _commit_tree(tree_sha, "init: bob-context shadow branch")

    # Create the branch ref
    _git("update-ref", f"refs/heads/{BRANCH}", commit_sha)
    print(f"Initialised shadow branch '{BRANCH}' (commit {commit_sha[:8]}).")


def cmd_read(args) -> None:
    """Print file content from bob-context to stdout."""
    _check_path(args.path)
    content = _read_blob(args.path)
    if not content and not _branch_exists():
        print(f"Error: branch '{BRANCH}' does not exist. Run `bob-log init` first.", file=sys.stderr)
        sys.exit(1)
    sys.stdout.write(content)


def cmd_write(args) -> None:
    """Create or overwrite a file on bob-context."""
    _check_path(args.path)
    if not _branch_exists():
        print(f"Error: branch '{BRANCH}' does not exist. Run `bob-log init` first.", file=sys.stderr)
        sys.exit(1)
    _write_blob(args.path, args.content)


def cmd_append(args) -> None:
    """Append content to a file on bob-context (creates if absent)."""
    _check_path(args.path)
    if not _branch_exists():
        print(f"Error: branch '{BRANCH}' does not exist. Run `bob-log init` first.", file=sys.stderr)
        sys.exit(1)
    existing = _read_blob(args.path)
    _write_blob(args.path, existing + args.content)


def cmd_commit(args) -> None:
    """
    Commit all pending shadow-branch changes with the given message.

    Because _write_blob already creates a commit per write, this command
    is a no-op in the typical single-write flow. It is provided for cases
    where a caller has staged changes via lower-level calls and wants an
    explicit named commit, or simply as a semantic marker.
    """
    if not _branch_exists():
        print(f"Error: branch '{BRANCH}' does not exist. Run `bob-log init` first.", file=sys.stderr)
        sys.exit(1)
    # Re-commit the current tree with a new message (amend-style without touching history)
    tree_sha = _current_tree_sha()
    parent_sha = _current_commit_sha()
    commit_sha = _commit_tree(tree_sha, args.message, parent_sha)
    _git("update-ref", f"refs/heads/{BRANCH}", commit_sha)
    print(f"Committed tree {tree_sha[:8]} as {commit_sha[:8]}: {args.message}")


def cmd_ls(args) -> None:
    """List files/directories on bob-context at the given path."""
    if not _branch_exists():
        print(f"Error: branch '{BRANCH}' does not exist. Run `bob-log init` first.", file=sys.stderr)
        sys.exit(1)
    path = args.path or ""
    output = _list_tree(path)
    if not output:
        prefix = f"'{path}'" if path else "root"
        print(f"(empty or path not found: {prefix})")
        return
    for line in output.splitlines():
        # Format: "<mode> <type> <sha>\t<name>"
        meta, name = line.split("\t", 1)
        mode, obj_type, sha = meta.split()
        marker = "/" if obj_type == "tree" else ""
        print(f"{name}{marker}")


def cmd_export(args) -> None:
    """Copy a file from bob-context into the working tree at dest."""
    _check_path(args.path)
    if not _branch_exists():
        print(f"Error: branch '{BRANCH}' does not exist. Run `bob-log init` first.", file=sys.stderr)
        sys.exit(1)
    content = _read_blob(args.path)
    if content == "" :
        # Distinguish "empty file" from "not found"
        result = _git("cat-file", "-e", f"{BRANCH}:{args.path}", check=False)
        if result.returncode != 0:
            print(f"Error: '{args.path}' not found on branch '{BRANCH}'.", file=sys.stderr)
            sys.exit(1)
    dest = Path(args.dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content, encoding="utf-8")
    print(f"Exported '{args.path}' -> '{dest}'")


def cmd_delete(args) -> None:
    """Delete a file from bob-context."""
    _check_path(args.path)
    if not _branch_exists():
        print(f"Error: branch '{BRANCH}' does not exist. Run `bob-log init` first.", file=sys.stderr)
        sys.exit(1)

    # Check the file exists first
    result = _git("cat-file", "-e", f"{BRANCH}:{args.path}", check=False)
    if result.returncode != 0:
        print(f"Error: '{args.path}' not found on branch '{BRANCH}'.", file=sys.stderr)
        sys.exit(1)

    # Rebuild the root tree without the target entry
    parts = PurePosixPath(args.path).parts

    def _remove_from_tree(parts_remaining: tuple, current_prefix: str) -> str:
        """Recursively rebuild the tree with the target entry removed."""
        if current_prefix:
            result = _git("ls-tree", f"{BRANCH}:{current_prefix}", check=False)
        else:
            result = _git("ls-tree", BRANCH, check=False)
        lines = [l for l in result.stdout.splitlines() if l.strip()]

        entry_map = {}
        for line in lines:
            meta, name = line.split("\t", 1)
            mode, obj_type, sha = meta.split()
            entry_map[name] = (mode, obj_type, sha)

        name = parts_remaining[0]
        if len(parts_remaining) == 1:
            # Leaf: remove it
            entry_map.pop(name, None)
        else:
            # Intermediate dir: recurse
            sub_prefix = f"{current_prefix}/{name}" if current_prefix else name
            if entry_map.get(name):
                sub_tree_sha = _remove_from_tree(parts_remaining[1:], sub_prefix)
                if sub_tree_sha:
                    entry_map[name] = ("040000", "tree", sub_tree_sha)
                else:
                    # Empty subtree — remove the directory entry too
                    entry_map.pop(name, None)

        if not entry_map:
            return ""
        mktree_input = "\n".join(
            f"{mode} {obj_type} {sha}\t{entry_name}"
            for entry_name, (mode, obj_type, sha) in entry_map.items()
        ) + "\n"
        return _git("mktree", input=mktree_input).stdout.strip()

    new_tree_sha = _remove_from_tree(parts, "")
    if not new_tree_sha:
        print("Error: resulting tree would be empty.", file=sys.stderr)
        sys.exit(1)

    parent_sha = _current_commit_sha()
    commit_sha = _commit_tree(new_tree_sha, f"delete: {args.path}", parent_sha)
    _git("update-ref", f"refs/heads/{BRANCH}", commit_sha)
    print(f"Deleted '{args.path}' from '{BRANCH}'.")


# ---------------------------------------------------------------------------
# Sub-Task 8 — log and diff commands
# ---------------------------------------------------------------------------

def cmd_log(args) -> None:
    """Print commit history of bob-context, optionally filtered by path and/or --since <sha>."""
    if not _branch_exists():
        print(f"Branch '{BRANCH}' does not exist. Run `bob-log init` first.", file=sys.stderr)
        sys.exit(1)

    rev_range = f"{args.since}..{BRANCH}" if getattr(args, "since", None) else BRANCH
    log_args = ["log", rev_range, "--format=%h\t%ae\t%ai\t%s"]
    if getattr(args, "path", None):
        _check_path(args.path)
        log_args += ["--", args.path]

    result = _git(*log_args, check=False)
    if result.returncode != 0 or not result.stdout.strip():
        print("(no commits)")
        return
    for line in result.stdout.splitlines():
        parts = line.split("\t", 3)
        if len(parts) == 4:
            sha, author, date, msg = parts
            print(f"{sha}  {date[:19]}  {author}  {msg}")
        else:
            print(line)


def cmd_diff(args) -> None:
    """Print unified diff of the last two commits touching <path> on bob-context."""
    _check_path(args.path)
    if not _branch_exists():
        print(f"Branch '{BRANCH}' does not exist. Run `bob-log init` first.", file=sys.stderr)
        sys.exit(1)

    result = _git("log", BRANCH, "--format=%H", "-2", "--", args.path, check=False)
    commits = [c for c in result.stdout.splitlines() if c.strip()]
    if len(commits) < 2:
        print(f"No prior version of '{args.path}' to diff against.")
        return

    newer, older = commits[0], commits[1]
    diff = _git("diff", older, newer, "--", args.path, check=False)
    sys.stdout.write(diff.stdout)

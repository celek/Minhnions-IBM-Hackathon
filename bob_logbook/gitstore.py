"""Git plumbing for the bob-context shadow branch (no CLI, no printing)."""

import subprocess
from pathlib import PurePosixPath


BRANCH = "bob-context"

# Repo that every git command runs in. None = current working directory.
# Set from `-C/--repo` or $BOB_LOG_REPO in main().
REPO_DIR = None


# ---------------------------------------------------------------------------
# Path safety
# ---------------------------------------------------------------------------

def _check_path(path: str) -> None:
    """Raise ValueError if path would escape the shadow branch root or violate flat-structure rules.

    Allowed paths:
      - Any single-component filename at the root (e.g. 'notes.md', 'decisions.md')
      - chat/<username>.md — the one permitted subdirectory, used by the hook

    Everything else (arbitrary subdirectories) is rejected.
    """
    if path.startswith("/"):
        raise ValueError(f"Path must be relative, got: {path!r}")
    parts = PurePosixPath(path).parts
    if not parts:
        raise ValueError("Path must not be empty.")
    if ".." in parts:
        raise ValueError(f"Path must not contain '..': {path!r}")
    # Enforce flat structure: allow root files and chat/* only
    if len(parts) > 1:
        if parts[0] != "chat":
            raise ValueError(
                f"Subdirectories are not allowed (only root files and chat/* are permitted): {path!r}"
            )
        if len(parts) > 2:
            raise ValueError(f"Path inside chat/ must be a single filename: {path!r}")


# ---------------------------------------------------------------------------
# Git helpers
# ---------------------------------------------------------------------------

def _git(*args: str, input: str = None, check: bool = True) -> subprocess.CompletedProcess:
    """Run a git command, return CompletedProcess. Raises on non-zero exit when check=True."""
    # Use binary I/O so the OS never converts \n → \r\n in stdin/stdout regardless of platform
    # settings (Windows core.autocrlf, locale, etc.).  We decode stdout/stderr ourselves.
    raw_input = input.encode("utf-8") if input is not None else None
    result = subprocess.run(
        ["git", "-c", "core.autocrlf=false"] + list(args),
        capture_output=True,
        input=raw_input,
        cwd=REPO_DIR,
    )
    # Expose decoded strings on the result so callers work identically to the text=True API.
    result.stdout = result.stdout.decode("utf-8", errors="replace")
    result.stderr = result.stderr.decode("utf-8", errors="replace")
    if check and result.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args)!r} failed (exit {result.returncode}):\n{result.stderr.strip()}"
        )
    return result


def _branch_exists() -> bool:
    """Return True if the bob-context branch ref exists."""
    result = _git("rev-parse", "--verify", BRANCH, check=False)
    return result.returncode == 0


def _current_tree_sha() -> str:
    """Return the tree SHA currently pointed to by bob-context HEAD."""
    return _git("rev-parse", f"{BRANCH}^{{tree}}").stdout.strip()


def _current_commit_sha() -> str:
    """Return the commit SHA of bob-context HEAD."""
    return _git("rev-parse", BRANCH).stdout.strip()


# ---------------------------------------------------------------------------
# Core plumbing
# ---------------------------------------------------------------------------

def _read_blob(path: str) -> str:
    """Read file content from bob-context:<path>. Returns empty string if absent."""
    result = _git("show", f"{BRANCH}:{path}", check=False)
    if result.returncode != 0:
        return ""
    return result.stdout


def _write_blob(path: str, content: str) -> None:
    """
    Write `content` to `path` on the bob-context branch.

    Flow:
      1. hash-object -w  → blob SHA
      2. mktree patches  → tree SHA  (rebuild full tree with new/updated entry)
      3. commit-tree     → commit SHA
      4. update-ref      → move branch pointer
    """
    # 1. Store the blob
    blob_sha = _git("hash-object", "-w", "--stdin", input=content).stdout.strip()

    # 2. Build the new tree
    new_tree_sha = _make_tree_with(path, blob_sha)

    # 3. Create commit
    parent_sha = _current_commit_sha() if _branch_exists() else None
    commit_sha = _commit_tree(new_tree_sha, f"write: {path}", parent_sha)

    # 4. Advance the branch pointer
    _git("update-ref", f"refs/heads/{BRANCH}", commit_sha)


def _make_tree_with(file_path: str, blob_sha: str) -> str:
    """
    Return a new root tree SHA that is identical to the current bob-context tree
    except that `file_path` now points to `blob_sha`.

    Handles nested directories by rebuilding each intermediate tree bottom-up.
    """
    parts = PurePosixPath(file_path).parts  # e.g. ("chat", "alice.md")

    # Collect existing entries for every tree level we'll need to rebuild.
    # We work from the root down, gathering existing ls-tree lines per directory.
    def existing_entries(tree_prefix: str) -> list:
        """Return ls-tree lines for tree_prefix on bob-context, or [] if absent."""
        ref = f"{BRANCH}:{tree_prefix}" if tree_prefix else BRANCH
        if tree_prefix:
            result = _git("ls-tree", f"{BRANCH}:{tree_prefix}", check=False)
        else:
            result = _git("ls-tree", BRANCH, check=False)
        if result.returncode != 0:
            return []
        return [line for line in result.stdout.splitlines() if line.strip()]

    def rebuild(parts_remaining: tuple, current_prefix: str) -> str:
        """
        Recursively rebuild the tree.
        `parts_remaining` is the path components still to descend into.
        `current_prefix` is the directory path from root (empty = root).
        Returns the SHA of the rebuilt tree.
        """
        entries = existing_entries(current_prefix)

        # Parse existing entries into a dict keyed by name
        # Format: "<mode> <type> <sha>\t<name>"
        entry_map = {}
        for line in entries:
            meta, name = line.split("\t", 1)
            mode, obj_type, sha = meta.split()
            entry_map[name] = (mode, obj_type, sha)

        name = parts_remaining[0]

        if len(parts_remaining) == 1:
            # Leaf: insert/replace blob entry
            entry_map[name] = ("100644", "blob", blob_sha)
        else:
            # Intermediate directory: recurse
            sub_prefix = f"{current_prefix}/{name}" if current_prefix else name
            sub_tree_sha = rebuild(parts_remaining[1:], sub_prefix)
            entry_map[name] = ("040000", "tree", sub_tree_sha)

        # Serialise back to mktree input
        mktree_input = "\n".join(
            f"{mode} {obj_type} {sha}\t{entry_name}"
            for entry_name, (mode, obj_type, sha) in entry_map.items()
        )
        if mktree_input:
            mktree_input += "\n"

        return _git("mktree", input=mktree_input).stdout.strip()

    return rebuild(parts, "")


def _commit_tree(tree_sha: str, message: str, parent_sha: str = None) -> str:
    """Create a new commit object and return its SHA."""
    args = ["commit-tree", tree_sha, "-m", message]
    if parent_sha:
        args += ["-p", parent_sha]
    return _git(*args).stdout.strip()


def _list_tree(path: str) -> str:
    """Return raw ls-tree output for `path` on bob-context."""
    if path:
        result = _git("ls-tree", f"{BRANCH}:{path}", check=False)
    else:
        result = _git("ls-tree", BRANCH, check=False)
    if result.returncode != 0:
        return ""
    return result.stdout

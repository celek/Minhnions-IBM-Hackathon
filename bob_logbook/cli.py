"""Command-line wiring: argument parsing and dispatch to the command modules."""

import argparse
import os
import sys

from . import gitstore
from .commands import (
    cmd_init, cmd_read, cmd_write, cmd_append, cmd_commit, cmd_ls,
    cmd_export, cmd_delete, cmd_log, cmd_diff,
)
from .configure import cmd_configure
from .export import cmd_export_json
from .server import cmd_serve, cmd_stop


# ---------------------------------------------------------------------------
# CLI wiring
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bob-log",
        description="Bob Logbook — git shadow-branch AI workspace CLI",
    )
    parser.add_argument(
        "-C", "--repo",
        metavar="PATH",
        default=None,
        help="Git repo to operate on (default: $BOB_LOG_REPO, else current directory). "
             "Must come before the subcommand.",
    )
    sub = parser.add_subparsers(dest="command", metavar="command")
    sub.required = True

    # init
    sub.add_parser("init", help="Idempotently create the bob-context shadow branch")

    # read
    p_read = sub.add_parser("read", help="Print file contents from bob-context")
    p_read.add_argument("path", help="Relative path within bob-context")

    # write
    p_write = sub.add_parser("write", help="Create or overwrite a file on bob-context")
    p_write.add_argument("path", help="Relative path within bob-context")
    p_write.add_argument("content", help="File content to write")

    # append
    p_append = sub.add_parser("append", help="Append content to a file on bob-context")
    p_append.add_argument("path", help="Relative path within bob-context")
    p_append.add_argument("content", help="Content to append")

    # commit
    p_commit = sub.add_parser("commit", help="Create a named commit on bob-context")
    p_commit.add_argument("message", help="Commit message")

    # ls
    p_ls = sub.add_parser("ls", help="List files on bob-context")
    p_ls.add_argument("path", nargs="?", default="", help="Directory path (default: root)")

    # export
    p_export = sub.add_parser("export", help="Copy a file from bob-context to the working tree")
    p_export.add_argument("path", help="Relative path within bob-context")
    p_export.add_argument("dest", help="Destination path in the working tree")

    # export-json
    p_export_json = sub.add_parser(
        "export-json",
        help="Dump all bob-context files to a JSON file for the HTML viewer",
    )
    p_export_json.add_argument(
        "dest",
        nargs="?",
        default="",
        help="Destination .json path (omit to print to stdout)",
    )

    # delete
    p_delete = sub.add_parser("delete", help="Delete a file from bob-context")
    p_delete.add_argument("path", help="Relative path within bob-context")

    # log
    p_log = sub.add_parser("log", help="Show commit history of bob-context")
    p_log.add_argument("path", nargs="?", default=None, help="Filter to commits touching this path")
    p_log.add_argument("--since", metavar="SHA", default=None, help="Show only commits after this SHA")

    # diff
    p_diff = sub.add_parser("diff", help="Show unified diff of last two commits touching a file")
    p_diff.add_argument("path", help="Relative path within bob-context")

    # serve
    p_serve = sub.add_parser(
        "serve",
        help="Start a local HTTP server with live SSE updates (default port 4242)",
    )
    p_serve.add_argument(
        "--port", "-p",
        type=int,
        default=4242,
        help="Port to listen on (default: 4242)",
    )
    p_serve.add_argument(
        "--no-open",
        action="store_true",
        help="Do not open the browser automatically",
    )

    # stop
    p_stop = sub.add_parser("stop", help="Stop a running `serve` (default port 4242)")
    p_stop.add_argument(
        "--port", "-p",
        type=int,
        default=4242,
        help="Port the server is running on (default: 4242)",
    )

    # configure
    p_conf = sub.add_parser(
        "configure",
        help="Set up the repo (-C) for logging: init the branch and merge the hooks into .bob/settings.json",
    )
    p_conf.add_argument("--no-push", action="store_true",
                        help="Make the hook never push bob-context to origin")
    p_conf.add_argument("--serve", action="store_true",
                        help="Start the viewer after configuring (opt-in)")
    p_conf.add_argument("--port", "-p", type=int, default=4242,
                        help="Port for --serve (default: 4242)")
    p_conf.add_argument("--no-open", action="store_true",
                        help="With --serve, do not open the browser")

    return parser


HANDLERS = {
    "stop": cmd_stop,
    "configure": cmd_configure,
    "init": cmd_init,
    "read": cmd_read,
    "write": cmd_write,
    "append": cmd_append,
    "commit": cmd_commit,
    "ls": cmd_ls,
    "export": cmd_export,
    "export-json": cmd_export_json,
    "delete": cmd_delete,
    "log": cmd_log,
    "diff": cmd_diff,
    "serve": cmd_serve,
}


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    repo = args.repo or os.environ.get("BOB_LOG_REPO") or None
    gitstore.REPO_DIR = repo
    try:
        if repo and not os.path.isdir(repo):
            raise ValueError(f"Repo path is not a directory: {repo!r}")
        HANDLERS[args.command](args)
    except (RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

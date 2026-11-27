"""Local HTTP server (`serve`) with live SSE updates, and `stop`."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .gitstore import (
    BRANCH,
    _git,
    _branch_exists,
)
from .export import _build_export_payload


# ---------------------------------------------------------------------------
# Serve command
# ---------------------------------------------------------------------------

def _export_json_bytes() -> bytes:
    """Return the export-json payload as UTF-8 bytes (for the HTTP server)."""
    payload = json.dumps(_build_export_payload(), ensure_ascii=True, indent=2)
    return payload.encode("utf-8")


def cmd_serve(args) -> None:
    """Start a local HTTP server that serves viewer.html with live SSE updates."""
    port = args.port
    viewer_path = Path(__file__).resolve().parent.parent / "viewer.html"

    if not viewer_path.exists():
        print(f"Error: viewer.html not found at {viewer_path}", file=sys.stderr)
        sys.exit(1)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *a):
            pass  # suppress default access log

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self._serve_file(viewer_path.read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/api/export":
                data = _export_json_bytes()
                self._serve_bytes(data, "application/json")
            elif self.path == "/api/stream":
                self._serve_sse()
            else:
                self.send_response(404)
                self.end_headers()

        def _serve_file(self, data: bytes, ctype: str):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _serve_bytes(self, data: bytes, ctype: str):
            self._serve_file(data, ctype)

        def _serve_sse(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            last_sha = ""
            ping_counter = 0
            try:
                while True:
                    current_sha = _git("rev-parse", BRANCH, check=False).stdout.strip()
                    if current_sha != last_sha:
                        last_sha = current_sha
                        self.wfile.write(b"data: new-data\n\n")
                        self.wfile.flush()
                    ping_counter += 1
                    if ping_counter >= 15:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                        ping_counter = 0
                    time.sleep(1)
            except (BrokenPipeError, ConnectionResetError):
                pass  # client disconnected

    url = f"http://localhost:{port}"
    repo_root = _git("rev-parse", "--show-toplevel").stdout.strip()
    print(f"Repo: {repo_root}")
    if not _branch_exists():
        print(f"Warning: branch '{BRANCH}' does not exist in this repo — run `init` first.", file=sys.stderr)
    print(f"Bob Logbook server running at {url}")
    print(f"Open in your browser: {url}")
    print(f"Press Ctrl+C to stop, or run `bob_log.py stop --port {port}` from any terminal.\n")

    server = ThreadingHTTPServer(("localhost", port), Handler)

    if not getattr(args, "no_open", False):
        # The socket is already listening, so the browser's request queues until serve_forever() starts.
        # open() returns False (no exception) when no browser is available, e.g. over SSH or in WSL.
        if not webbrowser.open(url):
            print(f"Could not open a browser automatically — open {url} yourself.")

    def _on_sigterm(signum, frame):
        raise KeyboardInterrupt  # let `stop` (SIGTERM) take the same clean-shutdown path as Ctrl+C

    signal.signal(signal.SIGTERM, _on_sigterm)
    pidfile = _pidfile(port)
    pidfile.write_text(str(os.getpid()))

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        server.server_close()
        pidfile.unlink(missing_ok=True)


def _pidfile(port: int) -> Path:
    """PID file written by `serve` so `stop` can find it (one per port)."""
    return Path(tempfile.gettempdir()) / f"bob-log-serve-{port}.pid"


def cmd_stop(args) -> None:
    """Stop a `serve` process started on the given port."""
    pidfile = _pidfile(args.port)
    if not pidfile.exists():
        raise RuntimeError(
            f"No server recorded on port {args.port}. If one is running from an older version, "
            f"stop it with Ctrl+C in its terminal."
        )
    pid = int(pidfile.read_text().strip())
    # Guard against a stale pidfile whose PID was reused by an unrelated process.
    cmdline = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout
    if "bob_log" not in cmdline:
        pidfile.unlink(missing_ok=True)
        print(f"No server running on port {args.port} (removed stale PID file).")
        return
    os.kill(pid, signal.SIGTERM)
    print(f"Stopped server on port {args.port} (pid {pid}).")

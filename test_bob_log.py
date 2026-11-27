#!/usr/bin/env python3
"""test_bob_log.py — Integration tests for bob_log.py

Each test case operates in an isolated temporary git repository so the
real repo is never touched.  Tests call the command functions directly
(bypassing argparse) to avoid shell quoting concerns.

Run with:
    python3 test_bob_log.py
"""

import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

# ---------------------------------------------------------------------------
# Point bob_logbook at the temp repo rather than cwd
# ---------------------------------------------------------------------------
# Every git call goes through gitstore._git, which runs in gitstore.REPO_DIR.
# setUp sets it to a temp repo for the in-process tests.

SCRIPT_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPT_DIR))

from bob_logbook import commands, gitstore, server  # noqa: E402  (import after path manipulation)


def _make_ns(**kwargs) -> types.SimpleNamespace:
    """Build a minimal argparse-style Namespace from keyword args."""
    return types.SimpleNamespace(**kwargs)


class TestBobLog(unittest.TestCase):
    """Full integration suite — every test gets a fresh git repo."""

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def setUp(self) -> None:
        self.repo_dir = tempfile.mkdtemp(prefix="bob_log_test_")
        env = {**os.environ, "GIT_DIR": os.path.join(self.repo_dir, ".git")}

        def _run(*args):
            subprocess.run(
                list(args),
                cwd=self.repo_dir,
                check=True,
                capture_output=True,
            )

        _run("git", "init")
        _run("git", "config", "user.email", "test@test.local")
        _run("git", "config", "user.name", "Test")

        # Redirect every git call into our temp repo
        gitstore.REPO_DIR = self.repo_dir

    def tearDown(self) -> None:
        gitstore.REPO_DIR = None
        import shutil
        shutil.rmtree(self.repo_dir, ignore_errors=True)

    # ------------------------------------------------------------------
    # Sub-Task 2 tests
    # ------------------------------------------------------------------

    def test_init_creates_branch(self) -> None:
        """bob-log init should create the bob-context branch."""
        commands.cmd_init(_make_ns())
        result = subprocess.run(
            ["git", "rev-parse", "--verify", "bob-context"],
            cwd=self.repo_dir,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, "bob-context branch should exist after init")

    def test_init_is_idempotent(self) -> None:
        """Running init twice should not raise or corrupt the branch."""
        commands.cmd_init(_make_ns())
        sha1 = subprocess.run(
            ["git", "rev-parse", "bob-context"],
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        ).stdout.strip()
        commands.cmd_init(_make_ns())  # second call
        sha2 = subprocess.run(
            ["git", "rev-parse", "bob-context"],
            cwd=self.repo_dir,
            capture_output=True,
            text=True,
        ).stdout.strip()
        self.assertEqual(sha1, sha2, "Second init should leave branch pointer unchanged")

    def test_write_then_read(self) -> None:
        """Write a file and read it back — content must match exactly."""
        commands.cmd_init(_make_ns())
        commands.cmd_write(_make_ns(path="notes.md", content="hello world\n"))
        out = gitstore._read_blob("notes.md")
        self.assertIn("hello world", out)

    def test_write_overwrites(self) -> None:
        """A second write to the same path should replace the content."""
        commands.cmd_init(_make_ns())
        commands.cmd_write(_make_ns(path="file.md", content="original\n"))
        commands.cmd_write(_make_ns(path="file.md", content="replaced\n"))
        out = gitstore._read_blob("file.md")
        self.assertIn("replaced", out)
        self.assertNotIn("original", out)

    def test_append_accumulates(self) -> None:
        """Append should add to, not replace, existing content."""
        commands.cmd_init(_make_ns())
        commands.cmd_write(_make_ns(path="log.md", content="line1\n"))
        commands.cmd_append(_make_ns(path="log.md", content="line2\n"))
        out = gitstore._read_blob("log.md")
        self.assertIn("line1", out)
        self.assertIn("line2", out)

    def test_append_creates_if_absent(self) -> None:
        """Append to a non-existent file should create it."""
        commands.cmd_init(_make_ns())
        commands.cmd_append(_make_ns(path="new.md", content="fresh content\n"))
        out = gitstore._read_blob("new.md")
        self.assertIn("fresh content", out)

    def test_working_tree_untouched(self) -> None:
        """Writing to the shadow branch must NOT create files in the working tree."""
        commands.cmd_init(_make_ns())
        commands.cmd_write(_make_ns(path="secret.md", content="sensitive data\n"))
        self.assertFalse(
            (Path(self.repo_dir) / "secret.md").exists(),
            "shadow-branch write must not create a file in the working tree",
        )

    def test_ls_lists_files(self) -> None:
        """ls at the root should show written files."""
        commands.cmd_init(_make_ns())
        commands.cmd_write(_make_ns(path="alpha.md", content="a\n"))
        commands.cmd_write(_make_ns(path="beta.md", content="b\n"))
        output = gitstore._list_tree("")
        self.assertIn("alpha.md", output)
        self.assertIn("beta.md", output)

    def test_ls_subdirectory(self) -> None:
        """ls should work on a subdirectory path."""
        commands.cmd_init(_make_ns())
        commands.cmd_write(_make_ns(path="chat/alice.md", content="hi\n"))
        output = gitstore._list_tree("chat")
        self.assertIn("alice.md", output)

    def test_export_writes_file(self) -> None:
        """export should copy the shadow-branch file into the working tree."""
        commands.cmd_init(_make_ns())
        commands.cmd_write(_make_ns(path="data.md", content="exported content\n"))
        dest = str(Path(self.repo_dir) / "out" / "data.md")
        commands.cmd_export(_make_ns(path="data.md", dest=dest))
        self.assertTrue(Path(dest).exists(), "export destination file should exist")
        self.assertIn("exported content", Path(dest).read_text())

    def test_path_jail_rejects_absolute(self) -> None:
        """Absolute paths must be rejected."""
        with self.assertRaises((ValueError, SystemExit)):
            gitstore._check_path("/etc/passwd")

    def test_path_jail_rejects_dotdot(self) -> None:
        """Paths containing '..' must be rejected."""
        with self.assertRaises((ValueError, SystemExit)):
            gitstore._check_path("../../escape")

    def test_commit_command(self) -> None:
        """commit should create a new commit on top of the existing HEAD."""
        commands.cmd_init(_make_ns())
        commands.cmd_write(_make_ns(path="x.md", content="x\n"))
        sha_before = subprocess.run(
            ["git", "rev-parse", "bob-context"],
            cwd=self.repo_dir, capture_output=True, text=True,
        ).stdout.strip()
        commands.cmd_commit(_make_ns(message="manual checkpoint"))
        sha_after = subprocess.run(
            ["git", "rev-parse", "bob-context"],
            cwd=self.repo_dir, capture_output=True, text=True,
        ).stdout.strip()
        self.assertNotEqual(sha_before, sha_after, "commit should advance branch pointer")


class TestRepoFlag(unittest.TestCase):
    """-C/--repo and $BOB_LOG_REPO run the real CLI against a repo other than cwd."""

    def setUp(self) -> None:
        self.repo_dir = tempfile.mkdtemp(prefix="bob_log_repo_")
        self.other_dir = tempfile.mkdtemp(prefix="bob_log_other_")  # not a git repo
        subprocess.run(["git", "init", "-q"], cwd=self.repo_dir, check=True)

    def tearDown(self) -> None:
        import shutil
        shutil.rmtree(self.repo_dir, ignore_errors=True)
        shutil.rmtree(self.other_dir, ignore_errors=True)

    def _cli(self, *args, env_repo=None):
        env = {k: v for k, v in os.environ.items() if k != "BOB_LOG_REPO"}
        if env_repo:
            env["BOB_LOG_REPO"] = env_repo
        return subprocess.run(
            [sys.executable, str(SCRIPT_DIR / "bob_log.py"), *args],
            cwd=self.other_dir, capture_output=True, text=True, env=env,
        )

    def test_repo_flag_targets_other_repo(self) -> None:
        self.assertEqual(self._cli("-C", self.repo_dir, "init").returncode, 0)
        self.assertEqual(self._cli("-C", self.repo_dir, "append", "notes.md", "hi\n").returncode, 0)
        out = self._cli("--repo", self.repo_dir, "read", "notes.md")
        self.assertEqual(out.stdout, "hi\n")

    def test_env_var_targets_other_repo(self) -> None:
        self.assertEqual(self._cli("init", env_repo=self.repo_dir).returncode, 0)
        self.assertEqual(self._cli("ls", env_repo=self.repo_dir).returncode, 0)

    def test_without_flag_uses_cwd(self) -> None:
        """cwd (other_dir) is not a git repo, so the command must fail."""
        self.assertNotEqual(self._cli("init").returncode, 0)

    def test_bad_repo_path_errors(self) -> None:
        res = self._cli("-C", os.path.join(self.other_dir, "missing"), "ls")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("not a directory", res.stderr)

    def test_serve_then_stop(self) -> None:
        import socket
        import time
        with socket.socket() as s:
            s.bind(("localhost", 0))
            port = s.getsockname()[1]
        self._cli("-C", self.repo_dir, "init")
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT_DIR / "bob_log.py"), "-C", self.repo_dir, "serve", "--port", str(port), "--no-open"],
            cwd=self.other_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            pidfile = server._pidfile(port)
            for _ in range(50):
                if pidfile.exists():
                    break
                time.sleep(0.1)
            self.assertTrue(pidfile.exists(), "serve should write a PID file")
            res = self._cli("stop", "--port", str(port))
            self.assertEqual(res.returncode, 0, res.stderr)
            proc.wait(timeout=10)
            self.assertFalse(pidfile.exists(), "PID file should be removed on shutdown")
        finally:
            if proc.poll() is None:
                proc.kill()

    def test_init_twice_warns_on_stderr_and_exits_zero(self) -> None:
        self.assertEqual(self._cli("-C", self.repo_dir, "init").returncode, 0)
        res = self._cli("-C", self.repo_dir, "init")
        self.assertEqual(res.returncode, 0)
        self.assertIn("already exists", res.stderr)
        self.assertEqual(res.stdout, "")

    def test_hook_no_push_flag_skips_push(self) -> None:
        """With --no-push the hook must not push, even when an origin exists."""
        bare = tempfile.mkdtemp(prefix="bob_log_bare_")
        try:
            subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
            subprocess.run(["git", "remote", "add", "origin", bare], cwd=self.repo_dir, check=True)
            self._cli("-C", self.repo_dir, "init")
            payload = '{"hook_event_name":"UserPromptSubmit","session_id":"t","prompt":"hi"}'
            hook = str(SCRIPT_DIR / "bob-log-hook.py")
            env = {k: v for k, v in os.environ.items()}
            subprocess.run([sys.executable, hook, "--no-push"], input=payload, text=True,
                           cwd=self.repo_dir, env=env, check=True)
            import time
            time.sleep(1)
            refs = subprocess.run(["git", "branch", "--list"], cwd=bare, capture_output=True, text=True).stdout
            self.assertNotIn("bob-context", refs)
            # Without the flag it does push (default behaviour).
            subprocess.run([sys.executable, hook], input=payload, text=True,
                           cwd=self.repo_dir, env=env, check=True)
            for _ in range(30):
                refs = subprocess.run(["git", "branch", "--list"], cwd=bare, capture_output=True, text=True).stdout
                if "bob-context" in refs:
                    break
                time.sleep(0.2)
            self.assertIn("bob-context", refs)
        finally:
            import shutil
            shutil.rmtree(bare, ignore_errors=True)

    def test_stop_without_server_errors(self) -> None:
        res = self._cli("stop", "--port", "59999")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("No server recorded", res.stderr)


class TestConfigure(unittest.TestCase):
    """`configure` merges hooks into <repo>/.bob/settings.json and checks trust / push access."""

    def setUp(self) -> None:
        import json as _json
        self._json = _json
        self.repo_dir = os.path.realpath(tempfile.mkdtemp(prefix="bob_log_conf_"))
        self.home = tempfile.mkdtemp(prefix="bob_log_home_")
        subprocess.run(["git", "init", "-q"], cwd=self.repo_dir, check=True)
        self.settings = Path(self.repo_dir) / ".bob" / "settings.json"

    def tearDown(self) -> None:
        import shutil
        shutil.rmtree(self.repo_dir, ignore_errors=True)
        shutil.rmtree(self.home, ignore_errors=True)

    def _configure(self, *extra):
        env = {**os.environ, "HOME": self.home}
        return subprocess.run(
            [sys.executable, str(SCRIPT_DIR / "bob_log.py"), "-C", self.repo_dir, "configure", *extra],
            cwd=self.home, capture_output=True, text=True, env=env,
        )

    def _trust(self, status="TRUST_FOLDER"):
        path = Path(self.home) / ".bob" / "trustedFolders.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self._json.dumps({"version": 1, "folders": {self.repo_dir: status}}))

    def _load(self):
        return self._json.loads(self.settings.read_text())

    def test_fresh_repo_gets_branch_and_both_hooks(self) -> None:
        res = self._configure("--no-push")
        self.assertEqual(res.returncode, 0, res.stderr)
        hooks = self._load()["hooks"]
        self.assertEqual(set(hooks), {"UserPromptSubmit", "Stop"})
        cmd = hooks["Stop"][0]["hooks"][0]["command"]
        self.assertIn(str(SCRIPT_DIR / "bob-log-hook.py"), cmd)
        self.assertIn(sys.executable, cmd)
        self.assertTrue(cmd.endswith("--no-push"))
        ls = subprocess.run(["git", "rev-parse", "--verify", "bob-context"], cwd=self.repo_dir, capture_output=True)
        self.assertEqual(ls.returncode, 0)

    def test_push_is_default_without_flag(self) -> None:
        self._configure()
        cmd = self._load()["hooks"]["Stop"][0]["hooks"][0]["command"]
        self.assertNotIn("--no-push", cmd)

    def test_second_run_changes_nothing(self) -> None:
        self._configure()
        before = self.settings.read_text()
        res = self._configure()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("no changes", res.stdout)
        self.assertEqual(self.settings.read_text(), before)
        self.assertFalse(self.settings.with_name("settings.json.bak").exists())

    def test_merge_keeps_existing_settings_and_hooks(self) -> None:
        self.settings.parent.mkdir(parents=True)
        original = {
            "theme": "dark",
            "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]},
        }
        self.settings.write_text(self._json.dumps(original))
        res = self._configure()
        self.assertEqual(res.returncode, 0, res.stderr)
        merged = self._load()
        self.assertEqual(merged["theme"], "dark")
        stop_cmds = [h["command"] for g in merged["hooks"]["Stop"] for h in g["hooks"]]
        self.assertIn("echo mine", stop_cmds)
        self.assertEqual(len([c for c in stop_cmds if "bob-log-hook.py" in c]), 1)
        self.assertEqual(self._json.loads(self.settings.with_name("settings.json.bak").read_text()), original)

    def test_existing_bob_log_hook_is_not_duplicated(self) -> None:
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text(self._json.dumps({"hooks": {"Stop": [
            {"hooks": [{"type": "command", "command": "python3 /elsewhere/bob-log-hook.py"}]}]}}))
        self._configure()
        stop_cmds = [h["command"] for g in self._load()["hooks"]["Stop"] for h in g["hooks"]]
        self.assertEqual(stop_cmds, ["python3 /elsewhere/bob-log-hook.py"])
        self.assertIn("UserPromptSubmit", self._load()["hooks"])

    def test_invalid_json_is_left_untouched(self) -> None:
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text("{ not json")
        res = self._configure()
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("not valid JSON", res.stderr)
        self.assertIn("UserPromptSubmit", res.stderr)  # prints the snippet to add by hand
        self.assertEqual(self.settings.read_text(), "{ not json")

    def test_old_array_hooks_format_is_left_untouched(self) -> None:
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text(self._json.dumps({"hooks": [{"event": "Stop"}]}))
        res = self._configure()
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(self._json.loads(self.settings.read_text()), {"hooks": [{"event": "Stop"}]})

    def test_trust_check(self) -> None:
        self._trust()
        self.assertIn("Bob trusts", self._configure("--no-push").stdout)
        self._trust("DONT_TRUST")
        self.assertIn("NOT trust", self._configure("--no-push").stderr)
        (Path(self.home) / ".bob" / "trustedFolders.json").write_text(self._json.dumps({"folders": {}}))
        self.assertIn("not in Bob's trusted folders", self._configure("--no-push").stderr)

    def test_unreachable_origin_warns(self) -> None:
        subprocess.run(["git", "remote", "add", "origin", os.path.join(self.home, "nope.git")],
                       cwd=self.repo_dir, check=True)
        res = self._configure()
        self.assertEqual(res.returncode, 0)
        self.assertIn("cannot reach or authenticate", res.stderr)

    def test_reachable_origin_notes_push(self) -> None:
        bare = os.path.join(self.home, "bare.git")
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        subprocess.run(["git", "remote", "add", "origin", bare], cwd=self.repo_dir, check=True)
        res = self._configure()
        self.assertIn("hook pushes bob-context", res.stdout)
        self.assertNotIn("cannot reach", res.stderr)

    def test_no_origin_means_nothing_pushed(self) -> None:
        self.assertIn("no 'origin' remote", self._configure().stdout)

    def test_generated_hook_command_actually_logs(self) -> None:
        """Run the exact command written to settings.json, as Bob would, and check it logs."""
        self._configure("--no-push")
        cmd = self._load()["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
        payload = '{"hook_event_name":"UserPromptSubmit","session_id":"s1","prompt":"hello from test"}'
        run = subprocess.run(cmd, shell=True, input=payload, text=True, cwd=self.repo_dir,
                             capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, "")  # hook stdout is injected into the model context
        log = subprocess.run([sys.executable, str(SCRIPT_DIR / "bob_log.py"), "-C", self.repo_dir,
                              "read", f"chat/{os.environ.get('USER', 'unknown')}.md"],
                             capture_output=True, text=True).stdout
        self.assertIn("hello from test", log)


if __name__ == "__main__":
    unittest.main(verbosity=2)

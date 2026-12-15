"""Tests for kingdom-guard. Run: python3 -m unittest discover -s . -p 'test_*.py'"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import guard  # noqa: E402
import install  # noqa: E402
import kg  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.proj = Path(self.tmp.name).resolve()
        subprocess.run(["git", "-C", str(self.proj), "init", "-q"], check=True)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("KG_", "CLAUDE_PROJECT"))}
        self.env["KG_PROJECT"] = str(self.proj)
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(self.env)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(old)))

    def bash(self, cmd):
        return guard.check({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(self.proj)})

    def tool(self, name, **inp):
        return guard.check({"tool_name": name, "tool_input": inp, "cwd": str(self.proj)})

    def task(self, paths):
        kg.main(["add", "t", "--paths", ",".join(paths)])
        kg.main(["next"])


class AddAll(Base):
    def test_blocks_bulk_add(self):
        for c in ["git add -A", "git add .", "git add --all", "git add -Av", "git -C x add .", "ls && git add *", "git add -u"]:
            self.assertIsNotNone(self.bash(c), c)

    def test_allows_named_add(self):
        for c in ["git add a.py b.py", "git add -- src/x.py", "git status"]:
            self.assertIsNone(self.bash(c), c)

    def test_quoted_text_is_not_a_command(self):
        self.assertIsNone(self.bash('git log --grep "git add -A is bad"'))
        self.assertIsNone(self.bash("echo 'run git add . later'"))


class CommitPaths(Base):
    def test_no_task_no_restriction(self):
        self.assertIsNone(self.bash("git commit -m x"))

    def test_task_requires_paths_after_dashes(self):
        self.task(["src"])
        self.assertIn("declares paths", self.bash("git commit -m x"))
        self.assertIsNotNone(self.bash("git commit -am x"))

    def test_inside_declared_paths_ok(self):
        self.task(["src", "docs/a.md"])
        self.assertIsNone(self.bash("git commit -m x -- src/a.py docs/a.md"))

    def test_outside_declared_paths_blocked(self):
        self.task(["src"])
        self.assertIn("outside", self.bash("git commit -m x -- src/a.py other/b.py"))
        self.assertIsNotNone(self.bash("git commit -m x -- srcfoo/a.py"))
        self.assertIsNotNone(self.bash("git commit -m x -- ../src/a.py"))

    def test_staged_file_outside_blocks(self):
        self.task(["src"])
        (self.proj / "stray.txt").write_text("x")
        subprocess.run(["git", "-C", str(self.proj), "add", "stray.txt"], check=True)
        self.assertIn("stray.txt", self.bash("git commit -m x -- src"))

    def test_env_paths_override(self):
        os.environ["KG_PATHS"] = "lib"
        self.assertIsNotNone(self.bash("git commit -m x -- src/a.py"))
        self.assertIsNone(self.bash("git commit -m x -- lib/a.py"))


class Branch(Base):
    def test_blocks_branch_changes(self):
        for c in ["git checkout -b feat", "git switch other", "git branch newone", "git checkout feature/x", "git checkout -B y"]:
            self.assertIsNotNone(self.bash(c), c)

    def test_allows_restore_and_listing(self):
        for c in ["git checkout -- a.py", "git checkout HEAD -- a.py", "git branch", "git branch --show-current", "git branch -a",
                  "git branch --list 'f*'"]:
            self.assertIsNone(self.bash(c), c)


class Secrets(Base):
    def test_blocks_reading_secret_files(self):
        for c in ["cat .env", "head -n1 config/.env.production", "grep KEY ~/.ssh/id_rsa", "cp server.pem /tmp/x", "source .env"]:
            self.assertIsNotNone(self.bash(c), c)
        self.assertIsNotNone(self.tool("Read", file_path=str(self.proj / ".env")))
        self.assertIsNotNone(self.tool("Read", file_path="/home/u/credentials.json"))

    def test_allows_templates_and_mentions(self):
        self.assertIsNone(self.bash("cat .env.example"))
        self.assertIsNone(self.bash("echo 'put your key in .env'"))
        self.assertIsNone(self.tool("Read", file_path=str(self.proj / "README.md")))

    def test_rule_can_be_switched_off(self):
        (self.proj / ".kingdom-guard.json").write_text(json.dumps({"rules": {"secret_read": False}}))
        self.assertIsNone(self.bash("cat .env"))


class WriteOutside(Base):
    def test_write_tools(self):
        (self.proj / ".kingdom-guard.json").write_text(json.dumps({"allow_write_dirs": ["/tmp/zz-none"]}))
        self.assertIsNotNone(self.tool("Write", file_path="/etc/hosts", content="x"))
        self.assertIsNotNone(self.tool("Edit", file_path=str(self.proj / ".." / "x.txt")))
        self.assertIsNone(self.tool("Write", file_path=str(self.proj / "a.txt"), content="x"))
        self.assertIsNone(self.tool("Write", file_path="rel/a.txt", content="x"))
        self.assertIsNotNone(self.tool("Write", file_path="/tmp/scratch.txt", content="x"))  # allow list replaced above

    def test_shell_redirect(self):
        self.assertIsNotNone(self.bash("echo hi > /home/other/f.txt"))
        self.assertIsNone(self.bash("echo hi > out.txt"))
        self.assertIsNone(self.bash("make 2>/dev/null"))
        self.assertIsNone(self.bash("echo '>> /etc/x' "))

    def test_guard_state_is_protected(self):
        self.assertIsNotNone(self.tool("Write", file_path=str(self.proj / ".kingdom-guard" / "state.json"), content="{}"))
        self.assertIsNotNone(self.tool("Edit", file_path=str(self.proj / ".kingdom-guard.json")))


class SpendCap(Base):
    def test_cap_blocks_everything_when_reached(self):
        kg.main(["cap", "5"])
        kg.main(["spend", "4.99"])
        self.assertIsNone(self.bash("ls"))
        kg.main(["spend", "0.02"])
        self.assertIn("spend cap", self.bash("ls"))
        self.assertIn("spend cap", self.tool("Read", file_path="a.txt"))

    def test_no_cap_no_block(self):
        kg.main(["spend", "999"])
        self.assertIsNone(self.bash("ls"))


class Team(Base):
    def test_queue_flow(self):
        kg.main(["add", "one", "--paths", "a,b"])
        kg.main(["add", "two"])
        self.assertEqual(kg.main(["next"]), 0)
        self.assertEqual(kg.main(["next"]), 1)  # one is still active
        kg.main(["spend", "1.5"])
        kg.main(["done"])
        st = kg.load()
        self.assertEqual([t["status"] for t in st["tasks"]], ["done", "queued"])
        self.assertEqual(st["tasks"][0]["spent_usd"], 1.5)
        self.assertEqual(guard.declared_paths(st), [])

    def test_bad_usage(self):
        self.assertEqual(kg.main([]), 1)
        self.assertEqual(kg.main(["spend", "abc"]), 1)
        self.assertEqual(kg.main(["done"]), 1)


class Hook(Base):
    def run_hook(self, payload):
        return subprocess.run([sys.executable, str(HERE / "guard.py")], input=payload, text=True, capture_output=True,
                              env=self.env)

    def test_exit_codes(self):
        bad = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git add -A"}, "cwd": str(self.proj)})
        p = self.run_hook(bad)
        self.assertEqual(p.returncode, 2)
        self.assertIn("kingdom-guard", p.stderr)
        self.assertTrue((self.proj / ".kingdom-guard" / "blocks.jsonl").exists())
        ok = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git status"}, "cwd": str(self.proj)})
        self.assertEqual(self.run_hook(ok).returncode, 0)

    def test_garbage_input_never_breaks_the_session(self):
        self.assertEqual(self.run_hook("not json").returncode, 0)

    def test_session_start_prints_kg_path_and_never_blocks(self):
        p = self.run_hook(json.dumps({"hook_event_name": "SessionStart", "cwd": str(self.proj)}))
        self.assertEqual(p.returncode, 0)
        self.assertIn(str(HERE / "kg.py"), p.stdout)
        self.assertFalse((self.proj / ".kingdom-guard" / "blocks.jsonl").exists())

    def test_session_start_runs_even_at_spend_cap(self):
        kg.main(["cap", "1"])
        kg.main(["spend", "5"])
        p = self.run_hook(json.dumps({"hook_event_name": "SessionStart", "cwd": str(self.proj)}))
        self.assertEqual(p.returncode, 0)

    def test_plugin_hooks_register_session_start(self):
        hooks = json.loads((HERE / "hooks" / "hooks.json").read_text())
        command = hooks["hooks"]["SessionStart"][0]["hooks"][0]["command"]
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/guard.py", command)
        self.assertIn("PreToolUse", hooks["hooks"])

    def test_plugin_command_survives_spaces_in_path(self):
        # unquoted, python3 cannot open the script and exits 2, which blocks every tool call
        hooks = json.loads((HERE / "hooks" / "hooks.json").read_text())
        command = hooks["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "plugin dir with spaces"
            root.mkdir()
            for name in ("guard.py", "config.default.json"):
                shutil.copy(HERE / name, root / name)
            ok = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git status"}, "cwd": str(self.proj)})
            p = subprocess.run(command, shell=True, input=ok, text=True, capture_output=True,
                               env=dict(self.env, CLAUDE_PLUGIN_ROOT=str(root)))
            self.assertEqual(p.returncode, 0, p.stderr)


class Installer(unittest.TestCase):
    def test_backup_idempotent_and_uninstall(self):
        with tempfile.TemporaryDirectory() as d:
            s = Path(d) / "settings.json"
            s.write_text(json.dumps({"model": "x", "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": []}]}}))
            self.assertEqual(install.main(["--settings", str(s)]), 0)
            install.main(["--settings", str(s)])
            data = json.loads(s.read_text())
            self.assertEqual(len(data["hooks"]["PreToolUse"]), 2)  # the user's own entry + ours, once
            self.assertEqual(data["model"], "x")
            self.assertTrue(list(Path(d).glob("settings.json.bak-*")))
            install.main(["--uninstall", "--settings", str(s)])
            self.assertEqual(len(json.loads(s.read_text())["hooks"]["PreToolUse"]), 1)

    def test_installed_command_survives_spaces_in_path(self):
        with tempfile.TemporaryDirectory() as d:
            clone = Path(d) / "my clone with spaces"
            clone.mkdir()
            for name in ("install.py", "guard.py", "config.default.json"):
                shutil.copy(HERE / name, clone / name)
            s = Path(d) / "settings.json"
            subprocess.run([sys.executable, str(clone / "install.py"), "--settings", str(s)], check=True,
                           capture_output=True)
            command = json.loads(s.read_text())["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
            env = {k: v for k, v in os.environ.items() if not k.startswith(("KG_", "CLAUDE_PROJECT"))}
            env["KG_PROJECT"] = d
            for cmd, code in (("git status", 0), ("git add -A", 2)):
                call = json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": d})
                p = subprocess.run(command, shell=True, input=call, text=True, capture_output=True, env=env)
                self.assertEqual(p.returncode, code, p.stderr)

    def test_invalid_json_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            s = Path(d) / "settings.json"
            s.write_text("{broken")
            self.assertEqual(install.main(["--settings", str(s)]), 1)
            self.assertEqual(s.read_text(), "{broken")


class Manifests(unittest.TestCase):
    def test_manifests_valid(self):
        p = json.loads((HERE / ".claude-plugin" / "plugin.json").read_text())
        m = json.loads((HERE / ".claude-plugin" / "marketplace.json").read_text())
        h = json.loads((HERE / "hooks" / "hooks.json").read_text())
        self.assertEqual(p["name"], "kingdom-guard")
        self.assertEqual(m["plugins"][0]["name"], p["name"])
        self.assertIn("guard.py", h["hooks"]["PreToolUse"][0]["hooks"][0]["command"])
        self.assertIn("MIT License", (HERE / "LICENSE").read_text())

    def test_no_private_names_shipped(self):
        bad = ["OVERGOD".lower(), "c:\\users", "/mnt/c/users", "lois-kingdom"]
        for f in HERE.rglob("*"):
            if f.is_file() and f.suffix in {".py", ".md", ".json", ".sh"} and f.name != "test_guard.py":
                txt = f.read_text(encoding="utf-8").lower()
                for b in bad:
                    self.assertNotIn(b, txt, f.name)


if __name__ == "__main__":
    unittest.main()

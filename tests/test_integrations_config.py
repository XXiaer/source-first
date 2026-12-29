"""No host discovery, user-level settings or third-party dependencies."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "integrations" / "configure.py"
TARGETS = {
    "codex": ".codex/hooks.json",
    "claude-code": ".claude/settings.local.json",
    "cursor": ".cursor/hooks.json",
    "github-copilot": ".github/hooks/source-first.json",
    "antigravity": ".agents/hooks.json",
    "opencode": ".opencode/plugins/source-first/index.ts",
}


class Configure(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="source first ")
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)

    def run_config(self, name, *args, code=0):
        result = subprocess.run([sys.executable, "-IB", str(CONFIG), name,
                                 "--project", str(self.project), *args],
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, code, result.stderr)
        return json.loads(result.stdout)

    def test_create_preview_repeat_and_remove(self):
        for name, rel in TARGETS.items():
            with self.subTest(platform=name):
                target = self.project / rel
                preview = self.run_config(name)
                self.assertFalse(target.exists())
                self.assertEqual(preview["action"], "create")
                self.run_config(name, "--apply")
                data = target.read_text(encoding="utf-8")
                if target.suffix == ".json":
                    self.assertIn("bridge.py", str(json.loads(data)))
                    self.assertNotIn("--allow-followup", data)
                else:
                    self.assertIn("Plugin.define", data)
                    self.assertIn('hook("context"', data)
                    self.assertIn('hook("execute.after"', data)
                self.assertEqual(self.run_config(name, "--apply")["action"], "unchanged")
                self.run_config(name, "--remove", "--apply")
                self.assertFalse(target.exists())

    def test_existing_config_guarded_and_unknown_continuation_rejected(self):
        path = self.project / TARGETS["codex"]
        path.parent.mkdir()
        original = b'{"hooks":{"Stop":[]}}'
        path.write_bytes(original)
        for flags in ([], ["--remove"]):
            self.assertEqual(self.run_config("codex", "--apply", *flags, code=1)["action"], "refused")
            self.assertEqual(path.read_bytes(), original)
        for platform in ("github-copilot", "antigravity", "opencode"):
            self.run_config(platform, "--allow-followup", "--apply", code=1)
            self.assertFalse((self.project / TARGETS[platform]).exists())

    def test_generated_command_runs_and_honors_budget(self):
        import shlex
        flags = ["--allow-followup", "--used-repairs", "2"]
        self.run_config("codex", "--apply", *flags)
        settings = json.loads((self.project / TARGETS["codex"]).read_text(encoding="utf-8"))
        command = settings["hooks"]["Stop"][0]["hooks"][0]["command"]
        payload = json.loads((ROOT / "tests/fixtures/integrations/codex.json").read_bytes())
        payload["last_assistant_message"] = "已检索知网"
        event = json.dumps(payload).encode()
        result = subprocess.run(shlex.split(command), input=event, cwd=self.project,
                                capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), {})
        self.assertIn(b"review", result.stderr)
        self.assertIn(b"R08", result.stderr)
        self.run_config("codex", "--apply", "--remove", *flags)

    def test_copilot_direct_exec_and_args(self):
        config = json.loads(self.run_config("github-copilot")["content"])
        for hook, fixture in (("sessionStart", "github-copilot-start"), ("agentStop", "github-copilot"),
                              ("subagentStop", "github-copilot-child")):
            command = config["hooks"][hook][0]
            event = (ROOT / "tests/fixtures/integrations" / (fixture + ".json")).read_bytes()
            result = subprocess.run([command["exec"], *command["args"]], cwd=self.project,
                                    input=event, capture_output=True, check=True, timeout=10)
            if hook == "sessionStart":
                self.assertIn("avoid duplicate effects", json.loads(result.stdout)["additionalContext"])
                self.assertIn(b"reminder", result.stderr)
                continue
            self.assertEqual(json.loads(result.stdout), {})
            self.assertIn(b"review" if hook == "subagentStop" else b"no_draft", result.stderr)

    def test_opencode_v1(self):
        target=self.project/'.opencode/plugins/source-first.ts'
        self.run_config("opencode-v1", "--apply")
        data=target.read_text(encoding='utf8')
        self.assertIn("experimental.chat.system.transform",data)
        self.assertNotIn("@argv@",data)
        self.assertIn('"opencode"',data)
        self.run_config("opencode-v1","--remove","--apply")
        self.assertFalse(target.exists())

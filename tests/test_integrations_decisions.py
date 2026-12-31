"""Decision reminders and opt-in local, revision-bound task diagnostics."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "tests" / "fixtures" / "integrations"
BRIDGE = ROOT / "integrations" / "bridge.py"
SECRET = "PRIVATE_PROMPT_SHOULD_NEVER_APPEAR"


def fixture(name, **fields):
    data = json.loads((SAMPLES / (name + ".json")).read_bytes())
    data.update(fields)
    return data


def inspect(platform, event, *flags):
    result = subprocess.run([sys.executable, "-IB", str(BRIDGE), platform, "--inspect", *flags],
                            input=json.dumps(event).encode(), capture_output=True, check=True, timeout=10)
    assert SECRET not in (result.stdout + result.stderr).decode()
    return json.loads(result.stdout)


class Decisions(unittest.TestCase):
    def test_first_request_reminders_never_copy_user_data_or_grant_permissions(self):
        for host, hook in (("codex", "UserPromptSubmit"), ("claude-code", "UserPromptSubmit"),
                           ("cursor", "sessionStart"), ("antigravity", "PreInvocation"),
                           ("github-copilot", "sessionStart"), ("opencode", "context")):
            with self.subTest(host=host):
                event = fixture(host + "-start", transcriptPath=SECRET)
                for key in ("prompt", "initialPrompt", "lastUserInput"):
                    if key in event:
                        event[key] += SECRET
                result = inspect(host, event, "--allow-followup")
                self.assertEqual(result["status"], "reminder")
                self.assertFalse(result["pre_display_blocked"])
                payload = result["response"]
                if host in ("codex", "claude-code"):
                    specific = payload["hookSpecificOutput"]
                    self.assertEqual(specific["hookEventName"], hook)
                    self.assertEqual(set(specific), {"hookEventName", "additionalContext"})
                    text = specific["additionalContext"]
                elif host == "antigravity":
                    text = payload["injectSteps"][0]["systemMessage"]["systemMessage"]
                else:
                    text = payload[{"cursor": "additional_context", "github-copilot": "additionalContext",
                                    "opencode": "text"}[host]]
                for phrase in ("source-first", "ask", "authorization", "target", "success", "repeat"):
                    self.assertIn(phrase, text)
                self.assertNotIn("decision", payload)
                if host != "opencode":
                    config = json.loads((ROOT / "integrations" / host / "example.json").read_bytes())
                    self.assertIn(hook, config.get("hooks", config.get("source-first")))

    def test_prompt_specific_risks_only_change_fixed_guidance(self):
        def guidance(prompt):
            return inspect("codex", fixture("codex-start", prompt=prompt))["signals"]
        self.assertEqual(guidance("写一首春天的小诗"), [])
        self.assertIn("reference", guidance("发给他"))
        self.assertIn("effect", guidance("Deploy to production"))
        self.assertIn("retry", guidance("超时了，再发一次"))
        self.assertEqual(guidance("请重新部署它。"), guidance("请重新部署它。" + SECRET))

    def test_unsupported_and_repeated_hooks_do_not_inject(self):
        for host, fields in (("codex", {"prompt": None}), ("claude-code", {"session_id": ""}),
                             ("cursor", {"session_id": None}),
                             ("github-copilot", {"source": "unknown"}),
                             ("antigravity", {"invocationNum": 1}),
                             ("antigravity", {"invocationNum": False}),
                             ("antigravity", {"lastUserInput": "谢谢"})):
            with self.subTest(host=host, fields=fields):
                self.assertEqual(inspect(host, fixture(host + "-start", **fields))["response"], {})


class TaskCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "authorized.json"
        self.event = fixture("codex", last_assistant_message="Done.")
        self.task = {"schema_version": "4.0", "run_id": "isolated", "turn_id": "task-1",
                     "phase": "deliver", "draft_revision": hashlib.sha256(b"Done.").hexdigest(),
                     "project": "demo", "nodes": [{"id": SECRET, "kind": "requirement",
                                                   "state": "pending"}], "required": [SECRET]}

    def check(self, event=None, run_id="isolated", host="codex"):
        self.file.write_text(json.dumps(self.task), encoding="utf-8")
        return inspect(host, event or self.event, "--task-file", str(self.file), "--run-id", run_id)

    def test_match_checks_pending_and_fulfilled_without_exposing_node_ids(self):
        report = self.check()
        self.assertFalse(report["task_check"]["ready"])
        self.assertGreater(report["task_check"]["issue_count"], 0)
        self.assertEqual(report["response"], {})
        self.task["nodes"][0]["state"] = "fulfilled"
        self.assertTrue(self.check()["task_check"]["ready"])

    def test_stale_or_unbound_task_never_claims_readiness(self):
        for key in ("session_id", "turn_id", "last_assistant_message"):
            report = self.check(dict(self.event, **{key: "other"}))
            self.assertEqual(report["task_check"], {"status": "unbound"})
        self.assertEqual(self.check(run_id="other")["task_check"], {"status": "unbound"})
        self.assertEqual(self.check(host="claude-code")["task_check"], {"status": "unbound"})
        self.task["phase"] = "plan"
        self.assertEqual(self.check()["task_check"], {"status": "unbound"})

    def test_embedded_untrusted_task_and_paths_are_ignored(self):
        event = dict(self.event, task=self.task, task_file=SECRET, transcript_path=SECRET)
        self.assertNotIn("task_check", inspect("codex", event))
        self.assertEqual(inspect("codex", event, "--task-file", str(self.file),
                                 "--run-id", "isolated")["task_check"], {"status": "unavailable"})

    def test_documented_pair_binds_exact_draft_revision(self):
        flags = ["--task-file", str(SAMPLES / "codex-task.json"), "--run-id", "isolated"]
        event = fixture("codex-deliver")
        result = inspect("codex", event, *flags)
        self.assertEqual(result["task_check"], {"status": "evaluated", "ready": True, "issue_count": 0})
        event["last_assistant_message"] += "\n"
        self.assertEqual(inspect("codex", event, *flags)["task_check"], {"status": "unbound"})

    def test_task_rejects_oversize_broken_or_invalid_files(self):
        payload = json.dumps(self.task).encode()
        for raw in (payload.ljust(1048577), b"{", b"\xff", json.dumps(dict(self.task, nodes=[])).encode()):
            with self.subTest(size=len(raw)):
                self.file.write_bytes(raw)
                result = inspect("codex", self.event, "--task-file", str(self.file), "--run-id", "isolated")
                self.assertEqual(result["task_check"], {"status": "unavailable"})
                self.assertEqual(result["response"], {})

    def test_task_diagnostics_cannot_run_as_command_hook_or_trigger_repairs(self):
        state = self.file.with_suffix(".sqlite")
        task = ["--task-file", str(self.file)]
        session = ["--run-id", "isolated"]
        for flags in (task + session, ["--inspect", *task], ["--inspect", *session],
                      ["--inspect", *task, *session, "--allow-followup", "--state", str(state)]):
            result = subprocess.run([sys.executable, "-IB", str(BRIDGE), "codex", *flags],
                                    input=json.dumps(self.event).encode(), capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")
            self.assertFalse(state.exists())


class EvidenceReminders(unittest.TestCase):
    def test_only_inject_matching_questions(self):
        for prompt, signal, phrase in [
                ("请根据纪要写出负责人和预算。", "material", "missing"),
                ("这份报告的上限和实测值相差多少万元？", "quantity", "units"),
                ("我记得上次确认过，照旧处理。", "memory", "speaker"),
                ("这个任务已经导出成功了吗？", "outcome", "readback"),
                ("Summarize the transcript and calculate the total.", "material", "missing"),
                ("Calculate the profit margin.", "quantity", "units"),
                ("What did I confirm last time?", "memory", "speaker"),
                ("Was the export completed?", "outcome", "readback")]:
            with self.subTest(signal=signal, prompt=prompt):
                val = inspect("codex", fixture("codex-start",prompt=prompt+SECRET))
                self.assertIn(signal, val["signals"])
                context = val["response"]["hookSpecificOutput"]["additionalContext"]
                self.assertIn(phrase,context)
                self.assertNotIn(SECRET,context)
                self.assertLess(len(context),800)
        generic = inspect("codex", fixture("codex-start",prompt="虚构一则有关风的寓言。"))
        ctx = generic["response"]["hookSpecificOutput"]["additionalContext"]
        self.assertLessEqual(len(ctx),235)
        self.assertNotIn("readback",ctx)

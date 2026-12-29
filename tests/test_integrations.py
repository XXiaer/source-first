"""Offline native JSON hook tests. No host, network, model or credentials."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "tests" / "fixtures" / "integrations"
BRIDGE = ROOT / "integrations" / "bridge.py"
FLAGGED = "相似度为 99%"


def sample(name, **fields):
    event = json.loads((SAMPLES / (name + ".json")).read_text(encoding="utf-8"))
    event.update(fields)
    return event


class Bridge(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name) / "test state.sqlite"

    def invoke(self, platform, event, *flags):
        raw = event if isinstance(event, bytes) else json.dumps(event).encode()
        return subprocess.run([sys.executable, "-IB", str(BRIDGE), platform,
                               "--state", str(self.state), *flags], input=raw,
                              capture_output=True, timeout=10)

    def inspect(self, platform, event, *flags):
        result = self.invoke(platform, event, "--inspect", *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_codex_local_check_is_advisory_by_default(self):
        result = self.inspect("codex", sample("codex"))
        self.assertEqual(result["status"], "review")
        self.assertIn({"line": 1, "rule": "R01"}, result["errors"])
        self.assertEqual(result["response"], {})
        self.assertNotIn("unsafe", str(result))
        self.assertFalse(result["pre_display_blocked"])

    def test_codex_native_reason_is_safe_and_only_requested_once(self):
        event = sample("codex", last_assistant_message="`SHOULD_NOT_ECHO` https://unverified.invalid/abc\n" + FLAGGED)
        def hook(**changes):
            result = self.invoke("codex", dict(event, **changes), "--allow-followup")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn(b"SHOULD_NOT_ECHO", result.stdout + result.stderr)
            return json.loads(result.stdout)

        first = hook()
        self.assertEqual(first["decision"], "block")
        self.assertIn("L2 R08", first["reason"])
        self.assertNotIn("R01", first["reason"])
        self.assertNotIn("unverified.invalid", first["reason"])
        self.assertEqual(hook(), {})
        self.assertEqual(hook(last_assistant_message="已检索知网"), {})
        self.assertEqual(hook(turn_id="new-id", stop_hook_active=True), {})
        self.assertEqual(hook(turn_id="new-id", last_assistant_message="Done."), {})
        self.assertEqual(hook(session_id="other")["decision"], "block")
        self.assertNotIn(b"SHOULD_NOT_ECHO", self.state.read_bytes())

    def test_missing_external_evidence_alone_does_not_spend_budget(self):
        for platform in ("codex", "claude-code"):
            event = sample(platform)
            event["last_assistant_message"] += "\nrequests==2.3.4\n函数 foo 定义于 `foo.py:3`"
            result = self.inspect(platform, event, "--allow-followup")
            self.assertEqual(result["response"], {})
            self.assertEqual({e["rule"] for e in result["errors"]}, {"R01", "R10", "R11"})
            self.assertFalse(self.state.exists())
        self.inspect("cursor", sample("cursor"), "--allow-followup")
        self.assertEqual(self.inspect("cursor", sample("cursor-stop"), "--allow-followup")["response"], {})

    def test_concurrent_duplicate_stop_reserves_once(self):
        from concurrent.futures import ThreadPoolExecutor
        event = sample("codex", last_assistant_message=FLAGGED)
        with ThreadPoolExecutor(max_workers=3) as pool:
            calls = [pool.submit(self.inspect, "codex", event, "--allow-followup") for _ in range(3)]
        results = [call.result() for call in calls]
        self.assertEqual([item["status"] for item in results], ["review"] * 3)
        self.assertEqual(sum(bool(item["response"]) for item in results), 1)

    def test_unusable_events_and_state_never_look_like_success(self):
        for fields, status in [
            ({"last_assistant_message": None}, "no_draft"),
            ({"last_assistant_message": "  "}, "no_draft"),
            ({"hook_event_name": "Interrupt"}, "stopped"),
            ({"turn_id": None}, "unattributed"),
            ({"session_id": ""}, "unattributed"),
            ({"stop_hook_active": "false"}, "unattributed"),
        ]:
            result = self.inspect("codex", sample("codex", **fields), "--allow-followup")
            self.assertEqual((result["status"], result["response"]), (status, {}))
        for raw in (b"no json", b"[]", b"x" * 1048577):
            result = self.invoke("codex", raw)
            self.assertEqual(json.loads(result.stdout), {})
            self.assertIn(b"invalid_event", result.stderr)
        self.state.mkdir()
        result = self.invoke("codex", sample("codex", last_assistant_message=FLAGGED), "--allow-followup")
        self.assertEqual(json.loads(result.stdout), {})
        self.assertIn(b"state_error", result.stderr)

    def test_claude_separates_parent_and_children_and_limits_repair(self):
        event = sample("claude-code", last_assistant_message=FLAGGED)
        def check(*flags, **fields):
            result = self.inspect("claude-code", dict(event, **fields), "--allow-followup", *flags)
            return result["response"]
        self.assertEqual(check("--used-repairs", "2"), {})
        self.assertEqual(check(background_tasks=[{"status": "running"}]), {})
        self.assertEqual(check(session_crons=[{"id": "scheduled"}]), {})
        self.assertEqual(check("--used-repairs", "1")["decision"], "block")
        self.assertEqual(check(), {})
        self.assertEqual(check(hook_event_name="SubagentStop"), {})
        self.assertEqual(check(hook_event_name="SubagentStop", agent_id="child"), {})
        self.assertEqual(check(session_id="other", stop_hook_active=True), {})
        self.assertEqual(check(session_id="other")["decision"], "block")
        self.assertEqual(check(session_id="other", hook_event_name="SubagentStop", agent_id="child")["decision"], "block")
        self.assertEqual(check(session_id="other", hook_event_name="SubagentStop", agent_id="third"), {})

    def test_cursor_consumes_latest_check_once_by_generation(self):
        flags = ["--allow-followup"]
        def save(**fields):
            fields.setdefault("text", FLAGGED)
            return self.inspect("cursor", sample("cursor", **fields), *flags)
        def stop(**fields):
            return self.inspect("cursor", sample("cursor-stop", **fields), *flags)["response"]

        self.assertEqual(save()["response"], {})
        self.assertEqual(stop(generation_id="other"), {})
        self.assertEqual(stop(conversation_id="elsewhere"), {})
        self.assertIn("R08", stop()["followup_message"])
        save()
        self.assertEqual(stop(), {})
        save(generation_id="b")
        save(generation_id="b", text="Done")
        self.assertEqual(stop(generation_id="b"), {})
        save(generation_id="c")
        self.assertEqual(stop(generation_id="c", status="aborted"), {})
        save(generation_id="c")
        self.assertEqual(stop(generation_id="c"), {})
        save(generation_id="d")
        self.assertEqual(stop(generation_id="d", loop_count=1), {})

    def test_copilot_does_not_use_child_as_main_or_read_transcript(self):
        child = self.inspect("github-copilot", sample("github-copilot-child"), "--allow-followup")
        self.assertEqual((child["status"], child["response"]), ("review", {}))
        self.assertEqual(child["scope"], "subagent")
        main = self.inspect("github-copilot", sample("github-copilot",
                            transcriptPath="never/read.jsonl"), "--allow-followup")
        self.assertEqual((main["status"], main["response"]), ("no_draft", {}))

    def test_antigravity_does_not_classify_idle_as_success(self):
        def inspect(**changes):
            return self.inspect("antigravity", sample("antigravity", **changes))
        self.assertIn("injectSteps", inspect(hookEventName="SessionStart")["response"])
        self.assertEqual(inspect(fullyIdle=False)["status"], "pending")
        self.assertEqual(inspect(terminationReason="USER_CANCELED")["status"], "stopped")
        self.assertEqual(inspect()["status"], "no_draft")
        self.assertEqual(inspect(continuationActive=True)["response"], {})

    def test_opencode_accepts_minimized_plugin_events(self):
        result = self.inspect("opencode", {"event": "context"})
        self.assertIn("source-first", result["response"]["text"])
        observed = self.inspect("opencode", sample("opencode"))
        self.assertEqual((observed["status"], observed["response"]), ("tool_returned", {}))
        failure = self.inspect("opencode", sample("opencode", status="error"))
        self.assertEqual(failure["status"], "tool_error")

    def test_advisory_hook_exposes_only_locations_and_refuses_foreign_db(self):
        import sqlite3
        from contextlib import closing
        draft = sample("codex")
        normal = self.invoke("codex", draft)
        self.assertIn(b"L1 R01", normal.stderr)
        self.assertNotIn(b"unsafe", normal.stderr)
        with closing(sqlite3.connect(str(self.state))) as db:
            db.execute("CREATE TABLE foreign_data (x)")
        result = self.invoke("codex", dict(draft, last_assistant_message=FLAGGED), "--allow-followup")
        self.assertIn(b"state_error", result.stderr)
        self.assertEqual(json.loads(result.stdout), {})
        with closing(sqlite3.connect(str(self.state))) as db:
            self.assertEqual(db.execute("SELECT name FROM sqlite_master").fetchall(), [("foreign_data",)])

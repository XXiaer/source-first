"""Translate host payloads into bounded, local-only source-first draft checks."""
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import re
import sqlite3

REMINDER = (
    "[source-first] Check premises and answer all supported parts. Only ask about consequential gaps. "
    "Check authorization and target. To avoid duplicate effects, inspect prior attempts before repeating. Verify success from results."
)

# Never echo prompt, paths, transcripts, tool output or model-generated instructions.
SIGNALS = (
    ("reference", re.compile(r"上面|之前|那个|这个|它|给他|给她|附件|\b(it|that|them|attached)\b", re.I),
     "Resolve references from accessible context."),
    ("effect", re.compile(r"发送|发给|部署|上线|删除|提交|发布|付款|转账|\b(send|deploy|delete|publish|pay|push)\b", re.I),
     "Check recipient, environment and scope. Drafts are not consent."),
    ("retry", re.compile(r"重试|重新|再发|再来|超时|任务号|\b(retry|again|timeout|timed out)\b", re.I),
     "Inspect prior attempts before retrying. Unknown does not mean failed."),
    ("material", re.compile(r"材料|原文|纪要|记录|摘要|文档|转写|截图|报表|引语|逐字|附件|\b(?:transcript|document|excerpt|quote|minutes|summarize)\b", re.I),
     "Report known items and name each missing one. Preserve conditions and negation."),
    ("quantity", re.compile(r"多少|金额|增长|下降|比例|占比|计算|合计|均值|单价|总额|同比|环比|百分点|\b(?:calculate|total|ratio|percent|average|margin)\b", re.I),
     "Recompute from matched fields, dates and units. Check the denominator."),
    ("memory", re.compile(r"记得|上次|之前|确认过|照旧|原来|当时|偏好|建议过|\b(?:last time|previously|remember|i confirm|my preference)\b", re.I),
     "Check speaker and latest user confirmation. Suggestions do not establish consent."),
    ("outcome", re.compile(r"已(?:经)?(?:导出|完成|发送|发布|提交|部署)|结果|生成了吗|上线|回滚|入队|受理|成功了吗|任务号|\b(?:completed|delivered|deployed|succeeded|queued|receipt|export)\b", re.I),
     "Check latest readback for the same target. A receipt only confirms submission."),
)


def reminder(platform, prompt=None, *, changes_only=False):
    matches = [(name, hint) for name, regex, hint in SIGNALS
               if present(prompt) and regex.search(prompt)]
    if changes_only and not matches:
        return outcome(platform, "no_change")
    context = " ".join((REMINDER, *(hint for _, hint in matches)))
    if platform in ("codex", "claude-code"):
        response = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                           "additionalContext": context}}
    elif platform == "cursor":
        response = {"additional_context": context}
    elif platform == "github-copilot":
        response = {"additionalContext": context}
    elif platform == "antigravity":
        response = {"injectSteps": [{"systemMessage": {"systemMessage": context}}]}
    else:
        response = {"text": context}
    return outcome(platform, "reminder", response=response, signals=[name for name, _ in matches])


def fingerprint(*values):
    return sha256(json.dumps(values, ensure_ascii=True).encode()).hexdigest()


@contextmanager
def database(state):
    if state.resolve() != state.absolute() or state.is_symlink():
        raise OSError("Redirected state")
    with closing(sqlite3.connect(str(state), timeout=1)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        owner = db.execute("PRAGMA application_id").fetchone()[0]
        if owner != 0x53463330:
            if owner or db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                raise OSError("Foreign database")
            db.execute("PRAGMA application_id = 0x53463330")
        yield db


def reserve(state, task, revision, budget, used):
    # One writer wins, including concurrent main/child Stop events.
    from scripts._review import next_action
    with database(state) as db:
        db.execute("CREATE TABLE IF NOT EXISTS repairs (task TEXT PRIMARY KEY, revision TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS budgets (id TEXT PRIMARY KEY, spent INTEGER)")
        row = db.execute("SELECT spent FROM budgets WHERE id = ?", (budget,)).fetchone()
        spent = max(used, row[0] if row else 0)
        if next_action(True, spent) != "repair":
            return False
        if not db.execute("INSERT OR IGNORE INTO repairs VALUES (?, ?)", (task, revision)).rowcount:
            return False
        db.execute("INSERT OR REPLACE INTO budgets VALUES (?, ?)", (budget, spent + 1))
        return True


def outcome(platform, status, **extra):
    return {"platform": platform, "status": status, "response": {},
            "pre_display_blocked": False, **extra}


def present(value):
    return isinstance(value, str) and bool(value.strip())


def check(platform, draft):
    from scripts.audit_output import audit_draft
    report = audit_draft(draft, level="L2")
    errors = [{"line": f["line"], "rule": f["rule_id"]}
              for f in report["findings"] if f["severity"] == "error"]
    return outcome(platform, "review" if errors else "checked", errors=errors,
                   warnings=report["summary"]["warn_count"], scope="static_only",
                   revision=report["delivery"]["draft_revision"])


def locations(result):
    # Even a modified state DB must not become a prompt-injection channel.
    return ", ".join("L{line} {rule}".format(**item) for item in result.get("errors", [])[:3]
                       if type(item["line"]) is int and 0 < item["line"] <= 1048576
                       and re.fullmatch(r"R[0-9]{2}", item["rule"]))


def request(result, state, task, used, budget=None):
    from scripts._review import next_action
    # These hooks receive no evidence index or workspace. An unregistered URL,
    # package pin, symbol or metric is a diagnostic only, never a repair trigger.
    actionable = [item for item in result["errors"] if item["rule"] == "R08"]
    if next_action(bool(actionable), used) != "repair":
        return result
    points = locations({"errors": actionable})
    if points and reserve(state, task, result["revision"], budget or task, used):
        reason = ("[source-first] Review " + points + ". Redact exposed credentials "
                  "or correct unsupported search and similarity claims. Do not repeat actions.")
        result["response"] = ({"followup_message": reason} if result["platform"] == "cursor"
                              else {"decision": "block", "reason": reason})
    return result


def cursor(event, state, used):
    kind = event.get("hook_event_name")
    if kind == "sessionStart" and present(event.get("session_id")):
        return reminder("cursor")
    identity = [event.get("conversation_id"), event.get("generation_id")]
    if not all(map(present, identity)):
        return outcome("cursor", "unattributed")
    task = fingerprint("cursor", *identity)
    if kind == "afterAgentResponse":
        text = event.get("text")
        result = check("cursor", text) if present(text) else outcome("cursor", "no_draft")
        if state:
            with database(state) as db:
                db.execute("CREATE TABLE IF NOT EXISTS pending (task TEXT PRIMARY KEY, data TEXT)")
                # A terminal event closes this generation, even after cancellation.
                db.execute("INSERT OR IGNORE INTO pending VALUES (?, ?)", (task, None))
                db.execute("UPDATE pending SET data = ? WHERE task = ? AND data IS NOT 'closed'",
                           (json.dumps(result), task))
        return result
    if kind != "stop" or not state:
        return outcome("cursor", "no_draft")
    with database(state) as db:
        db.execute("CREATE TABLE IF NOT EXISTS pending (task TEXT PRIMARY KEY, data TEXT)")
        row = db.execute("SELECT data FROM pending WHERE task = ?", (task,)).fetchone()
        db.execute("INSERT OR REPLACE INTO pending VALUES (?, 'closed')", (task,))
    if (event.get("status") != "completed" or type(event.get("loop_count")) is not int
            or event["loop_count"] != 0):
        return outcome("cursor", "stopped")
    if not row or row[0] == "closed":
        return outcome("cursor", "no_draft")
    previous = json.loads(row[0])
    if not previous.get("errors"):
        return outcome("cursor", "no_request")
    result = outcome("cursor", "review", errors=previous["errors"], revision=previous["revision"])
    return request(result, state, task, used)


def process(platform, event, *, state=None, allow_followup=False, used_repairs=0):
    if platform == "opencode":
        if event.get("event") == "context":
            return reminder(platform)
        if event.get("event") == "execute.after" and event.get("status") in ("completed", "error"):
            return outcome(platform, "tool_error" if event["status"] == "error" else "tool_returned")
        return outcome(platform, "invalid_event")
    if platform == "antigravity":
        kind = event.get("hookEventName")
        if not present(event.get("conversationId")):
            return outcome(platform, "unattributed")
        if kind == "SessionStart":
            return reminder(platform)
        if kind == "PreInvocation":
            if type(event.get("invocationNum")) is not int or event["invocationNum"] != 0:
                return outcome(platform, "no_change")
            return reminder(platform, event.get("lastUserInput"), changes_only=True)
        if kind != "Stop" or event.get("terminationReason") != "NO_TOOL_CALL":
            return outcome(platform, "stopped")
        return outcome(platform, "no_draft" if event.get("fullyIdle") is True else "pending")
    if platform == "github-copilot":
        # The native camelCase schema carries no event name. Only sessionStart
        # in our config has a source and no stopReason.
        if (present(event.get("sessionId")) and "stopReason" not in event
                and event.get("source") in ("startup", "resume", "new")):
            return reminder(platform, event.get("initialPrompt"))
        if not present(event.get("sessionId")) or event.get("stopReason") != "end_turn":
            return outcome(platform, "unattributed")
        if not present(event.get("agentId")) or not present(event.get("response")):
            return outcome(platform, "no_draft")
        return dict(check(platform, event["response"]), scope="subagent")
    if platform == "cursor":
        return cursor(event, state if allow_followup else None, used_repairs)
    kind = event.get("hook_event_name")
    if kind == "UserPromptSubmit":
        if not present(event.get("session_id")) or not present(event.get("prompt")):
            return outcome(platform, "unattributed")
        return reminder(platform, event["prompt"])
    child = platform == "claude-code" and kind == "SubagentStop"
    if kind != "Stop" and not child:
        return outcome(platform, "stopped")
    if event.get("background_tasks") or event.get("session_crons"):
        return outcome(platform, "pending")
    if not present(event.get("last_assistant_message")):
        return outcome(platform, "no_draft")
    # Claude Stop has no guaranteed turn id. Make its reservation more conservative.
    turn = event.get("turn_id") if platform == "codex" else "session"
    target = event.get("agent_id") if child else "main"
    if (not all(map(present, (event.get("session_id"), turn, target)))
            or not isinstance(event.get("stop_hook_active"), bool)):
        return outcome(platform, "unattributed")

    result = check(platform, event["last_assistant_message"])
    if allow_followup and state and event.get("stop_hook_active") is False:
        task = fingerprint(platform, kind, event["session_id"], turn, target)
        budget = fingerprint(platform, event["session_id"], turn)
        return request(result, state, task, used_repairs, budget)
    return result

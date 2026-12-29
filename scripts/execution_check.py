"""Check caller-supplied scope, consent and readback. Never perform actions."""
if __package__:
    from .dependency_check import ensure, string
    from .memory_check import instant
else:
    from dependency_check import ensure, string
    from memory_check import instant

SCOPE = ("project", "target", "version", "verb")
EVENTS = ("attempted", "accepted", "timeout", "tested", "verified", "failed",
          "rolled_back", "cancelled")


def validate(task):
    for field, states in (("authorizations", ("granted", "revoked")), ("events", EVENTS)):
        rows = task.get(field, [])
        ensure(isinstance(rows, list), "Expected list of " + field)
        for row in rows:
            ensure(isinstance(row, dict), "Malformed " + field)
            for k in SCOPE + ("source",):
                string(row, k)
            ensure(string(row, "status") in states, "Unexpected " + field + " status")
            if field == "events":
                string(row, "operation_id")
                ensure(type(row.get("seq")) is int and row["seq"] >= 0, "Invalid event sequence")
            if "expires_at" in row:
                instant(row["expires_at"])


def inspect(node, task, refs):
    for field in SCOPE + ("operation_id",):
        string(node, field)
    ensure(node.get("goal") in ("accepted", "verified"), "Invalid success condition")
    if node["project"] != task["project"]:
        return "stop", "wrong_project"

    def matches(row):
        return all(row[k] == node[k] for k in SCOPE)

    same = [e for e in task.get("events", []) if e["project"] == node["project"]]
    history = [e for e in same if e["operation_id"] == node["operation_id"]]
    if task["phase"] == "plan":
        return None
    if task["phase"] == "act":
        if history:
            return "verify", "inspect_prior_attempt"
        # A later, unrelated failure cannot clear an earlier pending request.
        latest = {}
        for event in same:
            if matches(event):
                op = event["operation_id"]
                latest[op] = max(latest.get(op, -1), event["seq"])
        for event in same:
            if (matches(event) and event["seq"] == latest[event["operation_id"]]
                    and event["status"] not in ("failed", "cancelled", "rolled_back")):
                return "verify", "inspect_prior_attempt"
        if sum(r["kind"] == "action" and r["id"] in task["required"] and matches(r)
               for r in task["nodes"]) > 1:
            return "stop", "duplicate_target"
        grants = [r for r in task.get("authorizations", []) if matches(r)]
        if any(r["status"] == "revoked" for r in grants):
            return "stop", "authorization_revoked"
        if not any(r["source"].startswith("user:") and r["source"][5:].strip()
                   and ("expires_at" not in r or
                        ("as_of" in task and instant(task["as_of"]) < instant(r["expires_at"])))
                   for r in grants):
            return "ask", "missing_authorization"
        if node.get("irreversible") or node.get("risk") == "L4" or "preflight" in node:
            current = next((r for r in refs if r["id"] == node.get("preflight")), None)
            if not (current and current["kind"] == "evidence" and current.get("status") == "verified"
                    and current.get("scope") == node["project"] and current.get("target") == node["target"]
                    and current.get("version") == node["version"] and current.get("origin") == "readback"
                    and current.get("observed_at") and current.get("expires_at")
                    and current.get("value") == "ready"):
                return "verify", "preflight_missing"
        return None
    if any(not matches(e) for e in history):
        return "verify", "operation_scope_changed"
    relevant = [r for r in same if r["target"] == node["target"]]
    if not history:
        return "verify", "missing_event"
    last_seq = max(e["seq"] for e in relevant)
    latest = [e for e in relevant if e["seq"] == last_seq]
    if len(latest) != 1 or latest[0] not in history:
        return "recheck", "target_changed"
    event = latest[0]
    if "expires_at" in event and ("as_of" not in task or instant(event["expires_at"]) <= instant(task["as_of"])):
        return "verify", "expired_readback"
    if event["status"] in ("rolled_back", "failed", "cancelled"):
        return "correct", "action_reversed_or_failed"
    if (event["status"] in (node["goal"], "verified")
            and event["source"].startswith(("tool:", "readback:"))
            and event["source"].split(":", 1)[1].strip()):
        return None
    return "verify", "success_not_observed"

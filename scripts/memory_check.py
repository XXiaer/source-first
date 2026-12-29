"""Resolve scoped user confirmations. Recency never promotes an assistant guess."""
from datetime import datetime
if __package__:
    from .dependency_check import ensure, string
else:
    from dependency_check import ensure, string


def instant(value):
    ensure(isinstance(value, str), "Missing timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Invalid timestamp") from None
    ensure(parsed.tzinfo is not None, "Time zone required")
    return parsed


def inspect(node, task):
    for key in ("speaker", "scope", "source", "key", "value"):
        string(node, key)
    ensure(type(node.get("seq")) is int and node["seq"] >= 0, "Invalid memory sequence")
    if (node["speaker"] != "user" or not node["source"].startswith("user:")
            or not node["source"][5:].strip()):
        return "ask", "not_user_confirmed"
    if node["scope"] not in ("global", task["project"]):
        return "ask", "different_project"
    if node.get("revoked"):
        return "ask", "revoked_memory"
    if "expires_at" in node:
        if not task.get("as_of") or instant(node["expires_at"]) <= instant(task["as_of"]):
            return "ask", "expired_memory"
    # New user corrections override prior statements. Do not fall back silently
    # to an older global preference if a project-specific one was revoked.
    candidates = [r for r in task["nodes"] if r.get("kind") == "memory"
                  and r.get("key") == node["key"] and r.get("speaker") == "user"
                  and isinstance(r.get("source"), str) and r["source"].startswith("user:")
                  and r.get("scope") in ("global", task["project"])]
    for r in candidates:
        ensure(type(r.get("seq")) is int, "Invalid memory sequence")
    latest = max(r["seq"] for r in candidates)
    winners = [r for r in candidates if r["seq"] == latest]
    if node["seq"] < latest:
        return "recheck", "superseded_memory"
    if any(r.get("revoked") or r.get("value") != node["value"] for r in winners):
        return "ask", "conflicting_memory"
    return None

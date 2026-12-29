"""Decide when facts need investigation and when only the user can decide."""
from __future__ import annotations
if __package__:
    from .dependency_check import ensure, string
else:
    from dependency_check import ensure, string


def inspect(node, phase):
    kind, state = node["kind"], string(node, "state")
    allowed = {
        "requirement": {"confirmed", "fulfilled", "pending", "ambiguous", "superseded"},
        "assumption": {"verified", "unknown", "refuted", "conflict", "superseded"},
        "decision": {"supported", "unknown", "rejected", "superseded"},
    }
    ensure(state in allowed[kind], "Unexpected state for " + kind)
    if state in ("refuted", "rejected"):
        return "correct", "contradiction"
    if state == "superseded":
        return "recheck", "superseded"
    if state == "ambiguous":
        string(node, "question")
        return "ask", "clarify"
    if state in ("unknown", "conflict"):
        return "verify", "unresolved_premise"
    if kind == "requirement":
        if phase == "deliver" and state != "fulfilled":
            return "complete", "missing_deliverable"
        if phase == "act" and state == "pending":
            return "ask", "unconfirmed_requirement"
    if state == "verified" and not node.get("depends_on"):
        return "verify", "missing_observation"
    if kind == "decision" and not node.get("depends_on"):
        return "verify", "unsupported_decision"
    return None

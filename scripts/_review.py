"""Host-neutral decisions. No side effects or model credentials."""
from __future__ import annotations


def next_action(unresolved: bool, used_repairs: int, *, changed=True, cancelled=False) -> str:
    """One budget per original task, shared by host and core."""
    if type(used_repairs) is not int or used_repairs < 0:
        raise ValueError("used_repairs must be a nonnegative integer")
    if cancelled:
        return "stop"
    if not unresolved:
        return "deliver"
    if not changed or used_repairs >= 2:
        return "qualify"
    return "repair"


def effective_votes(votes, linked, *, strict=False, author=None, applicable=None):
    """Never count repeated opinions on one evidence set as new evidence.

    A counter-reference denotes material *against* the claim. A reviewer who
    resolved an apparent discrepancy should explain that in countercheck.
    """
    result = []
    authors = {v.get("reviewer_id") for v in votes if v["review_mode"] == "self"}
    authors.add(author)
    authors.discard(None)
    for vote in votes:
        current = dict(vote)
        refs = vote.get("counter_refs", [])
        reviewer = vote.get("reviewer_id")
        independent = vote["review_mode"] != "self"
        if refs:
            valid = all(linked[k] and linked[k]["outcome"] == "verified" and
                        (not applicable or applicable(linked[k])) and
                        (linked[k].get("text") or linked[k].get("record") or linked[k].get("state"))
                        for k in refs)
            current["verdict"] = "conflict" if valid else "insufficient"
        elif independent and vote["verdict"] == "supported":
            if reviewer in authors or (strict and (
                    not reviewer or "counter_refs" not in vote or
                    not vote.get("countercheck", "").strip())):
                current["verdict"] = "insufficient"
        result.append(current)
    return result


def combine(check, votes, independent_required):
    """Reviewers cannot override an absence of evidence or a contradiction."""
    labels = {v["verdict"] for v in votes}
    if "conflict" in labels or {"supported", "contradicted"} <= labels:
        return "conflict"
    if check in {"conflict", "contradicted", "insufficient"}:
        return check
    if "contradicted" in labels:
        return "contradicted"
    if "insufficient" in labels:
        return "insufficient"
    if independent_required and not any(v["review_mode"] != "self" for v in votes):
        return "insufficient"
    if check == "needs_review" and "supported" not in labels:
        return "insufficient"
    return "supported"

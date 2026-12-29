"""Require support for each typed premise, never infer generality from a sample."""
if __package__:
    from . import source_check
    from .dependency_check import ensure
else:
    import source_check
    from dependency_check import ensure


def inspect(node, refs):
    ensure(node.get("basis", "fact") in ("fact", "preference", "derivation"), "Invalid basis")
    ensure("value" not in node or isinstance(node["value"], str), "Invalid decision value")
    if not refs:
        return "verify", "missing_support"
    if node.get("basis") == "preference":
        if not any(r["kind"] == "memory" and r["key"] == node.get("key")
                   and r["value"] == node.get("value") for r in refs):
            return "ask", "unconfirmed_preference"
        return None
    sources = [r for r in refs if r["kind"] == "evidence"]
    if node.get("basis") == "derivation":
        if (all(r["kind"] in ("decision", "assumption") for r in refs)
                and isinstance(node.get("rule"), str) and node["rule"].strip()
                and all(r.get("basis") != "preference" for r in refs)):
            return None
        return "verify", "missing_derivation"
    match = [r for r in sources if source_check.covers(r, node)]
    minimum = node.get("min_sources", 1)
    ensure(type(minimum) is int and minimum >= 1, "Invalid min_sources")
    if len({r["origin"] for r in match}) < minimum:
        return "verify", "insufficient_independent_support"
    if len({r["subject"] for r in match}) != 1:
        return "verify", "ambiguous_subject"
    # A claim can never silently widen an observation's explicit limits.
    for r in match:
        for k in ("population", "relation", "quantifier", "metric", "unit", "direction", "period",
                  "version", "target", "asset", "region", "interval", "channel"):
            if k in r and k not in node:
                return "verify", "missing_scope"
    values = {r["value"] for r in match}
    if len(values) > 1:
        return "verify", "conflicting_observations"
    if "value" in node and node["value"] not in values:
        return "correct", "value_mismatch"
    return None

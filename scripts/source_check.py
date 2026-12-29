"""Check provenance, validity and media boundaries of supplied observations."""
if __package__:
    from .dependency_check import ensure, string
    from .memory_check import instant
else:
    from dependency_check import ensure, string
    from memory_check import instant


def interval(row):
    pair = row.get("interval")
    ensure(isinstance(pair, list) and len(pair) == 2 and
           all(type(x) in (int, float) and 0 <= x < 1e12 for x in pair)
           and pair[0] < pair[1], "Invalid half-open interval")
    return pair


def inspect(node, task):
    for key in ("origin", "location", "subject", "status"):
        string(node, key)
    status = node["status"]
    ensure(status in {"verified", "blocked", "source_failed", "not_found", "ambiguous"},
           "Invalid evidence outcome")
    ensure(node.get("use", "support") in ("support", "disclose"), "Unknown use")
    if node.get("use") == "disclose":
        return None if status != "verified" else ("verify", "unexpected_success")
    if status != "verified":
        return "verify", "unverified_observation"
    string(node, "value")
    if node.get("superseded"):
        return "recheck", "superseded_evidence"
    if node.get("scope", task["project"]) not in (task["project"], "global"):
        return "verify", "different_project"
    if "valid_from" in node:
        if not task.get("as_of") or instant(task["as_of"]) < instant(node["valid_from"]):
            return "verify", "not_yet_valid"
    if "expires_at" in node:
        if not task.get("as_of") or instant(task["as_of"]) >= instant(node["expires_at"]):
            return "verify", "stale_evidence"
    if "observed_at" in node and "as_of" not in task:
        return "verify", "missing_reference_time"
    if "observed_at" in node and task.get("as_of") and instant(node["observed_at"]) > instant(task["as_of"]):
        return "verify", "future_evidence"
    if "modality" in node:
        ensure(node["modality"] in ("image", "audio", "video", "pdf", "sheet"), "Unknown modality")
        string(node, "asset")
        channels = {"audio": ("sound", "transcript"), "video": ("frames", "sound", "subtitles"),
                    "pdf": ("page", "text", "ocr"), "sheet": ("cell", "values", "formula"),
                    "image": ("pixels", "ocr")}
        ensure(string(node, "channel") in channels[node["modality"]], "Invalid media channel")
        if node["modality"] in ("video", "audio"):
            interval(node)
        if node["modality"] in ("pdf", "sheet"):
            string(node, "region")
    # A contradictory record must not vanish simply by omitting its ID from dependencies.
    scope = ("subject", "asset", "channel", "region", "interval", "version", "modality",
             "period", "population", "unit", "metric", "relation", "target", "quantifier")
    for other in task["nodes"]:
        if (other is node or other.get("kind") != "evidence" or other.get("superseded")
                or other.get("scope", task["project"]) not in (task["project"], "global")
                or other.get("status") != "verified" or (other.get("value") == node["value"]
                    and other.get("direction") == node.get("direction"))):
            continue
        if other.get("valid_from") and task.get("as_of") and instant(other["valid_from"]) > instant(task["as_of"]):
            continue
        if other.get("expires_at") and task.get("as_of") and instant(other["expires_at"]) <= instant(task["as_of"]):
            continue
        if all(node.get(k) == other.get(k) for k in scope):
            return "verify", "conflicting_observations"
    return None


def covers(source, claim):
    if source.get("use") == "disclose" or source.get("status") != "verified":
        return False
    for key in ("subject", "target", "asset", "modality", "region", "channel", "version", "population",
                "relation", "metric", "unit", "direction", "period", "quantifier"):
        if key in claim and string(claim, key) != source.get(key):
            return False
    if "interval" in claim:
        a, b = interval(claim)
        if "interval" not in source:
            return False
        start, end = interval(source)
        if not (start <= a and b <= end):
            return False
    if "asset" in claim:
        string(claim, "channel")
        if source.get("modality") in ("audio", "video") and "interval" not in claim:
            return False
        if source.get("region") and "region" not in claim:
            return False
    if claim.get("fresh_after"):
        if not source.get("observed_at") or instant(source["observed_at"]) < instant(claim["fresh_after"]):
            return False
    return True

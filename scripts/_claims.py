"""Validate v3/v4 claim packets and link them to supplied observations.

The host owns event provenance. A well-formed packet is not an attestation.
Only identifiers, statuses and locations in the draft go into the result.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation, localcontext

if __package__:
    from . import _checks, _review, scope_check as scope, number_normalize, quantity_check, statement_check
else:
    import _checks, _review, scope_check as scope, number_normalize, quantity_check, statement_check

ID = re.compile(r"[\w.-]{1,96}")
KINDS = {"fact", "quote", "calculation", "execution", "field", "inference", "lookup_failure"}
STATES = {"attempted", "accepted", "tested", "confirmed", "failed", "rolled_back", "cancelled"}
OUTCOMES = {"verified", "not_found", "source_failed", "blocked", "ambiguous"}
VERDICTS = {"supported", "insufficient", "contradicted", "conflict"}
MODES = {"self", "independent", "multi_model"}
# Secondary detector for consequential statements left out of the host ledger.
SIGNAL = re.compile(
    r"https?://[^\s)）]+|10\.\d{4,9}/\S+|\d+(?:\.\d+)?\s*(?:%|个百分点|倍|年)"
    r"|(?<!\w)v?\d+\.\d+\.\d+|(?:已|成功)(?:完成|提交|部署|上线|发布|运行|发送|通过|验证)"
    r"|(?:测试|部署|上传|发送)(?:成功|通过|完成)|不存在|研究表明|[`][^`\n]+\.(?:py|ts|js|md)(?::\S+)?[`]"
    r"|从未(?:发布|上架)|已(?:全部|正式|完全)(?:完成|上线|部署)"
    r"|\b(?:deployed|published|verified|tests passed|pip install|npm install)\b", re.I)


def revision(text):
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def string(row, key):
    value = row.get(key)
    require(isinstance(value, str) and value.strip(), "Missing or invalid " + key)
    return value


def identifier(row, key):
    value = string(row, key)
    require(ID.fullmatch(value), "Invalid identifier " + key)
    return value


def rows(packet, key):
    values = packet.get(key)
    require(isinstance(values, list) and all(isinstance(v, dict) for v in values),
            "Expected array of objects: " + key)
    return values


def unique(items, key):
    index = {identifier(x, key): x for x in items}
    require(len(index) == len(items), "Duplicate " + key)
    return index


def ids(row, key, valid):
    values = row.get(key)
    require(isinstance(values, list) and all(isinstance(i, str) and i in valid for i in values)
            and len(values) == len(set(values)), "Invalid or unknown " + key)
    return values


def timestamp(value):
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Expected ISO 8601 timestamp") from None
    require(t.tzinfo is not None, "Time zone required")
    return t


def validate(text, p, review):
    require(isinstance(p, dict) and p.get("schema_version") in ("3.0", "4.0"), "Expected claims 3.0 or 4.0")
    require(p.get("draft_revision") == revision(text), "Stale draft_revision")
    for key in ("run_id", "turn_id"):
        identifier(p, key)
    if "author_id" in p:
        identifier(p, "author_id")
    for k in ("changed", "cancelled"):
        require(k not in p or type(p[k]) is bool, "Invalid " + k)
    obs = unique(rows(p, "observations"), "observation_id")
    claims = unique(rows(p, "claims"), "claim_id")
    require(claims and ids(p, "required", claims), "Missing claims or required IDs")
    for o in obs.values():
        string(o, "origin")
        string(o, "location")
        timestamp(string(o, "observed_at"))
        require(string(o, "outcome") in OUTCOMES, "Invalid outcome")
        for field in ("evidence_id", "target", "state", "text", "subject"):
            if field in o:
                string(o, field)
        for field in ("valid_from", "valid_until"):
            if field in o:
                timestamp(string(o, field))
        if "valid_from" in o and "valid_until" in o:
            require(timestamp(o["valid_from"]) < timestamp(o["valid_until"]), "Empty validity window")
    for c in claims.values():
        require(string(c, "kind") in KINDS, "Unknown kind")
        require("steps" not in c or c["kind"] == "calculation", "Only calculations accept steps")
        string(c, "subject")
        string(c, "predicate")
        span = c.get("span")
        require(isinstance(span, list) and len(span) == 2 and all(type(x) is int for x in span)
                and 0 <= span[0] < span[1] <= len(text) and text[slice(*span)].strip(),
                "Invalid span (expected nonempty character range)")
        ids(c, "evidence_refs", obs)
        if "as_of" in c:
            timestamp(string(c, "as_of"))
        for field in ("population", "statistic", "quantifier"):
            if field in c:
                string(c, field)
        if c["kind"] == "field":
            require(string(c, "field") in {"title", "version_or_date", "year", "authors",
                                         "author_count", "license", "latest_version", "lineno"},
                    "Unsupported metadata field")
            string(c, "value")
        elif c["kind"] == "execution":
            string(c, "target")
            require(string(c, "state") in STATES, "Unknown execution state")
    votes = {key: [] for key in claims}
    if review is not None:
        require(isinstance(review, dict) and all(p[k] == review.get(k) for k in
                ("schema_version", "draft_revision", "run_id", "turn_id")), "Stale review")
        seen = set()
        for item in rows(review, "reviews"):
            key = identifier(item, "claim_id")
            mode = string(item, "review_mode")
            require(key in claims and mode in MODES, "Invalid review key/mode")
            uid = (key, mode, identifier(item, "reviewer_id") if "reviewer_id" in item else "")
            require(uid not in seen, "Duplicate review")
            seen.add(uid)
            require(string(item, "verdict") in VERDICTS, "Invalid verdict")
            string(item, "reason")
            if "counter_refs" in item:
                ids(item, "counter_refs", obs)
            if "countercheck" in item:
                require(isinstance(item["countercheck"], str), "Invalid countercheck")
            require(set(ids(item, "evidence_refs", obs)) == set(claims[key]["evidence_refs"]),
                    "Review must assess the same evidence set")
            votes[key].append(item)
    return obs, claims, votes


def _pair(items):
    return isinstance(items, list) and len(items) == 2 and all(
        isinstance(x, str) and x.strip() for x in items)


def _occurrences(value, unit, text):
    """Locate a decimal and the optional unit without matching IDs or unit prefixes."""
    if unit and not re.fullmatch(r"[A-Za-z%\u4e00-\u9fff/²³]{1,16}", unit):
        return ()
    suffix = r"\s*" + re.escape(quantity_check.normalize(unit))
    if unit and unit[-1].isascii():
        suffix += r"(?![A-Za-z0-9_/])"
    suffix += {"元": r"(?!素|件|组|数据)", "单": r"(?!位|独|据|价)",
               "人": r"(?!民|口|员|均)", "家": r"(?!庭)", "秒": r"(?!表)"}.get(unit, "")
    # Keep the literal scale of typed quantities ("2 万元" is not "2 元").
    clean = quantity_check.normalize(text)
    if unit and not re.fullmatch(r"[%倍人名家例次件台份]|个百分点", unit):
        normalized = clean
    else:
        normalized = number_normalize.normalize(clean)
    return re.finditer(r"(?<![\w.%-])" + re.escape(value) + r"(?!\d|\.\d)" + suffix,
                       normalized, re.ASCII)


def _bound_inputs(c, args, evidence, op, result_unit):
    """Check explicit units, compatible operations and one source occurrence per input."""
    units = c.get("operand_units", ["", ""])
    if "operand_units" in c:
        if not _pair(units):
            return False
        left, right = units
        if op in ("sum", "difference") and not (left == right == result_unit):
            return False
        if op in ("growth_percent", "ratio_percent", "percentage_points") and left != right:
            return False
        if op == "percentage_points" and left != "%":
            return False
        if op == "product" and not quantity_check.product_unit(left, right, result_unit):
            return False
        if op == "ratio" and result_unit not in ("", left, left + "/" + right):
            return False
    elif result_unit and op in ("sum", "difference"):
        units = [result_unit, result_unit]
    by_id = {o["observation_id"]: o.get("text", "") for o in evidence}
    refs = c.get("operand_refs")
    if "operand_refs" in c and (not _pair(refs) or not set(refs) <= by_id.keys()):
        return False
    infer = "operand_units" not in c and op in ("ratio_percent", "growth_percent", "percentage_points", "product")
    options = []
    for i, (value, unit) in enumerate(zip(args, units)):
        locations = {}
        for key in ([refs[i]] if refs is not None else by_id):
            for match in _occurrences(value, unit, by_id[key]):
                token = quantity_check.INPUT_UNIT.match(match.string, match.end()) if infer else None
                label = token[0] if token else ""
                locations.setdefault(label, set()).add((key, match.start()))
        options.append(locations)
    # A repeated value still needs two observations. A ratio of typed counts
    # cannot silently use a year, an order ID or a different physical unit.
    if infer and op == "product":
        # Omitted annotations cannot turn a typed product into an arbitrary result.
        if any(len(group) != 1 for group in options):
            return False
        left, right = (next(iter(group)) for group in options)
        if not (left or right or result_unit):
            return len(options[0][left] | options[1][right]) >= 2
        return (bool(left and right and result_unit)
                and quantity_check.product_unit(left, right, result_unit)
                and len(options[0][left] | options[1][right]) >= 2)
    labels = options[0].keys() & options[1].keys()
    if infer and op == "percentage_points":
        labels = labels & {"%"}
    return any(len(options[0][key] | options[1][key]) >= 2 for key in labels)


def calculation(c, text, evidence):
    """Closed operation list, decimal arithmetic and finite literal inputs."""
    if "steps" in c:
        if __package__:
            from . import _steps
        else:
            import _steps
        return _steps.verify(c, text, evidence, _occurrences)
    args = c.get("operands")
    answer = c.get("value")
    unit = c.get("unit", "")
    if not (isinstance(args, list) and len(args) == 2 and isinstance(unit, str)):
        return "insufficient"
    if not all(isinstance(x, str) and re.fullmatch(r"-?\d{1,24}(?:\.\d{1,12})?", x)
               for x in args + [answer]):
        return "insufficient"
    op = c.get("operation")
    if not isinstance(op, str) or not _bound_inputs(c, args, evidence, op, unit):
        return "insufficient"
    if not any(_occurrences(answer, unit, text)):
        return "insufficient"
    stated = [value for _, value in quantity_check.amounts(quantity_check.normalize(text))]
    intended = [value for _, value in quantity_check.amounts(answer + unit)]
    if stated != intended:
        return "insufficient"
    a, b = map(Decimal, args)
    with localcontext() as ctx:
        ctx.prec = 80
        ops = {"sum": lambda: a+b, "difference": lambda: a-b, "product": lambda: a*b,
               "ratio": lambda: a/b, "ratio_percent": lambda: a*100/b,
               "growth_percent": lambda: (b-a)*100/a,
               "percentage_points": lambda: b-a}
        if op not in ops or (op.endswith("_percent") and unit != "%"):
            return "insufficient"
        if op == "percentage_points" and unit not in ("个百分点", "pp"):
            return "insufficient"
        try:
            expected = ops[op]()
            places = c.get("decimal_places")
            if places is not None:
                if type(places) is not int or not 0 <= places <= 12:
                    return "insufficient"
                expected = expected.quantize(Decimal(1).scaleb(-places))
        except (InvalidOperation, ZeroDivisionError):
            return "insufficient"
        return "supported" if expected == Decimal(answer) else "contradicted"


def link(observation, index):
    if "evidence_id" not in observation:
        if observation["origin"] not in {"material", "tool", "readback", "user", "browser"}:
            return None
        return observation
    records = index.get(observation["evidence_id"], [])
    if len(records) != 1:
        return None
    r = records[0]
    if r.get("status") != observation["outcome"]:
        return None
    # Never upgrade a metadata record through a model-provided excerpt.
    snippet = r.get("excerpt", "") if r.get("evidence_scope") in (
        "excerpt", "fulltext", "abstract") else ""
    return {**observation, "text": snippet, "record": r,
            "observed_at": r.get("checked_at") or observation["observed_at"]}


def in_window(c, observation):
    """A claim's as_of is both its applicability point and the minimum check time."""
    checked = timestamp(observation["observed_at"])
    at = timestamp(c["as_of"]) if c.get("as_of") else checked
    if checked < at:
        return False
    for row in (observation, observation.get("record", {})):
        if "valid_from" in row and timestamp(string(row, "valid_from")) > at:
            return False
        if "valid_until" in row and timestamp(string(row, "valid_until")) <= at:
            return False
    return True


def failure_disclosure(c, text, evidence):
    """A failed observation can substantiate a narrowly scoped failure notice."""
    if c["kind"] not in ("fact", "lookup_failure") or len(evidence) != 1:
        return False
    o = evidence[0]
    if o["outcome"] not in ("source_failed", "blocked") or not scope.FAILURE.search(text):
        return False
    rec = o.get("record", {})
    targets = [x for x in (rec.get("locator"), rec.get("title"), o.get("target"), o.get("subject")) if x]
    if not targets and scope.mentions(text, c["subject"]):
        targets = [c["subject"]]
    if not targets and re.search(r"[a-z0-9._-]+", text, re.I | re.ASCII):
        return False
    if targets and not any(scope.mentions(text, target) for target in targets):
        return False
    # No extra conclusions in a failure notice. Split additional claims into their own spans.
    if scope.asserted(text, scope.ABSENT) or scope.asserted(text, scope.COMPLETE):
        return False
    for target in targets:
        text = text.replace(target, "")
    for clause in re.split(r"[，,。；;\n]", text):
        if not clause.strip() or scope.HEDGE.search(clause) or re.fullmatch(
                r"\s*(?:暂不判断|暂不下结论|暂不作判断|无法判断|结果未知|未核验)[。.\s]*", clause):
            continue
        if not scope.FAILURE.search(clause) or re.search(r"但|所以|因此|证实|确认|成功|已(?:经)?发布", clause):
            return False
    return True


def execution(c, text, evidence, observations):
    target, state = c["target"], c["state"]
    if not scope.consistent_readback(text, target, state):
        return "insufficient"
    if any(x != target for x in scope.JOB.findall(text)):
        return "insufficient"
    if (re.fullmatch(r"[A-Za-z][\w.-]*\d[\w.-]*", target, re.ASCII)
            and re.search(r"(?<![\w.-])[A-Za-z]+\d+(?![\w.-])", text, re.ASCII)
            and not scope.mentions(text, target)):
        return "insufficient"

    def eligible(o):
        return (o and o.get("target") == target and o["origin"] in ("tool", "readback")
                and "record" not in o and o["outcome"] == "verified" and o.get("state") in STATES)
    matching = [o for o in evidence if eligible(o) and o["state"] == state
                and (state != "confirmed" or o["origin"] == "readback")]
    matching = [o for o in matching if scope.consistent_readback(o.get("text"), target, state)]
    if not matching:
        return "insufficient"
    # Ordering depends on event timestamps, never JSON order or selective references.
    timeline = [o for o in observations if eligible(o)]
    latest = max(timestamp(o["observed_at"]) for o in timeline)
    states = {o["state"] for o in timeline if timestamp(o["observed_at"]) == latest}
    if len(states) > 1:
        return "conflict"
    if state not in states:
        return "contradicted" if states & {"failed", "rolled_back", "cancelled"} else "insufficient"
    if not any(timestamp(o["observed_at"]) == latest for o in matching):
        return "insufficient"
    return "supported"


def deterministic(c, text, evidence, observations=None):
    if not evidence or any(not o or not in_window(c, o) for o in evidence):
        return "insufficient"
    if any(o.get("subject", c["subject"]) != c["subject"] for o in evidence):
        return "insufficient"
    if any(o["outcome"] != "verified" for o in evidence):
        return "supported" if failure_disclosure(c, text, evidence) else "insufficient"
    if c["kind"] == "lookup_failure":
        return "insufficient"
    sources = "\n".join(o.get("text", "") for o in evidence)
    kind = c["kind"]
    # Do not let one true quantity or a self-signed fact cover extra assertions.
    if kind not in ("execution", "quote") and (scope.asserted(text, scope.COMPLETE) or re.search(
            r"已(?:经)?(?:部署|上线|提交|发送|执行|运行)|(?:部署|上传|发送|测试)(?:成功|通过)|\b(?:I|we) (?:deployed|sent|ran)\b",
            text, re.I)):
        return "insufficient"
    if kind in ("fact", "inference", "execution") and any(quantity_check.unsupported(text, sources)):
        return "insufficient"
    if kind in ("calculation", "execution", "field"):
        amounts = _checks.PCT.findall(number_normalize.normalize(text))
        if amounts and (kind != "calculation" or amounts != _checks.PCT.findall(
                number_normalize.normalize(str(c.get("value")) + str(c.get("unit"))))):
            return "insufficient"
    if kind == "field":
        field = c["field"]
        expected = _checks.norm(c["value"])
        if re.fullmatch(r"\d+(?:\.\d+)*", expected):
            if not re.search(r"(?<![\d.])"+re.escape(expected)+r"(?!\d|\.\d)", text):
                return "insufficient"
        elif expected not in _checks.norm(text):
            return "insufficient"
        vals = set()
        for o in evidence:
            rec = o.get("record", {})
            val = rec.get(field, (rec.get("raw_ref") or {}).get(field))
            if val is not None and val != "":
                vals.add(_checks.norm(val))
        if len(vals) > 1:
            return "conflict"
        if not vals:
            return "insufficient"
        return "supported" if expected in vals else "contradicted"
    if kind == "execution":
        return execution(c, text, evidence, observations or evidence)
    if not sources.strip():
        return "insufficient"
    if kind == "calculation":
        return calculation(c, text, evidence)
    if kind == "quote":
        quote = c.get("value", text)
        if not isinstance(quote, str) or not quote.strip() or quote not in text or not statement_check.faithful(quote, sources):
            return "insufficient"
        if quote == text:
            return "supported"
    for field in ("population", "statistic", "quantifier"):
        if field in c and not all(scope.label_present(field, c[field], s) for s in (text, sources)):
            return "insufficient"
    if statement_check.problem(text, sources):
        return "insufficient"
    if not scope.scope_ok(text, sources) or scope.polarity_conflict(text, sources):
        return "insufficient"
    for clause, amount in _checks.quantities(text):
        if not _checks.matches_quantity(clause, sources, *amount.groups()):
            return "insufficient"
    return "needs_review"


def assess(text, p, review, records, level, blocked=False):
    obs, claims, votes = validate(text, p, review)
    index = {}
    for rec in records:
        index.setdefault(rec.get("evidence_id"), []).append(rec)
    linked = {k:link(o, index) for k,o in obs.items()}
    results = []
    unresolved = []
    covered = []
    for key, c in claims.items():
        a, b = c["span"]
        covered.append((a, b))
        evidence = [linked[k] for k in c["evidence_refs"]]
        check = deterministic(c, text[a:b], evidence, linked.values())
        opinions = _review.effective_votes(votes[key], linked, strict=p["schema_version"] == "4.0",
                                          author=p.get("author_id"),
                                          applicable=lambda o: (in_window(c, o) and
                                              o.get("subject", c["subject"]) == c["subject"]))
        verdict = _review.combine(check, opinions, level == "L4" or c.get("risk") == "L4")
        if verdict != "supported":
            unresolved.append(key)
        results.append({"claim_id":key, "line":text.count("\n",0,a)+1,
                        "check":check, "verdict":verdict,
                        "evidence_sets":len({frozenset(v["evidence_refs"]) for v in opinions}),
                        "review_modes":sorted({v["review_mode"] for v in votes[key]})})
    gaps = sorted({text.count("\n",0,m.start())+1 for pattern in (
                   SIGNAL, number_normalize.CHINESE, quantity_check.AMOUNT, scope.COMPLETE,
                   scope.FAILED, statement_check.CONFIRMATION)
                   for m in pattern.finditer(text)
                   if not any(a <= m.start() and b >= m.end() for a,b in covered)})
    action = _review.next_action(bool(unresolved or gaps or blocked), p.get("used_repairs",0),
                                 changed=p.get("changed",True), cancelled=p.get("cancelled",False))
    return {"scope":"structured","draft_revision":revision(text),"required":len(p["required"]),
            "checked":len(results),"unresolved":unresolved,"unmapped_lines":gaps,
            "results":results,"action":action,"ready":action=="deliver"}

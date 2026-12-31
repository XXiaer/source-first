"""Bind declared answer fields to a revision, spans and local material IDs.

A map can show an omission or a contradiction. It cannot certify that the
declared fields capture the whole request, or that a paraphrase is faithful.
"""
import re

if __package__:
    from . import _claims, _checks, quantity_check, statement_check, scope_check
    from .dependency_check import ensure, identifiers
else:
    import _claims, _checks, quantity_check, statement_check, scope_check
    from dependency_check import ensure, identifiers


_UNKNOWN = re.compile(
    r"未明确|未列出|没有给出|未(?:公布|披露|显示|提供|注明|确定|提及)|暂缺|不清楚|缺少|不详|待确认"
    r"|(?:无法|不能|尚难)(?:由此|据此|准确|直接)?(?:确认|确定|判断|推断|得知|计算|推算)"
    r"|\b(?:not (?:given|provided|specified|stated|known|reported|recorded)|cannot determine|unclear|no .{0,24}on file)\b", re.I)
_CONFLICT = re.compile(r"冲突|不一致|相互矛盾|说法不同|相左|\b(?:contradict\w*|conflict\w*|disagree\w*)\b", re.I)


def discloses_gap(text):
    return bool(statement_check.UNKNOWN.search(text) or _UNKNOWN.search(text))


def required(source):
    if "required_fields" not in source:
        return []
    names = source["required_fields"]
    ensure(isinstance(names, list) and 1 <= len(names) <= 128 and
           all(isinstance(n, str) and n == n.strip() and 1 <= len(n) <= 96 and
               n.isprintable() for n in names) and len(set(names)) == len(names),
           "Expected 1..128 distinct, nonempty field names")
    return names


def template(handoff, findings):
    names = required(handoff)
    if not names:
        return {}
    rows = {r["field"]: r["refs"] for r in findings}
    ensure(len(rows) == len(findings) and rows.keys() == set(names), "Extraction field mismatch")
    return {"coverage_template": dict(
        packet_id=handoff["packet_id"], draft_revision=handoff["draft_revision"],
        fields=[dict(field=k, status="unchecked", refs=rows[k], span=None) for k in names])}


def _consistent(text, excerpts):
    source = "\n".join(excerpts)
    if statement_check.problem(text, source) or any(quantity_check.unsupported(text, source)):
        return False
    if scope_check.pending_target(text, [
            dict(status="verified", evidence_scope="excerpt", excerpt=s) for s in excerpts]):
        return False
    return all(any(_checks.matches_quantity(part, item, *metric.groups()) or
                   quantity_check.exact_derivation(part, item, *metric.groups(), context=text)
                   for item in excerpts) for part, metric in _checks.quantities(text))


def _stated_amount(field, materials):
    """Only flag an explicit, unqualified amount directly following the requested field."""
    marker = re.compile(re.escape(field) + r"\s*(?:为|是|[:：])?\s*")
    for source in materials:
        for part in statement_check.CLAUSE.split(source):
            m = marker.search(part)
            if not m or discloses_gap(part) or statement_check.TENTATIVE.search(part):
                continue
            tail = quantity_check.normalize(part[m.end():])
            if quantity_check.AMOUNT.match(tail) or _checks.PCT.match(tail):
                return True
    return False


def check(draft, handoff, coverage, claims=None):
    names = required(handoff)
    if not names:
        ensure(coverage is None, "--coverage requires required_fields in --materials")
        return None
    rows = {}
    if coverage is not None:
        ensure(isinstance(coverage, dict) and set(coverage) == {"packet_id", "draft_revision", "fields"}
               and handoff["packet_id"] == coverage["packet_id"]
               and _claims.revision(draft) == coverage["draft_revision"], "Invalid or stale coverage")
        fields = _claims.rows(coverage, "fields")
        for row in fields:
            ensure(set(row) == {"field", "status", "refs", "span"} and row["field"] in names
                   and row["field"] not in rows, "Unknown or duplicate field")
            rows[row["field"]] = row

    by_id = {r["id"]: r["text"] for r in handoff["materials"]}
    used, unresolved = set(), []
    if claims is not None:
        _claims.validate(draft, claims, None)
    for index, name in enumerate(names):
        row = rows.get(name)
        if row is None:
            unresolved.append(dict(index=index, reason="missing"))
            continue
        refs = identifiers(row["refs"])
        ensure(set(refs) <= by_id.keys(), "Unknown material reference")
        state, span = row["status"], row["span"]
        ensure(state in ("answered", "unknown", "conflict", "unchecked"), "Invalid field status")
        if state == "unchecked":
            unresolved.append(dict(index=index, reason="unchecked"))
            continue
        ensure(isinstance(span, list) and len(span) == 2 and all(type(x) is int for x in span)
               and 0 <= span[0] < span[1] <= len(draft) and draft[slice(*span)].strip(), "Invalid field span")
        text = draft[slice(*span)]
        gap = discloses_gap(text)
        conflict = bool(_CONFLICT.search(text))
        reason = None
        if tuple(span) in used:
            reason = "reused_span"
        elif state == "unknown":
            if not gap:
                reason = "unnamed_gap"
            elif _stated_amount(name, by_id.values()):
                reason = "known_as_unknown"
        elif not refs:
            reason = "missing_support"
        elif state == "conflict":
            if not conflict:
                reason = "unreported_conflict"
        elif gap or conflict:
            reason = "unresolved_as_answer"
        elif claims is None:
            if not _consistent(text, [by_id[key] for key in refs]):
                reason = "field_mismatch"
        elif not any(c["span"][0] <= span[0] and span[1] <= c["span"][1]
                     and set(c["evidence_refs"]) == set(refs) for c in claims["claims"]):
            reason = "unbound_claim"
        used.add(tuple(span))
        if reason:
            unresolved.append(dict(index=index, reason=reason))
    return dict(required=len(names), mapped=len(rows), unresolved=unresolved)

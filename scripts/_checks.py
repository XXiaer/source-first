"""High precision cross-checks on explicit prose. No I/O or model calls."""
from __future__ import annotations

import re
import unicodedata

if __package__:
    from . import scope_check as scope
    from .number_normalize import PCT, normalize
else:
    import scope_check as scope
    from number_normalize import PCT, normalize

YEAR = re.compile(r"(?:发表于|出版于|发行于|published (?:in|on))\s*((?:19|20)\d{2})", re.I)
RELEASE_YEAR = re.compile(r"(?<!\d)((?:19|20)\d{2})\s*年\s*(?:正式|首次)?(?:问世|发表|出版|刊发|面世|发行)")
SOLE_BY = re.compile(r"(?:由|^|[，,。；;：:]\s*)\s*([A-Za-z][A-Za-z.'-]*(?: +[A-Za-z][A-Za-z.'-]*){0,5}|[\u4e00-\u9fff]{2,4}?)\s*(?:独立撰写|独自撰写|独著|独立完成|单独撰写)", re.I)
TITLE = re.compile(r"(?:标题|题名|篇名|title)\s*(?:为|是|叫|is|[:：])\s*(?:《([^》]+)》|[“\"]([^”\"]+)[”\"]|([^。；，\n]+?)(?=。|；|，|https?://|$))", re.I)
SOLE = re.compile(r"(?:唯一作者(?:为|是)|sole author is)\s*([^，。；\n]+)", re.I)
PIN = re.compile(r"(?<![\w.-])([a-z0-9][\w.-]*)\s*==\s*(\d+\.\d+[\w.+!-]*)", re.I | re.ASCII)
RELEASE = re.compile(r"\b(pypi|npm|crates)\s*(?:已发布|已有|发布了|releases?|has released|上有)?\s*"
                     r"([@\w./-]+)[ @]+v?(\d+(?:\.\d+){1,3}(?:[-+][\w.-]+)?)", re.I | re.ASCII)
DEF = re.compile(r"(?:函数|类|方法|function|class|method)\s*`?([\w.]+)`?\s*(?:定义在|定义于|位于|(?:is )?defined (?:at|in))"
                 r"\s*`([^`\n]+?):L?(\d+)(?:-L?(\d+))?`", re.I)
METRICS = (
    re.compile(r"准确率|accuracy", re.I), re.compile(r"耗时|用时|延迟|时延|latency|runtime", re.I),
    re.compile(r"召回率|recall", re.I), re.compile(r"精确率|precision", re.I),
    re.compile(r"吞吐量|吞吐率|throughput", re.I), re.compile(r"\bF1\b", re.I),
)
DOWN = re.compile(r"降低|减少|下降|缩短|下滑|减小|少了|降了|减了|decreas|reduc|lower", re.I)
UP = re.compile(r"提升|增加|提高|增长|多了|上升|升了|增了|延长|increas|higher|improv", re.I)


def norm(text):
    return " ".join(unicodedata.normalize("NFKC", str(text)).casefold().split())


def clauses(text):
    return re.split(r"[。；;，,\n]|(?<=\.)\s+", normalize(text))


def quantities(text):
    for clause in clauses(text):
        for metric in PCT.finditer(clause):
            yield clause, metric


def matches_quantity(text, excerpt, value, unit, *, check_scope=True):
    """All attributes must match within one clause of the cited excerpt."""
    for part in clauses(excerpt):
        if bool(scope.NEGATED.search(part)) != bool(scope.NEGATED.search(text)):
            continue
        if not any(m.groups() == (value, unit) for m in PCT.finditer(part)):
            continue
        if any(metric.search(text) and not metric.search(part) for metric in METRICS):
            continue
        if any(pattern.search(text) and not pattern.search(part) for pattern in (UP, DOWN)):
            continue
        if check_scope and not scope.scope_ok(text, part):
            continue
        return True
    return False


def metadata(line, records):
    candidates = [r for r in records if r.get("entity_type") in ("paper", "url")
                  and r.get("status") == "verified"]
    if len(candidates) != 1:
        return
    obj = candidates[0]
    raw = obj.get("raw_ref") or {}
    target = obj["evidence_id"]
    for title in TITLE.finditer(line):
        declared = next(g for g in title.groups() if g).strip(" `.,")
        if norm(declared) != norm(obj.get("title", "")):
            yield "R09", target, "title_mismatch", "核对所引记录的完整原始标题，译名请注明"
    if obj.get("entity_type") == "paper":
        for year in YEAR.findall(line) + RELEASE_YEAR.findall(line):
            if year != str(raw.get("year") or obj.get("version_or_date", ""))[:4]:
                yield "R09", target, "year_mismatch", "发表年份与引用记录不一致或缺失"
        for author in SOLE.findall(line) + SOLE_BY.findall(line):
            if raw.get("author_count") != 1 or norm(author) != norm(raw.get("authors", "")):
                yield "R09", target, "author_mismatch", "引用记录不支持该唯一作者"


def checks(line, fenced, records, idx, workspace, local_module, *, structured=False):
    # Dependency pins must be checked inside requirements code blocks too.
    pins = [("pypi", m[1], m[2].rstrip(".")) for m in PIN.finditer(line)]
    if fenced and not re.fullmatch(r"\s*[\w.-]+\s*==\s*[\w.+!-]+(?:\s*(?:#|;).*)?\s*", line):
        pins.clear()
    if re.search(r"\bpip\d*\s+install\s", line):
        pins.clear()  # R01 handles install commands, including --live-check
    if not fenced:
        pins.extend(m.groups() for m in RELEASE.finditer(line))
    for eco, name, version in pins:
        if not idx.is_package_verified(eco, name, version):
            yield "R10", name + "@" + version, "unverified_pin", "请核对同一生态下指定包的精确版本"
    if fenced:
        return
    yield from metadata(line, records)
    for sentence in re.split(r"[。；;\n]", line):
        if idx.failure_applies(sentence) and scope.asserted(sentence, scope.ABSENT):
            yield "R18", "lookup", "absence_from_failure", "检索失败不能证明对象不存在或从未发布"
        if not structured:
            for part in scope.job_parts(sentence):
                target = scope.pending_target(part, idx.records)
                if target:
                    yield "R17", target, "missing_readback", "受理记录不能证明同一任务已经完成"
    for match in DEF.finditer(line):
        symbol, path, start, end = match.groups()
        loc = path + "::" + symbol
        evidence = [r for r in idx.records if r.get("locator") == loc]
        if workspace:
            evidence = local_module().verify_local_refs(workspace, symbols=[loc])["evidence"]
        if not any(r.get("status") == "verified" and
                   int(start) <= int(r["raw_ref"]["lineno"]) <= int(end or start)
                   for r in evidence if (r.get("raw_ref") or {}).get("lineno")):
            yield "R11", loc, "definition_mismatch", "所引范围没有覆盖对应符号的定义行"
    # Structured checking binds each number to its own claim and observation.
    if structured:
        return
    excerpts = [r.get("excerpt") or "" for r in records if r.get("status") == "verified"
                and r.get("evidence_scope") in ("excerpt", "abstract", "fulltext")]
    for clause, metric in quantities(line):
        if not ("已实证" in line or records):
            continue
        if re.search(r"假设|示例|粗估|推断/建议|无法确认|未给出|未证实", clause):
            continue
        if any(matches_quantity(clause, s, *metric.groups()) for s in excerpts):
            continue
        if any(matches_quantity(clause, s, *metric.groups(), check_scope=False) for s in excerpts):
            yield "R16", metric[0], "scope_mismatch", "请核对证据中的样本范围、量词与统计口径"
        else:
            yield "R12", metric[0], "metric_unsupported", "需核对原文中的指标、单位、数值及变化方向"

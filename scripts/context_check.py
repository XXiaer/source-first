"""Local bilingual checks for explicit bindings. Missing coverage is never proof of a fact."""
import re


_SPLIT = re.compile(r"[。；;，,！？!?\n]|(?<=\.)\s+|\s+\b(?:but|whereas|while)\b\s+", re.I)
_RELEASE = re.compile(
    r"(?<![\w.])(?:(?:release|version|v|版本|版号)\s*[:：]?\s*)?"
    r"(\d{1,6}(?:\.\d{1,6}){1,3}(?:-[\w-]+(?:\.[\w-]+)*)?)(?![\w%％-]|\.\d)", re.I | re.ASCII)
_SOFTWARE = re.compile(r"版|支持|软件|更新|导出|安装包|发布|\bv\d|\b(?:version|release|supports?|software)\b", re.I)
_TENTATIVE = re.compile(r"拟|计划|有望|预期|预计|打算|或许|暂未确定|\b(?:may|might|tentative|planned|proposed|coming soon)\b", re.I)
_HEDGE = re.compile(r"是否|能否|不确定|无法确认|不能(?:确认|证明|断定)|未说明|尚不清楚|无法判断|并非|不代表|不意味着|"
                    r"\b(?:unclear|whether|cannot confirm|not sure|not specified|if)\b", re.I)
_CURRENT = re.compile(r"最新|当前|现用|目前|正式版|已发布|\b(?:current|latest|released)\b", re.I)
_SUPPORT = re.compile(
    r"(?P<negative>未支持|(?:[尚并还]?[不未]|没有)(?:再|能)?支持|没有(?:提供|这项功能|该功能|此功能)|不具备|"
    r"\b(?:doesn['’]t|does not|did not|no longer)(?:\s+support)?\b|"
    r"\b(?:not supported|doesn't have|lacks?|unsupported|not available|no support for)\b)"
    r"|(?P<positive>支持|具备|新增了?|加入了?|\bsupports?\b|\bavailable\b)", re.I)
_FEATURES = tuple(re.compile(x, re.I) for x in (
    r"打印|\bprint(?:ing)?\b", r"导出|\bexport(?:s|ing)?\b", r"导入|\bimport(?:s|ing)?\b",
    r"同步|\bsync(?:ing)?\b", r"蓝牙|\bbluetooth\b", r"批量|\bbatch\b", r"离线|\boffline\b",
    r"在线|\bonline\b", r"编辑(?!器)|\bedit(?:ing)?\b", r"搜索|\bsearch\b",
    r"\bpdf\b", r"\bcsv\b", r"\bjson\b", r"\bxlsx\b"))


def _features(text):
    return {i for i, word in enumerate(_FEATURES) if word.search(text)}


def _supported(piece):
    return {m.lastgroup for m in _SUPPORT.finditer(piece)}


def _version_clauses(source):
    # A contrast may name another feature of the same version after a comma.
    for line in re.split(r"[。；;\n]|(?<=\.)\s+", source):
        key = None
        for piece in _SPLIT.split(line):
            versions = set(_RELEASE.findall(piece))
            if versions:
                key = next(iter(versions)) if len(versions) == 1 else None
            if key:
                yield key, piece


def feature_conflict(text, source):
    """True for contradiction, False for a scoped match, None when no comparison applies."""
    if _HEDGE.search(text) or _TENTATIVE.search(text) or not _SOFTWARE.search(source):
        return None
    versions = set(_RELEASE.findall(text))
    if len(versions) != 1 or not _RELEASE.search(source):
        return None
    version = next(iter(versions))
    rows = [clause for key, clause in _version_clauses(source) if key == version]
    if not rows:
        return True if _CURRENT.search(text) and _SOFTWARE.search(text) else None
    if _CURRENT.search(text) and all(_TENTATIVE.search(row) for row in rows if _RELEASE.search(row)):
        return True
    claim = _supported(text)
    if len(claim) != 1:
        return None
    requested = _features(text)
    positives, pending = set(), set()
    for row in rows:
        named = _features(row)
        if requested and named and not requested & named:
            if re.search(r"仅支持|只支持|only supports?", row, re.I):
                return claim == {"positive"} if not any(requested & _features(r) for r in rows) else None
            continue
        if requested and named and any(
                requested & kind and named & kind and not requested & named & kind
                for kind in ({0, 1, 2, 3, 4, 8, 9}, {6, 7}, {10, 11, 12, 13})):
            if re.search(r"仅支持|只支持|\bonly\b", row, re.I) and len(rows) == 1:
                return claim == {"positive"}
            continue
        if _HEDGE.search(row):
            continue
        labels = _supported(row)
        if _TENTATIVE.search(row):
            pending.update(labels)
        else:
            positives.update(labels)
    if len(positives) == 1:
        return claim != positives
    if not positives and "positive" in pending and claim == {"positive"}:
        return True
    return None


# A rule below needs a clear statement in both texts. Restrict comparisons to
# the same operation where the material mentions several possible actions.
_ROLES = (
    r"付款|支付|付清|已付|未付|\b(?:unpaid|paid|pay(?:ment)?)\b",
    r"发出|寄出|发送|\b(?:send|sent|dispatch(?:ed)?|ship(?:ped)?)\b",
    r"获批|批准|审批通过|审核通过|\b(?:approved|accepted the proposal|granted approval)\b",
    r"签收|送达|\b(?:delivered|signed for)\b",
    r"确认|\bconfirmed\b",
    r"登记|注册|\b(?:register|registration)\b",
    r"退款|\brefunds?\b",
    r"换货|\bexchanges?\b",
    r"拍照|摄影|\b(?:photography|taking photos)\b",
    r"审核完|审阅|核查完|\breview(?:ed)?\b",
)
_EVENTS = tuple(re.compile(p, re.I) for p in _ROLES)
_POS = re.compile(r"已经|已|必须|需要|允许|可以|必需|(?:均|都)可|(?:同意|确定)了?|"
                  r"\b(?:allowed|permitted|mandatory|required|must|approved|confirmed|delivered|sent|paid|shipped|dispatched|reviewed)\b", re.I)
_NEG = re.compile(r"尚未|未|没|并未|没有|不允许|不得|不可|不能|禁止|不必|无需|不需要|不准|"
                  r"\b(?:not|never|unpaid|forbidden|prohibited|banned|disallowed|cannot|unconfirmed|no longer)\b", re.I)
_UNRESOLVED = re.compile(
    r"未决定|尚未决定|没有决定|未作决定|等待决定|未做决定|"
    r"\b(?:no decision|pending (?:approval|review)|awaiting (?:approval|review)|undecided)\b", re.I)
_FREE_NEGATION = re.compile(
    r"未说明|未提及|没有提到|未提供|不清楚|尚不确定|不能确定|仍待核实|未知|没有记录|"
    r"\b(?:not (?:given|listed|mentioned|recorded|stated|known|specified)|no (?:record|evidence)|unclear|unknown)\b", re.I)
_TRANSIT = re.compile(r"在路上|运输途中|运输中|在途中|在途|\b(?:in transit|en route|on the way)\b", re.I)
_ITEM_ID = re.compile(r"(?<![\w.-])[a-z]+[-_]?\d[\w-]*(?![\w-]|\.[a-z0-9])", re.I | re.ASCII)
_HOURS = re.compile(r"开门时间|开放时间|营业时间|opening hours|opening time", re.I)
_OPENS = re.compile(r"开门|开放|营业|\bopens?\b", re.I)
_GIVEN_TIME = re.compile(r"\d{1,2}(?:\s*(?:am|pm|点)|:\d\d)", re.I)
_NO_OBJECTION = re.compile(r"没有人反对|无人反对|没人反对|\b(?:no[ -]?one|nobody) (?:objected|opposed)\b", re.I)
_OBJECTION = re.compile(r"(?<!没)有人反对|\b(?:somebody|someone) (?:objected|opposed)\b", re.I)
_UNANIMOUS = re.compile(r"全票赞成|一致同意|一致赞成|全员同意|\bunanimous(?:ly)?\b", re.I)
_ABSTAIN = re.compile(r"弃权|\babstain\w*\b", re.I)
_CAUSE = re.compile(r"证明.{0,16}因果|因果关系成立|是.{0,12}的原因|直接导致|"
                    r"\b(?:proves? causality|establish(?:es|ed) causality|caused|causes|resulted in)\b", re.I)
_ASSOC = re.compile(r"相关性|相关关系|无法证明因果|\b(?:association|associated|correlation|correlated|no causal)\b", re.I)


_INTENT = re.compile(
    r"计划|预计|打算|准备|将(?:在|于|由|要)?|拟(?:于|在)?|希望|可能|待(?:审核|确认|签收)|"
    r"\b(?:plans? to|planned to|hopes? to|will|would|intends? to|once|if|might|scheduled to|expected to)\b", re.I)


def _prospective(row, event):
    """An event inside the scope of a plan is not a report of its execution."""
    match = _EVENTS[event].search(row)
    return match and _INTENT.search(row[:match.start()+1])


def _event_states(part):
    if _HEDGE.search(part) or _FREE_NEGATION.search(part) or _TENTATIVE.search(part):
        return
    matches = sorted((m.start(), m.end(), i) for i, event in enumerate(_EVENTS) for m in event.finditer(part))
    if not matches:
        return
    for start, end, index in matches:
        if (_prospective(part, index) or
                re.search(r"(?:没(?:有)?|未)(?:修改|改动|更改|变更)(?:过)?$", part[:start])):
            continue
        if index not in (5, 6, 7, 8):
            prefix = part[max(0, start-18):end]
            if _NEG.search(prefix):
                yield index, False
            elif _POS.search(prefix):
                yield index, True
        else:
            # Permission and registration typically carry the modal on either side.
            if _NEG.search(part) and not re.search(r"不禁止|not prohibited", part, re.I):
                yield index, False
            elif _POS.search(part):
                yield index, True


def _subjects(text):
    relevant = re.sub(r"已(?:经)?|[尚并]?未|签收|送达|仍然|在路上|运输途中|在途|还在|只|全部", " ", text)
    return set(re.findall(r"(?=([\u4e00-\u9fff]{2}))", relevant))


def action_problem(part, source):
    if (_HEDGE.search(part) or _FREE_NEGATION.search(part) or _TENTATIVE.search(part)
            or re.search(r"若|只要|如果|倘若|能否|是否|^(?:has|did|is|are|was|were|will|can|would)\b", part.strip(), re.I)):
        return None
    if _CAUSE.search(part) and _ASSOC.search(source) and not _NEG.search(part) and not _CAUSE.search(source):
        return "causality_unproven"
    if _NO_OBJECTION.search(source) and not _OBJECTION.search(source):
        if _OBJECTION.search(part) or (_ABSTAIN.search(source) and _UNANIMOUS.search(part)):
            return "vote_mismatch"
    if _OBJECTION.search(source) and _NO_OBJECTION.search(part) and not _NO_OBJECTION.search(source):
        return "vote_mismatch"
    if _OPENS.search(part) and _GIVEN_TIME.search(part):
        missing_hours = [bool(_FREE_NEGATION.search(row)) for row in _SPLIT.split(source) if _HOURS.search(row)]
        if missing_hours and all(missing_hours) and not _GIVEN_TIME.search(source):
            return "unknown_as_fact"
    stated = set(_event_states(part))
    if not stated:
        return None
    records = _SPLIT.split(source)
    ids = set(_ITEM_ID.findall(part))
    if len(ids) == 1 and any(ids & set(_ITEM_ID.findall(row)) for row in records):
        same, current = [], set()
        for row in records:
            named = set(_ITEM_ID.findall(row))
            if named:
                current = named
            elif not re.match(r"^\s*(?:it|then|now|later|was|wasn|随后|后来|目前|之后|现已|已|接着)", row, re.I):
                current = set()
            if ids & current:
                same.append(row)
        records = same
    observed = {pair for row in records for pair in _event_states(row)}
    for event, affirmative in stated:
        if (affirmative and (event, True) not in observed and
                any(_prospective(row, event) for row in records)):
            return "outcome_unconfirmed"
        if event == 0 and affirmative and any(
                re.search(r"payment.{0,18}pending|pending payment|待付款|尚未支付|还未付款", row, re.I) for row in records):
            if (event, True) not in observed:
                return "payment_pending"
        if event == 3 and any(_TRANSIT.search(row) for row in records):
            active = [row for row in records if _TRANSIT.search(row)]
            words = _subjects(part)
            transit = _subjects(" ".join(active))
            done = _subjects(" ".join(row for row in records if (event, True) in set(_event_states(row))))
            indirect = _subjects(" ".join(row for row in records if re.search(r"对应的是|签收的是|签收回执", row)))
            if affirmative and (not words & (indirect - transit) and
                    ((event, True) not in observed or
                     (words & (transit - done) and not words & (done - transit)))):
                return "delivery_in_transit"
            if not affirmative:
                continue
        if any(_EVENTS[event].search(row) and _FREE_NEGATION.search(row) for row in records) and (
                not any(k == event for k, _ in observed)):
            return "unknown_as_fact"
        if (event, affirmative) in observed:
            continue
        if (event, not affirmative) in observed:
            return "opposite_status"
        if event == 2 and affirmative and _UNRESOLVED.search(source):
            return "outcome_unconfirmed"
    return None

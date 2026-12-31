"""Conservative checks for explicit subject, quantifier, polarity and state changes."""
from __future__ import annotations

import re
from datetime import datetime, timezone

if __package__:
    from . import context_check
else:
    import context_check

UNIVERSAL = re.compile(r"所有|全部|全体|每(?:一)?(?:名|个|位|家|人|组|次|例|台|所)|全都|人人|无一例外|一律|(?:均|都)(?:已|能|可|有|达|通|降低|提高|上升|下降|增加|减少|改善|缩短|支持|满足)|\b(?:all|every|everyone)\b", re.I)
MAJORITY = re.compile(r"(?:绝大|大)?多数|大部分|过半|一半以上|\b(?:most|majority)\b", re.I)
RESTRICTED = re.compile(r"试点|抽样|部分|少数|局部|个别|某些|试用|受访|入组|样本")
ALIASES = {"实验组": "试验组", "控制组": "对照组", "平均值": "平均", "均值": "平均",
           "受试人群": "受试者", "病人": "患者", "职员": "员工", "顾客": "客户"}


def canonical(text):
    for alias, name in ALIASES.items():
        text = text.replace(alias, name)
    return text


def label_present(field, label, text):
    label, text = canonical(label), canonical(text)
    if label in text:
        return True
    patterns = {"quantifier": (UNIVERSAL, MAJORITY), "statistic": STATS}.get(field, ())
    return any(p.fullmatch(label) and p.search(text) for p in patterns)


GROUP = re.compile(r"试验组|实验组|对照组|控制组|治疗组|安慰剂组|试点组|[甲乙丙丁A-Z]组", re.I)
POPULATION = re.compile(r"客户|用户|患者|员工|受试者|样本|企业|学校|学生")
STATS = tuple(re.compile(p, re.I) for p in (r"平均|均值|\b(?:average|mean)\b", r"中位|\bmedian\b", r"P95(?!\d)", r"P99(?!\d)"))
NEGATED = re.compile(r"并未|并非|没有|未能|未出现|未曾|未(?=提高|降低|增加|减少|上升|下降|提升|增长|改善|达到)|不曾|不升|不降|\b(?:not|no|never)\b", re.I)
ACTION = re.compile(r"(未获|未能|没有|并未|并非|尚未|未|不|已经|已获|已)?(启用|开启|达标|通过|生效|具备|支持|允许|同意|获批|完成)")
HEDGE = re.compile(r"(?:不能|不可|无法|难以|不足以|尚未|未能)(?:据此|直接)?(?:断言|证明|说明|确认|断定|认定|推断|判断|确定|得出)|不代表|不等于|不意味着|并非|不能据此|尚无证据(?:表明|证明)|不能说|不能认为", re.I)
ABSENT = re.compile(r"从(?:来)?(?:未|没有|没)(?:上架|发布|存在|发行|收录|上线|注册)|(?:根本|压根)(?:就)?(?:没(?:有)?|未)(?:发布|上架|存在|收录|上线|这个包)|不存在|没有这个包|查无此包|从未有过|已下架|\b(?:never (?:published|released|listed)|does not exist)\b", re.I)
FAILURE = re.compile(r"(?:查询|请求|检索|核验|访问|连接|查找).{0,80}?(?:失败|受限|受阻|超时|未完成|被拒)|限流|超时|网络异常|无法(?:连接|访问|查询|检索)|(?:query|lookup|request) failed|timed out", re.I)
COMPLETE = re.compile(
    r"(?:已(?:经)?|成功)(?:全部|全都|正式|完全|顺利|成功)?"
    r"(?:完成|部署|上线|生效|发送|执行完毕|交付|办结|生成|导出|上传|发布|入账|到账|送达)"
    r"|(?:部署|发送|执行|上传|发布|任务|生成|导出|下载|付款|支付|转账|导入|回读)(?:成功|完成|完毕)"
    r"|(?:可以|可直接|可供|可)下载|\b(?:(?:is|was|are) (?:now )?complete|completed|deployed|delivered|finished|succeeded|downloadable)\b",
    re.I)
TERMINAL = {
    "rolled_back": re.compile(r"已(?:被)?回滚|\brolled[ _-]?back\b", re.I),
    "cancelled": re.compile(r"已(?:被)?(?:撤回|撤销|取消|移除)|\b(?:cancelled|canceled|revoked)\b", re.I),
    "failed": re.compile(r"已(?:经)?(?:失败|报错)|(?:执行|任务|导出|上传|发布|发送|部署|支付|处理)失败"
                         r"|失败了|\bfailed\b", re.I),
}
FAILED = re.compile("|".join(p.pattern for p in TERMINAL.values()), re.I)
_WAITING = re.compile(
    r"\b(?:accepted|submitted|pending|queued|processing|completion unknown|not complete[d]?|not delivered)\b"
    r"|受理|入队|排队|待处理|等待处理|处理中|已提交|未完成|未能完成|结果未知|等待发送|尚未生效", re.I)
PENDING = re.compile(_WAITING.pattern + "|" + FAILED.pattern, re.I)
_JOB_ID = r"[a-z][a-z0-9_.-]*\d[a-z0-9_-]*|\d+"
JOB = re.compile(r"(?:编号|任务|工单|作业|回执|job|ticket)\s*[:：#-]?\s*(" + _JOB_ID + r")", re.I | re.ASCII)
_BARE_JOB = re.compile(r"(?<![\w.-])[a-z][a-z0-9_.-]*\d[a-z0-9_-]*(?![\w-]|\.[a-z0-9])", re.I | re.ASCII)
_NOT_ASSERTION = re.compile(
    r"如果|假如|假设|倘若|若是|是否|能否|预计|尚不清楚|并不能|不能确认|不能认定|不确定"
    r"|(?:别|不要|不得)把|写成|未说明|不保证|没有证据|难以确定|并不表示|(?:还|尚)?没(?:有)?证实"
    r"|\b(?:if|whether|may|might|cannot confirm|not sure|unconfirmed)\b", re.I)
_NEGATOR = re.compile(r"(?:不|没|未|尚无|无|不是|并非|没有|尚未|待|无法|不能|\bnot|\bnever)\s*$", re.I)
_BOUNDARY = re.compile(r"[，,。；;！!\n]|但是|然而|因此|所以|仍然|(?<=\.)\s+|\bbut\b", re.I)


def mentions(text, target):
    return bool(target and re.search(r"(?<![\w.-])" + re.escape(target) + r"(?![\w-]|\.[a-z0-9])",
                                     text, re.I | re.ASCII))


def asserted(text, pattern):
    """Distinguish factual statements from a negated, questioned or conditional outcome."""
    text = re.sub(r"[“「『][^”」』\n]+[？?][”」』]", "", text)
    for clause in _BOUNDARY.split(text):
        if clause.rstrip().endswith(("?", "？", "吗", "未知", "未确认", "无法确定")):
            continue
        for match in pattern.finditer(clause):
            before = clause[:match.start()]
            if not (_NEGATOR.search(before) or HEDGE.search(before) or _NOT_ASSERTION.search(before)):
                return True
    return False


def scope_ok(text, source):
    text, source = canonical(text), canonical(source)
    if UNIVERSAL.search(text) and (not UNIVERSAL.search(source) or
                                   set(RESTRICTED.findall(source)) - set(RESTRICTED.findall(text))):
        return False
    if MAJORITY.search(text) and not MAJORITY.search(source):
        return False
    for pattern in (GROUP, POPULATION):
        subjects = set(pattern.findall(text))
        if subjects - set(pattern.findall(source)):
            return False
    return all(not p.search(text) or p.search(source) for p in STATS)


def polarity_conflict(text, source):
    if HEDGE.search(text) or re.search(r"是否|能否|不能(?:断定|认定|确认)|尚不清楚", text):
        return False
    def actions(sentence):
        for match in ACTION.finditer(sentence):
            marker, action = match.groups()
            before = sentence[max(0, match.start()-12):match.start()]
            after = sentence[match.end():match.end()+7]
            if (re.search(r"才(?:会|算|能|可)?$|如果|除非|假设", before)
                    or re.match(r"才(?:能|可|允许)|的话", after)):
                continue
            yield action, marker in {"未获", "未能", "没有", "并未", "并非", "尚未", "未", "不"}
    observed = set(actions(source))
    if re.search(r"被否决|遭否决|表决否决|提案否决", source):
        observed.add(("通过", True))
    for act, neg in actions(text):
        if (act, not neg) not in observed or (act, neg) in observed:
            continue
        if act in ("支持", "具备") and context_check.feature_conflict(text, source) is False:
            continue
        return True
    return False


def job_parts(sentence):
    """Separate adjacent jobs without losing a target on a continuation."""
    return re.split(r"[，,](?=\s*(?:编号|任务|工单|作业|回执|job|ticket|[a-z][\w.-]*\d))",
                    sentence, flags=re.I | re.ASCII)


def _targets(text):
    return set(JOB.findall(text)) | set(_BARE_JOB.findall(text))


_CONTINUATION = re.compile(
    r"^\s*(?:随后|之后|后来|接着|最终|现已|目前|当前|该任务|该工单|重试后|再次|回读|状态|又|已|未|还在|"
    r"文件|产物|可下载|可供下载|可直接下载|执行|部署|上传|发布|导出|下载|发送|结果|成功|处理中|(?:then|later|now|finally|it|was)\b)", re.I)


def reported_state(part):
    """Last actual status in one clause. Ignore hypothetical or negated final states."""
    found = [(m.start(), "pending") for m in _WAITING.finditer(part)]
    if not part.rstrip().endswith(("?", "？", "吗", "未知", "未确认", "无法确定")):
        for name, pattern in (("confirmed", COMPLETE), *TERMINAL.items()):
            for match in pattern.finditer(part):
                before = part[:match.start()]
                if not (_NEGATOR.search(before) or HEDGE.search(before) or _NOT_ASSERTION.search(before)):
                    found.append((match.start(), name))
    return max(found)[1] if found else None


def _events(text, title=""):
    """Carry a job ID only across a clear log continuation, not a new subject."""
    active = {title} if re.fullmatch(_JOB_ID, title, re.I | re.ASCII) else set()
    first = True
    for part in _BOUNDARY.split(text):
        if not part.strip():
            continue
        targets = _targets(part)
        if targets:
            active = targets
        elif not first and not _CONTINUATION.search(part):
            active = set()
        first = False
        if active:
            state = reported_state(part)
            if state:
                for key in active:
                    yield key, state


def consistent_readback(text, target, state):
    """A trusted state field cannot override an explicit contradiction in the same log."""
    if not text:
        return True  # A host may provide a typed event without a transcript.
    events = dict(_events(text, target))
    if target in events:
        value = events[target]
    elif events or (JOB.search(text) and target not in JOB.findall(text)):
        return False
    else:
        value = reported_state(text)
    if value == "pending":
        return state in ("attempted", "accepted", "tested")
    return value is None or value == state


def unbound_outcome(text, source):
    """A single unnumbered receipt alone cannot establish success or failure."""
    if _targets(source) or _targets(text) or "\n" in source or not _WAITING.search(source):
        return False
    if asserted(source, COMPLETE) or asserted(source, FAILED):
        return False
    if re.search(r"如果|假如|若(?:已|能)|假设|倘若|\bif\b", text, re.I):
        return False
    return asserted(text, COMPLETE) or asserted(text, FAILED)


def pending_target(text, records):
    if not (asserted(text, COMPLETE) or asserted(text, FAILED)):
        return None
    candidates = _targets(text)
    if not candidates:
        return None
    claims = dict(_events(text))
    events = {}
    for rec in records:
        if rec.get("status") != "verified" or rec.get("evidence_scope") not in ("excerpt", "fulltext", "abstract"):
            continue
        snippet = rec.get("excerpt") or ""
        if not any(mentions(snippet, k) or k == rec.get("title") for k in candidates):
            continue
        states = dict(_events(snippet, rec.get("title") or ""))
        for k in candidates & states.keys():
            try:
                stamp = datetime.fromisoformat((rec.get("checked_at") or "").replace("Z", "+00:00"))
                stamp = stamp.astimezone(timezone.utc) if stamp.tzinfo else None
            except (ValueError, AttributeError, OverflowError):
                stamp = None
            events.setdefault(k, []).append((stamp, states[k]))
    for k in sorted(events):
        rows = events[k]
        latest = max((stamp for stamp, _ in rows if stamp is not None), default=None)
        claimed = claims.get(k)
        if claimed and claimed != "pending" and any(
                value != claimed and stamp in (None, latest) for stamp, value in rows):
            return k
    return None

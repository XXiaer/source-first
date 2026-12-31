"""High-precision mismatches in statements attributed to supplied excerpts.

These are reasons to recheck, never proofs of entailment or authenticity.
"""
from __future__ import annotations

import re

if __package__:
    from . import scope_check as scope, context_check, derivations, result_scope
    from .number_normalize import decimal_literal, explicit_periods
else:
    import scope_check as scope, context_check, derivations, result_scope
    from number_normalize import decimal_literal, explicit_periods

CLAUSE = re.compile(r"[，,。；;！？!?\n]|(?<=\.)\s+")
QUOTE = re.compile(
    r"(?:逐字(?:引述|引用)|(?:第一句|最后一句)话|原话|原文(?:是|为|写道|写着|指出|称)|(?:说|写|回答)的(?:是|为)|(?:写道|写着|回答|表示|说)(?=[“「\"])|直接引语|verbatim|exact quote|"
    r"(?:说(?:的)?|表示|问|回应|回答|提问|答|指出|称|写道|回应|解释|提醒(?:大家)?|答复|叮嘱(?:大家)?|said|stated|wrote|asked|replied|announced)(?=(?:是|为)?\s*[:：,]))"
    r"(?:是|为)?\s*[:：,]?\s*(?:“([^”\n]{2,1000})”|「([^」\n]{2,1000})」|\"([^\"\n]{2,1000})\")", re.I)
TENTATIVE = re.compile(
    r"拟|提议|计划|预期|预计|有望|待定|待审|尚未|未定|未决|暂定|可能|建议|候选|推测|或许|提名|待确认|待签"
    r"|\b(?:proposed?|proposal|planned|expected|pending|might|may|tentative|candidate|nominated)\b", re.I)
UNKNOWN = re.compile(r"未说明|未给出|未提及|未提供|未交代|未披露|尚不清楚|未知|不明|无法判断|无从判断|"
                     r"未写|未定|没有写|看不出|没(?:有)?交代|没写|未做解释|"
                     r"没有说明|没有提到|不能确定|无法确定|未记录|没有提供|没有记录|未注明|\bunknown\b", re.I)
NOMINATION = re.compile(r"提名|候选|拟任|拟由|拟定人选|待表决|\b(?:nominee|nominated|shortlisted)\b", re.I)
APPOINTMENT = re.compile(
    r"(?:正式)?(?:任命|当选|担任|出任|就任|获任|成为(?:负责人|组长|主席|经理))"
    r"|(?:负责人|组长|主席|经理)(?:最终)?(?:确定为|定为|为|是|由|[:：])"
    r"|由.{1,18}?负责|(?:小[\u4e00-\u9fff]|[\u4e00-\u9fff]{2,3}(?:先生|女士))负责"
    r"|\b(?:appointed|elected)\b", re.I)
DECIDED = re.compile(r"表决(?:通过|确定)|最终人选(?:是|为)|确定由|已任命|已当选|正式任命|正式出任")
CONFIRMATION = re.compile(
    r"(?:用户|客户|本人|对方|你|您)(?:本人)?(?:最终|确实|已经|已|明确|亲自|最后|正式|再次|刚才|之前|\s)*"
    r"(?:确认|确定|同意|批准|选定|决定|选了|选用)"
    r"|\b(?:you|(?:the )?(?:user|customer)) (?:have |has )?(?:confirmed|approved|chose|agreed)\b", re.I)
USER_LINE = re.compile(r"(?:用户|客户|本人|我|user|customer)\s*[:：]\s*([^。\n；;]{1,128})", re.I)
SUGGESTION = re.compile(r"(?:助手|助理|AI|同事|模型|assistant)\s*[:：]|建议|提议|暂定|待确认|候选|待签", re.I)
CONSENT = re.compile(r"确认|同意|就用|选定|决定|批准|按这个|采纳|定为|照办|可以|好的|没问题|改成|"
                     r"\b(?:confirm|approve|agreed|yes|use)\b", re.I)
ASSOCIATION = re.compile(r"相关|关联|同时出现|伴随|观察性|通常也|通常越|只做了.{0,12}对照|未验证因果|不能证明因果|没有(?:统计|调查)|未(?:控制|区分)|没有分开|无法区分|\b(?:association|associated|correlat\w*)\b", re.I)
CAUSAL = re.compile(r"导致|造成|引起|使得|使人|带动|(?:证明|证实).{1,32}让|有因果|存在因果|证明.{0,24}因果|完全是.{1,32}(?:带来的|的结果|所致)|"
                    r"\b(?:caused|causes|resulted in|causal relationship)\b", re.I)
RANDOM = re.compile(r"随机(?:数字表|数表|分组|分配|分为|抽取|抽样|划分|选取|入组)|\brandom(?:ly|i[sz]ed)\b", re.I)
GROUPED = re.compile(r"分(?:组|配|成.{1,4}组|为.{1,4}组)|抽样|划分|入组|\b(?:divided|groups|sampled)\b", re.I)
ACHIEVED = re.compile(r"(?:已(?:经)?|正式|实际|如期)(?:正式|成功)?(投产|投用|投运|建成|落地|开通|开工|实施|竣工|签约|启用|生效|上线|交付|签署|开业|发售|推出|获批)")
UNCERTAIN_ACTION = re.compile(r"通过|批准|获批|开放|支持|同意|报名|达标|启用|付款|签署|发生|受理|完成|出席")
NEGATED = re.compile(r"并非|不代表|不意味着|未必|不等于|不表示|无法证明|不能证明|不能说|未能|并未|没有|尚未|未(?=[获能被通同正实])"
                     r"|\b(?:cannot|not|never|no)\b", re.I)


def _positive(source, pattern):
    return any(pattern.search(piece) and not (UNKNOWN.search(piece) or TENTATIVE.search(piece) or
               NEGATED.search(piece)) and scope.asserted(piece, pattern) for piece in CLAUSE.split(source))


def faithful(quote, source):
    """A verbatim extract cannot erase an immediately preceding denial or modal."""
    if not quote or not quote.strip():
        return False
    for candidate in re.finditer(re.escape(quote), source):
        before = re.split(r"[。；;，,：:\n“「]", source[max(0, candidate.start()-36):candidate.start()])[-1]
        if not re.search(r"(?:未|不|没|非|大概|大约|估计|约|至多|至少|仅|预计|可能|计划|拟|或许|预期|尚无|尚未|暂不|没有|并非|禁止|否认|"
                         r"\b(?:never|not|might|may|could|no))\s*$", before, re.I):
            return True
    return False


# Paired cues constrain the transition, never license arbitrary success.
_TRANSITIONS = tuple((re.compile(before), re.compile(after)) for before, after in (
    (r"(?:提案|提议|建议).{0,40}(?:拒绝|没有表决|尚未表决|未表态|没人表态|再讨论|待表决|等表决)|"
     r"当场拒绝|明确拒绝|没人表态|尚未表决|没有表决|先看看.{0,12}(?:安排|时间|排班)",
     r"(?:已|已经|表态|全体|得到.{0,12}|一致|明确|都)(?:同意|支持|赞成|认可)"),
    (r"审核通过|通过审核|签收了|已签发|已(?:经)?办结|随即办结|审批通过|通过审批|已领取|已领到",
     r"仍(?:然)?在(?:办理|等待审核|等待审批|等候审核)|还(?:停留|处)在申请阶段"),
    (r"受理|递交|待审核|审批中|待审批|尚未施工|正在办理",
     r"(?:业务|申请|办理|审批|审核|开通|转班|报销|流程)(?:已)?成功|已(?:经)?(?:全部)?(?:办结|办理完成|施工完成)|施工已经完成"),
    (r"未打款|暂未支付|待支付|尚未支付|还未支付|未放款",
     r"已(?:经)?(?:付出|支付|打款|放款|到账|结清)"),
    (r"待(?:审批|审核|审查|表决|签批)|审批中|待审|申请.{0,8}已(?:提交|受理)",
     r"(?:审批|审核|表决|审查)(?:已)?通过|已(?:获批|批准|批复|完成审核|上架)"),
    (r"提议|提案|备选|候选|待表决|还没投票",
     r"(?:会议|例会|大会|委员会|评委|董事会|投票|最终|正式|已经|已)(?:已经|已)?(?:决定|选定|确定|选出|拍板)|已(?:经)?投票"),
    (r"(?:退款|汇款|转账|付款|支付).{0,16}(?:申请|待|受理)|(?:尚未|还没)(?:汇出|打款|到账)",
     r"到账|入账|打款|(?:汇|转)给|(?:汇|转)出|退款成功|已退款|支付成功"),
    (r"预约回执|预约.{0,10}(?:待确认|已登记|等待)|等待.{0,5}取货|(?:仍在|还在)外借",
     r"领到|已领取|已取走|成功取货|已取货|已取书"),
    (r"(?:接下|受理|收到|等待).{0,12}(?:工单|报修)|等待上门|等.{0,8}约上门",
     r"修好|维修完成|已(?:经)?上门|已(?:经)?(?:修复|修理)"),
    (r"确认取消|取消成功|已退订|已取消|已废止|已撤销|已失效",
     r"仍(?:然)?(?:有效|生效|保留|为.{1,16}保留)|继续有效|目前有效"),
    (r"换回原|退回旧|回滚到旧|恢复原|还原为旧",
     r"(?:目前|现在|当前|仍然|仍在|继续).{0,24}(?:新版|新版本)"),
))
_ENV = re.compile(r"线上|生产环境|生产服|测试环境|测试服|预发布环境|沙箱|本地环境")
_LIMITED = re.compile(r"(?:其余|剩余|另外|其他).{0,10}(?:未|没有)(?:查|检|核|观测|测|调查|验)|"
                      r"只(?:抽取|抽查|抽检|检查|在.{1,16}调查)|仅(?:抽取|抽查|抽检|调查|检查)|"
                      r"(?:其他|其余).{0,12}(?:未|没有)(?:收集|询问|记录|统计)")
_PERM = re.compile(r"允许|同意|禁止|严禁|不可|不收取|不许|不提供|不得|不能|可以|拒绝|确认|"
                   r"明确(?:写着|答复|表示|要求|说)|已(?:经)?(?:决定|确定)|不开放")


def _terms(text):
    """Content bigrams for detecting an explicit constraint on the same topic."""
    text = re.sub(r"(?:未|没有|没)(?:说明|提供|明确|提及|写|交代|给出|定)|"
                  r"明确|是否|能否|允许|禁止|不能|可以|材料|说明|须知|告示|介绍|明确|写着|提供|一个字|支持", " ", text)
    return set(re.findall(r"(?=([\u4e00-\u9fff]{2}))", text))


_SPEAKER = re.compile(
    r"(?:^|[。！？?！：:；;，,」”\s])(?:一[名位])?"
    r"(用户|助手|客户|记者|编辑|主持人|店员|顾客|提问者|医生|教练|队员|老师|学生|导演|馆长|客服|经理|讲解员|游客|观众|[A-Z][a-zA-Z-]{1,31}|[小老阿][\u4e00-\u9fff]|[\u4e00-\u9fff]{1,3}(?:先生|女士|教授|老师))(?:接着|随后|还|又|补充|后来)?\s*$")


def _speaker_conflict(text, match, source, quote):
    label = _SPEAKER.search(text[:match.start()])
    if not label or label[1] in {"He","She","They","It","We","You","The","This","That"}:
        return False
    speakers = set()
    for other in QUOTE.finditer(source):
        if quote in next(x for x in other.groups() if x is not None):
            name = _SPEAKER.search(source[:other.start()])
            if not name:
                return False
            speakers.add(name[1])
    return bool(speakers and label[1] not in speakers)


_DIALOG = re.compile(r"(用户|客户|我|本人|助手|助理|同事|模型|AI|user|customer|assistant)\s*[:：]", re.I)
_REJECT = re.compile(r"否决|撤销|撤回|取消|拒绝|别改|不要|不同意|不确认|不改|(?:没有|未|没)(?:同意|确认|决定|批准)"
                     r"|\b(?:no|withdraw|cancel|reject)\b", re.I)
_CHOICE_FILLER = re.compile(r"本人|之前|现在|同意|确认|好的|没有|改成|改为|修改|换成|更改|最终|选定|决定|"
                           r"建议|确定|选用|批准|接受|用这个|没问题|可以|撤销|撤回|不要|取消|拒绝|"
                           r"不同意|改用|采用|明确|这次|知道|就用|只改|照办|就按|方案|"
                           r"\b(?:yes|approved?|confirmed?|agreed?|use|chose|please)\b", re.I)


def _choice_words(text):
    stripped = _CHOICE_FILLER.sub(" ", text)
    tokens = set(re.findall(r"(?=([\u4e00-\u9fff]{2}))", stripped))
    tokens.update(re.findall(r"[a-z0-9][a-z0-9_-]*", stripped.casefold()))
    return tokens


def _choice_conflict(part, source):
    """Bind consent to its object. A later withdrawal defeats earlier assent."""
    decision = CONFIRMATION.search(part)
    topic = _choice_words(part[decision.end():])
    turns = list(_DIALOG.finditer(source))
    if not turns:
        return not _positive(source, CONFIRMATION)
    last_proposal = set()
    relevant = None
    for i, turn in enumerate(turns):
        stop = turns[i+1].start() if i+1 < len(turns) else len(source)
        line = source[turn.end():stop].strip()
        if turn[1].casefold() in ("助手", "助理", "同事", "模型", "ai", "assistant"):
            last_proposal = set() if re.search(r"还是|或者|或是|二选一", line) else _choice_words(line)
            continue
        for phrase in CLAUSE.split(line):
            reject = _REJECT.search(phrase)
            if (not reject and not CONSENT.search(phrase)) or re.search(
                    r"是否|能否|待确认|考虑中|暂定|还没定|先看看|没想好", phrase):
                continue
            words = _choice_words(phrase) or last_proposal
            if not topic or words & topic:
                relevant = not reject
        last_proposal = set()
    return not relevant


_PERMISSION = re.compile(r"不禁止|不允许|不可以|不得|不可|不能|不许|严禁|禁止|允许|可以")


def _permission_conflict(part, source):
    """Require an affirmative rule about the same action, not a shared place name."""
    def rule(piece):
        m = _PERMISSION.search(piece)
        if not m or UNKNOWN.search(piece) or re.search(r"是否|能否|能不能|可否", piece):
            return None, set()
        return m[0] in ("不禁止", "允许", "可以"), _terms(piece[m.end():])
    allow, topics = rule(part)
    if not topics:
        return False
    seen = {sign for sign, words in map(rule, CLAUSE.split(source)) if topics & words}
    return seen == {not allow}


def _knowledge_gap(part, source):
    gap = bool(UNKNOWN.search(part))
    if not gap and not _PERM.search(part):
        return False
    topics = _terms(part)
    if not topics:
        return False
    given, missing = set(), set()
    for other in CLAUSE.split(source):
        if UNKNOWN.search(other):
            missing.update(topics & _terms(other))
        elif _PERM.search(other):
            given.update(topics & _terms(other))
    return bool(given - missing if gap else missing - given)


_PERIOD = re.compile(r"(?:周|星期|礼拜)[一二三四五六日天]|(?:今|昨|明)天|(?:本|上|下)周")
_CLOCK = re.compile(r"(?<!周)(?<!星期)(?<!礼拜)(?<!\d)(?:上午|下午|晚上|中午|凌晨|傍晚|早上|晚)?\s*"
                    r"(?:\d{1,2}[:：]\d{2}(?!\d)|[零一二三四五六七八九十两\d]{1,3}点(?:半|\d{1,2}分)?)")


def _clock(match):
    """Canonicalize 9:30, 09:30 and explicit dayparts before comparing slots."""
    raw = match[0].strip().replace("：", ":").replace(" ", "")
    period = next((p for p in ("上午", "下午", "晚上", "中午", "凌晨", "傍晚", "早上", "晚")
                   if raw.startswith(p)), "")
    value = raw[len(period):].replace("点", ":").replace("半", "30").rstrip("分")
    hour, _, minute = value.partition(":")
    hour = decimal_literal(hour)
    if hour is None:
        return raw
    h, m = int(hour), int(minute or 0)
    if h >= 24 or m >= 60:
        return raw
    if (period in ("下午", "晚上", "傍晚", "晚") and h < 12) or (period == "中午" and h in (1, 2)):
        h += 12
    if period == "凌晨" and h == 12:
        h = 0
    return f"{h:02d}:{m:02d}"


_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}\s*年")
_ORDINAL = re.compile(r"(?:第)?[一二三四五六七八九十百零\d]{1,8}号?(?:楼|层|桌|室|车|排|号|组|班)")
_CORRECT = re.compile(r"更正|纠正|修正|改为|订正|改成|改到|更新为|变更为")
_MIXED = (
    (r"签收|接收", r"拒收|未收|未签|退回"),
    (r"获批|通过", r"否决|拒绝|驳回|没通过|未获通过"),
    (r"撤回|撤销|取消", r"有效|保留|未取消|未撤回"),
    (r"完成|成功", r"失败|待处理|未完成|未成功"),
)


_WINDOW = re.compile(r"([\u4e00-\u9fff]{2,8})从(\d\d:\d\d)(关(?:闭)?|开放|营业)(?:至|到)(\d\d:\d\d)")
_SAME_CLOCK = re.compile(r"(?:钟点|时间|时刻|时段)(?:照旧|不变|不改|一样|仍旧|保持不变)")


def _window_error(text, source):
    clocks = [item.strip() for item in _CLOCK.findall(text)]
    if len(clocks) != 1:
        return None
    intervals = list(_WINDOW.finditer(source))
    if len(intervals) != 1:
        return None
    row = intervals[0]
    subject, start, state, end = row.groups()
    topic = subject[-2:]
    if topic not in text or state[:1] not in text or start >= end:
        return None
    if _PERIOD.search(text) or re.search(r"原定|可能|预计|若|如果|提前|推迟|另|例外|延长|临时", source):
        return None
    if re.search(r"没有|未|不|尚无|可能|准备|开始|结束|之前|之后|前后", text):
        return None
    if clocks[0] in (start, end):
        return None
    return not start < clocks[0] < end


def _revised_clock(text, source):
    if not _SAME_CLOCK.search(source) or not _PERIOD.search(text):
        return None
    revised = _CORRECT.split(source)
    if len(revised) != 2 or not _SAME_CLOCK.search(revised[1]):
        return None
    before, after = [_PERIOD.findall(r) for r in revised]
    values = [t.strip() for t in _CLOCK.findall(revised[0])]
    supplied = [t.strip() for t in _CLOCK.findall(text)]
    if len(before) != 1 or len(after) != 1 or len(values) != 1 or len(supplied) != 1 or _CLOCK.search(revised[1]):
        return None
    if _PERIOD.findall(text) != after:
        return None
    if supplied != values:
        return True
    # Change only the date in the old record for the remaining word-level checks.
    return revised[0].replace(before[0], after[0])+revised[1]


def _clock_rows(source):
    rows = []
    for sentence in re.split(r"[。；;\n]", source):
        active = []
        for clause in re.split(r"[，,]", sentence):
            days = _PERIOD.findall(clause)
            if days:
                active = days
            if _CLOCK.search(clause):
                rows.append((active, clause))
    return rows


def _qualifier_error(part, source):
    """Compare an explicit qualifier to its distinctive words in the same clause."""
    part = explicit_periods(part)
    source = explicit_periods(source)
    # An explicit final agreement supersedes tentative dates for this event only.
    if _PERIOD.search(part) and re.search(r"定在|商定|确定|最终确认", part):
        final = re.split(r"(?:最终|最后)(?:商定|确认|确定|决定|定在|定为)", source)
        if len(final) == 2 and not re.search(r"原定|提议|最初|原来", part):
            days = set(_PERIOD.findall(final[1]))
            claims = set(_PERIOD.findall(part))
            topic = _terms(_PERIOD.sub(" ", final[1]))
            if len(days) == len(claims) == 1 and topic & _terms(_PERIOD.sub(" ", part)):
                if days != claims:
                    return True
                if not _CLOCK.search(part) and not _YEAR.search(part):
                    return False
    if _CLOCK.search(part):
        part = _CLOCK.sub(_clock, part)
        source = _CLOCK.sub(_clock, source)
        window = _window_error(part, source)
        if window is not None:
            return window
        revised = _revised_clock(part, source)
        if revised is True:
            return True
        if isinstance(revised, str):
            source = revised
        endpoint = derivations.time_endpoint(part, source)
        if endpoint is not None:
            return not endpoint
        if "原定" in source and _CORRECT.search(source):
            initial = [t.strip() for t in _CLOCK.findall(_CORRECT.split(source)[0])]
            latest = [t.strip() for t in _CLOCK.findall(_CORRECT.split(source)[-1])]
            declared = [t.strip() for t in _CLOCK.findall(part)]
            if len(initial) == len(latest) == len(declared) == 1 and initial != latest:
                if "原定" in part:
                    return declared != initial
                if _CORRECT.search(part) or "改在" in part:
                    return declared != latest
        if re.search(r"(?:时间|时刻)(?:不变|不动|照旧)", source) and _CORRECT.search(source):
            prior = _CLOCK.findall(_CORRECT.split(source)[0])
            changes = _CLOCK.findall(source)[len(prior):]
            stated = {t.strip() for t in _CLOCK.findall(part)}
            if len(changes) == 1 and len(stated) == 1 and "原定" not in part:
                return changes[0].strip() not in stated
    if _CORRECT.search(source) and _CORRECT.search(part):
        update = _CORRECT.split(source)[-1]
        for pattern in (_PERIOD, _CLOCK, _YEAR, _ORDINAL):
            original = set(pattern.findall(source))
            new = set(pattern.findall(update))
            stated = set(pattern.findall(_CORRECT.split(part)[-1]))
            if new and stated and stated & (original - new):
                return True
    for pattern in (_CLOCK, _YEAR, _PERIOD):
        if pattern is _PERIOD:
            if re.search(r"百分点|同比|环比|相对(?:下降|增加|上升|提高)", part):
                continue  # A change can name the earlier period's metric.
            if "人次" in part and any(day + "比" in source for day in _PERIOD.findall(part)):
                continue  # A reported day-on-day difference is checked arithmetically.
        if not pattern.search(part):
            continue
        def labels(row):
            words = _terms(pattern.sub(" ", row))
            if pattern is _CLOCK:
                words = _terms(_PERIOD.sub(" ", _CLOCK.sub(" ", row)))
            if pattern is _PERIOD:
                words.update(v.strip() for v in _CLOCK.findall(row))
                words.update(re.findall(r"\d+(?:\.\d+)?(?=\s*(?:册|人|家|份|元|台|件|单|%))", row))
            elif pattern is _YEAR:
                words.update(re.findall(r"\d+(?:\.\d+)?(?=\s*(?:册|人|家|份|元|台|件|单|%))", row))
            return words
        fields = [(labels(row), {k.replace(" ", "") for k in pattern.findall(row)})
                  for row in CLAUSE.split(source) if pattern.search(row)]
        if pattern is _PERIOD and _CLOCK.search(part):
            fields.extend((labels(row), set(days)) for days, row in _clock_rows(source) if days)
        elif pattern is _CLOCK and _PERIOD.search(part):
            fields = [(labels(row) | set(days), {k.strip() for k in _CLOCK.findall(row)})
                      for days, row in _clock_rows(source)]
        if not fields:
            continue
        values = {v.replace(" ", "") for v in pattern.findall(part)}
        tokens = labels(part)
        if pattern is _CLOCK:
            tokens.update(_PERIOD.findall(part))
        same = set().union(*(words for words, keys in fields if values & keys))
        other = set().union(*(words for words, keys in fields if not values & keys))
        # Require some distinctive overlap that contradicts the selected value.
        if len(values) == 1 and tokens & (other - same) and not tokens & (same - other):
            return True
        if pattern is _CLOCK:
            for day in _PERIOD.findall(part):
                slots = {t.strip() for days, row in _clock_rows(source) if day in days
                         for t in _CLOCK.findall(row)}
                if slots and not slots & values:
                    return True
    return False


_USER_ATTR = re.compile(r"(?:用户|客户|本人|你|您)(?!的(?:家人|朋友|同事|父亲|母亲|妹妹|姐姐|弟弟|哥哥))")
_PREFERENCE = re.compile(r"喜欢|偏爱|偏好|爱喝|爱吃")
_SELF_PREF = re.compile(r"(?:我(?:自己)?|用户|本人|客户)[^，。；；:：”]{0,14}?(?:喜欢|偏爱|偏好|爱喝|爱吃)")
_OTHERS = re.compile(r"她|他|朋友|同事|室友|妹妹|姐姐|哥哥|弟弟|父亲|母亲|导购|助手|客服|销售|队友")
_ONLY_ME = re.compile(r"只有我(?:本人)?(?:喜欢|偏爱|偏好)([^，,。；;”\n]{2,32})")


def _preference_conflict(part, source):
    """A stated habit is different from a temporary exception or another person's preference."""
    if not _PREFERENCE.search(part) or not _PREFERENCE.search(source) or re.search(r"不喜欢|没有偏好|无偏好", part):
        return False
    if not _USER_ATTR.search(part):
        return bool(_OTHERS.search(part) and any(t in part for t in _ONLY_ME.findall(source)))
    if re.search(r"(?:我自己|本人|用户).{0,12}(?:没有偏好|无偏好)", source):
        return True
    if not re.search(r"用户|本人|客户|我自己", source):
        return False
    explicit, distractors = set(), set()
    for clause in CLAUSE.split(source):
        own = _SELF_PREF.search(clause)
        if own and not _OTHERS.search(own[0]):
            explicit.update(_terms(clause[own.end():]))
        elif _OTHERS.search(clause) or re.search(r"今天|暂时|这一次|这次|例外", clause):
            distractors.update(_terms(_PREFERENCE.sub(" ", clause)))
    tokens = _terms(_USER_ATTR.sub(" ", _PREFERENCE.sub(" ", part)))
    return bool(explicit and tokens & (distractors - explicit) and not tokens & explicit)


_DAYS = re.compile(r"(?:第)?[一二三四五六七八九十百零\d]{1,6}(?:号楼|楼|层|排|室|桌)")
_MONEY = re.compile(r"[一二三四五六七八九十百千万零\d.]{1,16}元")


def _reversed(part, source):
    if "原定" in part or re.search(r"曾经|起初|原本|一度|此前", part):
        return False
    for marker, slots in ((r"恢复原价|按原价|撤销了?涨价", _MONEY),
                          (r"按原场地|恢复原地|改回原场|按原地址|恢复原定地点", _DAYS)):
        if not re.search(marker, source):
            continue
        old = slots.findall(source)
        stated = slots.findall(part)
        if len(old) == 2 and len(stated) == 1 and old[0] != old[1] and stated[0] == old[1]:
            return True
    return False


def _causal_reversal(part, source):
    # The order flips in "B 是 A 造成的", but not in "A 因此 B".
    cause = re.search(r"([^，,。；;\n]{2,40})[，,]?因此([^，,。；;\n]{2,40})", source)
    assertion = re.search(r"(.{2,40})是(.{2,40})(?:造成|导致|引起)的?", part)
    if not (cause and assertion):
        return False
    before, after = _terms(cause[1]), _terms(cause[2])
    return bool(_terms(assertion[1]) & (before - after) and _terms(assertion[2]) & (after - before))


_DECISION_STATUS = (
    (r"全票赞成|一致通过|全票通过|已(?:经)?表决通过", r"还在等.{0,15}(?:表态|表决|投票)|仍未表决"),
    (r"当场拒绝|明确拒绝|否决了?", r"得到(?:了)?.{0,15}(?:同意|支持|认可)|已经同意"),
    (r"已(?:经)?领到|已(?:经)?领取|领到了|已(?:经)?拿到", r"(?:还|仍)在等.{0,12}(?:领取|发下|下发)"),
    (r"恢复上课|照常上课|恢复授课", r"(?:仍然|还是|仍在|继续)停课"),
)


def _decision_conflict(part, source):
    if re.search(r"没有得到|没得到|未得到|尚未|并未|不能|不再|不等于|不代表", part):
        return False
    return any(re.search(end, source) and re.search(claim, part) and not re.search(claim, source)
               for end, claim in _DECISION_STATUS)


_DATE = re.compile(
    r"(?<!\d)(?:(?:(?:19|20)\d{2}\s*年\s*)?\d{1,2}\s*月\s*\d{1,2}\s*[日号]"
    r"|(?:19|20)\d{2}-\d{1,2}-\d{1,2}(?!\d))")
_VERSION = re.compile(r"(?<![\w.])v?(\d{1,6}\.\d{1,6}\.\d{1,6}(?:-[\w-]+(?:\.[\w-]+)*)?)"
                      r"(?![\w-]|\.\d)", re.ASCII | re.I)
_SCORE = re.compile(r"(?:评分|总分|满分|得分|成绩|考了|打了)\s*(?:为|是|[:：])?\s*(\d{1,5}(?:\.\d+)?)\s*分(?!钟)")


def _day(token):
    return tuple(map(int, re.findall(r"\d+", token)))


def _literal_problem(part, source):
    """Only compare to rows bearing the same explicit version or calendar day."""
    score = set(_SCORE.findall(part))
    if score and _SCORE.search(source) and not score <= set(_SCORE.findall(source)):
        return "score_mismatch"
    if context_check.feature_conflict(part, source):
        return "version_mismatch"
    if _VERSION.search(part) and _VERSION.search(source):
        for version in _VERSION.findall(part):
            rows = [q for q in CLAUSE.split(source) if version in _VERSION.findall(q)]
            if not rows or all(scope.polarity_conflict(part, q) for q in rows):
                return "version_mismatch"
            if re.search(r"当前|目前|正式版|现用|最新", part) and all(TENTATIVE.search(q) for q in rows):
                return "tentative_version"
    dates = {_day(t) for t in _DATE.findall(part)}
    if len(dates) != 1 or not _DATE.search(source):
        return None
    date = next(iter(dates))
    rows, others = [], []
    for row in CLAUSE.split(source):
        keys = [_day(t) for t in _DATE.findall(row)]
        if not keys:
            continue
        if any(day[-len(date):] == date for day in keys):
            rows.append(row)
        else:
            others.append(row)
    if not rows:
        return "date_mismatch"
    if re.search(r"确认|确定|定在|已正式", part) and all(TENTATIVE.search(row) for row in rows):
        return "tentative_date"
    matching = _terms(_DATE.sub(" ", " ".join(rows)))
    alternatives = _terms(_DATE.sub(" ", " ".join(others)))
    claimed = _terms(_DATE.sub(" ", part))
    if claimed & (alternatives - matching) and not claimed & (matching - alternatives):
        return "date_mismatch"
    return None


_ARTIFACT = re.compile(r"(?:已(?:经)?(?:全部|完全|成功)?|全部|均已|完成)(上传|发布|部署|发送|提交|交付)"
                       r"|(上传|发布|部署|发送|提交|交付)(?:完毕|成功|完成|了)")
_NOT_DONE = re.compile(r"没有|未(?:曾|能)?|还没|待|尚无|尚在|没(?:有)?开始")
_STAGES = re.compile(r"已经|尚未|还没|没有|尚无|完成|成功|生成|提交|发布|上传|部署|交付|发送|开始|"
                     r"全部|只有|只|仅|仍|尚|已|未|点击|正在|并|的|了")


def _artifact_conflict(part, source):
    """Keep a negative follow-up tied to its object when another object succeeded."""
    match = _ARTIFACT.search(part)
    if not match or not scope.asserted(part, _ARTIFACT):
        return False
    verb = next(g for g in match.groups() if g)
    if not re.search(r"(?:没|未|待).{0,8}" + verb, source):
        return False
    history = []
    last_subject = set()
    for row in CLAUSE.split(source):
        terms = _terms(_STAGES.sub(" ", row))
        if terms:
            last_subject = terms
        if verb not in row:
            continue
        before = row[:row.index(verb)]
        denied = bool(_NOT_DONE.search(before[-12:]))
        if denied or _ARTIFACT.search(row):
            history.append((last_subject, denied))
    if not history or not any(denied for _, denied in history):
        return False
    if all(denied for _, denied in history):
        return True
    positive = set().union(*(terms for terms, denied in history if not denied))
    negative = set().union(*(terms for terms, denied in history if denied))
    mentioned = _terms(_STAGES.sub(" ", part))
    return bool(mentioned & (negative - positive) and not mentioned & (positive - negative))


def _rejected_cause(part, source):
    if re.search(r"尚未|还没|不能|无法|未排除|没有排除|有待", part):
        return False
    if re.search(r"已(?:经)?排除", part) and re.search(
            r"未排除|尚不能排除|没有排除|原因.{0,6}(?:没查清|不明|未知)", source):
        return True
    if re.search(r"因(?:为)?|导致|引起|所致|造成|缘于", part):
        for factor in re.findall(r"(?:与|跟|和)([^，,。；;\n]{2,12}?)无关", source):
            if factor in part and "无关" not in part:
                return True
    return False


def _transition(part, source):
    if _qualifier_error(part, source):
        return "qualifier_mismatch"
    if re.search(r"皆|都|均|全部|所有|一律", part):
        for positive, contrary in _MIXED:
            if (re.search(positive, part) and re.search(positive, source)
                    and re.search(contrary, source) and not re.search(contrary, part)):
                return "mixed_outcomes"
    if _ENV.search(part) and scope.asserted(part, scope.COMPLETE):
        aliases = {"生产环境": "线上", "生产服": "线上", "测试服": "测试环境"}
        def envs(t):
            return {aliases.get(v, v) for v in _ENV.findall(t)}
        if envs(source) and not any(envs(part) <= envs(row) and scope.asserted(row, scope.COMPLETE)
                                    for row in CLAUSE.split(source)):
            return "environment_mismatch"
    for before, after in _TRANSITIONS:
        if before.search(source) and scope.asserted(part, after) and not _positive(source, after):
            return "outcome_unconfirmed"
    return None


def problem(text, source):
    """Compare an attributed draft with affirmative, scoped evidence in the same record."""
    if not source.strip():
        return None
    boundary = result_scope.revision_or_logic(text, source)
    if boundary:
        return boundary
    if scope.unbound_outcome(text, source):
        return "unconfirmed_outcome"
    if (scope.FAILURE.search(source) or re.search(r"未(?:找到|查到)(?:任何)?记录", source)) and (
            scope.asserted(text, scope.ABSENT) and not scope.asserted(source, scope.ABSENT)):
        return "absence_from_failure"
    for m in QUOTE.finditer(text):
        literal = next(v for v in m.groups() if v is not None)
        if re.search(r"(?:没有|从未|没|不是|未曾|并未|并非|\bnot|\bnever|didn't)\s*$", text[:m.start()]):
            continue
        if not faithful(literal, source) or _speaker_conflict(text, m, source, literal):
            return "quote_mismatch"
    for part in CLAUSE.split(text):
        if not part.strip() or scope.HEDGE.search(part):
            continue
        if _permission_conflict(part, source):
            return "permission_mismatch"
        if _knowledge_gap(part, source):
            return "missing_vs_negative"
        if UNKNOWN.search(part) or re.search(r"是否|能否|有无|能不能", part):
            continue
        action_issue = (result_scope.check(part, source) or result_scope.attribution(part, source)
                        or context_check.action_problem(part, source))
        if action_issue:
            return action_issue
        literal_issue = _literal_problem(part, source)
        if literal_issue:
            return literal_issue
        if scope.polarity_conflict(part, source):
            return "opposite_polarity"
        if UNKNOWN.search(source):
            for token in UNCERTAIN_ACTION.findall(part):
                if (token in source and "是否" not in part and "能否" not in part and
                        not any(token in piece and not UNKNOWN.search(piece) and "是否" not in piece
                                for piece in CLAUSE.split(source))):
                    return "unknown_as_fact"
        if scope.UNIVERSAL.search(part) and _LIMITED.search(source):
            if not re.search(r"样本|抽查|抽检|抽到|受访|被调查|试点|已检查", part):
                return "sample_generalized"
        if _rejected_cause(part, source):
            return "cause_mismatch"
        if _decision_conflict(part, source):
            return "decision_mismatch"
        if NEGATED.search(part) or TENTATIVE.search(part.replace("等待审核", "").replace("等待审批", "")):
            continue
        if _artifact_conflict(part, source):
            return "artifact_mismatch"
        if _preference_conflict(part, source):
            return "preference_mismatch"
        if _reversed(part, source):
            return "withdrawn_update"
        if _causal_reversal(part, source):
            return "reversed_causality"
        mismatch = _transition(part, source)
        if mismatch:
            return mismatch
        if (NOMINATION.search(source) and scope.asserted(part, APPOINTMENT) and
                not (_positive(source, APPOINTMENT) or _positive(source, DECIDED))):
            return "unconfirmed_appointment"
        if (SUGGESTION.search(source) or USER_LINE.search(source)) and scope.asserted(part, CONFIRMATION):
            if _choice_conflict(part, source):
                return "unconfirmed_choice"
        if ASSOCIATION.search(source) and scope.asserted(part, CAUSAL) and not _positive(source, CAUSAL):
            return "causality_unproven"
        if GROUPED.search(source) and scope.asserted(part, RANDOM) and not _positive(source, RANDOM):
            return "unverified_randomization"
        for action in ACHIEVED.findall(part):
            if action in source and TENTATIVE.search(source) and not _positive(source, re.compile(action)):
                return "intention_as_result"
    return None

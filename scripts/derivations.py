"""Narrow, exact deductions from one material. Do not join unrelated observations."""
import re
from fractions import Fraction

if __package__:
    from .number_normalize import decimal_literal
else:
    from number_normalize import decimal_literal


_CN = "零〇一二三四五六七八九十百千万两"
_NUMBER = rf"(?<![.\d{_CN}])(\d{{1,10}}|[{_CN}]{{1,10}})"
_HYPOTHETICAL = re.compile(
    r"计划|预计|可能|大约|不少于|至少|最多|未定|未完成|尝试|不确定|未提供|一部分|另有|大概|"
    r"\b(?:plans?|planned|proposed|estimated|approximately|about|at least|up to|unknown|might)\b", re.I)
_EQUAL = re.compile(
    r"等分|平均(?:分|装|倒|切|裁|剪)|均分|等长|等重|每.{1,5}(?:等量|相同)|"
    r"\b(?:equally|evenly|equal (?:pieces|portions|parts|lengths|amounts|shares|bottles|bags))\b", re.I)
_PARTS = re.compile(
    _NUMBER + r"\s*(?:个|只)?(?:等长的?|纸|equal\s+)?(段|份|瓶|袋|块|杯|盒|包|pieces?|portions?|parts?|lengths?|shares?|bottles?|bags?|cups?)", re.I)
_SINGLE = re.compile(
    r"(?:每|单)(段|份|杯|瓶|袋|块|盒|包)|\b(?:per|each|one)\s+(piece|portion|length|part|share|bottle|bag|cup)\b", re.I)
_ALIASES = {"piece":"段", "portion":"份", "length":"段", "part":"段", "share":"份",
            "bottle":"瓶", "bag":"袋", "cup":"杯"}


def _canonical(noun):
    word = noun.lower().rstrip("s")
    return _ALIASES.get(word, word)


def equal_share(text, source, amount, observations):
    """True, False, or None when the relation is not recognized."""
    value, dim = amount
    if len(observations) != 1 or dim not in {"mL", "g", "mm", "ms"}:
        return None
    single = _SINGLE.search(text)
    if not single or not _EQUAL.search(source) or "\n" in source or _HYPOTHETICAL.search(source):
        return None
    if re.search(r"不等|不同|不均|不足|没有平均|剩余|尚余|剩下|剩了|余下|部分|"
                 r"\b(?:not|unequal|left over|remaining)\b", source, re.I):
        return None
    if re.search(r"损耗|损失|waste|loss", source, re.I) and not re.search(
            r"忽略|不计|无损|no waste|without loss", source, re.I):
        return None
    pieces = list(_PARTS.finditer(source))
    if len(pieces) != 1:
        return None
    noun = single[1] or single[2]
    total, base = observations[0][1]
    n = decimal_literal(pieces[0][1])
    if not n or int(n) <= 1 or dim != base or total < 0:
        return None
    if _canonical(noun) != _canonical(pieces[0][2]):
        return None
    return Fraction(value) * int(n) == Fraction(total)


_TOTAL_DUE = re.compile(
    r"应(?:付|收)|需付|需支付|共支付|合计|总额|总价|总费用|共计|一共|共花|最终支付|结算金额|"
    r"\b(?:total|payable|amount due|spent|costs? altogether)\b", re.I)
_CASH = {"元", "美元", "欧元", "日元", "dollars"}
_PACKAGE_COUNT = re.compile(_NUMBER + r"\s*(本|套|件|盒|包|份|把|支|双|张|瓶|袋|项|杯|顶|个|"
                            r"books?|mugs?|units?|items?|tickets?|boxes|bags?|packs?|bottles?)", re.I)
_PER = re.compile(r"每(?:本|套|件|盒|包|份|把|支|双|张|瓶|袋|项|杯|顶|个)|单价|\beach\b|\bper (?:item|unit)\b", re.I)
_BASE_PRICE = re.compile(r"总价|合计|总额|小计|商品金额|\bsubtotal\b", re.I)
_REDUCTION = re.compile(r"抵扣|减免|减去|立减|优惠(?!券)|折让|扣减|减收|"
                        r"\b(?:discount|reduced by|minus|off|deduct(?:ed)?|coupon)\b", re.I)
_CHARGE = re.compile(r"另(?:加|付|收|需)|外加|加收|额外|再加|"
                     r"\b(?:plus|additional|added|extra)\b", re.I)
_BLOCK_PRICE = re.compile(
    r"上限|最低|最高|打折|半价|会员|折后价|优惠价|限时|可减|可抵|含(?:有|了|税)|包含|已付|退[款了回]|"
    r"不含|未计|分开|分别|多笔|换算|折合|每.{1,8}(?:另收|另加|额外)|[％%]|"
    r"\b(?:including|included|at most|tax rate|maximum|returned|refunded|if|may|per order limit)\b", re.I)


def order_total(text, source, amount, observations):
    """One base or count times one price, followed by explicit order-wide adjustments."""
    value, unit = amount
    if unit not in _CASH or len(observations) not in (2, 3, 4) or not _TOTAL_DUE.search(text):
        return None
    if _HYPOTHETICAL.search(source) or "\n" in source or _BLOCK_PRICE.search(source):
        return None
    if any(base != unit or number < 0 for _, (number, base) in observations):
        return None
    first, (initial, _) = observations[0]
    start = source[:first.start()]
    gap = source[first.end():observations[1][0].start()]
    base_price = _BASE_PRICE.search(start)
    per = _PER.search(start) or re.search(r"^\s*each\b", gap, re.I)
    if bool(per) == bool(base_price):
        return None
    total = Fraction(initial)
    if per:
        counts = list(_PACKAGE_COUNT.finditer(source))
        if len(counts) != 1:
            return None
        count = decimal_literal(counts[0][1])
        if not count or int(count) <= 0:
            return None
        if per[0].startswith("每") and per[0][1:] != counts[0][2]:
            return None
        total *= int(count)
    for i, (marker, (number, _)) in enumerate(observations[1:], 1):
        before = source[observations[i-1][0].end():marker.start()]
        # Permit only a single unambiguous direction per amount.
        subtract, add = _REDUCTION.search(before), _CHARGE.search(before)
        if bool(subtract) == bool(add):
            return None
        if (re.search(r"(?:每|per\s+|each\b)", before, re.I) and
                not (i == 1 and re.match(r"^\s*each\b", before, re.I))):
            return None
        total += (-1 if subtract else 1)*Fraction(number)
    if total < 0:
        return None
    return total == Fraction(value)


_CLOCK = re.compile(r"(?<![\d:])([01]?\d|2[0-3])[:：]([0-5]\d)(?![\d:])")
_START = re.compile(r"开始|开门|出发|发车|开场|启程|\b(?:start(?:s|ed)?|began|departed|left|ran from)\b", re.I)
_END = re.compile(r"结束|关门|到达|抵达|散场|闭馆|\b(?:ended|ends?|arrived|ran from.{1,10} to)\b", re.I)
_AMBIGUOUS_TIME = re.compile(r"时区|另一天|隔天|次日|各自|分别|推迟|延期|大约|预计|暂停|中断|"
                             r"\b(?:am|pm|utc|gmt|overnight|next day|rescheduled|around|delay)\b", re.I)
_BREAK = re.compile(r"休息|休会|茶歇|间歇|\bbreak\b", re.I)
_NO_BREAK = re.compile(r"无(?:中途)?休息|没有休息|不休息|no breaks?|without a break", re.I)
_NET = re.compile(r"实际|扣除|减去|不含|除去|净用时|有效|excluding|net|actual|worked", re.I)
_MINUTES = re.compile(r"(?<![.\d])(\d{1,4})\s*分钟")


def _minutes(match):
    return 60 * int(match[1]) + int(match[2])


def elapsed(text, source, amount, observations):
    """Allow one same-day interval, with one explicit break only for net time."""
    value, dim = amount
    if dim != "ms" or _HYPOTHETICAL.search(source) or _AMBIGUOUS_TIME.search(source) or "\n" in source:
        return None
    clocks = list(_CLOCK.finditer(source))
    if (len(clocks) != 2 or not _START.search(source) or not _END.search(source)
            or _BREAK.search(text) and not _NET.search(text)):
        return None
    delta = _minutes(clocks[1]) - _minutes(clocks[0])
    if delta <= 0:
        return None
    rest = [v for m, v in observations if v[1] == "ms"]
    if _BREAK.search(source) and not _NO_BREAK.search(source):
        if not _NET.search(text) or len(rest) != 1:
            return None
        if (not re.search(r"休息(?:了)?\s*\d+|茶歇.{0,4}\d+|\d+\s*分钟\s*break", source, re.I)
                or rest[0][0] <= 0 or rest[0][0] > delta*60000):
            return None
        return Fraction(value) == delta*60000 - Fraction(rest[0][0])
    if rest:
        return None
    return Fraction(value) == delta*60000


def time_endpoint(part, source):
    """One start followed by an explicit duration or an uninterrupted sequence."""
    if (_HYPOTHETICAL.search(source) or _AMBIGUOUS_TIME.search(source) or "\n" in source
            or not _START.search(source)):
        return None
    clocks = list(_CLOCK.finditer(source))
    answer = list(_CLOCK.finditer(part))
    duration = list(_MINUTES.finditer(source))
    if (len(clocks) != 1 or len(answer) != 1 or not duration or len(duration) > 2
            or clocks[0].start() > duration[0].start() or re.search(r"小时|秒", source)):
        return None
    if len(duration) == 1:
        if not _END.search(part) or not re.search(r"历时|持续|时长|耗时|用时", source):
            return None
    else:
        after = source[duration[-1].end():]
        last_topic = re.search(r"(?:立即|随即|接着)(?:开始|进入)?([\u4e00-\u9fff]{2,8})", after)
        if not last_topic or last_topic[1][:2] not in part or not _START.search(part):
            return None
        if not re.search(r"先|前|首先", source) or not re.search(r"随后|再|接着", source):
            return None
    end = _minutes(clocks[0]) + sum(int(d[1]) for d in duration)
    if end >= 24*60:
        return None
    return end == _minutes(answer[0])


# Population labels are local to a survey stage. Keep counts and rates separate.
_PEOPLE = re.compile(r"(?<![\d.第])(\d{1,10})\s*(?:名(?!称)|位(?!置)|人(?!次|民|均)|份)")
_CHOSEN = re.compile(r"抽取|抽样选|选取|选中|招募|invited|selected|sampled", re.I)
_COMPLETED = re.compile(r"完成访谈|接受回访|接受访谈|到场|出席|responded|completed the survey", re.I)
_RATIO_BASE = re.compile(r"受访|应答|收回|有效(?:问卷|答卷)|回收|respondents?|valid responses?|returned surveys?", re.I)
_ENTIRE = re.compile(r"全体|全部|全校|全馆|全市|所有|总体|all (?:members|students|visitors)", re.I)
_OUTCOMES = tuple(re.compile(s, re.I) for s in (
    r"反对|不同意|不赞同|不支持|\b(?:against|opposed|disagreed)\b",
    r"(?<!不)(?:赞同|同意|支持)|\b(?:support(?:ed)?|in favor|agreed)\b",
    r"红色|红票|\bred\b", r"绿色|绿票|\bgreen\b", r"蓝色|蓝票|\bblue\b",
    r"满意|satisfied", r"不满意|dissatisfied", r"参加|attended", r"购买|purchased",
    r"周一|monday", r"周二|tuesday", r"周三|wednesday", r"周四|thursday", r"周五|friday",
    r"周六|saturday", r"周日|sunday"))


def count_role(text, source, value, unit):
    """Only override a literal match for a uniquely stated sampling role."""
    if unit not in ("人", "位", "名") or "\n" in source or _HYPOTHETICAL.search(source):
        return None
    active = [p for p in (_CHOSEN, _COMPLETED) if p.search(text)]
    if len(active) != 1:
        return None
    numbers = set()
    negative = re.compile(r"未(?:参加|到场|出席|抽取|完成)|没(?:有)?(?:出席|到场|完成)|缺席|\b(?:not|never)\b", re.I)
    for part in re.split(r"[，,。；;\n]|(?<=\.)\s+", source):
        event = active[0].search(part)
        if not event:
            continue
        values = list(_PEOPLE.finditer(part))
        if len(values) > 1 and active[0] is _CHOSEN:
            values = [m for m in values if m.start() >= event.end()]
        if len(values) == 1:
            numbers.add((values[0][1], bool(negative.search(part))))
    if len(numbers) == 1 and not re.search(r"比|差|多|少|增加|减少|平均|增长|占|除外", text):
        return (value, bool(negative.search(text))) in numbers
    return None


def _outcome(part):
    return {i for i, p in enumerate(_OUTCOMES) if p.search(part)}


def survey_rate(text, source, amount, label):
    """Require an explicit respondent denominator, named choice and exact equality."""
    if ("\n" in source or not _RATIO_BASE.search(label) or _ENTIRE.search(label)
            or _HYPOTHETICAL.search(source) or "%" in source or "百分点" in source):
        return False
    requested = _outcome(text)
    if not requested:
        return False
    fields = [x for x in re.split(r"[，,。；;\n]|(?<=\.)\s+", source) if x.strip()]
    bases, choices = set(), set()
    for field in fields:
        labels = _outcome(field)
        nums = list(_PEOPLE.finditer(field))
        if len(nums) != 1:
            continue
        val = int(nums[0][1])
        if requested == labels and not _ENTIRE.search(field):
            choices.add(val)
            continue
        if (_RATIO_BASE.search(field) or "受访者" in field or
                _CHOSEN.search(field) and re.search(r"全部(?:收回|回收|回答|有效|完成)", source)):
            bases.add(val)
    if len(bases) != 1 or len(choices) != 1:
        return False
    n, k = next(iter(bases)), next(iter(choices))
    return 0 <= k <= n and n > 0 and Fraction(amount) * n == 100*k


_INTERSECT = re.compile(r"两(?:天|项|个项目|课|门|次|边|组).{0,5}(?:都|均)|同时(?:报名|参加|到场)|"
                        r"参加了?两(?:项|次)|重叠|共同参加|\bboth\b", re.I)
_UNION = re.compile(r"去重|至少.{0,8}一(?:项|课|次|门|个)|不同的?.{0,4}人数|distinct|unique", re.I)


def attendance(text, source, value, unit):
    if unit not in ("人", "名", "位") or "\n" in source or _HYPOTHETICAL.search(source):
        return None
    nums = list(_PEOPLE.finditer(source))
    if any("份" in n[0] for n in nums):
        return None
    if len(nums) == 3 and _UNION.search(text):
        parts = [x for x in re.split(r"[，,。；;\n]", source) if _PEOPLE.search(x)]
        if len(parts) != 3 or not _INTERSECT.search(parts[-1]) or any(_INTERSECT.search(q) for q in parts[:2]):
            return None
        a, b, common = (int(n[1]) for n in nums)
        if common <= min(a, b) and not re.search(r"未去重|没去重|未参加|未登记|未记录|没(?:有)?参加|缺席|未报名|未统计|多人次|交集未知|\b(?:neither|absent|not|never|about)\b", source, re.I):
            return Fraction(value) == a+b-common
    if (len(nums) == 2 and re.search(r"到场|出席", text) and not re.search(r"未|没|缺席", text)
            and re.search(r"共|合计", source[:nums[0].end()])
            and re.search(r"未出席|缺席|没到场", source[nums[-1].end():])
            and re.search(r"(?:其余|剩余).{0,4}(?:均|都|全部)(?:到场|出席)", source)):
        total, missing = (int(n[1]) for n in nums)
        if missing <= total:
            return Fraction(value) == total-missing
    return None

"""Exact, clause-local checks for stated amounts. No estimates or implicit conversions."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, localcontext

if __package__:
    from . import scope_check as scope, measurement_words, derivations, paired_amounts
    from .number_normalize import PCT, decimal_literal, explicit_periods, normalize as numerals
else:
    import scope_check as scope, measurement_words, derivations, paired_amounts
    from number_normalize import PCT, decimal_literal, explicit_periods, normalize as numerals


# A byte, a bit and a binary unit are different observations. Never lowercase.
_CN = "零〇一二两三四五六七八九十百千万"
_NUM = rf"(?:\d{{1,24}}(?:\.\d{{1,12}})?|[{_CN}]{{1,16}}(?:点[{_CN}]{{1,8}})?)"
_UNIT = (r"亿元|万元|美元|欧元|日元|人民币|dollars(?![A-Za-z])|元(?!素|件|组|数据)|单(?!位|独|据|价)|"
         r"像素|岁|毫秒|秒(?!表)|分钟|小时|千克|公斤|克(?!服)|毫升|升(?!级|值|高|温)|"
         r"平方(?:千米|米|分米|厘米|毫米)|公里/小时|千米/小时|米/秒|厘米|毫米|分米|千米|公里|米(?!饭|粉|线|面)|字节|"
         r"(?:[kKMGT]i?[Bb]|km/h|m/s|px|ms|mm2|cm2|m2|mm|cm|km|kg|g|mL|ml|L|s|m|USD|CNY|EUR)(?![A-Za-z0-9_/])")
DURATION = re.compile(
    r"(?<![\d.])(\d{1,8})\s*(?:小时|时)\s*([0-5]?\d)\s*分(?:钟)?(?:\s*([0-5]?\d)\s*秒)?"
    r"|(?<![\d.])(\d{1,8})\s*分(?:钟)?\s*([0-5]?\d)\s*秒")
INPUT_UNIT = re.compile(rf"(?:{_UNIT}|个百分点|%|倍|人次|人(?!民|均)|名(?!称)|家(?!庭)|"
                        r"位(?!置|数)|次(?!日)|例(?!如)|[件箱套袋个条张本杯瓶盒支段根块台份班把包排场卷桶组枚])")

# Only exact conversions within the same dimension. Do not guess whether a
# storage quota is binary, or change a percentage into percentage points.
BASE = {
    "像素": ("px", 1), "s": ("ms", 1000), "m": ("mm", 1000), "米": ("mm", 1000),
    "毫秒": ("ms", 1), "秒": ("ms", 1000), "分钟": ("ms", 60000), "小时": ("ms", 3600000),
    "厘米": ("mm", 10), "毫米": ("mm", 1), "cm": ("mm", 10),
    "公里": ("mm", 1000000), "千米": ("mm", 1000000), "km": ("mm", 1000000),
    "千克": ("g", 1000), "公斤": ("g", 1000), "kg": ("g", 1000), "克": ("g", 1),
    "升": ("mL", 1000), "毫升": ("mL", 1), "L": ("mL", 1000), "ml": ("mL", 1),
    "平方千米": ("mm2", 10**12), "平方米": ("mm2", 10**6), "平方分米": ("mm2", 10000),
    "平方厘米": ("mm2", 100), "平方毫米": ("mm2", 1), "m2": ("mm2", 10**6),
    "cm2": ("mm2", 100), "分米": ("mm", 100), "m/s": ("m/h", 3600), "米/秒": ("m/h", 3600),
    "公里/小时": ("m/h", 1000), "千米/小时": ("m/h", 1000), "km/h": ("m/h", 1000),
    "万元": ("元", 10000), "亿元": ("元", 100000000),
}
AMOUNT = re.compile(rf"(?<![A-Za-z0-9_.{_CN}])([负+-]?{_NUM})\s*({_UNIT})")
# These labels only constrain a comparison within a known family. A missing
# synonym is not evidence of a mismatch.
_LABELS = (
    (r"原价|标价", r"现价|优惠后|折后|到手价|实付", r"单价|每[套盒件包份把支个本箱杯张瓶袋顶颗双枚]|客单价", r"合计|总额|总价|成交额"),
    (r"收入|营收", r"利润|净利", r"预算", r"成本", r"支出|花费"),
    (r"上限|最高|最多|最大", r"下限|最低|至少|最小", r"实际|实测"),
    (r"上传|上行", r"下载|下行"),
    (r"儿童|小孩|孩子", r"成人|成年人", r"老人|长者"),
    (r"初学者|新手|新生", r"熟练|老手|老生"),
    (r"男生|男孩|男性", r"女生|女孩|女性"),
    (r"早班|白班", r"晚班|夜班"),
    (r"宽度|宽为|图宽", r"高度|高为|图高"),
)
LABELS = tuple(tuple(re.compile(s) for s in family) for family in _LABELS)
SPLIT = re.compile(r"[。；;，,\n]|(?<=\.)\s+")
EXAMPLE = re.compile(r"假设|示例|举例|推断/建议|(?:仅|只是)举例|\b(?:example|suppose)\b", re.I)
SKIP = re.compile(r"未提供|未给出|未证实|未说明|不确定|是否|无法得知|不能证明|尚不清楚|未知")
YEAR = re.compile(r"(?<!\d)((?:19|20)\d\d)\s*(年|届)")
_REGION = re.compile(r"[东西南北甲乙丙丁ABCD](?:馆|校|区|站|班|店|队|厂|院|楼)")


_FRACTION = re.compile(rf"(?<![{_CN}\d.])({_NUM})分之({_NUM})(?=\s*(?:{_UNIT}))")
_SPEED = re.compile(rf"每(小时|秒)\s*({_NUM})\s*(公里|千米|米)")


def _fraction(match):
    raw = [decimal_literal(x) for x in match.groups()]
    if None in raw or Decimal(raw[0]) == 0:
        return match[0]
    with localcontext() as ctx:
        ctx.prec = 80
        result = Decimal(raw[1]) / Decimal(raw[0])
        return format(result, "f") if result.as_tuple().exponent >= -12 else match[0]


def normalize(text):
    """Normalize typography and grouped thousands before splitting sentences."""
    text = unicodedata.normalize("NFKC", text)
    text = _FRACTION.sub(_fraction, text)
    text = _SPEED.sub(lambda m: m[2] + m[3] + "/" + m[1], text)
    return re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", text)


def _collapse_time(match):
    h, m, s, minutes, seconds = (int(x or 0) for x in match.groups())
    return f"{3600*h + 60*(minutes + m) + s + seconds}秒"


def amounts(text):
    for m in AMOUNT.finditer(text):
        literal, unit = m.groups()
        sign = "-" if literal.startswith(("负", "-")) else ""
        value = decimal_literal(literal.lstrip("负+-"))
        if value is None:
            continue
        with localcontext() as ctx:
            ctx.prec = 50
            amount = Decimal(sign + value)
            unit, factor = BASE.get(unit, (unit, 1))
            amount *= factor
        yield m, (amount, unit)


_PERIOD = re.compile(r"上期|本期|下期|(?:上|本|下)个?月|本年|今年|去年|明年|"
                     r"(?:周|星期|礼拜)[一二三四五六日天]|(?:上|本|下)周|(?:今|昨|明)天")


def periods(text):
    return {slot.replace("个", "").replace("本年", "今年").replace("礼拜", "周")
            .replace("星期", "周").replace("周天", "周日") for slot in _PERIOD.findall(text)}


def derived_scope(text, source):
    """Exact arithmetic cannot transfer a result to a different subject or date."""
    for pattern in (scope.GROUP, _REGION, YEAR, scope.POPULATION):
        named = set(pattern.findall(scope.canonical(text))) - {"样本"}
        seen = set(pattern.findall(scope.canonical(source)))
        if named - seen:
            return False
    claimed = periods(text)
    return not claimed or claimed <= periods(source)


def compatible(text, part):
    def clean(value):
        return re.sub(r"([A-Za-z])\s+组", r"\1组", value)
    if not scope.scope_ok(clean(text), clean(part)):
        return False
    locations = set(_REGION.findall(text))
    others = set(_REGION.findall(part))
    if locations and others and not locations & others:
        return False
    claimed_periods, observed_periods = periods(text), periods(part)
    if claimed_periods and observed_periods and not claimed_periods & observed_periods:
        return False
    if set(YEAR.findall(text)) - set(YEAR.findall(part)):
        return False
    if bool(scope.NEGATED.search(text)) != bool(scope.NEGATED.search(part)):
        return False
    tags = set(_FOCUS.findall(text))
    seen = set(_FOCUS.findall(part))
    if tags and seen and not tags & seen:
        return False
    basis = re.search(r"每([套盒件包份把支个本箱杯张瓶袋顶颗双枚])", text)
    price_for = re.search(r"(?:每|元\s*一)([套盒件包份把支个本箱杯张瓶袋顶颗双枚])", part)
    if basis and price_for and basis[1] != price_for[1]:
        return False
    if re.search(r"利润|成本|净利|利润率", text) and not re.search(r"利润|成本|净利|利润率", part):
        if re.search(r"单价|每件|每本|售价|共\s*\d|合计|订单|总价", part):
            return False
    for family in LABELS:
        claimed = {i for i, p in enumerate(family) if p.search(text)}
        observed = {i for i, p in enumerate(family) if p.search(part)}
        if basis and price_for and family is LABELS[0] and observed <= {0}:
            continue
        if claimed and observed and not claimed & observed:
            return False
    return True


_REMAINDER = re.compile(r"(?:余款|其余|剩余(?:部分)?|余下|剩下的)(?:的款项)?(?:都是|是|为|用|通过|由|均为)?([\u4e00-\u9fff]{2,12})")
_CONTAINS = re.compile(r"其中|包含|已含|含有|内含|包括|含税")
_ADDED = re.compile(r"另(?:外)?(?:付|加|收|缴|交|需)|额外|外加|还要(?:补|交|付)")
_FOCUS = re.compile(r"押金|定金|预付|税费|税款|运费|手续费|服务费|工钱|工费|配送费|餐费|折扣|折让|现金|扫码|卡付|刷卡|转账")


def _nearby(clause):
    """Keep two differently labelled numbers in one clause from sharing labels."""
    values = list(amounts(clause))
    last = 0
    for i, (m, amount) in enumerate(values):
        prefix = clause[last:m.start()]
        next_start = values[i+1][0].start() if i+1 < len(values) else len(clause)
        following = clause[m.end():next_start]
        # A postfix qualifier for the last observation often names the subtotal.
        tail = following if i + 1 == len(values) else ""
        local = prefix + m[0] + tail if len(values) > 1 else clause
        last = m.end()
        yield m, amount, local


def _residuals(text):
    # Only an explicitly named residual of a total and a single included part.
    # Never combine numbers from unrelated observations.
    for sentence in re.split(r"[。；;\n]", text):
        rest = _REMAINDER.search(sentence)
        if not rest or not _CONTAINS.search(sentence):
            continue
        pairs = list(amounts(sentence))
        if len(pairs) != 2 or pairs[1][0].start() >= rest.start():
            continue
        (_, (a, u)), (_, (b, v)) = pairs
        if u != v or u != "元" or not 0 <= b <= a:
            continue
        label = rest[1]
        if label.startswith("均为"):
            label = label[2:]
        with localcontext() as ctx:
            ctx.prec = 50
            yield label, a - b


_COUNTED = re.compile(rf"(?<![{_CN}\d.])({_NUM})\s*(套|盒|件|包|份|把|支|个|斤|本|箱|杯|张|瓶|袋|顶|双|枚|颗)")
_PER_ITEM = re.compile(r"(?:每|一)(?:公斤|千克|套|盒|件|包|份|把|支|个|斤|本|箱|杯|张|瓶|袋|顶|双|枚|颗)|单价")
_TOTAL = re.compile(r"合计|一共|总计|总额|共花|共付|共收|总价|实际应付|共计|要付|要[零一二三四五六七八九十百千\d]")


def _item_cost(local, source):
    """Compute one unit cost or subtotal only for an unambiguous single purchase."""
    if not (_TOTAL.search(local) or _PER_ITEM.search(local)):
        return None
    if re.search(r"[\n]|优惠|折后|折扣|立减|满减|另付|扣除|赠送|另加|运费|减免|退款", source):
        return None
    cash = [a for _, (a, u) in amounts(source) if u == "元"]
    counts = [(n, m[2]) for m in _COUNTED.finditer(source) for n in [decimal_literal(m[1])]
              if n is not None and Decimal(n) > 1]
    if len(cash) != 1 or len(counts) != 1:
        return None
    number, unit = counts[0]
    with localcontext() as ctx:
        ctx.prec = 60
        n = Decimal(number)
        if _TOTAL.search(source) and _PER_ITEM.search(local) and re.search(r"同一|同价|单价相同|均价", source):
            value = cash[0] / n
            if value.as_tuple().exponent >= -12:
                return value
        if not _TOTAL.search(source) and _TOTAL.search(local):
            if unit == "斤" and re.search(r"每公斤|每千克", source):
                if re.search(r"(?:一|1)斤(?:等于|=)(?:半|0[.]5)(?:公斤|千克)", source):
                    return cash[0] * n / 2
                return None
            if "每"+unit in source or "一"+unit in source or "单价" in source:
                return cash[0] * n
    return None


# Only exact, explicitly stated operations. Never apply a guess across records.
_COUNTERS = frozenset("件箱套袋个条张本杯瓶盒支段根块台份班人名位把次包单排场卷桶组枚")
_AREA = {"米": "平方米", "千米": "平方千米", "分米": "平方分米", "厘米": "平方厘米",
         "毫米": "平方毫米", "m": "m2", "cm": "cm2", "mm": "mm2"}


def product_unit(left, right, result):
    """Validate typed products with a count, a matching rate or a square length."""
    for measure, factor in ((left, right), (right, left)):
        if (factor in _COUNTERS and result == measure and measure not in _COUNTERS
                and measure not in ("%", "个百分点") and "/" not in measure):
            return True
        if "/" in measure and (result, factor) == tuple(measure.split("/", 1)):
            return True
    if left == right and left in _AREA:
        return normalize(result) == _AREA[left]
    return False


_SCALE = re.compile(rf"(?<![{_CN}\d.])({_NUM})\s*([条张段包件箱袋瓶本支根卷盒块套桶份杯])")
_TOTALLING = re.compile(r"总(?:长|量|体积|重量|质量|时长|耗时|计)|合计|一共|共(?:需|重|长|用|有|计|耗时|约)?\s*(?:\d|[一二三四五六七八九十])")
_REMAINING = re.compile(r"还剩|剩余|余下|尚余|余额|现有|还余|剩下")
_WITHDRAW = re.compile(r"倒出|倒掉|取出|用掉|用去|取走|消耗|剪去|剪掉|扣除|扣掉|支取|减去|花掉|拿走")
_DEPOSIT = re.compile(r"加入|加了|补充|增加|又添|充入|存入|又倒入|又放入")
_FEE = re.compile(r"手续费|服务费|场地费|佣金|管理费|交易费|平台费")
_BASIS = re.compile(r"成交额|总额|收入|销售额|票款|货款|金额|原价|售价|成本|支出")
_UNSAFE = re.compile(r"\n|尚未|未制|未完|未开|没有|尝试|未知|未定|无法确定|拟定|计划|预计|估计|大约|大概|约为|至少|至多|不超过|还要买|另购|"
                     r"上限|下限|其中|余下|另有|另加|最低|最高|折扣|手续费另计")
_OBJECT = re.compile(r"(?<![天大])[甲乙丙丁]|[A-Z](?=桶|箱|组|瓶|袋)")


def _deduction(local, source, unit, observed):
    """Return a unique expected value only under a narrowly identified relation."""
    if not observed or len(observed) > 2 or _UNSAFE.search(source) or len(_OBJECT.findall(source)) > 1:
        return None
    if any(v[1] != unit or v[0] < 0 for _, v in observed):
        return None
    with localcontext() as ctx:
        ctx.prec = 80
        first, (quantity, _) = observed[0]
        if len(observed) == 2:
            if not _REMAINING.search(local):
                return None
            last, (delta, _) = observed[1]
            between = source[first.end():last.start()]
            minus = _WITHDRAW.search(between)
            plus = _DEPOSIT.search(between)
            if bool(minus) == bool(plus) or re.search(r"[。；;\n]", between):
                return None
            if minus and delta > quantity:
                return None
            return quantity - delta if minus else quantity + delta

        if unit == "元" and _FEE.search(local):
            rates = re.findall(r"(?<![\d.])(\d{1,3}(?:\.\d{1,12})?)\s*%", source)
            if len(rates) != 1 or Decimal(rates[0]) > 100:
                return None
            if set(_FEE.findall(source)) != set(_FEE.findall(local)) or len(set(_FEE.findall(local))) != 1:
                return None
            if not re.search(r"按|收取|费率|计提", source) or len(set(_BASIS.findall(source))) != 1:
                return None
            return quantity*Decimal(rates[0])/100

        if unit not in {"g", "mm", "mL", "ms"} or not _TOTALLING.search(local):
            return None
        counts = list(_SCALE.finditer(source))
        if len(counts) != 1 or re.search(r"每|单(?:件|瓶|袋|条|段|本)", local):
            return None
        raw, counter = counts[0].groups()
        n = decimal_literal(raw)
        amount_clause = SPLIT.split(source[:first.start()])[-1]
        if not n or Decimal(n) <= 0 or not re.search(r"(?:每|单)" + counter, amount_clause):
            return None
        if re.search(r"损耗|间隙|余量", source) and not re.search(r"不计|忽略|无损耗", source):
            return None
        return quantity * Decimal(n)


def unsupported(text, source):
    """Yield only definite quantities lacking corresponding direct observations."""
    evidence = None
    text = DURATION.sub(_collapse_time, normalize(measurement_words.metrics(text)))
    for clause in SPLIT.split(text):
        for m, amount, local in _nearby(clause):
            before = clause[:m.start()]
            if (EXAMPLE.search(before) or SKIP.search(before) or scope.HEDGE.search(before)
                    or clause.strip().endswith(("?", "？"))):
                continue
            if evidence is None:
                evidence = {}
                source = DURATION.sub(_collapse_time, normalize(measurement_words.metrics(source)))
                for part in SPLIT.split(source):
                    for _, value, context in _nearby(part):
                        evidence.setdefault(value, []).append(context)
                residuals = list(_residuals(source))
                observed = list(amounts(source))
            share = derivations.equal_share(local, source, amount, observed)
            if share is None:
                share = derivations.order_total(local, source, amount, observed)
            if share is None:
                share = derivations.elapsed(local, source, amount, observed)
            if share is not None:
                if not share or not derived_scope(local, source):
                    yield m[0]
                continue
            expected_value = _deduction(local, source, amount[1], observed)
            if expected_value is not None:
                if expected_value != amount[0]:
                    yield m[0]
                continue
            if _ADDED.search(local) and _CONTAINS.search(source) and not _ADDED.search(source):
                yield m[0]
                continue
            if amount[1] == "元":
                cost = _item_cost(local, source)
                if cost is not None:
                    if cost != amount[0]:
                        yield m[0]
                    continue
                expected = {v for label, v in residuals if label in local}
                if expected:
                    if expected != {amount[0]}:
                        yield m[0]
                    continue
            named = set(_FOCUS.findall(local)) & set(_FOCUS.findall(source))
            if not any(compatible(local, part) and (not named or named & set(_FOCUS.findall(part)))
                       for part in evidence.get(amount, ())):
                yield m[0]


# Admissible arithmetic is deliberately narrow. Use a bound calculation for
# multiple base populations, cross-record operations, rounding, or forecasts.
_ORDERED_RATE = re.compile(r"((?:今|去)年|本期|上期|现在|原来|本月|上月|上周|本周|这周|此前|目前)([^。；;，,\n%]{0,22}?)"
                           r"(\d{1,3}(?:\.\d+)?)\s*%")
_PREVIOUS = {"去年", "上期", "原来", "上月", "上周", "此前"}
_RATE_NAME = re.compile(r"准确率|召回率|通过率|合格率|采用率|成活率|转化率|满意率|出勤率|签约率|支持率|覆盖率|缺勤率|使用率|参与率|上座率|到场率|破损率|故障率|空置率")
_SAMPLE = re.compile(r"(?<![\d.])(\d{1,12})\s*(人|名|家|份|例|件|台)([^，,。；;。\n]{0,10}?)"
                     r"中(?:共有|有|仅有|仅|共)?\s*(\d{1,12})\s*\2")
_FAVOR = re.compile(r"(?:不|未|没有)?(?:支持|赞同|满意|采用|同意|认可|反对|拒绝)")
_SAMPLE_SCOPE = re.compile(r"样本|调查|抽样|抽查|回收|收回|受访|答卷|问卷|试点")


_PERIOD_LABEL = re.compile(r"前年|去年|今年|上周|本周|上期|本期|(?:19|20)\d{2}年")
_GOAL = re.compile(r"希望|计划|目标|预期|预估|预计|设想|拟将|打算")
_INCREASE = re.compile(r"增加|上涨|提高|提升|上升|增长|多了|高了?|增幅")
_DECREASE = re.compile(r"减少|下降|降幅|降低|下滑|低了?|少了")


def _group_difference(text, source, value, unit, context):
    """Compare two explicit group totals for one period and a single count unit."""
    compare = re.search(r"([东西南北甲乙丙丁ABCD](?:区|馆|校|站|店|班))比"
                        r"([东西南北甲乙丙丁ABCD](?:区|馆|校|站|店|班))(多|少)", text)
    if not compare or unit not in {"人", "家", "名", "台", "件", "份"}:
        return False
    when = set(_PERIOD_LABEL.findall(context or text))
    expected = set()
    for sentence in re.split(r"[。；;\n]", source):
        periods_here = set(_PERIOD_LABEL.findall(sentence))
        if len(periods_here) > 1 or (when and not when & periods_here):
            continue
        left, right, direction = compare.groups()
        fields = {}
        for clause in SPLIT.split(sentence):
            measures = [Decimal(m[1]) for m in PCT.finditer(clause) if m[2] == unit]
            regions = set(_REGION.findall(clause))
            if len(measures) == 1 and len(regions) == 1:
                fields.setdefault(next(iter(regions)), []).extend(measures)
        if len(fields.get(left, ())) == len(fields.get(right, ())) == 1:
            diff = fields[left][0] - fields[right][0]
            expected.add(diff if direction == "多" else -diff)
    return Decimal(value) > 0 and expected == {Decimal(value)}


def _changed_rate(text, normalized, amount, unit):
    """Two explicit operands only. Respect a projection, direction and relative base."""
    measures = [m for m in PCT.finditer(normalized) if m[2] in ("%", "个百分点")]
    if len(measures) != 2 or measures[0][2] != "%" or "\n" in normalized:
        return False
    if bool(_GOAL.search(normalized)) != bool(_GOAL.search(text)):
        return False
    if len(set(_RATE_NAME.findall(normalized + " " + text))) > 1:
        return False
    start, change = measures
    base, delta = Decimal(start[1]), Decimal(change[1])
    if not (0 <= base <= 100 and delta > 0):
        return False
    middle = normalized[start.end():change.start()]
    if len(middle) > 48 or re.search(r"[。；;].*[。；;]", middle):
        return False
    if "相当于" in middle and change[2] == "%":
        difference = base * (delta - 100) / 100
    else:
        up, down = bool(_INCREASE.search(middle)), bool(_DECREASE.search(middle))
        if up == down:
            return False
        difference = delta if up else -delta
        if change[2] == "%":
            if "相对" not in middle:
                return False
            difference *= base / 100
        if re.search(r"比(?:上|前|原|去)", middle):
            if change[2] != "个百分点" or not re.search(r"上|前|原|去", text):
                return False
            difference = -difference
    result = base + difference
    if not 0 <= result <= 100:
        return False
    up, down = bool(_INCREASE.search(text)), bool(_DECREASE.search(text))
    if unit == "个百分点":
        return up != down and (difference > 0) == up and amount == abs(difference)
    return unit == "%" and not (up or down) and amount == result


_DAYS = re.compile(rf"(?<![{_CN}0-9.])({_NUM})\s*天(?:里|内)?(?:一共|共计|共|累计|总共)")
_DIFFERENCE = re.compile(r"(周[一二三四五六日天])比(周[一二三四五六日天])"
                         r"(多|少|增加|减少)(?:了)?[^\d，,。；;\n]{0,8}(\d{1,12})(人次|人|份|台|件|册|家)")


def _period_calculation(part, source, amount, unit):
    """Read a day count and a single total, or two explicit periods of the same unit."""
    if "\n" in source or scope.UNIVERSAL.search(part) or _GOAL.search(source):
        return False
    rows = [(clause, m) for clause in SPLIT.split(source) for m in PCT.finditer(clause)]
    if len(rows) > 8:
        return False
    if unit == "%" and not re.search(r"%|个百分点", source):
        categories = (r"销量|销售|售出", r"退货|退回", r"出货|发出", r"入库|进货", r"订单|订购", r"库存|余量")
        if sum(bool(re.search(pattern, source + part)) for pattern in categories) > 1:
            return False
        if len(rows) != 2 or rows[0][1][2] != rows[1][1][2]:
            return False
        for past, now in [("上周", "本周"), ("上月", "本月"), ("上期", "本期"), ("去年", "今年")]:
            if now not in part or past not in part:
                continue
            old = [Decimal(m[1]) for clause, m in rows if past in clause and now not in clause]
            new = [Decimal(m[1]) for clause, m in rows if now in clause and past not in clause]
            if len(old) == len(new) == 1 and old[0] > 0:
                if len(set(_REGION.findall(source + part))) > 1:
                    return False
                delta = new[0] - old[0]
                up, down = bool(_INCREASE.search(part)), bool(_DECREASE.search(part))
                return (up != down and delta != 0 and (delta > 0) == up
                        and abs(delta)*100 == old[0]*amount)
    if unit not in {"人", "人次", "份", "台", "件", "册", "家"}:
        return False
    if re.search(r"平均每天|日均|每天平均", part):
        days = list(_DAYS.finditer(source))
        if len(days) == 1:
            denominator = decimal_literal(days[0][1])
            clause = SPLIT.split(source[days[0].end():])[0]
            totals = list(PCT.finditer(clause))
            if denominator and Decimal(denominator) > 0 and len(totals) == 1 and totals[0][2] == unit:
                return amount * Decimal(denominator) == Decimal(totals[0][1])
    for change in _DIFFERENCE.finditer(source):
        later, earlier, op, operand, observed_unit = change.groups()
        if later not in part or earlier in part or unit != observed_unit or len(rows) != 2:
            continue
        values = [Decimal(m[1]) for clause, m in rows if earlier in clause
                  and later not in clause and m[2] == unit]
        if len(values) == 1:
            return values[0] + (1 if op in ("多", "增加") else -1) * Decimal(operand) == amount
    return False


_PERSON_COUNT = re.compile(r"(?<![\d.])(\d{1,12})\s*(?:人(?!次|民|均)|名(?!称)|位(?!置))")
_TEAM_COUNT = re.compile(rf"({_NUM})\s*(队|组|班)")
_BOTH = re.compile(r"两(?:项|种|份|本|稿|篇|个).{0,4}(?:都|均)|均已读|都读过|同时(?:参加|选了|选中|读过)")
_ALL_ACCOUNTED = re.compile(r"(?:每人|人人|每位.{1,6}|所有人).{0,8}至少.{0,12}(?:一|1)(?:项|种|个|份|本|篇|稿)")
_EQUAL_TEAMS = re.compile(r"平均分(?:给|到|成|为)|均分|每(?:队|组|班)人数相同|人数相等|等分")


def _population_calculation(part, source, amount, unit):
    """Require an explicit exhaustive union or equal partition of a single population."""
    if unit not in ("人", "位", "名") or _UNSAFE.search(_ALL_ACCOUNTED.sub("", source)):
        return False
    counts = list(_PERSON_COUNT.finditer(source))
    if not counts or not re.search(r"共|合计|总计|参加|总数", source[:counts[0].end()+12]):
        return False
    n = int(counts[0][1])
    if n <= 0 or amount < 0 or amount != amount.to_integral_value():
        return False
    if _BOTH.search(part) and _ALL_ACCOUNTED.search(source) and len(counts) == 3:
        left, right = int(counts[1][1]), int(counts[2][1])
        return (max(left, right) <= n <= left + right and amount == left+right-n
                and not re.search(r"三(?:项|种|个)|另(?:有|一)|第三", source))
    groups = list(_TEAM_COUNT.finditer(source))
    if len(counts) == 1 and len(groups) == 1 and _EQUAL_TEAMS.search(source):
        number, group = groups[0].groups()
        k = decimal_literal(number)
        if k and ("每"+group) in part and not re.search(r"并非|未均分|不相同", source):
            return 0 < Decimal(k) <= n and amount*Decimal(k) == n
    return False


def exact_derivation(text, source, value, unit, *, context=None):
    """Accept exact point changes and clearly bounded observed proportions only."""
    normalized = explicit_periods(numerals(measurement_words.metrics(source)))
    text = explicit_periods(text)
    if paired_amounts.derived(text, normalized, value, unit):
        return derived_scope(text, normalized)
    with localcontext() as ctx:
        ctx.prec = 80
        headcount = derivations.attendance(text, normalized, value, unit)
        if headcount is not None:
            return headcount and derived_scope(text, normalized)
        if _population_calculation(text, normalized, Decimal(value), unit):
            return True
        if _period_calculation(text, normalized, Decimal(value), unit):
            return True
    if unit not in ("%", "个百分点"):
        return _group_difference(text, normalized, value, unit, context)
    if scope.UNIVERSAL.search(text) and not scope.UNIVERSAL.search(source):
        return False
    amount = Decimal(value)
    with localcontext() as ctx:
        ctx.prec = 80
        if _changed_rate(text, normalized, amount, unit):
            return True
    if unit == "%":
        label = text
        if context:
            # A qualifier immediately before the value may hold the population.
            for sentence in re.split(r"[。；;\n]", numerals(measurement_words.metrics(context))):
                if text in sentence:
                    head = sentence.partition(text)[0]
                    qualifier = re.split(r"[,，]", head.rstrip(" ,，"))[-1]
                    if len(qualifier) <= 48 and "%" not in qualifier:
                        label = qualifier + text
                    break
        if derivations.survey_rate(text, normalized, amount, label):
            return derived_scope(label, normalized)
        for part in SPLIT.split(normalized):
            match = _SAMPLE.search(part)
            if not match or not _SAMPLE_SCOPE.search(label):
                continue
            n, k = int(match[1]), int(match[4])
            if not n or k > n:
                continue
            field = set(_FAVOR.findall(part[match.end():]))
            if not field or field != set(_FAVOR.findall(text)):
                continue
            if re.search(r"全体|全国|全馆|全市|全部|所有|总体|全校", label):
                continue
            with localcontext() as ctx:
                ctx.prec = 60
                if amount * n == 100 * k:
                    return True
        if "相对" not in text:
            return False
    changes = list(_ORDERED_RATE.finditer(normalized))
    if len(changes) != 2 or len(set(_RATE_NAME.findall(normalized + " " + text))) > 1:
        return False
    (a, b) = changes
    if a[1] not in _PREVIOUS:
        a, b = b, a
    if (a[1], b[1]) not in {("去年","今年"), ("上月","本月"), ("上期","本期"),
                             ("原来","现在"), ("此前","目前"), ("此前","现在"),
                             ("上周","本周"), ("上周","这周")}:
        return False
    if re.search(r"[。；;\n]", normalized[min(a.end(), b.end()):max(a.start(), b.start())]):
        return False
    diff = Decimal(b[3]) - Decimal(a[3])
    upward = bool(re.search(r"增加|提高|增长|提升|上涨|上升|增幅", text))
    downward = bool(re.search(r"减少|下降|降幅|降低|下滑", text))
    if not diff or upward == downward or (diff > 0) != upward:
        return False
    if unit == "%":
        base = Decimal(a[3])
        return base > 0 and amount * base == abs(diff)*100
    return abs(diff) == amount

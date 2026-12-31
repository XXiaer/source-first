"""Exact arithmetic for two labelled observations. Return False without an aligned formula."""
from fractions import Fraction
import re

_PERSON = re.compile(r"(?<![\d.])([0-9]{1,9})\s*人(?!次|均|民)")
_VISIT = re.compile(r"(?<![\d.])([0-9]{1,9})\s*人次")
_JOIN = re.compile(r"至少.{0,4}一(?:项|次|个|场)|去重|不重复|不同的?人|合计|共有|\b(?:unique|distinct|total|in all)\b", re.I)
_INTERSECTION = re.compile(
    r"重叠|交集|两(?:项|天|组|场|门|个).{0,4}(?:都|均)(?:参加|报名|到场|出席|有)|同时(?:参加|报名|到场)|"
    r"\b(?:attended|in|at|went to|joined) both (?:sessions?|days?|groups?|events?|weeks?|classes?)\b", re.I)
_UNCERTAIN = re.compile(
    r"没(?:有)?参加|未参加|未登记|未记录|未报名|缺席|未去重|至少|至多|最多|大约|可能|各自预计|假设|超过|不足|大概|估计|"
    r"\b(?:about|approx\w*|at least|at most|if|estimated|neither|either|might|may|up to|did not attend)\b", re.I)
_GOAL = re.compile(r"预计|目标|预期|希望|计划|\b(?:goal|target|planned|forecast|expected|projected)\b", re.I)
_ALL = re.compile(r"合计|共(?:计|有|得)|总(?:和|计|数|人次)|\b(?:sum|total|in all|combined)\b", re.I)
_FEWER = re.compile(r"少(?:了)?|下降|减少|降至|降到|低于|未达|\b(?:fewer|fell|down|decreased|lower|short)\b", re.I)
_MORE = re.compile(r"多(?:了)?|上升|增加|升至|升到|高于|\b(?:more|rose|up|increased|higher)\b", re.I)
_DAILY = re.compile(r"日均|每天平均|平均每天|每日平均|开放日平均|\b(?:daily|per day)\b", re.I)
_RATIO = re.compile(r"(?<![\d.-])([0-9]{1,8}) (?:out )?of ([0-9]{1,8})(?![\d.]\d)", re.I)
_MONTH = re.compile(r"(?:十[一二]?|[一二三四五六七八九]|1[012]|[1-9])月|\b(?:January|February|March|April|"
                    r"May|June|July|August|September|October|November|December)\b", re.I)
_UNRELATED = re.compile(r"预估|口径不同|不含|换算|排除|含重复|\b(?:approximate|maybe|projected|around)\b", re.I)
_RATES = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,8})?)%")
_DAILY_COUNT = re.compile(r"开放\s*(\d{1,3})\s*天[ ,]*(?:共|合计|共计)?(?:接待|到访|来访)\s*(\d{1,9})人次")


def _change(part, delta, amount):
    up, down = bool(_MORE.search(part)), bool(_FEWER.search(part))
    return up != down and delta != 0 and (delta > 0) == up and abs(delta) == amount


def _attendance(text, source, amount, unit):
    """Same-unit attendance sums require disjoint visit entries or a stated intersection."""
    if unit not in ("人", "名", "位", "人次") or _UNRELATED.search(source):
        return False
    if unit == "人次" and _VISIT.search(source):
        numbers = " ".join(line for line in re.split(r"[。；;\n]|(?<=\.)\s+", source) if _VISIT.search(line))
        if (_GOAL.search(text) or re.search(r"[甲乙丙丁A-Z][组队班]", text)
                and not re.search(r"[与和及]|两组", text)):
            return False
        if (_UNCERTAIN.search(numbers) or re.search(
                r"更正|改成|纠正|修订|修改|上限|下限|原本|原来|至多|最低|最高|\b(?:corrected|revised|or|previously)\b",
                numbers, re.I)):
            return False
        visits = _VISIT.findall(source)
        if (not _ALL.search(text) or len(visits) > 2 or _PERSON.search(source) or _GOAL.search(source)
                or re.search(r"合计|总计|其中|包含|已计入|包括|\b(?:of which|including|total)\b", source, re.I)):
            return False
        if len(visits) == 1:
            shared = re.search(r"\d+人次.{0,45}?\band (\d{1,9}) (?:at|to|for) (?:the )?\w+\b", source, re.I)
            if not shared or not re.search(r"\b(?:visit counts?|repeat visits?|visits? were|visits? to)\b", source, re.I):
                return False
            visits.append(shared[1])
        return sum(map(int, visits)) == amount

    rows = re.split(r"[。；;\n]|(?<=\.)\s+", source)
    counts = " ".join(row for row in rows if not _GOAL.search(row))
    if _UNCERTAIN.search(counts) or _VISIT.search(counts) or not _INTERSECTION.search(counts):
        return False
    people = list(_PERSON.finditer(counts))
    if len(people) == 2:
        shared = re.search(r"\d+人 (?:in|at) .{0,35}?\band (\d{1,9}) (?:in|at) ", counts, re.I)
        if not shared:
            return False
        counts = counts[:shared.end(1)]+"人"+counts[shared.end(1):]
        people = list(_PERSON.finditer(counts))
    if len(people) != 3:
        return False
    labels = _INTERSECTION.findall(counts)
    if len(labels) != 1:
        return False
    common_pos = _INTERSECTION.search(counts).start()
    nearby = [i for i, p in enumerate(people) if -8 <= common_pos-p.end() <= 4
              and not re.search(r"[,，。;]", counts[min(common_pos, p.end()):max(common_pos, p.end())])]
    if len(nearby) != 1:
        return False
    values = [int(p[1]) for p in people]
    common = values.pop(nearby[0])
    if common > min(values):
        return False
    if unit == "人次":
        return bool(_ALL.search(text)) and sum(values) == amount
    union = sum(values)-common
    if _GOAL.search(text):
        goals = [int(v) for row in rows if _GOAL.search(row) for v in _PERSON.findall(row)]
        return len(goals) == 1 and _change(text, union-goals[0], amount)
    return bool(_JOIN.search(text)) and union == amount


def _anchored(text, measurements, periods, amount, pattern):
    # One rate per period or an explicit ordered pair. Do not accept a bag of candidate values.
    labels = _MONTH.findall(text)
    numbers = [Fraction(x) for x in pattern.findall(text)]
    if len(labels) == 1 and len(periods) == 2 and labels[0] in periods and len(numbers) == 1:
        return amount == measurements[periods.index(labels[0])]
    if len(numbers) != 2 or numbers != measurements:
        return False
    if labels and labels != periods:
        return False
    return (_change(text, measurements[1]-measurements[0], abs(measurements[1]-measurements[0]))
            and bool(re.search(r"从|from", text, re.I)))


def _days(text, source, amount):
    periods = _MONTH.findall(source)
    counts = _DAILY_COUNT.findall(source)
    if (len(counts) != 2 or len(periods) != 2 or len(set(periods)) != 2
            or len(_VISIT.findall(source)) != 2 or _GOAL.search(source)):
        return False
    days, totals = zip(*[(int(d), int(v)) for d, v in counts])
    if not all(0 < d <= 31 for d in days):
        return False
    if _DAILY.search(text):
        metric = [Fraction(v, d) for v, d in zip(totals, days)]
    else:
        metric = list(totals)
    labels = _MONTH.findall(text)
    if len(_VISIT.findall(text)) == 1 and (_FEWER.search(text) or _MORE.search(text)):
        if labels and labels[0] != periods[1]:
            return False
        return _change(text, metric[1]-metric[0], amount)
    return _anchored(text, metric, periods, amount, _VISIT)


def _paired_rate(text, source, amount, unit):
    rows = _RATIO.findall(source)
    # The month in “In May” must not be treated as the modal verb.
    literal = re.sub(r"\b(?:In|in|of|during|for) May\b|\bMay (?:plan|goal)\b", "month", source)
    if len(rows) != 2 or _UNCERTAIN.search(literal):
        return False
    observations = [(int(k), int(n)) for k, n in rows]
    if any(n == 0 or k > n for k, n in observations):
        return False
    rates = [Fraction(100*k, n) for k, n in observations]
    if re.search(r"\b(?:seat|seats)\b", source, re.I):
        if (len(re.findall(r"\bfilled\s+\d+ (?:out )?of \d+", source, re.I)) != 2
                or not re.search(r"\b(?:occupancy|filled|seats?|share)\b", text, re.I)):
            return False
        periods = _MONTH.findall(source)
        if len(periods) < 2 or periods[0] == periods[1]:
            return False
        if unit == "个百分点":
            return _change(text, rates[1]-rates[0], amount)
        change = re.search(r"(\d{1,3}(?:\.\d+)?)个百分点\s+to\s+\d", text, re.I)
        if change:
            return _change(text, rates[1]-rates[0], Fraction(change[1])) and amount == rates[1]
        return _anchored(text, rates, periods[:2], amount, _RATES)
    if (re.search(r"\btrips?\b", source, re.I)
            and len(re.findall(r"\d+\s+(?:out )?of\s+\d+.{0,24}\bon time\b", source, re.I)) == 2
            and rates[0] == rates[1]
            and re.search(r"\b(?:both|routes?|tied|same|on time)\b", text, re.I)):
        if unit == "%":
            return amount == rates[0]
        goals = _RATES.findall(source)
        return bool(_GOAL.search(source)) and len(goals) == 1 and _change(text, rates[0]-Fraction(goals[0]), amount)
    return False


_FEEDBACK = re.compile(
    r"(十[一二]?月|[一二三四五六七八九]月|\d{1,2}月)[^,。;\n]{0,12}?(?:收到|收回|回收)\s*(\d{1,8})份"
    r"(?:反馈|答卷|问卷)?[, ]{1,4}其中\s*(\d{1,8})份([^\n,。;]{2,30})")
_SHEETS = re.compile(r"(?<!\d)(\d{1,8})份")


def _feedback(text, source, amount, unit):
    pairs = _FEEDBACK.findall(source)
    if len(pairs) != 2 or len(_SHEETS.findall(source)) != 4 or _UNCERTAIN.search(source):
        return False
    (start, n1, k1, a), (end, n2, k2, b) = pairs
    if start == end or (a != b and not ("建议" in a and "同一建议" in b)):
        return False
    over = [int(k1), int(k2)]
    bases = [int(n1), int(n2)]
    if not all(0 <= k <= n and n > 0 for k, n in zip(over, bases)):
        return False
    rates = [Fraction(100*k, n) for k, n in zip(over, bases)]
    if unit == "份":
        if len(_SHEETS.findall(text)) == 2:
            return _anchored(text, over, [start, end], amount, _SHEETS)
        if start in text and end not in text or not re.search(r"这样|此类|同一|建议", text):
            return False
        return _change(text, over[1]-over[0], amount)
    if unit == "个百分点":
        return _change(text, rates[1]-rates[0], amount)
    if unit == "%" and re.search(r"占比|比例|建议率", text):
        return _anchored(text, rates, [start, end], amount, _RATES)
    return False


def derived(text, source, value, unit):
    if len(source) > 2048 or "\n" in source or _UNRELATED.search(source):
        return False
    amount = Fraction(value)
    if "其中" in source and _feedback(text, source, amount, unit):
        return True
    if unit in ("%", "个百分点"):
        return _paired_rate(text, source, amount, unit)
    if unit == "人次" and _DAILY_COUNT.search(source):
        return _days(text, source, amount)
    return _attendance(text, source, amount, unit)

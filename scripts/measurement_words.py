"""Canonical spellings of literal units in short English/Chinese material.

Only match an adjacent quantity and unit. Never infer a currency from '$',
a type from a bare number, or a person count from a number of visits.
"""
import re
import unicodedata

_SMALL = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_VALUE = {word: str(i) for i, word in enumerate(_SMALL)}
for i, tens in enumerate(_TENS, 2):
    _VALUE[tens] = str(i * 10)
    for digit, name in enumerate(_SMALL[1:10], 1):
        _VALUE[tens + " " + name] = str(10 * i + digit)

_UNITS = (
    (r"percentage\s+points?", "个百分点"), (r"percent(?:age)?", "%"),
    (r"milliseconds?", "毫秒"), (r"seconds?", "秒"), (r"minutes?|mins?", "分钟"),
    (r"hours?|hrs?", "小时"), (r"millimet(?:er|re)s?", "毫米"), (r"centimet(?:er|re)s?", "厘米"),
    (r"kilomet(?:er|re)s?", "千米"), (r"met(?:er|re)s?", "米"),
    (r"kilograms?", "千克"), (r"grams?", "克"), (r"millilit(?:er|re)s?", "毫升"),
    (r"lit(?:er|re)s?", "升"), (r"bytes?", "字节"), (r"pixels?", "像素"),
    (r"usd|u[.]?s[.]? dollars?", "美元"), (r"euros?|eur", "欧元"), (r"yuan|cny|rmb", "元"),
    (r"dollars?", "dollars"), (r"orders?", "单"),
    (r"survey respondents?", "人受访者"), (r"responded(?= to)", "人受访者 responded"),
    (r"(?:unique|distinct)\s+(?:people|visitors|participants|attendees)", "人 unique"),
    (r"visits?", "人次"), (r"visitors?", "人访客"), (r"respondents?", "人受访者"),
    (r"people|persons?|participants?|attendees?|applicants?|readers?", "人"),
    (r"students?", "人学生"), (r"employees?", "人 员工"), (r"customers?", "人客户"),
    (r"tickets?", "张票"), (r"items?", "件"), (r"copies|forms?|surveys?", "份"),
)
_DNUM = r"\d{1,18}(?:\.\d{1,12})?"
_NUM = (rf"(?:{_DNUM}|(?:{'|'.join(_TENS)})(?:[ -](?:{'|'.join(_SMALL[1:10])}))?|"
        rf"{'|'.join(_SMALL)})")
_TOKENS = "|".join(f"(?P<u{i}>{word})" for i, (word, _) in enumerate(_UNITS))
_EXPRESSION = re.compile(rf"(?<![a-z0-9_.])(?P<number>{_NUM})[ \t]*(?:{_TOKENS})(?![a-z0-9_/])", re.ASCII | re.I)
_CURRENCY = re.compile(rf"(?<![a-z0-9_])(USD|EUR|CNY|RMB|US\$|€)\s*({_DNUM})(?!\d|\.\d)", re.ASCII | re.I)
_CHANGE = re.compile(r"\b(increased?|rose|rise|grew|decreased?|fell|decrease|dropped|declined?)\s+(?:by\s+)?(?=\d)", re.I)
_LABELS = (
    (r"last month", "上月"), (r"this month", "本月"), (r"last year", "去年"), (r"this year", "今年"),
    (r"revenue", "收入"), (r"(?:net )?profit", "利润"), (r"price", "价格"),
    (r"average|mean", "平均"), (r"median", "中位"), (r"visitors?", "访客"),
)


def _literal(match):
    number = match["number"].casefold().replace("-", " ")
    unit = _UNITS[int(match.lastgroup[1:])][1]
    return _VALUE.get(number, number) + unit


def literals(text):
    if not re.search("[A-Za-z€]", text):
        return text
    text = unicodedata.normalize("NFKC", text)
    symbols = {"USD": "美元", "US$": "美元", "CNY": "元", "RMB": "元", "EUR": "欧元", "€": "欧元"}
    text = re.sub(r"(?<=\d)-(?=(?:minute|second|hour)s?\b)", " ", text, flags=re.I)
    text = _CURRENCY.sub(lambda m: m[2] + symbols[m[1].upper()], text)
    if re.search(r"respondents?|participant|survey|questionnaire", text, re.I):
        text = re.sub(r"(?<![\d.])(\d+)\s+(?=chose |supported |selected |agreed )", r"\1人 ", text, flags=re.I)
    return _EXPRESSION.sub(_literal, text)


def metrics(text):
    """Use for comparisons only. Never substitute the normalized text into a quotation."""
    text = literals(text)
    text = re.sub(r"(?<=\d)\s*(?:名(?!称)|位(?!置|数|于|移|元))", "人", text)
    text = re.sub(r"(?<=\d)人(?=员工)", "人 ", text)
    if not re.search("[A-Za-z]", text):
        return text
    text = _CHANGE.sub(lambda m: "增加" if m[1].casefold().startswith(("inc", "r", "gre")) else "减少", text)
    for pattern, canonical in _LABELS:
        text = re.sub(r"\b(?:" + pattern + r")\b", canonical, text, flags=re.I | re.ASCII)
    return text

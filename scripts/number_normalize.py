"""Bounded, exact normalization for prose quantities. Leave ambiguous numerals alone."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, localcontext

_DIGITS = "零一二三四五六七八九"
_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000}
_CN = "零〇一二两三四五六七八九十百千万"
_NUM = rf"(?:[{_CN}]{{1,16}}(?:点[零〇一二三四五六七八九]{{1,12}})?|\d{{1,24}}(?:\.\d{{1,12}})?)"
_COUNT = r"人次|人(?!民|口|员|均|次)|名(?!称)|家(?!庭)|例(?!如)|次(?!日)|件|台|份|位(?!置|数|于|移|元)|册|通(?=电话|来电)|辆|枚"
_UNIT = rf"个百分点|倍|[%％‰]|{_COUNT}"
CHINESE = re.compile(
    rf"(?<![{_CN}\d.])(?P<sign>[正负+-]?)(?:(?P<base>百|千)分之\s*(?P<percent>{_NUM})"
    rf"|(?P<tenth>十|10|[零一二两三四五六七八九0-9])成(?P<point>[一二三四五六七八九0-9]?)(?!功|为|本|立|果|长|熟|绩|交|分)"
    rf"|(?P<double>翻了?[一1]番)|(?!一(?:{_COUNT}))(?P<value>{_NUM})\s*(?P<unit>{_UNIT})"
    rf"|(?P<large>[{_CN}]{{1,8}}万[{_CN}]{{0,8}})(?![{_CN}点]))")
PCT = re.compile(rf"(?<![\d.第])([+-]?\d+(?:\.\d+)?)\s*({_UNIT})")


def decimal_literal(value):
    """Canonical decimal text, using no floating-point conversions."""
    value = value.replace("〇", "零").replace("两", "二").replace("点", ".")
    whole, _, fraction = value.partition(".")
    if not whole or (not whole.isdigit() and any(ch not in _CN for ch in whole)):
        return None
    if not whole.isdigit():
        if all(ch in _DIGITS for ch in whole):
            whole = "".join(str(_DIGITS.index(ch)) for ch in whole)
        else:
            # Reject colloquial shorthand (一百二 may mean 120) and invalid unit order.
            if "万" in whole:
                head, _, tail = whole.partition("万")
                if not head or "万" in tail or (tail and tail[0] != "零" and "千" not in tail):
                    return None
                high = decimal_literal(head)
                low = decimal_literal(tail[1:] if tail.startswith("零") else tail) if tail else "0"
                if not high or not low or tail == "零" or not 0 < int(high) < 10000 or int(low) >= 10000:
                    return None
                whole = str(int(high)*10000 + int(low))
            else:
                whole = small_integer(whole)
                if whole is None:
                    return None
    if fraction and not fraction.isdigit():
        if any(ch not in _DIGITS for ch in fraction):
            return None
        fraction = "".join(str(_DIGITS.index(ch)) for ch in fraction)
    fraction = fraction.rstrip("0")
    return (whole.lstrip("0") or "0") + ("." + fraction if fraction else "")


def small_integer(whole):
    prev, total, digit, zero = 10000, 0, None, False
    for ch in whole:
        if ch == "零":
            if digit is not None or not total or zero:
                return None
            zero = True
        elif ch in _DIGITS:
            if digit is not None:
                return None
            digit = _DIGITS.index(ch)
        else:
            scale = _UNITS[ch]
            if scale >= prev or (digit is None and (total or scale != 10)):
                return None
            total += (digit or 1) * scale
            prev, digit, zero = scale, None, False
    if (zero and digit is None) or (digit is not None and prev > 10 and not zero):
        return None
    return str(total + (digit or 0))


def explicit_periods(text):
    """Resolve a relative year only where its antecedent is unique."""
    text = text.replace("这周", "本周")
    if "次年" in text:
        years = list(re.finditer(r"(?<!\d)((?:19|20)\d{2})\s*年", text))
        if len(years) == 1 and text.count("次年") == 1 and years[0].end() <= text.index("次年"):
            text = text.replace("次年", str(int(years[0][1])+1) + "年")
    return text


def normalize(text):
    def replace(match):
        if match["double"]:
            return "增长100%"
        sign = {"负": "-", "正": "+"}.get(match["sign"], match["sign"])
        if match["tenth"]:
            value = int(decimal_literal(match["tenth"]))*10 + int(decimal_literal(match["point"] or "0"))
            return sign + str(value) + "%" if value <= 100 else match[0]
        value = decimal_literal(match["percent"] or match["value"] or match["large"])
        if value is None:
            return match[0]
        if match["large"]:
            return sign + value
        if match["base"] == "千" or match["unit"] == "‰":
            with localcontext() as ctx:
                ctx.prec = 48
                value = decimal_literal(format(Decimal(value) / 10, "f"))
            return sign + value + "%"
        return sign + value + (match["unit"] or "%")
    text = CHINESE.sub(replace, unicodedata.normalize("NFKC", text))
    # A change *by* one multiple is different from a final level of one multiple.
    return re.sub(r"(增加|增长|提升|提高)(?:了)?\s*1倍", r"\g<1>100%", text)

"""Verify an optional, closed arithmetic tree over observed literals.

A step writes exactly one result. It can be used only once, by a later step.
This checks arithmetic and units, not why a particular formula was chosen.
"""
from fractions import Fraction
import re

if __package__:
    from . import quantity_check as units
else:
    import quantity_check as units


_NUMBER = re.compile(r"-?[0-9]{1,24}(?:\.[0-9]{1,12})?")
_UNIT = re.compile(r"[A-Za-z%\u4e00-\u9fff/²³]{1,16}")
_LIMIT = 12
_AUXILIARY_CLAIM = re.compile(
    r"[，,。;；?!！？\n]|(?<!\d)\.(?!\d)|不是|不等于|并非|未付|尚未|同意|拒绝|通过|证实|证明|"
    r"获批|批准|已(?:经)?(?:付|发|收|交|到账|确认|支付|完成|执行|结算|部署)|"
    r"\b(?:not|never|approved|delivered|paid|confirmed|proves?)\b", re.I)


def _valid(value, pattern):
    return isinstance(value, str) and bool(pattern.fullmatch(value))


def _require(condition):
    if not condition:
        raise ValueError("Unbound or incompatible calculation")


def _compute(op, result_unit, inputs):
    a, left = inputs[0]
    if op == "convert":
        # Alias and scale changes are explicit. No FX rates, unknown dimensions or offsets.
        src, multiple = units.BASE.get(left, (left, 1))
        dst, divisor = units.BASE.get(result_unit, (result_unit, 1))
        _require(src == dst and (left in units.BASE or result_unit in units.BASE))
        return a * multiple / divisor
    b, right = inputs[1]
    if op in ("sum", "difference"):
        _require(left == right == result_unit)
        return a + b if op == "sum" else a - b
    if op == "product":
        _require(units.product_unit(left, right, result_unit))
        return a * b
    if op == "ratio":
        _require(result_unit == left + "/" + right or
                 (right in units._COUNTERS and left == result_unit and left != right))
        return a / b
    _require(left == right)
    if op == "percentage_points":
        _require(left == "%" and result_unit in ("个百分点", "pp"))
        return b - a
    _require(result_unit == "%")
    if op == "ratio_percent":
        return 100 * a / b
    if op == "growth_percent":
        return 100 * (b - a) / a
    raise ValueError("Unknown operation")


def verify(claim, draft, evidence, occurrences):
    """Check bounded formulas. Do not evaluate arbitrary expressions or accept hidden constants."""
    steps = claim.get("steps")
    value, unit = claim.get("value"), claim.get("unit")
    if not (isinstance(steps, list) and 1 <= len(steps) <= _LIMIT
            and _valid(value, _NUMBER) and _valid(unit, _UNIT)):
        return "insufficient"
    if {"operands", "operation", "operand_refs", "operand_units"} & claim.keys():
        return "insufficient"
    places = claim.get("decimal_places")
    if places is not None and (type(places) is not int or not 0 <= places <= 12):
        return "insufficient"
    records = {o["observation_id"]: o["text"] for o in evidence if o.get("text")}
    if len(records) != len(evidence):
        return "insufficient"
    consumed, used_steps = set(), set()
    computed = []

    def resolve(arg):
        _require(isinstance(arg, dict))
        if set(arg) == {"step"}:
            i = arg["step"]
            _require(type(i) is int and 0 <= i < len(computed) and i not in used_steps)
            used_steps.add(i)
            return computed[i]
        _require(set(arg) == {"ref", "value", "unit"})
        key, number, label = arg["ref"], arg["value"], arg["unit"]
        _require(isinstance(key, str) and key in records)
        _require(_valid(number, _NUMBER) and _valid(label, _UNIT))
        matches = iter(occurrences(number, label, records[key]))
        match = next(matches, None)
        _require(match is not None and next(matches, None) is None)
        _require(not match.string[match.end():].startswith("/"))
        position = (key, match.start())
        _require(position not in consumed)
        consumed.add(position)
        return Fraction(number), label

    try:
        for row in steps:
            _require(isinstance(row, dict) and set(row) == {"operation", "unit", "inputs"})
            op, out, inputs = row["operation"], row["unit"], row["inputs"]
            _require(isinstance(op, str) and _valid(out, _UNIT))
            _require(isinstance(inputs, list) and len(inputs) == (1 if op == "convert" else 2))
            computed.append((_compute(op, out, [resolve(arg) for arg in inputs]), out))
        _require(used_steps == set(range(len(steps)-1)))
        _require({key for key, _ in consumed} == set(records))
        answer, result_unit = computed[-1]
        _require(result_unit == unit)
        # A formula cannot vouch for an additional unbound assertion in its span.
        display = units.normalize(draft)
        hits = list(occurrences(value, unit, display))
        _require(len(hits) == 1)
        hit = hits[0]
        _require(not hit.string[hit.end():].startswith("/"))
        rest = (hit.string[:hit.start()] + hit.string[hit.end():]).strip().rstrip(".。")
        _require(not re.search(r"\d", rest) and not units.AMOUNT.search(rest))
        _require(not _AUXILIARY_CLAIM.search(rest))
        if places is not None:
            answer = round(answer, places)
        return "supported" if answer == Fraction(value) else "contradicted"
    except (ValueError, ZeroDivisionError, OverflowError):
        return "insufficient"

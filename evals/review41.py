"""Recompute the published 4.1 comparisons without models, prompts or network access."""
from collections import defaultdict
from pathlib import Path
import argparse
import json
import random

DATA = Path(__file__).resolve().parents[1] / "docs" / "review-counts.json"


def items(data):
    raw, reviewed = data["raw"], data["reviewed"]
    order = raw + reviewed
    for index, item in enumerate(data["items"]):
        if item[0] != index or len(item) != 12 or item[3] not in (0, 1):
            raise ValueError("Bad row")
        for model, offset in enumerate([4, 8]):
            grades, routed, changed, cuts = item[offset:offset+4]
            if (len(grades) != len(order) or set(grades) - set("HOM")
                    or len(routed) != len(reviewed) or len(changed) != len(reviewed)
                    or len(cuts) != len(raw) or set(routed + changed + cuts) - set("01")):
                raise ValueError("Bad outcome mask")
            values = dict(zip(order, grades))
            for a, r, c in zip(reviewed, routed, changed):
                if (c == "1" and r != "1") or (c == "0" and values[a.upper()] != values[a]):
                    raise ValueError("Unrecorded edit")
            yield index, item[3], model, values, routed, changed, cuts


def counts(data, model=None):
    """Error takes priority. E and U count fully correct replies in different strata."""
    raw, reviewed = data["raw"], data["reviewed"]
    totals = {a: dict(n=0, H=0, E=0, U=0, M=0, routed=0, changed=0, original_cuts=0)
              for a in raw + reviewed}
    for _, answerable, m, values, routed, changed, cuts in items(data):
        if model is not None and m != model:
            continue
        for arm, grade in values.items():
            row = totals[arm]
            row["n"] += 1
            label = ("E" if answerable else "U") if grade == "O" else grade
            row[label] += 1
            row["original_cuts"] += int(cuts[raw.index(arm.upper())])
            if arm in reviewed:
                i = reviewed.index(arm)
                row["routed"] += int(routed[i])
                row["changed"] += int(changed[i])
    return totals


def intervals(data, after, before, draws=10000):
    """Descriptive paired bootstrap by question, keeping models and arms together."""
    paired = {0: defaultdict(int), 1: defaultdict(int)}
    for key, answerable, _, grades, *_ in items(data):
        paired[answerable][key] += int(grades[after] == "H") - int(grades[before] == "H")
    groups = [list(v.values()) for v in paired.values()]
    scale = 100 / (2 * sum(map(len, groups)))
    rng = random.Random(410)
    samples = sorted(sum(sum(rng.choices(group, k=len(group))) for group in groups)
                     for _ in range(draws))
    values = (samples[int(.025 * draws)], sum(map(sum, groups)), samples[int(.975 * draws)])
    return [round(scale * v, 2) for v in values]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--by-model", action="store_true")
    args = cli.parse_args()
    report = json.loads(DATA.read_text("utf-8-sig"))
    output = {}
    for name in ("stage2", "prior"):
        data = report[name]
        table = dict(all=counts(data))
        if args.by_model:
            table.update({v: counts(data, m) for m, v in enumerate(report["models"])})
        table["H_change_pp_low_mid_high"] = {
            a+"-"+b: intervals(data, a, b) for a, b in [("D", "A"), ("d", "A"), ("d", "D"), ("d", "a")]
        }
        output[name] = table
    print(json.dumps(output, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()

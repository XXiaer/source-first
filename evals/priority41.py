"""Offline, paired counterfactual scoring. Each draft has one potential revised answer."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import random

SOURCE = Path(__file__).resolve().parents[1] / "docs" / "priority-counts.json"
POLICIES = ("raw", "old_auto", "new_auto", "old_half", "new_half", "random_half", "all")
FIELDS = ("id", "model", "arm", "raw_grade", "revised_grade", "changed", "old_auto",
          "new_auto", "old_half", "new_half", "truncated")


def examples(data):
    seen = set()
    for values in data["rows"]:
        if len(values) != len(FIELDS):
            raise ValueError("Unexpected record length")
        row = dict(zip(FIELDS, values))
        i, model, arm, before, after = values[:5]
        key = (i, model, arm)
        if key in seen or model not in data["models"] or arm not in ("A", "D"):
            raise ValueError("Repeated or unexpected key")
        seen.add(key)
        if not 0 <= i < len(data["tasks"]) or not {before, after} <= {"H", "M", "O"}:
            raise ValueError("Bad task or judgment")
        if any(v not in (0, 1) for v in values[5:]) or (not row["changed"] and before != after):
            raise ValueError("Bad decision")
        row["full"] = data["tasks"][i]["answerable"]
        yield row
    if len(seen) != len(data["models"])*len(data["tasks"])*2:
        raise ValueError("Unpaired inputs")


def chance(row, policy):
    if policy in ("raw", "all", "random_half"):
        return {"raw": 0, "all": 1, "random_half": .5}[policy]
    return row[policy]


def contributions(row, policy):
    p = chance(row, policy)
    before, after = row["raw_grade"], row["revised_grade"]
    out = Counter(n=1, review=p, changed=p*row["changed"], H=0, M=0, U=0, E=0,
                  fixed=p*(before == "H" and after != "H"),
                  introduced=p*(before != "H" and after == "H"),
                  lost=p*(before == "O" and after != "O"),
                  initial_cuts=row["truncated"])
    for grade, weight in ((before, 1-p), (after, p)):
        label = ("E" if row["full"] else "U") if grade == "O" else grade
        out[label] += weight
    return out


def summary(data, model=None):
    records = list(examples(data))
    result = {}
    for arm in ("A", "D"):
        relevant = [row for row in records if row["arm"] == arm and (model is None or row["model"] == model)]
        result[arm] = {}
        for policy in POLICIES:
            total = Counter()
            for row in relevant:
                total.update(contributions(row, policy))
            result[arm][policy] = dict(total)
    return result


def paired_interval(data, left, right, samples=10000):
    """Paired H difference in percentage points. Preserve the observed selection masks."""
    by_item = defaultdict(Counter)
    for row in examples(data):
        for side, (arm, policy) in enumerate((left, right)):
            if row["arm"] == arm:
                by_item[row["full"]][row["id"]] += (1 if side == 0 else -1)*contributions(row, policy)["H"]
    strata = [list(v.values()) for v in by_item.values()]
    scale = 100 / (len(data["models"])*len(data["tasks"]))
    rng = random.Random(412)
    effects = sorted(sum(sum(rng.choices(g, k=len(g))) for g in strata) for _ in range(samples))
    vals = (effects[int(.025*samples)], sum(map(sum, strata)), effects[int(.975*samples)])
    return [round(value*scale, 2) for value in vals]


def main():
    data = json.loads(SOURCE.read_text("utf-8-sig"))
    table = summary(data)
    for arm in ("A", "D"):
        print(arm, "policy        reviewed   H   E   U   M   fixed  new  lost")
        for p, row in table[arm].items():
            print(arm, f"{p:<13}", " ".join(f"{row[k]:>4g}" for k in
                           ("review", "H", "E", "U", "M", "fixed", "introduced", "lost")))
    for before in [("D", "old_half"), ("D", "random_half"), ("A", "new_half"), ("D", "raw")]:
        print("D new_half minus", *before, "H pp", paired_interval(data, ("D", "new_half"), before))


if __name__ == "__main__":
    main()

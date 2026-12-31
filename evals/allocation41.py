"""Confirm the optional 50% pooled vs language-stratified policy on wave six."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import random

if __package__:
    from . import draft41
    from .priority41 import contributions
else:
    import draft41
    from priority41 import contributions

SOURCE = Path(__file__).resolve().parents[1] / "docs/allocation-counts.json"
POLICIES = ("raw", "old_pooled", "old_split", "new_pooled", "new_split")


def checked(data):
    """Apply the actual --rank eligibility rule. Do not pad with zero scores."""
    rows = draft41.checked(data, size=64)
    tasks = data["tasks"]
    grid = {(q["domain"], q["language"], q["difficulty"], q["answerable"]) for q in tasks}
    domains = {q["domain"] for q in tasks}
    expected = {(d, l, z, f) for d in domains for l in ("zh", "en")
                for z in ("basic", "complex") for f in (True, False)}
    if (len(domains) != 8 or grid != expected or any(type(q["answerable"]) is not bool for q in tasks)
            or data["independent_tasks"] != 64 or data["version"] != "4.1.0-rc.4"):
        raise ValueError("Unexpected wave")
    judge = data["judge"]
    if (judge["agree"] + judge["resolved"] != judge["distinct"]
            or not 64 <= data["original_distinct"] <= judge["distinct"] <= 512):
        raise ValueError("Review counts do not add up")
    for rev in ("old", "new"):
        groups = defaultdict(list)
        for r in rows:
            r[rev+"_pooled"] = r[rev+"_half"] * r[rev+"_auto"]
            groups[r["model"], r["arm"], r["language"]].append(r)
        for group in groups.values():
            if len(group) != 32:
                raise ValueError("Language strata not balanced")
            for j, r in enumerate(sorted(group, key=lambda row: row[rev+"_rank"])):
                r[rev+"_split"] = int(j < 16 and r[rev+"_auto"])
    return rows


def tally(data, *, omit_id=None):
    rows = checked(data)
    results = {}
    for arm in ("A", "D"):
        results[arm] = {}
        for policy in POLICIES:
            total = Counter(zh=0, en=0)
            for row in rows:
                if row["arm"] != arm or row["id"] == omit_id:
                    continue
                terms = contributions(row, policy)
                terms["target_H"] = terms["review"] * (row["raw_grade"] == "H")
                terms[row["language"]] = terms["review"]
                terms["correct"] = terms["E"]+terms["U"]
                total.update(terms)
            results[arm][policy] = dict(total)
    return results


def interval(data, metric, draws=10000):
    """Split minus pooled on the retained entry, paired by question across both models."""
    strata = defaultdict(Counter)
    for row in checked(data):
        if row["arm"] != "D":
            continue
        for sign, policy in [(1, "new_split"), (-1, "new_pooled")]:
            terms = contributions(row, policy)
            change = terms["E"] + terms["U"] if metric == "correct" else terms[metric]
            strata[row["language"], row["full"]][row["id"]] += sign * change
    rng = random.Random(415)
    cells = [list(x.values()) for x in strata.values()]
    distribution = sorted(sum(sum(rng.choices(c, k=len(c))) for c in cells) for _ in range(draws))
    return [round(100*n/128, 2) for n in (
        distribution[int(.025*draws)], sum(map(sum, cells)), distribution[int(.975*draws)])]


def main():
    data = json.loads(SOURCE.read_text("utf-8-sig"))
    result = tally(data)
    if result != data["expected"]:
        raise ValueError("Export does not match recorded rows")
    fields = ("review", "en", "zh", "H", "E", "U", "M", "correct", "target_H", "lost", "introduced")
    for arm, rows in result.items():
        print(arm, "policy", *fields)
        for name, row in rows.items():
            print(arm, f"{name:<15}", *[row[k] for k in fields])
    trimmed = tally(data, omit_id=15)["D"]
    print("D without ambiguous item 15, fixed selections", {k: (trimmed[k]["review"], trimmed[k]["H"],
                                                           trimmed[k]["correct"]) for k in ("new_pooled", "new_split")})
    for name in ("H", "correct"):
        print("D new_split minus new_pooled", name, "pp", interval(data, name))


if __name__ == "__main__":
    main()

"""Paired review evaluation shared by RC3 and RC4. The CLI reports RC3."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import random

if __package__:
    from .priority41 import contributions
else:
    from priority41 import contributions

SOURCE = Path(__file__).resolve().parents[1] / "docs" / "draft-counts.json"
FIELDS = ("id", "model", "arm", "raw_grade", "revised_grade", "changed",
          "old_score", "new_score", "old_rank", "new_rank", "truncated")
QUOTAS = {"quarter": 18, "half": 36, "three_quarters": 54}
POLICIES = ("raw", "old_auto", "new_auto", "old_quarter", "new_quarter", "old_half",
            "new_half", "random_half", "old_three_quarters", "new_three_quarters", "all")


def checked(data, *, size=72):
    """Require a complete paired matrix and a consistent ranking for every arm."""
    if data["schema"] != list(FIELDS) or len(data["tasks"]) != size or data["models"] != ["0.5", "1.5"]:
        raise ValueError("Unexpected dataset")
    rows, seen = [], set()
    ranks = defaultdict(dict)
    for values in data["rows"]:
        if len(values) != len(FIELDS):
            raise ValueError("Unexpected row")
        row = dict(zip(FIELDS, values))
        i, model, arm, raw, revised, changed = values[:6]
        if (type(i) is not int or not 0 <= i < size or model not in data["models"] or arm not in ("A", "D") or
                (i, model, arm) in seen or not {raw, revised} <= {"H", "M", "O"} or
                changed not in (0, 1) or (raw != revised and not changed) or row["truncated"] not in (0, 1)):
            raise ValueError("Invalid paired record")
        seen.add((i, model, arm))
        info = data["tasks"][i]
        row.update(full=info["answerable"], language=info["language"])
        for key in ("old", "new"):
            score, rank = row[key+"_score"], row[key+"_rank"]
            group = ranks[key, model, arm]
            if (type(score) is not int or score < 0 or type(rank) is not int or rank in group
                    or not 0 <= rank < size):
                raise ValueError("Invalid ranking")
            group[rank] = score
            row[key+"_auto"] = int(score > 0)
            for numerator, name in enumerate(QUOTAS, start=1):
                row[key+"_"+name] = int(rank < size * numerator // 4)
        rows.append(row)
    if len(seen) != size * 4:
        raise ValueError("Missing records")
    for group in ranks.values():
        if [group[i] for i in range(size)] != sorted(group.values(), reverse=True):
            raise ValueError("A score disagrees with its rank")
    return rows


def tally(data, model=None, language=None, require_chinese=False, *, size=72, difficulty=None):
    rows = checked(data, size=size)
    if require_chinese:
        missing = set(map(tuple, data["language_exceptions"]))
        for row in rows:
            for key, arm in (("raw_grade", row["arm"]), ("revised_grade", row["arm"].lower())):
                identity = (row["id"], row["model"], arm)
                if identity in missing:
                    if row[key] != "O":
                        raise ValueError("Unexpected language exception")
                    row[key] = "M"
                    missing.remove(identity)
        if missing:
            raise ValueError("Unmatched language exceptions")
    results = {}
    for arm in ("A", "D"):
        results[arm] = {}
        for key in POLICIES:
            total = Counter()
            for row in rows:
                if row["arm"] != arm or (model and row["model"] != model) or (language and row["language"] != language):
                    continue
                if difficulty and data["tasks"][row["id"]]["difficulty"] != difficulty:
                    continue
                terms = contributions(row, key)
                terms["target_H"] = terms["review"] * (row["raw_grade"] == "H")
                terms["correct"] = terms["E"] + terms["U"]
                total.update(terms)
            results[arm][key] = dict(total)
    return results


def interval(data, left, right, field="H", draws=10000, *, size=72, seed=413):
    """Paired, fixed-policy differences. Resample tasks within language x answerability."""
    sums = defaultdict(Counter)
    for row in checked(data, size=size):
        for sign, (arm, policy) in zip((1, -1), (left, right)):
            if arm == row["arm"]:
                c = contributions(row, policy)
                v = (c["E"]+c["U"]) if field == "correct" else c[field]
                sums[row["language"], row["full"]][row["id"]] += sign*v
    groups = [list(g.values()) for g in sums.values()]
    rng = random.Random(seed)
    distribution = sorted(sum(sum(rng.choices(g, k=len(g))) for g in groups) for _ in range(draws))
    lo, mid, hi = distribution[int(.025*draws)], sum(map(sum, groups)), distribution[int(.975*draws)]
    return [round(100*x/(size*2), 2) for x in (lo, mid, hi)]


def main():
    data = json.loads(SOURCE.read_text("utf-8-sig"))
    for arm, table in tally(data).items():
        print(arm, "policy              reviewed  H    E    U    M  targeted-H   fixed  new  lost")
        for key, row in table.items():
            names = ("review", "H", "E", "U", "M", "target_H", "fixed", "introduced", "lost")
            print(arm, f"{key:<20}", " ".join(f"{row[k]:>5g}" for k in names))
    strict = tally(data, require_chinese=True)
    print("Complete, Chinese required:", {a:{k:rows[k]["correct"] for k in ("old_half","new_half","new_auto")}
                                          for a,rows in strict.items()})
    for pair in (("D", "old_half"), ("A", "new_half"), ("D", "random_half"), ("D", "raw")):
        print("D new_half minus", *pair, "H pp", interval(data, ("D", "new_half"), pair))
    print("D new_half minus D old_half complete pp", interval(data, ("D", "new_half"), ("D", "old_half"), "correct"))


if __name__ == "__main__":
    main()

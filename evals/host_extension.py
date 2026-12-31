"""Recompute host trial with domain-cluster bootstrap and individual-panel sensitivity."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import random
import re

SOURCE = Path(__file__).resolve().parents[1] / "docs/host-extension-counts.json"
ARMS = ("A", "D", "N", "P")


def read():
    return json.loads(SOURCE.read_text("utf-8-sig"))


def validate(data):
    if (data["arms"] != list(ARMS) or set(data["entries"]) != set(ARMS)
            or len(set(data["entries"].values())) != 4 or len(data["raw"]) != 5
            or any(set(row) != set(ARMS) for row in data["raw"])):
        raise ValueError("Missing or duplicated inputs")
    for digest in [data["plan"], data["study"], *data["entries"].values(),
                   *(x for g in data["raw"] for x in g.values())]:
        if not isinstance(digest, str) or not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError("Invalid study hash")
    rows = data["tasks"]
    if len(rows) != 120 or any(type(t["full"]) is not bool or type(t["batch"]) is not int
                              or not isinstance(t["domain"], str) or not t["domain"].strip() for t in rows):
        raise ValueError("Expected 120 tasks")
    domains = {t["domain"] for t in rows}
    observed = {(t["domain"], t["language"], t["full"]) for t in rows}
    expected = {(d, lang, flag) for d in domains for lang in ("zh", "en") for flag in (True, False)}
    if (len(domains) != 30 or observed != expected
            or Counter(t["batch"] for t in rows) != {i: 24 for i in range(5)}):
        raise ValueError("Unexpected sample strata")
    disagreements = 0
    for task in rows:
        values = [task[key] for key in ("grades", "judgeA", "judgeB")]
        if not all(isinstance(v, str) and re.fullmatch("[HOM]{4}", v) for v in values):
            raise ValueError("Incomplete grade record")
        for grade, a, b in zip(*values):
            if a == b and grade != a:
                raise ValueError("Changed an undisputed result")
            disagreements += a != b
    votes = data["judging"]
    if (set(votes) != {"agree", "resolved", "distinct"}
            or any(type(v) is not int or v < 0 for v in votes.values())
            or votes["agree"]+votes["resolved"] != votes["distinct"]
            or not 120 <= votes["distinct"] <= 480
            or not votes["resolved"] <= disagreements <= votes["resolved"]*4
            or not votes["agree"] <= 480-disagreements <= votes["agree"]*4):
        raise ValueError("Inconsistent adjudication counts")
    return rows


def tally(rows, field="grades"):
    results = {}
    for i, g in enumerate(ARMS):
        count = Counter(row[field][i] for row in rows)
        results[g] = dict(n=len(rows), H=count["H"], M=count["M"], O=count["O"],
                          E=sum(r["full"] and r[field][i] == "O" for r in rows),
                          U=sum(not r["full"] and r[field][i] == "O" for r in rows))
    return results


def sensitivity(rows):
    checks = {g: tally(rows, g) for g in ("grades", "judgeA", "judgeB")}
    checks["uncontested"] = tally([r for r in rows if r["judgeA"] == r["judgeB"]])
    return checks


def paired(rows, base, draws=10000):
    """Retain four related tasks of a sampled domain together."""
    if base not in ARMS[:-1] or type(draws) is not int or draws < 100:
        raise ValueError("Invalid comparison")
    groups = defaultdict(list)
    moves = Counter()
    for row in rows:
        grades = row["grades"]
        pair = grades[ARMS.index(base)]+grades[ARMS.index("P")]
        groups[row["domain"]].append(pair)
        moves[pair] += 1
    if len(groups) != 30 or any(len(x) != 4 for x in groups.values()):
        raise ValueError("Incomplete domain pairs")
    result = dict(moves=dict(sorted(moves.items())))
    for key in ("H", "O"):
        rng = random.Random(4317)
        effects = [sum((b == key)-(a == key) for a, b in groups[domain]) for domain in sorted(groups)]
        samples = sorted(sum(rng.choices(effects, k=len(effects))) for _ in range(draws))
        result[key] = [round(100*x/len(rows), 2) for x in
                       (samples[int(.025*draws)], sum(effects), samples[int(.975*draws)])]
    return result


def without_language_conflicts(rows):
    """Exploratory only. Five English prompts had stricter language requirements in the key."""
    if len(rows) != 120:
        raise ValueError("Expected the archived task order")
    return tally([row for i, row in enumerate(rows) if i not in {28, 37, 40, 45, 46}])


def report(data):
    rows = validate(data)
    table = tally(rows)
    a, p = table["A"], table["P"]
    passed = p["H"] < a["H"] and p["H"]*5 <= a["H"]*4 and p["O"] > a["O"]
    return dict(full=table, target_met=passed, by={
        field: {str(value): tally([r for r in rows if r[field] == value])
                for value in sorted({r[field] for r in rows})} for field in ("domain", "language", "full", "batch")},
        sensitivity=sensitivity(rows), paired={g: paired(rows, g) for g in ARMS[:-1]})


if __name__ == "__main__":
    archival = read()
    results = report(archival)
    print("Language sensitivity", without_language_conflicts(archival["tasks"]))
    for name in ("full", "target_met", "paired", "sensitivity"):
        print(name, results[name])

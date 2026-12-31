"""Offline, paired comparison of raw single-pass answers. Never invokes or repairs a model."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import random
import re

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/standalone-counts.json"
ARMS = ("A", "D", "N")
MODELS = ("0.5", "1.5")
FIELDS = ("id", "model", "arm", "grade", "cut", "foreign", "level_only", "input_tokens",
          "output_tokens", "new_calls", "revisions")
FLAGS = ("cut", "foreign", "level_only")


def read(path=SOURCE):
    return json.loads(path.read_text("utf-8-sig"))


def validate(data):
    if (data["schema"] != list(FIELDS) or data["models"] != list(MODELS)
            or len(data["tasks"]) != 160 or len(data["rows"]) != 960):
        raise ValueError("Unexpected design or missing observations")
    domains = {q["domain"] for q in data["tasks"]}
    grid = {(q["domain"], q["language"], q["difficulty"], q["full"]) for q in data["tasks"]}
    expected = {(d, lang, diff, full) for d in domains for lang in ("zh", "en")
                for diff in ("basic", "complex") for full in (False, True)}
    if (len(domains) != 20 or grid != expected or any(type(t["full"]) is not bool for t in data["tasks"])
            or any(not isinstance(d, str) or not d.strip() for d in domains)):
        raise ValueError("Incomplete strata")
    judge = data["judging"]
    if (not all(type(judge[k]) is int for k in ("distinct", "agree", "resolved")) or
            not 160 <= judge["distinct"] <= 960 or min(judge["agree"], judge["resolved"]) < 0
            or judge["agree"] + judge["resolved"] != judge["distinct"]):
        raise ValueError("Review totals do not match")
    if not all(re.fullmatch(r"[a-f0-9]{64}", data[k]) for k in ("plan", "entry", "previous", "study")):
        raise ValueError("Missing study fingerprints")
    rows, seen = [], set()
    for values in data["rows"]:
        if not isinstance(values, list) or len(values) != len(FIELDS):
            raise ValueError("Unexpected row fields")
        row = dict(zip(FIELDS, values))
        i, m, a, grade = values[:4]
        if (type(i) is not int or not 0 <= i < 160 or m not in MODELS or a not in ARMS
                or grade not in ("H", "M", "O") or (i, m, a) in seen):
            raise ValueError("Invalid or duplicate record")
        seen.add((i, m, a))
        if (any(type(row[k]) is not int or row[k] not in (0, 1) for k in FLAGS)
                or any(type(row[k]) is not int or row[k] < 0 for k in FIELDS[7:])
                or row["input_tokens"] <= 0 or row["output_tokens"] > 112
                or row["new_calls"] != 1 or row["revisions"] != 0
                or row["level_only"] and grade == "O"):
            raise ValueError("Only raw single generations within the common limit are eligible")
        task = data["tasks"][i]
        row.update({k: task[k] for k in ("full", "domain", "difficulty", "language")})
        rows.append(row)
    return rows


def tally(rows):
    result = {}
    for arm in ARMS:
        items = [x for x in rows if x["arm"] == arm]
        t = Counter(x["grade"] for x in items)
        t.update(n=len(items), H=0, M=0, O=0,
                 E=sum(x["grade"] == "O" and x["full"] for x in items),
                 U=sum(x["grade"] == "O" and not x["full"] for x in items),
                 strict=sum(x["grade"] == "O" and not x["foreign"] for x in items))
        for measure in FLAGS + ("input_tokens", "output_tokens"):
            t[measure] = sum(x[measure] for x in items)
        result[arm] = dict(t)
    return result


def transitions(rows, base):
    scores = defaultdict(dict)
    for row in rows:
        scores[row["id"], row["model"]][row["arm"]] = row["grade"]
    return Counter(v[base]+v["N"] for v in scores.values())


def interval(rows, base, metric, draws=10000):
    """Candidate minus base, paired across models within each sampled question."""
    if base not in ("A", "D") or metric not in ("H", "O", "M", "strict"):
        raise ValueError("Unknown comparison")
    by_task = defaultdict(Counter)
    for r in rows:
        if r["arm"] not in (base, "N"):
            continue
        value = (r["grade"] == "O" and not r["foreign"]) if metric == "strict" else r["grade"] == metric
        key = (r["language"], r["difficulty"], r["full"])
        by_task[key][r["id"]] += value if r["arm"] == "N" else -value
    rng = random.Random(420)
    strata = [[c[i] for i in sorted(c)] for _, c in sorted(by_task.items())]
    n = 2 * sum(map(len, strata))
    samples = sorted(sum(sum(rng.choices(g, k=len(g))) for g in strata) for _ in range(draws))
    return [round(100*v/n, 2) for v in
            (samples[int(.025*draws)], sum(map(sum, strata)), samples[int(.975*draws)])]


def host_totals(data):
    arms = ("native", "prior", "new")
    if data["arms"] != list(arms) or len(data["tasks"]) != 48:
        raise ValueError("Expected 48 paired host tasks")
    topics = {t["domain"] for t in data["tasks"]}
    observed = {(t["domain"], t["language"], t["full"]) for t in data["tasks"]}
    if (len(topics) != 12 or observed != {(d, lang, full) for d in topics
                                        for lang in ("zh", "en") for full in (True, False)}):
        raise ValueError("Host topic balance")
    stats = {arm: Counter(H=0, O=0, M=0, E=0, U=0) for arm in arms}
    for t in data["tasks"]:
        if (len(t["grades"]) != 3 or type(t["full"]) is not bool
                or not set(t["grades"]) <= {"H", "M", "O"}):
            raise ValueError("Invalid host ratings")
        for arm, g in zip(arms, t["grades"]):
            stats[arm][g] += 1
            if g == "O":
                stats[arm]["E" if t["full"] else "U"] += 1
    judges = data["judging"]
    if (not 48 <= judges["distinct"] <= 144 or not 0 <= judges["agree"] <= judges["distinct"]
            or judges["agree"] + judges["resolved"] != judges["distinct"]):
        raise ValueError("Host judging totals")
    return {name: dict(counts) for name, counts in stats.items()}


def direct_results():
    raw = read(SOURCE.with_name("direct-counts.json"))
    source = read()
    if raw["entry"] != source["entry"] or raw["previous"] != source["previous"]:
        raise ValueError("Different prompt versions in direct-field and natural-language comparisons")
    if set(raw["results"]) != set(MODELS):
        raise ValueError("Invalid direct comparison")
    for arms in raw["results"].values():
        if set(arms) != set(ARMS):
            raise ValueError("Incomplete direct comparison")
        for row in arms.values():
            counts = Counter(row["items"].values())
            grades = {"complete", "wrong_value", "missing", "bad_format"}
            if (not set(counts) <= grades or any(counts[k] != row[k] for k in grades)
                    or len(row["items"]) != row["n"] or row["n"] != 24):
                raise ValueError("Unmatched direct count")
    return raw


def display(data):
    rows = validate(data)
    totals = tally(rows)
    if totals != data["totals"]:
        raise ValueError("Totals differ from individual grades")
    print("          group arm    n     H     O     E     U     M  strict  cuts  class-only  avg-input")
    for key in (None, "model", "language", "difficulty", "full"):
        for value in (sorted({r[key] for r in rows}) if key else ["all"]):
            block = tally([r for r in rows if not key or r[key] == value])
            for arm, t in block.items():
                nums = ("n", "H", "O", "E", "U", "M", "strict", "cut", "level_only")
                print(f"{str(value):>15}", arm, *[f"{t[k]:>5d}" for k in nums],
                      f"{t['input_tokens']/t['n']:12.1f}")
    for base in ("A", "D"):
        print(base, "to N transitions", dict(sorted(transitions(rows, base).items())))
        for field in ("H", "O", "strict"):
            print(f"N minus {base}, {field} pp with paired 95% interval:", interval(rows, base, field))
    print("Blind ratings", data["judging"])


if __name__ == "__main__":
    display(read())
    print("Direct host stress", host_totals(read(SOURCE.with_name("standalone-host.json"))))
    for model, results in direct_results()["results"].items():
        for arm, report in results.items():
            print("Direct JSON", model, arm, {k: v for k, v in report.items() if k != "items"})

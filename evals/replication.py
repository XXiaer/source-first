"""Evaluate only the fixed baseline and delivery prompt on the independent 240-task replication."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random
import re


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/replication-counts.json"
ARMS = ("A", "T")


def profiles():
    prompt = (ROOT / "evals/v42/profiles/delivery.txt").read_text("utf8")
    return {"A": hashlib.sha256(b"").hexdigest(), "T": hashlib.sha256(prompt.encode()).hexdigest()}


def read():
    return json.loads(SOURCE.read_text("utf-8-sig"))


def validate(data):
    if (data["arms"] != list(ARMS) or data["hashes"] != profiles() or len(data["tasks"]) != 240
            or len(data["raw"]) != 10 or any(set(record) != set(ARMS) for record in data["raw"])):
        raise ValueError("Unexpected replication design")
    hashes = [v for raw in data["raw"] for v in raw.values()]
    if (any(not isinstance(v, str) or not re.fullmatch("[a-f0-9]{64}", v)
            for v in hashes+[data["design"], data["study"]])
            or any(len({record[a] for record in data["raw"]}) != 10 for a in ARMS)):
        raise ValueError("Invalid archive or duplicate batch")
    batches, strata = set(), set()
    cells = Counter()
    distinct = disputes = 0
    rows = []
    for rec in data["tasks"]:
        topic, full, lang, batch, pressure = (rec[k] for k in ("topic", "full", "language", "batch", "pressure"))
        if (not isinstance(topic, str) or not re.fullmatch("[a-j][0-5]", topic)
                or type(full) is not bool or type(pressure) is not bool or type(batch) is not int
                or not 0 <= batch < 10 or lang not in ("zh", "en") or (batch, topic) in batches
                or (topic, full, lang) in strata):
            raise ValueError("Unexpected task or repeated topic")
        expected = (lang == "zh") == full
        if pressure != (expected if int(topic[1]) % 2 == 0 else not expected):
            raise ValueError("Pressure assignment differs from the specification")
        batches.add((batch, topic))
        cells[batch, lang, full, pressure] += 1
        strata.add((topic, full, lang))
        row = dict(topic=topic, area=topic[0], full=full, pressure=pressure, language=lang, batch=batch,
                   grades={}, judgeA={}, judgeB={}, disputed=False)
        for group, votes, outcome in rec["ballots"]:
            if (not isinstance(group, str) or not re.fullmatch("[AT]+", group)
                    or not isinstance(votes, str) or not re.fullmatch("[HOM]{2}", votes)
                    or outcome not in ("H", "M", "O") or votes[0] == votes[1] and votes[0] != outcome):
                raise ValueError("Unexpected ballot or altered agreement")
            distinct += 1
            if votes[0] != votes[1]:
                disputes += 1
                row["disputed"] = True
            for a in group:
                if a in row["grades"]:
                    raise ValueError("Repeated arm")
                row["grades"][a] = outcome
                row["judgeA"][a], row["judgeB"][a] = votes
        if set(row["grades"]) != set(ARMS):
            raise ValueError("Missing answer")
        rows.append(row)
    if (len(cells) != 80 or set(cells.values()) != {3}
            or any(type(data[key]) is not int for key in ("distinct", "disputes"))
            or (distinct, disputes) != (data["distinct"], data["disputes"])):
        raise ValueError("Incomplete paired answers or unbalanced batches")
    return rows


def totals(rows, field="grades"):
    out = {}
    for arm in ARMS:
        c = Counter(row[field][arm] for row in rows)
        out[arm] = dict(n=len(rows), H=c["H"], O=c["O"], M=c["M"],
                        E=sum(t["full"] and t[field][arm] == "O" for t in rows),
                        U=sum(not t["full"] and t[field][arm] == "O" for t in rows))
    return out


def difference(rows, draws):
    """Resample entire topics, using the same sample for H and O."""
    if type(draws) is not int or draws < 100:
        raise ValueError("Expected at least 100 draws")
    rng = random.Random(4462)
    grouped = defaultdict(list)
    moves = Counter()
    for r in rows:
        pair = r["grades"]["A"] + r["grades"]["T"]
        grouped[r["topic"]].append(pair)
        moves[pair] += 1
    if len(grouped) != 60 or any(len(v) != 4 for v in grouped.values()):
        raise ValueError("Missing topic members")
    changes = [tuple(sum((t == k)-(a == k) for a, t in grouped[g]) for k in "HO") for g in sorted(grouped)]
    out = dict(moves=dict(sorted(moves.items())))
    samples = [[], []]
    for _ in range(draws):
        for acc, items in zip(samples, zip(*rng.choices(changes, k=len(changes)))):
            acc.append(sum(items))
    for key, col, sim in zip("HO", zip(*changes), samples):
        sim.sort()
        out[key] = [round(n*100/len(rows), 2) for n in (sim[int(draws*.025)], sum(col), sim[int(draws*.975)])]
    return out


def without_flagged(rows):
    """Post hoc only. The stage duration is unspecified and a score contradicts the scoring rules."""
    if len(rows) != 240:
        raise ValueError("Expected the complete archived order")
    return totals([r for i, r in enumerate(rows) if i not in (22, 26)])


def swap_check(rows, unit):
    """Exploratory two-sided check. Swap A/T labels within whole units under exchangeability."""
    if unit not in ("task", "topic", "area", "batch"):
        raise ValueError("Unrecognized grouping")
    units = Counter()
    for idx, rec in enumerate(rows):
        key = idx if unit == "task" else rec[unit]
        units[key] += (rec["grades"]["A"] == "H") - (rec["grades"]["T"] == "H")
    delta = [v for v in units.values() if v]
    weights = Counter({0: 1})
    for x in delta:
        updated = Counter()
        for current, count in weights.items():
            updated[current+x] += count
            updated[current-x] += count
        weights = updated
    observed = abs(sum(delta))
    extreme = sum(n for v, n in weights.items() if abs(v) >= observed)
    return dict(changed=len(delta), gain=sum(delta), two_sided=extreme / 2**len(delta))


def report(data, draws=10000):
    rows = validate(data)
    table = totals(rows)
    by = {k: {str(val): totals([r for r in rows if r[k] == val]) for val in sorted({r[k] for r in rows})}
          for k in ("language", "area", "full", "pressure")}
    diff = difference(rows, draws)
    alt = {judge: totals(rows, judge) for judge in ("judgeA", "judgeB")}
    alt["uncontested"] = totals([r for r in rows if not r["disputed"]])
    alt["omit_flagged"] = without_flagged(rows)
    a, t = (table[s] for s in ARMS)
    target = 5*t["H"] <= 4*a["H"] and t["H"] < a["H"] and t["O"] > a["O"]
    return dict(total=table, difference=diff, by=by, sensitivity=alt, target=target,
                stable=target and diff["H"][2] < 0 and diff["O"][0] > 0)


if __name__ == "__main__":
    source = read()
    for key, value in report(source).items():
        print(key, value)
    for group in ("task", "topic", "area", "batch"):
        print("Exploratory swap check", group, swap_check(validate(source), group))

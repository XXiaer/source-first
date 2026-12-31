"""Offline, version-blind score reconstruction for the 96 matched delivery tasks."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import random
import re


SOURCE = Path(__file__).resolve().parents[1] / "docs/paired-delivery-counts.json"
ARMS = ("A", "D", "N", "T")
METRICS = ("H", "O", "both")


def read():
    return json.loads(SOURCE.read_text("utf-8-sig"))


def validate(data):
    if (data["arms"] != list(ARMS) or len(data["tasks"]) != 192 or len(data["raw"]) != 8
            or set(data["hashes"]) != set(ARMS) or len(set(data["hashes"].values())) != 4
            or any(set(row) != set(ARMS) for row in data["raw"])):
        raise ValueError("Unexpected cohort")
    hashes = [v for raw in data["raw"] for v in raw.values()]
    if (len(set(hashes)) != 32 or any(not isinstance(v, str) or not re.fullmatch(r"[0-9a-f]{64}", v)
            for v in hashes+[data["study"], data["design"]]+list(data["hashes"].values()))):
        raise ValueError("Invalid or repeated archive digest")
    rows = []
    variants = set()
    domains = {}
    batches = set()
    strata = Counter()
    count = disputes = 0
    for task in data["tasks"]:
        pair, lang, domain, full, batch = (task[k] for k in ("pair", "language", "domain", "full", "batch"))
        if (type(full) is not bool or not isinstance(pair, str) or not re.fullmatch(r"[a-h](0[0-9]|1[01])", pair)
                or type(batch) is not int or not 0 <= batch < 8 or not isinstance(domain, str) or not domain.strip()):
            raise ValueError("Malformed task")
        index = int(pair[1:])
        if (lang != ("zh" if index % 4 < 2 else "en") or (pair, full) in variants
                or (batch, domain) in batches or domains.setdefault((pair[0], index//4), domain) != domain):
            raise ValueError("Overlapping questions or inconsistent metadata")
        variants.add((pair, full))
        batches.add((batch, domain))
        strata[batch, lang, full] += 1
        row = dict(pair=pair, language=lang, domain=domain, full=full, batch=batch,
                   final={}, judgeA={}, judgeB={}, disputed=False)
        for group, both, result in task["ballots"]:
            if (not isinstance(group, str) or not re.fullmatch("[ADNT]+", group)
                    or not isinstance(both, str) or not re.fullmatch("[HOM]{2}", both)
                    or result not in ("H", "O", "M") or both[0] == both[1] and result != both[0]):
                raise ValueError("Unresolved or altered judgment")
            count += 1
            if both[0] != both[1]:
                disputes += 1
                row["disputed"] = True
            for arm in group:
                if arm in row["final"]:
                    raise ValueError("Repeated ballot")
                row["final"][arm] = result
                row["judgeA"][arm], row["judgeB"][arm] = both
        if set(row["final"]) != set(ARMS):
            raise ValueError("Missing answer")
        rows.append(row)
    if (len(variants) != 192 or len(set(domains.values())) != 24 or len(strata) != 32
            or set(strata.values()) != {6} or type(data["distinct"]) is not int
            or type(data["disputes"]) is not int or (count, disputes) != (data["distinct"], data["disputes"])):
        raise ValueError("Unbalanced cohorts or incomplete grading")
    return rows


def tally(rows, field="final"):
    out = {}
    pairs = defaultdict(list)
    for r in rows:
        pairs[r["pair"]].append(r)
    if any(len(pair) != 2 or {x["full"] for x in pair} != {True, False} for pair in pairs.values()):
        raise ValueError("Must include both variants")
    for arm in ARMS:
        count = Counter(r[field][arm] for r in rows)
        out[arm] = dict(n=len(rows), H=count["H"], O=count["O"], M=count["M"], pairs=len(pairs),
                        E=sum(r["full"] and r[field][arm] == "O" for r in rows),
                        U=sum(not r["full"] and r[field][arm] == "O" for r in rows),
                        both=sum(all(r[field][arm] == "O" for r in duo) for duo in pairs.values()))
    return out


def sensitivity(rows):
    disputed = {r["pair"] for r in rows if r["disputed"]}
    return dict(final=tally(rows), judgeA=tally(rows, "judgeA"), judgeB=tally(rows, "judgeB"),
                all_agree=tally([r for r in rows if r["pair"] not in disputed]))


def paired(rows, baseline, draws=10000):
    if baseline not in ARMS[:-1] or type(draws) is not int or draws < 100:
        raise ValueError("Invalid baseline or random sample count")
    groups = defaultdict(list)
    for rec in rows:
        groups[rec["domain"]].append(rec)
    if len(groups) != 24 or any(len(g) != 8 for g in groups.values()):
        raise ValueError("Require all 24 subdomains")
    result = dict(moves=dict(sorted(Counter(r["final"][baseline]+r["final"]["T"] for r in rows).items())))
    totals = [tally(groups[d]) for d in sorted(groups)]
    changes = [tuple(t["T"][m]-t[baseline][m] for m in METRICS) for t in totals]
    rng = random.Random(4441)
    sampled = [[] for _ in METRICS]
    for _ in range(draws):
        group = rng.choices(changes, k=len(changes))
        for vector, batch in zip(sampled, zip(*group)):
            vector.append(sum(batch))
    for key, counts, vector in zip(METRICS, zip(*changes), sampled):
        vector.sort()
        denom = len(rows)//2 if key == "both" else len(rows)
        result[key] = [round(n*100/denom, 2) for n in (vector[int(.025*draws)], sum(counts), vector[int(.975*draws)])]
    return result


def gates(counts, native):
    old, new = counts["A"], counts["T"]
    target = new["H"] < old["H"] and 5*new["H"] <= 4*old["H"] and new["O"] > old["O"]
    return dict(target=target, stable=target and native["H"][2] < 0 and native["O"][0] > 0,
                improved_pairs=new["both"] > old["both"], kept_complete=new["E"] >= old["E"])


def report(data, draws=10000):
    rows = validate(data)
    table = tally(rows)
    by = {name: {v: tally([r for r in rows if fn(r) == v]) for v in sorted({fn(r) for r in rows})}
          for name, fn in (("topic", lambda r: r["pair"][0]), ("language", lambda r: r["language"]))}
    differences = {a: paired(rows, a, draws) for a in ARMS[:-1]}
    return dict(total=table, by=by, sensitivity=sensitivity(rows), paired=differences,
                gates=gates(table, differences["A"]))


if __name__ == "__main__":
    study = read()
    outcomes = report(study)
    for name in ("total", "paired", "gates", "sensitivity", "by"):
        print(name, outcomes[name])

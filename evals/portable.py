"""Recompute the locked RC2 first-answer study. No network, inference, retries or grading."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import random
import re
import sys

if __package__:
    from . import evidence_pairs, standalone42
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import evidence_pairs
    import standalone42

PRIMARY = ("0.5", "1.5")
MODELS = PRIMARY + ("lfm",)
ARMS = ("A", "D", "E", "N")
HASH_NAMES = ("prior", "rc1", "entry", "plan", "study", "sealed", "raw_05", "raw_15", "raw_lfm")
CUT, FOREIGN, LABEL = 1, 2, 4
SOURCE = Path(__file__).resolve().parents[1] / "docs/portable-counts.json"
SERIES = ("grades", "flags", "input_tokens", "output_tokens", "calls", "edits")


def read(path=SOURCE):
    return json.loads(path.read_text("utf-8-sig"))


def validate(data):
    tasks, runs, votes, hashes = (data[name] for name in ("tasks", "runs", "judging", "hashes"))
    if (set(hashes) != set(HASH_NAMES) or any(not re.fullmatch(r"[a-f0-9]{64}", h) for h in hashes.values())
            or len({hashes[k] for k in ("prior", "rc1", "entry")}) != 3):
        raise ValueError("Need distinct, fingerprinted instructions")
    if (set(votes) != {"agree", "resolved", "distinct"}
            or any(type(v) is not int or v < 0 for v in votes.values())
            or votes["agree"]+votes["resolved"] != votes["distinct"]
            or not 160 <= votes["distinct"] <= 1920):
        raise ValueError("Unresolved or inconsistent grading")
    if (len(tasks) != 160 or set(runs) != set(MODELS)
            or any(set(t) != {"domain", "language", "difficulty", "full"}
                   or type(t["full"]) is not bool or not isinstance(t["domain"], str)
                   or not t["domain"].strip() for t in tasks)):
        raise ValueError("Unrecognized study design")
    domains = {q["domain"] for q in tasks}
    grid = {(d, lang, level, f) for d in domains for lang in ("zh", "en")
            for level in ("basic", "complex") for f in (True, False)}
    if len(domains) != 20 or grid != {(t["domain"], t["language"], t["difficulty"], t["full"]) for t in tasks}:
        raise ValueError("Unbalanced study")
    records = []
    for model, arms in runs.items():
        if set(arms) != set(ARMS):
            raise ValueError("Missing model/entry combination")
        for arm, series in arms.items():
            records.extend(records_for(tasks, model, arm, series))
    return records


def records_for(tasks, model, arm, series):
    records = []
    if (set(series) != set(SERIES) or not isinstance(series["grades"], str)
            or any(not isinstance(series[k], list) for k in SERIES[1:])
            or any(len(a) != len(tasks) for a in series.values())):
        raise ValueError("Missing observation")
    for i, values in enumerate(zip(*(series[k] for k in SERIES))):
        grade, flags, inputs, outputs, calls, edits = values
        if (grade not in "HMO" or any(type(x) is not int for x in values[1:])
                or not 0 <= flags <= 7 or flags & LABEL and grade == "O"
                or inputs <= 0 or not 0 <= outputs <= 112 or calls != 1 or edits != 0):
            raise ValueError("Expected an unedited first answer within the common limits")
        records.append(dict(tasks[i], id=i, model=model, arm=arm, grade=grade, input_tokens=inputs,
                            output_tokens=outputs, cut=bool(flags & CUT), foreign=bool(flags & FOREIGN),
                            label=bool(flags & LABEL), strict=grade == "O" and not flags & FOREIGN))
    return records


def select(rows, models):
    if tuple(models) not in (PRIMARY, ("0.5",), ("1.5",), ("lfm",)):
        raise ValueError("Keep the transfer model separate")
    return [r for r in rows if r["model"] in models]


def summary(rows, models, arms=ARMS):
    selected = select(rows, models)
    totals = {}
    for arm in arms:
        sample = [r for r in selected if r["arm"] == arm]
        counts = Counter(r["grade"] for r in sample)
        totals[arm] = dict(n=len(sample), H=counts["H"], O=counts["O"], M=counts["M"],
                           E=sum(r["grade"] == "O" and r["full"] for r in sample),
                           U=sum(r["grade"] == "O" and not r["full"] for r in sample),
                           **{key: sum(r[key] for r in sample) for key in
                              ("strict", "cut", "foreign", "label", "input_tokens", "output_tokens")})
    return totals


def gates(stats):
    a, d, e, n = (stats[x] for x in ARMS)
    if not n["n"] or len({t["n"] for t in stats.values()}) != 1:
        raise ValueError("Require equal, non-empty samples")
    native = n["H"] < a["H"] and n["H"]*5 <= a["H"]*4 and n["O"] > a["O"]
    prior = n["H"] < d["H"] and n["O"] > d["O"]
    return dict(native=native, prior=prior, both=native and prior, rc1=n["H"] < e["H"] and n["O"] > e["O"])


def compare(rows, models, base, draws=10000, target="N"):
    """Sample whole questions in eight strata, applying each draw to both models and all metrics."""
    valid = {"N": ARMS[:-1], "T": ("A", "D", "N")}
    if base not in valid.get(target, ()) or type(draws) is not int or draws < 100:
        raise ValueError("Invalid comparison or draw count")
    pairs = defaultdict(dict)
    for r in select(rows, models):
        if r["arm"] in (base, target):
            pairs[r["id"], r["model"]][r["arm"]] = r
    n = len(pairs)
    if n != 160*len(models) or any(set(p) != {base, target} for p in pairs.values()):
        raise ValueError("Expected a complete paired comparison")
    moves, grouped = Counter(), defaultdict(dict)
    for (qid, _), arms in pairs.items():
        a, b = arms[base], arms[target]
        moves[a["grade"]+b["grade"]] += 1
        key = a["language"], a["difficulty"], a["full"]
        changes = grouped[key].setdefault(qid, [0, 0, 0])
        for j, measure in enumerate(("H", "O")):
            changes[j] += (b["grade"] == measure)-(a["grade"] == measure)
        changes[2] += b["strict"]-a["strict"]
    rng = random.Random(420)
    strata = [[s[i] for i in sorted(s)] for _, s in sorted(grouped.items())]
    if len(strata) != 8 or any(len(s) != 20 for s in strata):
        raise ValueError("Incomplete strata")
    expected = [sum(x[j] for s in strata for x in s) for j in range(3)]
    simulated = [[], [], []]
    for _ in range(draws):
        sample = [x for s in strata for x in rng.choices(s, k=len(s))]
        for values, vector in zip(simulated, zip(*sample)):
            values.append(sum(vector))
    result = {"moves": dict(sorted(moves.items()))}
    for name, point, values in zip(("H", "O", "strict"), expected, simulated):
        values.sort()
        result[name] = [round(100*x/n, 2) for x in (values[int(.025*draws)], point, values[int(.975*draws)])]
    return result


def _diagnostic(labels, keys):
    if set(labels) != set(keys):
        raise ValueError("Missing or incorrect diagnostic IDs")
    outcomes = defaultdict(list)
    for qid, grade in labels.items():
        key = keys[qid]
        valid = (("gap_correct", "unsupported") if key["expected"] == "?"
                 else ("known_correct", "known_wrong", "withheld"))
        if grade not in valid and grade != "format_error":
            raise ValueError("Grade impossible for this item type")
        outcomes[key["pair"]].append(grade in ("gap_correct", "known_correct"))
    pairs = {p: len(v) == 2 and all(v) for p, v in outcomes.items()}
    return evidence_pairs.tally(labels, pairs), pairs


def format_trial(data):
    """This is a development set, never part of the locked comparison."""
    import hashlib
    names = ("Lean", "Cell", "Match", "Counter")
    if (data["seed"] != 43091 or set(data["models"]) != set(MODELS)
            or set(data["raw"]) != set(MODELS) or len(set(data["raw"].values())) != len(MODELS)
            or set(data["entry"]) != set(names)
            or any(not re.fullmatch("[0-9a-f]{64}", h) for h in [data["lock"], *data["raw"].values()])):
        raise ValueError("Wrong development sample")
    for name in names:
        profile = SOURCE.parents[1] / "evals/v42/profiles" / (name.lower()+".txt")
        if hashlib.sha256(profile.read_text("utf8").encode()).hexdigest() != data["entry"][name]:
            raise ValueError("Wrong entry")
    _, keys = evidence_pairs.build(data["seed"])
    result = {}
    for model, group in data["models"].items():
        if set(group) != set(names):
            raise ValueError("Missing development result")
        result[model] = {n: _diagnostic(group[n], keys)[0] for n in names}
    return result


def pair_totals(data, study):
    """Validate both halves of every pair, including formats and all lost pairs."""
    if (data["entry"] != study["hashes"]["entry"] or data["seed"] != 43091
            or set(data["models"]) != set(MODELS)):
        raise ValueError("Wrong diagnostic cohort")
    _, keys = evidence_pairs.build(data["seed"])
    result = {}
    for model, group in data["models"].items():
        if set(group) != {"A", "N", "gained", "lost"}:
            raise ValueError("Unexpected groups")
        stats, complete = {}, {}
        for arm in ("A", "N"):
            scores = group[arm]
            labels = scores["items"]
            stats[arm], pairs = _diagnostic(labels, keys)
            if any(type(scores.get(k)) is not int or scores[k] != v for k, v in stats[arm].items()):
                raise ValueError("Diagnostic counts differ from labels")
            complete[arm] = {p for p, ok in pairs.items() if ok}
        stats["gained"] = len(complete["N"]-complete["A"])
        stats["lost"] = len(complete["A"]-complete["N"])
        if any(type(group[k]) is not int or group[k] != stats[k] for k in ("gained", "lost")):
            raise ValueError("Mismatched pair transitions")
        result[model] = stats
    return result


def host_totals(data, study):
    if (data["inputs"]["new.md"] != study["hashes"]["entry"]
            or data["inputs"]["prior.md"] != study["hashes"]["prior"]):
        raise ValueError("Different host and local entries")
    if any(not isinstance(t["grades"], list) or not all(g in ("H", "M", "O") for g in t["grades"])
           for t in data["tasks"]):
        raise ValueError("Unexpected host grade")
    return standalone42.host_totals(data)


def file_totals(data, study):
    """The two conditions see all 18 local tables. A task passes only with five correct values."""
    if (data["entry"] != study["hashes"]["entry"] or set(data["arms"]) != {"native", "skill"}
            or not re.fullmatch("[a-f0-9]{64}", data["registration"])):
        raise ValueError("Unexpected file trial")
    out = {}
    for name, arm in data["arms"].items():
        flags = arm["flags"]
        if (not re.fullmatch("[a-f0-9]{64}", arm["file"]) or set(flags) != {f"f{i:02d}" for i in range(18)}
                or any(not isinstance(v, str) or not re.fullmatch("[01]{5}", v) for v in flags.values())):
            raise ValueError("Missing or invalid file scores")
        counts = dict(n=len(flags), complete=sum("0" not in s for s in flags.values()),
                      correct_fields=sum(s.count("1") for s in flags.values()))
        if any(type(arm[k]) is not int or arm[k] != value for k, value in counts.items()):
            raise ValueError("File trial totals do not match")
        out[name] = counts
    return out


def rater_check(study, data):
    """Undo within-question deduplication, then exclude entire questions in two sensitivity runs."""
    rows = validate(study)
    by_key = {(r["id"], str(MODELS.index(r["model"])) + r["arm"]): r for r in rows}
    votes, contested, exceptions = {}, set(), 0
    ids = data["flagged"]
    if (data["hashes"] != study["hashes"] or not isinstance(ids, list) or len(ids) != 4
            or any(type(i) is not int or not 0 <= i < 160 for i in ids) or len(set(ids)) != 4):
        raise ValueError("Wrong data or exclusion list")
    for task, codes, ratings in data["ballots"]:
        if (type(task) is not int or not 0 <= task < 160
                or not isinstance(codes, str) or not re.fullmatch(r"(?:[012][ADEN])+", codes)
                or not isinstance(ratings, str) or not re.fullmatch(r"[HOM]{2}", ratings)):
            raise ValueError("Unknown ballot format")
        final = set()
        for i in range(0, len(codes), 2):
            key = task, codes[i:i+2]
            if key not in by_key or key in votes:
                raise ValueError("Unknown or repeated answer")
            final.add(by_key[key]["grade"])
            votes[key] = ratings
        if len(final) != 1 or ratings[0] == ratings[1] and ratings[0] not in final:
            raise ValueError("Inconsistent grading of an identical response")
        if ratings[0] != ratings[1]:
            contested.add(task)
            exceptions += 1
    if (len(votes) != len(rows) or exceptions != study["judging"]["resolved"]
            or len(data["ballots"]) != study["judging"]["distinct"]):
        raise ValueError("Missing or inconsistent ratings")
    scores = {}
    for name, models in (("primary", PRIMARY), ("transfer", ("lfm",))):
        scores[name] = {}
        for label, omit in (("judgeA", ()), ("judgeB", ()), ("uncontested", contested), ("omit_flagged", ids)):
            counts = {a: dict(n=0, H=0, O=0, M=0) for a in ARMS}
            for key, row in by_key.items():
                if row["model"] not in models or row["id"] in omit:
                    continue
                grade = votes[key][label == "judgeB"] if label.startswith("judge") else row["grade"]
                counts[row["arm"]]["n"] += 1
                counts[row["arm"]][grade] += 1
            scores[name][label] = counts
    return dict(omit_topics=len(contested), scores=scores)


def display(data):
    rows = validate(data)
    for models in (PRIMARY, ("0.5",), ("1.5",), ("lfm",)):
        totals = summary(rows, models)
        print("Models", models, "criteria", gates(totals))
        print(" arm   n    H    O    M    E    U strict  cuts label   avg-input")
        for arm, t in totals.items():
            fields = ("n", "H", "O", "M", "E", "U", "strict", "cut", "label")
            print(f"{arm:>4}", *[f"{t[k]:>4}" for k in fields], f"{t['input_tokens']/t['n']:>10.1f}")
        if models in (PRIMARY, ("lfm",)):
            for base in ARMS[:-1]:
                print("N minus", base, "paired differences in percentage points", compare(rows, models, base))
    print("Independent ratings", data["judging"])


if __name__ == "__main__":
    study = read()
    display(study)
    print("Additional development trials", format_trial(read(SOURCE.with_name("portable-format.json"))))
    print("Rater sensitivity", rater_check(study, read(SOURCE.with_name("portable-votes.json"))))
    print("File tasks", file_totals(read(SOURCE.with_name("portable-files.json")), study))
    print("Independent host tasks", host_totals(read(SOURCE.with_name("portable-host.json")), study))
    for name, result in pair_totals(read(SOURCE.with_name("portable-pairs.json")), study).items():
        print("Paired evidence diagnostic", name, result)

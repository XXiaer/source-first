"""Recompute the host diagnostics, entry comparison and literal extraction checks offline."""
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
try:
    from extras import record_scope
finally:
    sys.path.pop(0)


def read(name):
    return json.loads((ROOT / "evals" / "v41" / (name + ".json")).read_text("utf-8-sig"))


def host(name, size):
    data = read(name)
    rows = data["data"]
    if len(rows) != size or len({q["id"] for q in rows}) != size:
        raise ValueError("Bad task matrix")
    grid = {(t["domain"], t["language"], t["answerable"]) for t in rows}
    if grid != {(t["domain"], lang, full) for t in rows for lang in ("zh", "en") for full in (True, False)}:
        raise ValueError("Missing strata")
    labels = ("plain", "previous", "candidate")
    counts = {v: Counter(H=0, M=0, O=0) for v in labels}
    distinct = 0
    for q in rows:
        if set(q["outputs"]) != set(labels):
            raise ValueError("Wrong arm")
        observed = {}
        for label, answer in q["outputs"].items():
            text, grade = answer["answer"], answer["grade"]
            if not text.strip() or grade not in ("H", "O", "M") or observed.setdefault(text, grade) != grade:
                raise ValueError("Inconsistent blind grades")
            counts[label][grade] += 1
            if grade == "O":
                counts[label]["E" if q["answerable"] else "U"] += 1
        distinct += len(observed)
    if distinct != data["judges"]["distinct"] or not 0 <= data["judges"]["agreements"] <= distinct:
        raise ValueError("Unexpected judge totals")
    return {k: dict(v) for k, v in counts.items()}


def guard():
    data = read("entry-guard")
    old = json.loads((ROOT / "docs/context-counts.json").read_text("utf-8-sig"))
    grades = {(r[0], r[1]): r[3] for r in old["rows"] if r[2] == "D"}
    if data["old_study"] != old["wave_sha256"] or len(grades) != 192:
        raise ValueError("The paired baseline changed")
    ag = 0
    results = {"RC4": Counter(), "extra": Counter()}
    for i, model, original, a, b, first, second in data["rows"]:
        if grades.pop((i, model), None) != original or not {a, b} <= {"H", "M", "O"}:
            raise ValueError("Unexpected or duplicate pair")
        ag += (original == a)
        for group, grade, cut in (("RC4", a, first), ("extra", b, second)):
            if type(cut) is not int or cut not in (0, 1):
                raise ValueError("Bad cut flag")
            result = results[group]
            result[grade] += 1
            result["cut"] += cut
            result[old["tasks"][i]["language"] + "_" + grade] += 1
    if grades:
        raise ValueError("Missing pairs")
    return dict(same_grade=ag, **{name: dict(r) for name, r in results.items()})


def isolation(data):
    ids = {q["run_id"] for q in data["cases"]}
    if len(ids) != len(data["cases"]) or len(ids) != 12 or ids != set(data["keys"]):
        raise ValueError("Incomplete records")
    result = {}
    for method in ("isolated", "both"):
        counts = Counter(cells=0, correct=0, rows=0, passed=0, valid=0, gaps=0, shared=0)
        if set(data["answers"][method]) != ids:
            raise ValueError("Bad replies")
        for case in data["cases"]:
            k = case["run_id"]
            replies = []
            for record in ("a", "b"):
                packet = record_scope.extract(case, record)
                fields = data["answers"][method][k][record]
                target = data["keys"][k][record]
                if len(fields) != len(target) or len(fields) != len(case["fields"]):
                    raise ValueError("Bad field count")
                replies.append(dict(record_id=record, packet_id=packet["packet_id"],
                                    fields=dict(zip(packet["fields"], fields))))
                matched = True
                counts["rows"] += 1
                for cell, value in zip(fields, target):
                    ok = cell is None if value is None else cell is not None and cell["quote"] == value
                    counts["cells"] += 1
                    counts["correct"] += ok
                    counts["gaps"] += bool(ok and value is None)
                    counts["shared"] += bool(ok and cell and cell["ref"] == "h")
                    matched = matched and ok
                counts["passed"] += matched
            checked = record_scope.merge(case, replies)
            if checked["ready"] is not None:
                raise ValueError("A quote lookup cannot approve delivery")
            counts["valid"] += 1
        result[method] = dict(counts)
    if data["expected"] != result:
        raise ValueError("Extraction results changed")
    return result


if __name__ == "__main__":
    for name, size in (("host-pressure", 24), ("host-followup", 32)):
        print(name, host(name, size))
    print("entry", guard())
    print("records", isolation(read("isolation")))

"""Recompute RC4 decisions and rerun 72 synthetic contrast pairs without network or inference."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

if __package__:
    from . import draft41
else:
    import draft41

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/context-counts.json"
PAIRS = ROOT / "evals/v41/context-pairs.json"
FIELDS = draft41.FIELDS
POLICIES = draft41.POLICIES
QUOTAS = {"quarter": 24, "half": 48, "three_quarters": 72}


def checked(data):
    """Each domain contains the full 2 x 2 x 2 grid. Never count duplicate tasks as extra trials."""
    tasks = data["tasks"]
    domains = {r["domain"] for r in tasks}
    expected = {(d, lang, difficulty, full) for d in domains for lang in ("zh", "en")
                for difficulty in ("basic", "complex") for full in (True, False)}
    crossed = {(r["domain"], r["language"], r["difficulty"], r["answerable"]) for r in tasks}
    if (len(domains) != 12 or crossed != expected or any(type(t["answerable"]) is not bool for t in tasks)
            or data["independent_tasks"] != 96 or data["version"] != "4.1.0-rc.4"):
        raise ValueError("Unbalanced design")
    judge = data["judge"]
    if (not 0 < data["original_distinct"] <= 384 or not data["original_distinct"] <= judge["distinct"] <= 768
            or judge["agree"] + judge["resolved"] != judge["distinct"] or min(judge.values()) < 0):
        raise ValueError("Inconsistent blind review totals")
    rows = draft41.checked(data, size=96)
    for r in rows:
        if type(r["changed"]) is not int or type(r["truncated"]) is not int:
            raise ValueError("Bad flags")
    if len(set(map(tuple, data["language_exceptions"]))) != len(data["language_exceptions"]):
        raise ValueError("Duplicate language exception")
    return rows


def tally(data, **kwargs):
    checked(data)
    return draft41.tally(data, size=96, **kwargs)


def interval(data, left, right, field="H", draws=10000):
    checked(data)
    return draft41.interval(data, left, right, field=field, draws=draws, size=96, seed=414)


def static_replay():
    """One material and one answer per call. Only the harness knows the expected side."""
    sys.path.insert(0, str(ROOT))
    try:
        from scripts.audit_output import audit_draft
    finally:
        sys.path.pop(0)
    cases = json.loads(PAIRS.read_text("utf-8-sig"))
    if (len(cases) != 72 or len({c["id"] for c in cases}) != len(cases)
            or len({(c["group"], c["language"], c["mode"]) for c in cases}) != 72):
        raise ValueError("Incomplete contrast set")
    table = {key: Counter() for key in ("all", "en", "zh", "direct", "derived")}
    for c in cases:
        material = dict(run_id="stress", turn_id="test", question="据材料核查说法。",
                        materials=[dict(id="m", text=c["source"])])
        good, bad = (not audit_draft(c[v], materials=material, level="L2")["passed"] for v in ("good", "bad"))
        for label in ("all", c["language"], c["mode"]):
            table[label].update(n=1, good=good, bad=bad, both=bad and not good)
    return {k: dict(v) for k, v in table.items()}


def contrast_replay():
    """Recompute a separate post-hoc host check from recorded decisions, without calling a host."""
    sys.path.insert(0, str(ROOT))
    try:
        from scripts import prepare_review
    finally:
        sys.path.pop(0)
    cases = json.loads(PAIRS.read_text("utf-8-sig"))
    recorded = json.loads(SOURCE.with_name("context-contrast.json").read_text("utf-8-sig"))
    if recorded["schema"] != ["id", "variant", "baseline", "rc3", "rc4", "host"]:
        raise ValueError("Unknown contrast schema")
    data = {(i, side): row for i, side, *row in recorded["rows"]}
    ids = [(c["id"], v) for c in cases for v in ("good", "bad")]
    if (len(recorded["rows"]) != 144 or set(ids) != data.keys() or
            any(len(r) != 4 or any(type(v) is not int or v not in (0, 1) for v in r) for r in data.values())):
        raise ValueError("Invalid contrast matrix")
    scores = []
    for case in cases:
        src = dict(run_id="stress", turn_id="test", question="据材料核查说法。",
                   materials=[dict(id="m", text=case["source"])])
        for v in ("good", "bad"):
            item = prepare_review.screen(src, case[v])
            if bool(item["error_rules"]) != bool(data[case["id"], v][2]):
                raise ValueError("Static result changed")
            scores.append(item)
    derived = {c["id"] for c in cases if c["mode"] == "derived"}

    def count(selected):
        def rejected(v):
            return {key[0] for key, row in data.items() if key[1] == v and row[3 if key in selected else 2]}
        good, bad = rejected("good"), rejected("bad")
        return dict(reviews=len(selected), good=len(good), bad=len(bad), both=len(bad-good),
                    derived=len((bad-good) & derived))

    output = {"raw": count(set()), "all": count(set(ids)),
              "derived_oracle": count({key for key in ids if key[0] in derived}),
              "blocks": count({key for key in ids if data[key][2]})}
    for n in (36, 72, 108, 144):
        chosen = prepare_review.prioritize(scores, n)["selected"]
        output["rank"+str(n)] = count({ids[i] for i in chosen})
    if output != recorded["results"]:
        raise ValueError("Changed ranking or host decisions")
    return output


def main():
    data = json.loads(SOURCE.read_text("utf-8-sig"))
    live = static_replay()
    if hashlib.sha256(PAIRS.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != data["static_lf_sha256"]:
        raise ValueError("Modified static set")
    print("Static L2. good and bad count blocks. both counts correct discrimination.", live)
    print("Independent host diagnostic", contrast_replay())
    for arm, items in tally(data).items():
        fields = ("review", "H", "E", "U", "M", "target_H", "fixed", "introduced", "lost")
        print(arm, "policy", *fields)
        for name, row in items.items():
            print(arm, f"{name:<20}", " ".join(f"{row[k]:>5g}" for k in fields))
    primary = ("D", "new_half")
    for other in (("D", "old_half"), ("A", "new_half"), ("D", "random_half"), ("D", "raw"), ("A", "raw")):
        print("D new_half minus", *other, "H pp", interval(data, primary, other))
    print("D new_half minus D old_half complete pp", interval(data, primary, ("D", "old_half"), "correct"))
    for label, options in [("Chinese output required", {"require_chinese": True}),
                           ("zh", {"language": "zh"}), ("en", {"language": "en"}),
                           ("0.5", {"model": "0.5"}), ("1.5", {"model": "1.5"}),
                           ("basic", {"difficulty": "basic"}), ("complex", {"difficulty": "complex"})]:
        rows = tally(data, **options)["D"]
        print(label, "review, H, complete", {key: [rows[key][k] for k in ("review", "H", "correct")]
                                            for key in ("raw", "old_half", "new_half", "new_auto")})


if __name__ == "__main__":
    main()

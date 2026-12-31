"""Recompute compact-prompt screening on previously opened questions."""
from collections import Counter
import hashlib
import re

if __package__:
    from . import portable
else:
    import portable


LABELS = ("Plain", "Reader", "Dual", "Map")
SOURCE = portable.SOURCE.with_name("short-prompts-counts.json")
PROFILES = portable.SOURCE.parents[1] / "evals/v42/profiles"


def prompt(name):
    return (PROFILES/(name.lower()+".txt")).read_text("utf8")


def entries():
    return {n: hashlib.sha256(prompt(n).encode()).hexdigest() for n in LABELS}


def report(data, study):
    portable.validate(study)
    models = portable.PRIMARY
    chosen = data["items"]
    if (data["prior"] != study["hashes"]["study"] or data["entries"] != entries()
            or set(data["scores"]) != set(models) or set(data["raw"]) != set(models)
            or any(not isinstance(v, str) or not re.fullmatch("[0-9a-f]{64}", v)
                   for v in [data["lock"], *data["raw"].values()])
            or len(set(data["raw"].values())) != len(models)):
        raise ValueError("Unexpected entries or archived model set")
    if (len(chosen) != 64 or any(type(i) is not int or not 0 <= i < 160 for i in chosen)
            or len(set(chosen)) != 64):
        raise ValueError("Expected 64 distinct question indices")
    strata = Counter((r["language"], r["difficulty"], r["full"]) for r in (study["tasks"][i] for i in chosen))
    if len(strata) != 8 or set(strata.values()) != {8}:
        raise ValueError("Missing or unbalanced strata")
    tables, shared = {}, 0
    for model in models:
        group = data["scores"][model]
        if set(group) != set(LABELS):
            raise ValueError("Missing or extra prompt variant")
        native = study["runs"][model]["A"]["grades"]
        summaries = {"A": Counter(native[i] for i in chosen)}
        for name, arm in group.items():
            if (set(arm) != {"grades", "shared"}
                    or not isinstance(arm["grades"], str) or not re.fullmatch("[HOM]{64}", arm["grades"])
                    or not isinstance(arm["shared"], str) or not re.fullmatch("[01]{64}", arm["shared"])):
                raise ValueError("Unexpected or missing grade")
            summaries[name] = Counter(arm["grades"])
            shared += arm["shared"].count("1")
        tables[model] = {arm: {k: c[k] for k in "HOM"} for arm, c in summaries.items()}
    total = {a: {k: sum(tables[m][a][k] for m in models) for k in "HOM"} for a in ("A",) + LABELS}
    tables["both"] = total
    eligible = [a for a in LABELS if total[a]["H"] < total["A"]["H"] and total[a]["O"] > total["A"]["O"]
                and all(r[a]["H"] <= r["A"]["H"] and r[a]["O"] >= r["A"]["O"] for r in tables.values())]
    eligible.sort(key=lambda name: (total[name]["H"], -total[name]["O"], len(prompt(name))))
    return dict(scores=tables, eligible=eligible, shared=shared)


if __name__ == "__main__":
    print(report(portable.read(SOURCE), portable.read()))

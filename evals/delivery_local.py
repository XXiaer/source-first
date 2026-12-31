"""An exploratory extra arm on previously opened questions. No baseline regeneration."""
import hashlib
import re

if __package__:
    from . import portable
else:
    import portable


SOURCE = portable.SOURCE.with_name("delivery-local-counts.json")
PROFILE = SOURCE.parents[1] / "evals/v42/profiles/delivery.txt"
ARMS = ("A", "D", "N", "T")


def validate(data, original):
    old = portable.validate(original)
    if (data["prior"] != original["hashes"]["study"]
            or set(data["runs"]) != set(portable.MODELS) or set(data["raw"]) != set(portable.MODELS)
            or len(set(data["raw"].values())) != len(portable.MODELS)
            or any(not re.fullmatch("[a-f0-9]{64}", v) for v in [*data["raw"].values(), data["registration"]])
            or data["entry"] != hashlib.sha256(PROFILE.read_text("utf8").encode()).hexdigest()):
        raise ValueError("Changed trial, model or entry")
    anchors = data["anchors"]
    if (any(not re.fullmatch("[HOM]{2}", k) or type(v) is not int or v < 0 for k, v in anchors.items())
            or sum(anchors.values()) != 40):
        raise ValueError("Expected 40 masked repeats")
    rows = [r for r in old if r["arm"] in ARMS]
    unseen = [0]*160
    for model, series in data["runs"].items():
        kept = series["reused"]
        if not isinstance(kept, list) or len(kept) != 160 or any(type(x) is not bool for x in kept):
            raise ValueError("Missing judgment source")
        fresh = portable.records_for(original["tasks"], model, "T", {k: v for k, v in series.items() if k != "reused"})
        for i, row in enumerate(fresh):
            if kept[i]:
                if row["grade"] not in {a["grades"][i] for g in original["runs"].values() for a in g.values()}:
                    raise ValueError("A reused grade was absent from the archived question")
            else:
                unseen[i] += 1
        rows.extend(fresh)
    votes = data["judging"]
    if (set(votes) != {"distinct", "agree", "resolved"}
            or any(type(v) is not int or v < 0 for v in votes.values())
            or votes["distinct"] != votes["agree"]+votes["resolved"]
            or not 40+sum(n > 0 for n in unseen) <= votes["distinct"] <= 40+sum(unseen)):
        raise ValueError("Inconsistent new votes or missing anchors")
    return rows


def report(data, original, draws=10000):
    rows = validate(data, original)
    out = dict(reused=sum(sum(group["reused"]) for group in data["runs"].values()),
               anchor_match=sum(v for k, v in data["anchors"].items() if k[0] == k[1]))
    for name, models in (("primary", portable.PRIMARY), ("lfm", ("lfm",)), ("0.5", ("0.5",)), ("1.5", ("1.5",))):
        table = portable.summary(rows, models, ARMS)
        comparison = {a: portable.compare(rows, models, a, draws, target="T") for a in ARMS[:-1]
                      if name in ("primary", "lfm")}
        out[name] = dict(total=table, paired=comparison)
    return out


if __name__ == "__main__":
    stats = report(portable.read(SOURCE), portable.read())
    for group, values in stats.items():
        print(group, values)

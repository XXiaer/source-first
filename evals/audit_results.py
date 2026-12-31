"""Retrospective static diagnostics. No generated text, grading, training or answer changes."""
import re

if __package__:
    from . import portable
else:
    import portable


REVISIONS = ("baseline", "first", "second", "final")
SOURCE = portable.SOURCE.with_name("portable-audit.json")


def bits(value, size):
    if not isinstance(value, str) or len(value) != size or set(value) - {"0", "1"}:
        raise ValueError("Expected a complete binary block of audit flags")
    return value


def contrasts(group):
    """The first variant is correct. The second contains one error. Controls are all correct."""
    if set(group) != {"paired", "control"}:
        raise ValueError("Missing the good/bad controls or valid variants")
    paired = bits(group["paired"], 128)
    controls = bits(group["control"], 64)
    good, bad = paired[::2], paired[1::2]
    return dict(both=sum(g == "0" and b == "1" for g, b in zip(good, bad)),
                blocked=bad.count("1"), false=good.count("1"), control_false=controls.count("1"))


def screen(rows, flags):
    if set(flags) != set(portable.MODELS):
        raise ValueError("Incomplete model list")
    expected = set()
    out = {}
    for model, group in flags.items():
        if set(group) != set(portable.ARMS):
            raise ValueError("Incomplete arms")
        out[model] = {label: [0, 0] for label in "HOM"}
        for arm, block in group.items():
            bits(block, 160)
            expected.update((model, arm, i) for i in range(160))
    for row in rows:
        m, a, i, g = (row[f] for f in ("model", "arm", "id", "grade"))
        if type(i) is not int or (m, a, i) not in expected or g not in out[m]:
            raise ValueError("Invalid or duplicated label")
        expected.remove((m, a, i))
        out[m][g][0] += int(flags[m][a][i])
        out[m][g][1] += 1
    if expected:
        raise ValueError("Missing grades")
    return out


def report(data, study):
    rows = portable.validate(study)
    if data["hashes"] != study["hashes"] or set(data["flags"]) != set(REVISIONS):
        raise ValueError("Expected all four snapshots and the same original study")
    if len(data["series"]) != 3:
        raise ValueError("Expected all three sets of stress probes")
    stages = []
    for name, series in zip(REVISIONS[1:], data["series"]):
        if (series["revision"] != name or not re.fullmatch("[0-9a-f]{64}", series["lock"])
                or set(series["flags"]) != {"baseline", "current"}):
            raise ValueError("Invalid order or missing component version")
        stages.append({tag: contrasts(group) for tag, group in series["flags"].items()})
    if len({s["lock"] for s in data["series"]}) != 3:
        raise ValueError("Duplicated stage")
    return dict(probes=stages, generated={tag: screen(rows, data["flags"][tag]) for tag in REVISIONS})


if __name__ == "__main__":
    results = report(portable.read(SOURCE), portable.read())
    for label, table in zip(REVISIONS[1:], results["probes"]):
        print("Stress probes", label, table)
    for label, table in results["generated"].items():
        print("Fixed answers [blocked, number graded]", label, table)

"""Compare two complete sets of first answers. No model calls, rewrites or excerpts."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

if __package__:
    from . import direct_cases as cases
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import direct_cases as cases


CATEGORIES = ("complete", "wrong_value", "missing", "bad_format")


def compare(before, after):
    left, right = (cases.score(rows) for rows in (before, after))
    keys = cases.key()

    def summary(ids):
        moves = Counter((left["items"][i], right["items"][i]) for i in ids)

        def gain(grade):
            return sum(v for (a, b), v in moves.items() if b == grade and a != grade)

        def loss(grade):
            return sum(v for (a, b), v in moves.items() if a == grade and b != grade)

        return dict(n=len(ids), became_complete=gain("complete"), lost_complete=loss("complete"),
                    complete_change=gain("complete")-loss("complete"),
                    wrong_change=gain("wrong_value")-loss("wrong_value"),
                    missing_change=gain("missing")-loss("missing"),
                    format_change=gain("bad_format")-loss("bad_format"),
                    transitions={a: {b: moves[a, b] for b in CATEGORIES} for a in CATEGORIES})

    result = summary(keys)
    result["by_task"] = {name: summary([i for i, fields in keys.items() if (None in fields.values()) == flag])
                         for name, flag in (("partial", True), ("full", False))}
    for name, scores in (("before", left), ("after", right)):
        result[name] = {k: v for k, v in scores.items() if k != "items"}
    return result


def load(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(2**22 + 1)
    if len(raw) > 2**22:
        raise ValueError("Input exceeds 4 MiB")
    return cases.parse(raw.decode("utf-8-sig"))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("baseline", help="Original replies without the skill")
    cli.add_argument("candidate", help="Original replies with the skill")
    args = cli.parse_args()
    try:
        results = compare(load(args.baseline), load(args.candidate))
        print(json.dumps(results, ensure_ascii=True, indent=2))
    except (OSError, ValueError, RecursionError):
        cli.error("Need two complete JSON reply sets with the same 24 unique IDs.")


if __name__ == "__main__":
    main()

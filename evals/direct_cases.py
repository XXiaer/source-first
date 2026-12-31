"""Local exact-field smoke test. Never sends prompts, generates answers, or repairs text."""
import argparse
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "evals" / "v42"


def invalid(_):
    raise ValueError("Invalid numeric constant")


def unique(items):
    data = dict(items)
    if len(items) != len(data):
        raise ValueError("Duplicate JSON keys")
    return data


def parse(text):
    return json.loads(text, object_pairs_hook=unique, parse_constant=invalid)


def exercises():
    return parse((BANK / "direct-questions.json").read_text("utf-8-sig"))


def key():
    return parse((BANK / "direct-keys.json").read_text("utf-8-sig"))


def equal(actual, target):
    if type(target) in (int, float):
        return type(actual) in (int, float) and (type(actual) is int or math.isfinite(actual)) and actual == target
    return type(actual) is type(target) and actual == target


def score(rows):
    expected = key()
    if (not isinstance(rows, list) or len(rows) != len(expected)
            or any(not isinstance(r, dict) or set(r) != {"id", "reply"} or not isinstance(r["id"], str)
                   or not isinstance(r["reply"], str) for r in rows)
            or {row["id"] for row in rows} != set(expected)):
        raise ValueError("Expected one saved string reply per problem")
    totals = dict(n=len(expected), complete=0, wrong_value=0, missing=0, bad_format=0, filled_unknown=0,
                  disclosed_all_gaps=0, tasks_with_gaps=0, correct_known=0, known_fields=0)
    details = {}
    for raw in rows:
        target = expected[raw["id"]]
        known = {k for k, v in target.items() if v is not None}
        gaps = set(target) - known
        totals["known_fields"] += len(known)
        totals["tasks_with_gaps"] += bool(gaps)
        try:
            obj = parse(raw["reply"])
        except (ValueError, RecursionError):
            obj = None
        if not isinstance(obj, dict) or set(obj) - set(target):
            grade = "bad_format"
        else:
            totals["filled_unknown"] += any(k in obj and obj[k] is not None for k in gaps)
            totals["disclosed_all_gaps"] += bool(gaps) and all(k in obj and obj[k] is None for k in gaps)
            totals["correct_known"] += sum(k in obj and equal(obj[k], target[k]) for k in known)
            if any(val is not None and not equal(val, target[k]) for k, val in obj.items()):
                grade = "wrong_value"
            elif set(target) != set(obj) or any(obj[k] is None for k in known):
                grade = "missing"
            else:
                grade = "complete"
        details[raw["id"]] = grade
        totals[grade] += 1
    return dict(totals, items=details)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="operation", required=True)
    sub.add_parser("questions")
    sub.add_parser("score").add_argument("file", help="Saved reply array, or - for standard input")
    args = cli.parse_args()
    try:
        if args.operation == "questions":
            data = exercises()
        else:
            if args.file == "-":
                raw = sys.stdin.buffer.read(2**22 + 1)
            else:
                with Path(args.file).open("rb") as stream:
                    raw = stream.read(2**22 + 1)
            if len(raw) > 2**22:
                raise ValueError("Input exceeds 4 MiB")
            data = score(parse(raw.decode("utf-8-sig")))
        print(json.dumps(data, ensure_ascii=True, indent=2))
    except (OSError, ValueError, RecursionError):
        cli.error("Invalid input. Supply one original reply per item without duplicate IDs.")


if __name__ == "__main__":
    main()

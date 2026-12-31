"""Read only the requested columns of exact matches in a UTF-8 CSV, TSV or flat JSON array."""
import argparse
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import math
from pathlib import Path
import sys

MAX_BYTES = 8 * 1024 * 1024
MAX_RECORDS = 100000
MAX_COLUMNS = 512
MAX_FIELDS = 64
MAX_RECORD_IDS = 20
MAX_VALUE = 8192


def invalid(_):
    raise ValueError("Unsupported number")


def integer(text):
    if len(text.lstrip("-")) > 256:
        raise ValueError("Oversized JSON integer")
    return int(text)


def number(text):
    """Do not silently round long decimal values, underflow or emit infinity."""
    if len(text) > 256:
        raise ValueError("Oversized JSON decimal")
    value = float(text)
    if not math.isfinite(value) or Decimal(str(value)) != Decimal(text):
        raise ValueError("Use a quoted string for high-precision data")
    return value


def unique(pairs):
    data = dict(pairs)
    if len(pairs) != len(data):
        raise ValueError("Duplicate column names")
    return data


def parse(text):
    return json.loads(text, parse_constant=invalid, parse_int=integer, parse_float=number, object_pairs_hook=unique)


def valid_name(key):
    return isinstance(key, str) and bool(key.strip()) and len(key) <= 256 and scalar(key)


def scalar(value):
    if type(value) in (str, int, bool, float) or value is None:
        if type(value) is float:
            return math.isfinite(value)
        if type(value) is str:
            return "\x00" not in value and not any("\ud800" <= ch <= "\udfff" for ch in value)
        return True
    return False


def records(raw, kind):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES or b"\x00" in raw:
        raise ValueError("Invalid or oversized table")
    source = raw.decode("utf-8-sig")
    if kind == "json":
        rows = parse(source)
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_RECORDS:
            raise ValueError("Expected an array of records")
        columns = set()
        for row in rows:
            if not isinstance(row, dict) or any(not valid_name(k) or not scalar(v) for k, v in row.items()):
                raise ValueError("Expected flat records with named columns")
            columns.update(row)
            if len(columns) > MAX_COLUMNS:
                raise ValueError("Too many columns")
        return columns, iter(rows)
    if kind not in ("csv", "tsv"):
        raise ValueError("File type must be CSV, TSV or JSON")
    reader = csv.reader(io.StringIO(source, newline=""), delimiter="," if kind == "csv" else "\t",
                        strict=True)
    names = next(reader, [])
    if (not 1 <= len(names) <= MAX_COLUMNS or len(set(names)) != len(names)
            or not all(valid_name(k) for k in names)):
        raise ValueError("Malformed table header")

    def unpack():
        for i, values in enumerate(reader, 1):
            if i > MAX_RECORDS or len(values) != len(names):
                raise ValueError("Unexpected record size or count")
            yield dict(zip(names, values))

    return set(names), unpack()

def query(raw, kind, where, fields, missing=()):
    """Return cell values only when every matching record agrees and none is missing."""
    if (not where or len(where) > MAX_FIELDS or not fields or len(fields) > MAX_FIELDS
            or not all(valid_name(f) for f in fields) or len(set(fields)) != len(fields)
            or not all(isinstance(s, str) for s in missing)):
        raise ValueError("Specify distinct output fields and at least one selector")
    markers = set(missing)

    def blank(value):
        return value is None or (isinstance(value, str) and (not value.strip() or value in markers))

    if (any(not valid_name(k) or not scalar(v) or blank(v) for k, v in where)
            or len(dict(where)) != len(where)
            or kind != "json" and any(not isinstance(v, str) for _, v in where)):
        raise ValueError("Duplicate, missing or invalid selector")

    def classify(row):
        # A blank selector makes a possible match only if no other selector rules it out.
        result = True
        for column, expected in where:
            actual = row.get(column)
            if blank(actual):
                result = None
            elif type(actual) is not type(expected) or actual != expected:
                return False
        return result

    values = {f: set() for f in fields}
    examples = {f: [] for f in fields}
    missing_count = {f: 0 for f in fields}
    matches = 0
    unresolved = 0
    uncertain = []
    try:
        columns, rows = records(raw, kind)
        if not set(dict(where)) <= columns:
            raise ValueError("Selector column is missing")
        for i, row in enumerate(rows, 1):
            match = classify(row)
            if match is None:
                unresolved += 1
                if len(uncertain) < MAX_RECORD_IDS:
                    uncertain.append(i)
            if not match:
                continue
            matches += 1
            for field in fields:
                value = row.get(field)
                if blank(value):
                    missing_count[field] += 1
                    continue
                if isinstance(value, str) and len(value) > MAX_VALUE:
                    raise ValueError("Requested cell too large")
                values[field].add((type(value), value))
                if len(examples[field]) < MAX_RECORD_IDS:
                    examples[field].append(i)
    except (csv.Error, InvalidOperation, RecursionError) as exc:
        raise ValueError("Cannot parse complete source") from exc
    results = {}
    for field in fields:
        present = values[field]
        count = missing_count[field]
        if field not in columns:
            status = "absent_column"
        elif not matches:
            status = "no_match"
        elif not present:
            status = "missing"
        elif len(present) > 1:
            status = "conflict"
        elif count:
            status = "partial"
        else:
            status = "recorded"
        item = dict(status=status, distinct=len(present), missing=count, records=examples[field])
        if status == "recorded":
            item["value"] = next(iter(present))[1]
        results[field] = item
    return dict(source_sha256=hashlib.sha256(raw).hexdigest(), matches=matches,
                unresolved_filters=unresolved, uncertain_records=uncertain, fields=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("source", type=Path, help="An existing local .csv, .tsv or .json file")
    parser.add_argument("--where", nargs=2, action="append", default=[], metavar=("FIELD", "TEXT"),
                        help="Exact text filter. Repeat for AND")
    parser.add_argument("--where-json", nargs=2, action="append", default=[], metavar=("FIELD", "SCALAR"),
                        help="Typed numeric or boolean equality for JSON input")
    parser.add_argument("--field", action="append", required=True, help="Column to report. Repeat for more")
    parser.add_argument("--missing", action="append", default=[], help="Additional exact text meaning missing")
    args = parser.parse_args()
    try:
        kind = args.source.suffix.lower().lstrip(".")
        if not args.source.is_file() or kind not in ("json", "csv", "tsv"):
            raise ValueError("Expected a regular table file")
        where = list(args.where)
        for field, text in args.where_json:
            value = parse(text)
            if kind != "json" or type(value) not in (int, float, bool):
                raise ValueError("Invalid typed selector")
            where.append((field, value))
        with args.source.open("rb") as stream:
            raw = stream.read(MAX_BYTES+1)
        result = query(raw, kind, where, args.field, args.missing)
        print(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))
    except (ValueError, OSError, InvalidOperation, RecursionError):
        print("Cannot query this table. Check file type, UTF-8, column names, filters and size limits.",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

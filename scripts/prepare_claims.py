"""Build an unverified v4 packet. Never fill in evidence or attest a result."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

if __package__:
    from . import _claims, _evidence
else:
    import _claims, _evidence


def skeleton(text, run_id, turn_id):
    text = text.replace("\r\n", "\n")
    claims = []
    for line in re.finditer(r"[^\n]+", text):
        if re.match(r"^\s*#{1,6}\s", line[0]):
            continue
        for item in re.finditer(r"[^。！？；]+[。！？；]?", line[0]):
            if not item[0].strip():
                continue
            offset = line.start()
            claims.append(dict(claim_id="c%d" % (len(claims)+1),
                               span=[offset+item.start(), offset+item.end()],
                               kind="fact", subject="", predicate="", evidence_refs=[]))
    return dict(schema_version="4.0", run_id=run_id, turn_id=turn_id,
                draft_revision=_claims.revision(text), used_repairs=0,
                required=[c["claim_id"] for c in claims], claims=claims, observations=[])


def main():
    _evidence.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--turn-id", required=True)
    args = parser.parse_args()
    try:
        text = sys.stdin.read() if args.draft == "-" else Path(args.draft).read_text("utf-8-sig")
        if not all(_claims.ID.fullmatch(x) for x in (args.run_id, args.turn_id)):
            parser.error("Invalid run or turn ID")
        print(json.dumps(skeleton(text, args.run_id, args.turn_id), ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

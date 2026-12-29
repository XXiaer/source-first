"""Source-first command hook. Only the native response goes to stdout."""
import argparse
import json
from pathlib import Path
import sys
import sqlite3

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integrations.common.events import process, outcome, locations


def inspect_task(path, run_id, event, result):
    """Bind one explicitly supplied file to a Codex Stop. Never follow payload paths."""
    if (result["platform"] != "codex" or event.get("hook_event_name") != "Stop"
            or not result.get("revision") or event.get("session_id") != run_id):
        return {"status": "unbound"}
    try:
        if path.is_symlink() or path.resolve(strict=True) != path.absolute() or not path.is_file():
            raise ValueError()
        with path.open("rb") as stream:
            raw = stream.read(1048577)
        if len(raw) > 1048576:
            raise ValueError()
        task = json.loads(raw.decode("utf-8-sig"))
        if (not isinstance(task, dict) or task.get("schema_version") != "4.0"
                or task.get("phase") != "deliver" or task.get("run_id") != run_id
                or task.get("turn_id") != event["turn_id"]
                or task.get("draft_revision") != result["revision"]):
            return {"status": "unbound"}
        from scripts.task_check import evaluate
        report = evaluate(task)
        return {"status": "evaluated", "ready": report["ready"] is True,
                "issue_count": len(report["issues"])}
    except Exception:
        # Never expose file paths, node ids, or validator messages to the host.
        return {"status": "unavailable"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=("codex", "claude-code", "cursor",
                                             "github-copilot", "antigravity", "opencode"))
    parser.add_argument("--used-repairs", type=int, choices=(0, 1, 2), default=0)
    parser.add_argument("--state", type=Path)
    parser.add_argument("--allow-followup", action="store_true")
    parser.add_argument("--inspect", action="store_true", help="Emit diagnostic envelope instead of native JSON")
    parser.add_argument("--task-file", type=Path, help="One explicitly authorized v4 task for offline inspection")
    parser.add_argument("--run-id", help="Expected Codex session for --task-file")
    args = parser.parse_args()
    if args.task_file is not None or args.run_id is not None:
        if not (args.inspect and args.task_file and args.run_id and not args.allow_followup):
            parser.error("Use --task-file with --run-id and --inspect only, without --allow-followup")
    try:
        raw = sys.stdin.buffer.read(1048577)
        if len(raw) > 1048576:
            raise ValueError()
        event = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(event, dict):
            raise ValueError()
    except (ValueError, RecursionError, OSError):
        result = outcome(args.platform, "invalid_event")
    else:
        try:
            result = process(args.platform, event, state=args.state,
                             allow_followup=args.allow_followup, used_repairs=args.used_repairs)
            if args.task_file:
                result["task_check"] = inspect_task(args.task_file, args.run_id, event, result)
        except (sqlite3.Error, OSError):
            result = outcome(args.platform, "state_error")
        except Exception:
            # Do not leak host data through tracebacks. Command hooks may fail open.
            result = outcome(args.platform, "audit_error")
    if not args.inspect:
        print("[source-first]", result["status"], locations(result), file=sys.stderr)
    print(json.dumps(result if args.inspect else result["response"]))


if __name__ == "__main__":
    main()

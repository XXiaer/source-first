"""Offline task checks for source-first. A decision never grants permission."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re
import sys

if __package__:
    from . import source_check, memory_check, risk_router, logic_check, execution_check
    from . import assumption_check, dependency_check as dep
else:
    import source_check, memory_check, risk_router, logic_check, execution_check
    import assumption_check
    import dependency_check as dep


def inspect_node(node, task, refs):
    kind = dep.string(node, "kind")
    if kind in ("requirement", "assumption", "decision"):
        problem = assumption_check.inspect(node, task["phase"])
        if problem or kind == "requirement":
            return problem
        return logic_check.inspect(node, refs)
    if kind == "memory":
        return memory_check.inspect(node, task)
    if kind == "evidence":
        return source_check.inspect(node, task)
    if kind == "action":
        if risk_router.classify(task, [node])[0] == "L4":
            node = dict(node, risk="L4")
        return execution_check.inspect(node, task, refs)
    raise ValueError("Unknown node kind")


def evaluate(task):
    dep.ensure(isinstance(task, dict) and task.get("schema_version") == "4.0", "Expected task 4.0")
    for k in ("run_id", "turn_id", "project"):
        dep.label(task.get(k))
    phase = task.get("phase")
    dep.ensure(phase in ("plan", "act", "deliver"), "Invalid phase")
    if phase == "deliver":
        dep.ensure(re.fullmatch("[0-9a-f]{64}", dep.string(task, "draft_revision")), "Invalid revision")
    dep.ensure(type(task.get("cancelled", False)) is bool, "Invalid cancellation flag")
    if "as_of" in task:
        memory_check.instant(task["as_of"])
    execution_check.validate(task)
    nodes, parents, order, needed = dep.graph(task)
    seen = set()
    for row in nodes.values():
        dep.string(row, "kind")
        if row["kind"] == "action":
            op = dep.string(row, "operation_id")
            dep.ensure(op not in seen, "Duplicate operation")
            seen.add(op)
        for field in ("superseded", "revoked", "irreversible"):
            dep.ensure(type(row.get(field, False)) is bool, "Expected boolean " + field)
        if "risk" in row:
            dep.ensure(row["risk"] in ("L0","L1","L2","L3","L4"), "Unknown risk")
    if phase == "act":
        dep.ensure(any(nodes[k]["kind"] == "action" for k in task["required"]), "Missing action")
    blocked, invalid, issues, questions = set(), [], [], []
    for key in order:
        node = nodes[key]
        problem = inspect_node(node, task, [nodes[x] for x in parents[key]])
        if any(x in blocked for x in parents[key]):
            invalid.append(key)
            problem = ("recheck", "dependency_invalid")
        if problem:
            blocked.add(key)
            if key in needed:
                action, code = problem
                issues.append(dict(id=key, action=action, code=code))
                if action == "ask":
                    q = (dep.string(node, "question") if "question" in node else
                         "是否授权在 {} 对 {} 的 {} 进行 {}？".format(
                             task["project"], node["target"], node["version"], node["verb"])
                         if code == "missing_authorization" else
                         "请确认本次适用的「{}」要求。".format(node.get("key", key)))
                    if q not in questions:
                        questions.append(q)
    priority = ("stop", "correct", "ask", "verify", "complete", "recheck")
    action = next((v for v in priority if any(i["action"] == v for i in issues)), "proceed")
    level, signals = risk_router.classify(task, (nodes[k] for k in needed))
    if task.get("cancelled"):
        return dict(level=level, signals=signals, ready=False, phase=phase, action="stop",
                    issues=[dict(action="stop", code="cancelled")], questions=[],
                    invalidated=order, independent=[])
    return dict(level=level, signals=signals, ready=not issues, action=action, phase=phase, issues=issues, questions=questions,
                invalidated=invalid, independent=sorted(set(nodes)-needed-blocked))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", help="JSON path or - for stdin")
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read() if args.packet == "-" else Path(args.packet).read_bytes()
        result = evaluate(json.loads(raw.decode("utf-8-sig")))
        rc = int(not result["ready"])
    except (ValueError, OSError, RecursionError, TypeError, KeyError) as exc:
        result = dict(ready=False, action="stop", error=str(exc) if type(exc) is ValueError else "Invalid task input")
        rc = 2
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())

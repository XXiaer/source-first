"""Validate a task graph and track invalidations without recursion or I/O."""
from collections import deque
import re

IDENT = re.compile(r"[\w.-]{1,96}")


def ensure(valid, reason):
    if not valid:
        raise ValueError(reason)


def label(value):
    ensure(isinstance(value, str) and IDENT.fullmatch(value), "Invalid ID")
    return value


def string(row, field):
    value = row.get(field)
    ensure(isinstance(value, str) and value.strip(), "Missing text field " + field)
    return value


def identifiers(values):
    ensure(isinstance(values, list), "Expected an ID list")
    result = [label(x) for x in values]
    ensure(len(set(result)) == len(result), "Duplicate reference")
    return result


def graph(task):
    data = task.get("nodes")
    ensure(isinstance(data, list) and 0 < len(data) <= 4096, "Expected 1..4096 nodes")
    nodes, parents = {}, {}
    for row in data:
        ensure(isinstance(row, dict), "Expected object")
        key = label(row.get("id"))
        ensure(key not in nodes, "Duplicate node")
        nodes[key] = row
        parents[key] = identifiers(row.get("depends_on", []))
    children = {k: [] for k in nodes}
    for key, refs in parents.items():
        for ref in refs:
            ensure(ref in nodes, "Missing dependency")
            children[ref].append(key)
    todo = deque(k for k in nodes if not parents[k])
    count = {k: len(refs) for k, refs in parents.items()}
    order = []
    while todo:
        key = todo.popleft()
        order.append(key)
        for child in children[key]:
            count[child] -= 1
            if not count[child]:
                todo.append(child)
    ensure(len(order) == len(nodes), "Dependency cycle")
    required = identifiers(task.get("required"))
    ensure(required and set(required) <= nodes.keys(), "Unknown or empty required set")
    needed = set(required)
    for key in reversed(order):
        if key in needed:
            needed.update(parents[key])
    return nodes, parents, order, needed

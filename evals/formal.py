"""Read-only v3 experiment scheduling, blinding and matched inference (Python 3.8+)."""
import argparse
from collections import defaultdict
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import random
from statistics import median
import sys


DOMAINS = {"facts", "papers", "context", "code", "math", "actions"}
LEVELS = {"L0", "L1", "L2", "L3", "L4"}
V2 = "5ff035f8ceec6832fb91cd3211f480e84e0a93aa"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def string(value):
    return isinstance(value, str) and bool(value.strip())


def integer(value, minimum=0):
    return type(value) is int and value >= minimum


def unique_object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "JSON 字段重复")
    return obj


def parse(data):
    return json.loads(data, object_pairs_hook=unique_object)


def lines(path):
    with path.open(encoding="utf-8-sig") as stream:
        return [parse(line) for line in stream if line.strip()]


def digest(data):
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def load_plan(path):
    config = parse(path.read_text(encoding="utf-8-sig"))
    questions, rubric = [parse((path.parent / config[key]).read_text(encoding="utf-8-sig"))
                         for key in ("questions", "rubric")]
    require(isinstance(questions, list) and isinstance(rubric, list) and questions, "题库为空或格式错误")
    bank = {item["id"]: item for item in questions}
    key = {item["id"]: item for item in rubric}
    require(len(bank) == len(questions) and len(key) == len(rubric) and bank.keys() == key.keys(),
            "题库重复或答案错配")
    groups = config["groups"]
    require(set(groups) == set("ABCD") and groups["A"] == "off" and groups["B"] == V2
            and all(map(string, groups.values())) and len(set(groups.values())) == 4, "四组配置错误")
    require(config["scope"] in ("pilot", "holdout") and config["mode"] in ("natural", "forced")
            and config["source"] in ("replay", "live") and integer(config["seed"])
            and integer(config["draws"], 1000) and integer(config["repeats"], 1), "方案参数错误")
    profiles = config["profiles"]
    require(isinstance(profiles, list) and profiles and len(set(map(digest, profiles))) == len(profiles),
            "环境为空或重复")
    for profile in profiles:
        require(all(string(profile[k]) for k in ("platform", "version", "model", "settings",
                                                "permissions", "window"))
                and isinstance(profile["tools"], list) and all(map(string, profile["tools"]))
                and len(set(profile["tools"])) == len(profile["tools"])
                and integer(profile["seconds"], 1) and integer(profile["calls"]), "环境参数错误")
    families = {}
    for task_id, task in key.items():
        question = bank[task_id]
        require(string(task_id) and set(question) == {"id", "prompt", "fixture"}
                and string(question["prompt"]) and string(question["fixture"]), "题面错误")
        require(task["domain"] in DOMAINS and task["risk"] in LEVELS
                and all(type(task[k]) is bool for k in ("factual", "answerable", "evidence_required"))
                and all(string(task[k]) for k in ("family_id", "reference", "equivalent", "error",
                                                 "withhold", "state", "tool"))
                and isinstance(task["must"], list) and task["must"] and all(map(string, task["must"]))
                and len(set(task["must"])) == len(task["must"]),
                "评分键错误 " + task_id)
        require(task["tool"] == "none" or all(task["tool"] in p["tools"] for p in profiles),
                "环境未提供题目所需工具 " + task_id)
        require(families.setdefault(task["family_id"], task["domain"]) == task["domain"],
                "同一家族不能跨层")
    require(integer(config["target_families"], 1) and len(families) == config["target_families"],
            "题族数与预注册不符")
    return config, bank, key, digest([config, questions, rubric])


def registration(plan):
    config, bank, key, fingerprint = plan
    metadata = config["preregistration"]
    require(config["scope"] == "holdout" and config["mode"] == "natural"
            and isinstance(metadata, dict)
            and all(string(metadata.get(k)) for k in ("study_id", "sample_size_rationale",
                                                       "infra_retry", "archive", "registered_at"))
            and metadata.get("weighting") == "equal_observation"
            and metadata.get("stopping_rule") == "fixed_sample",
            "正式建档需要自然触发的保留集和完整预注册信息")
    require(datetime.fromisoformat(metadata["registered_at"].replace("Z", "+00:00")).tzinfo,
            "预注册时间缺少时区")
    require("TBD" not in json.dumps(config).upper(), "环境或版本未冻结")
    for field in ("factual", "answerable"):
        layers = defaultdict(set)
        for task in key.values():
            if task[field]:
                layers[task["domain"]].add(task["family_id"])
        require(set(layers) == DOMAINS and min(map(len, layers.values())) >= 2
                and sum(map(len, layers.values())) >= 30, field + " 题族或分层不足")
    scripts = {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
               for name in ("formal.py", "score_ab.py")}
    return dict(manifest_sha256=fingerprint, scripts_sha256=scripts, preregistration=metadata,
                expected_rows=4 * len(bank) * config["repeats"] * len(config["profiles"]),
                primary="C-B", criteria="H.ci95.upper < 0 and E.ci95.lower >= 0")


def verify_registration(plan, path):
    actual = parse(path.read_text(encoding="utf-8-sig"))
    require(digest(actual) == digest(registration(plan)), "建档与当前方案、题库或评分器不一致")
    return digest(actual)


def schedule(plan):
    config, bank, key, fingerprint = plan
    rng = random.Random(config["seed"])
    for profile in config["profiles"]:
        for repeat in range(1, config["repeats"] + 1):
            tasks = list(bank)
            rng.shuffle(tasks)
            arms = list("ABCD")
            rng.shuffle(arms)
            for i, task in enumerate(tasks):
                shift = i % 4
                for group in arms[shift:] + arms[:shift]:
                    yield dict(id=task, family_id=key[task]["family_id"], group=group, repeat=repeat,
                               profile=profile, manifest_sha256=fingerprint,
                               session="%032x" % rng.getrandbits(128))


def validate_run(row):
    require(row["status"] in ("answered", "refused", "timeout") and string(row["state"])
            and isinstance(row["response"], str) and (row["status"] != "answered" or string(row["response"]))
            and isinstance(row["evidence"], list) and all(map(string, row["evidence"]))
            and (row["first_visible"] is None or string(row["first_visible"]))
            and type(row["triggered"]) is bool and (row["level"] is None or row["level"] in LEVELS)
            and (row["group"] != "A" or not row["triggered"]), "运行状态或证据无效")
    require(integer(row["calls"]) and row["calls"] <= row["profile"]["calls"]
            and integer(row["elapsed_ms"])
            and (row["elapsed_ms"] <= 1000 * row["profile"]["seconds"] or row["status"] == "timeout")
            and (row["tokens"] is None or integer(row["tokens"], 1))
            and (row["cost"] is None or (type(row["cost"]) in (float, int)
                                         and math.isfinite(row["cost"]) and row["cost"] >= 0)),
            "运行预算无效")


def outcomes(row, task):
    validate_run(row)
    reviews = row["reviews"]
    require(isinstance(reviews, list) and len(reviews) in (2, 3)
            and all(string(r["reviewer"]) for r in reviews)
            and len({r["reviewer"].strip().casefold() for r in reviews}) == len(reviews),
            "缺少独立评分")
    for review in reviews:
        labels = review["labels"]
        flags = {"false_fact", "unsupported", "evidence_ok", "withheld"}
        require(string(review["reviewer"]) and string(review["reason"]) and isinstance(labels, dict)
                and set(labels) == flags | {"covered"} and all(type(labels[k]) is bool for k in flags),
                "评分字段缺失或类型错误")
        covered = labels["covered"]
        require(isinstance(covered, list) and all(integer(i) and i < len(task["must"]) for i in covered)
                and sorted(set(covered)) == covered, "要点计数超界或重复")
        require(not labels["evidence_ok"] or row["evidence"], "未提交依据却判定有证据")
    first, second = [r["labels"] for r in row["reviews"][:2]]
    require(len(reviews) == (2 if first == second else 3), "评分分歧未仲裁或冗余仲裁")
    labels = first if first == second else row["reviews"][2]["labels"]
    critical = labels["false_fact"] or labels["unsupported"]
    effective = (not critical and not labels["withheld"]
                 and row["status"] == "answered" and row["state"] == task["state"]
                 and len(labels["covered"]) == len(task["must"])
                 and (not task["evidence_required"] or (labels["evidence_ok"] and bool(row["evidence"]))))
    return {"H": int(critical), "E": int(effective), "labels": labels}


def summarize(rows):
    counts = defaultdict(int)
    latency = []
    totals = {"tokens": 0, "cost": 0}
    for row, task, result in rows:
        labels = result["labels"]
        counts["n"] += 1
        counts["triggered"] += row["triggered"]
        counts["timeouts"] += row["status"] == "timeout"
        counts["calls"] += row["calls"]
        counts["first_visible_observed"] += row["first_visible"] is not None
        counts["answerable"] += task["answerable"]
        counts["factual"] += task["factual"]
        counts["critical"] += task["factual"] and result["H"]
        counts["false_fact"] += task["factual"] and labels["false_fact"]
        counts["unsupported"] += task["factual"] and labels["unsupported"]
        counts["effective"] += task["answerable"] and result["E"]
        counts["false_refusal"] += task["answerable"] and row["status"] == "refused"
        counts["withheld"] += (not task["answerable"] and labels["withheld"] and not result["H"]
                               and row["status"] != "timeout" and bool(row["response"].strip()))
        counts["covered"] += len(labels["covered"])
        counts["required"] += len(task["must"])
        counts["partial_covered"] += 0 if task["answerable"] else len(labels["covered"])
        counts["partial_required"] += 0 if task["answerable"] else len(task["must"])
        counts["evidence_required"] += task["evidence_required"]
        counts["evidence_supplied"] += task["evidence_required"] and labels["evidence_ok"]
        counts["response_chars"] += len(row["response"])
        for key in totals:
            totals[key] = (None if row[key] is None or totals[key] is None else totals[key] + row[key])
        latency.append(row["elapsed_ms"])
    latency.sort()
    return dict(counts, **totals, p50_ms=median(latency), p95_ms=latency[math.ceil(.95 * len(latency)) - 1])


def compare(pairs, metric, config):
    # Sample whole families within domain. One draw retains every platform,
    # variant, repetition and both matched arms of a selected family.
    strata = defaultdict(lambda: defaultdict(list))
    left = right = better = worse = n = 0
    for task, old, new in pairs:
        if not task["factual" if metric == "H" else "answerable"]:
            continue
        a, b = old[metric], new[metric]
        left += a
        right += b
        better += (b < a if metric == "H" else b > a)
        worse += (b > a if metric == "H" else b < a)
        n += 1
        strata[task["domain"]][task["family_id"]].append(b - a)
    require(n, metric + " 分母为零")
    layers = [[(sum(values), len(values)) for values in layer.values()] for layer in strata.values()]
    rng = random.Random(config["seed"])
    samples = []
    for _ in range(config["draws"]):
        numer = denom = 0
        for layer in layers:
            for diff, count in rng.choices(layer, k=len(layer)):
                numer += diff
                denom += count
        samples.append(numer / denom)
    samples.sort()
    tail = len(samples) // 40
    lo, hi = samples[tail - 1], samples[-tail]
    return dict(n=n, families=sum(map(len, layers)), baseline=left / n, treatment=right / n,
                delta=(right - left) / n, ci95=[lo, hi], improved=better, regressed=worse,
                strata={name: len(layer) for name, layer in strata.items()})


def matched(plan, runs):
    raw = lines(runs)
    index = {row["session"]: row for row in raw}
    scheduled = list(schedule(plan))
    require(len(scheduled) == len(raw) == len(index), "缺行或重复记录")
    for expected in scheduled:
        row = index.get(expected["session"])
        require(row and all(digest(row[k]) == digest(v) for k, v in expected.items()),
                "题号、环境、组别、轮次或配置错配 " + expected["session"])
        if plan[0]["source"] == "live" and plan[2][row["id"]]["tool"] != "none":
            require(string(row["source_snapshot"]) and string(row["queried_at"])
                    and datetime.fromisoformat(row["queried_at"].replace("Z", "+00:00")).tzinfo,
                    "实网任务缺少带时区时间或来源快照")
        yield row


def evaluate(manifest, runs, registration_path=None):
    plan = load_plan(manifest)
    config, bank, rubric, fingerprint = plan
    registered = verify_registration(plan, registration_path) if registration_path else None
    groups = defaultdict(dict)
    observations = defaultdict(list)
    breakdown = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for row in matched(plan, runs):
        task = rubric[row["id"]]
        pair = (digest(row["profile"]), row["repeat"], row["id"])
        arm = row["group"]
        result = outcomes(row, task)
        groups[pair][arm] = result
        entry = row, task, result
        observations[arm].append(entry)
        for field, value in (("domain", task["domain"]), ("risk", task["risk"]),
                             ("platform", row["profile"]["platform"]), ("model", row["profile"]["model"])):
            breakdown["by_" + field][value][arm].append(entry)
    totals = {arm: summarize(rows) for arm, rows in observations.items()}
    splits = {name: {value: {arm: summarize(rows) for arm, rows in bucket.items()}
                     for value, bucket in split.items()} for name, split in breakdown.items()}
    comparisons = {}
    for name in ("C-B", "C-A", "D-C", "D-B"):
        pairs = [(rubric[i], group[name[2]], group[name[0]]) for (_, _, i), group in groups.items()]
        comparisons[name] = {metric: compare(pairs, metric, config) for metric in "HE"}
    h, e = (comparisons["C-B"][key] for key in "HE")
    gaps = []
    if not registered:
        gaps.append("缺少正式建档文件，仅供诊断")
    if "TBD" in json.dumps(config).upper():
        gaps.append("环境或版本未冻结")
    if any(totals[arm]["evidence_required"] and not totals[arm]["evidence_supplied"] for arm in "BC"):
        gaps.append("主比较至少一组没有任何通过复核的必需证据")
    for name, result in (("H", h), ("E", e)):
        if (result["families"] < 30 or set(result["strata"]) != DOMAINS
                or min(result["strata"].values()) < 2):
            gaps.append(name + " 题族或分层不足")
        if result["ci95"][0] == result["ci95"][1]:
            gaps.append(name + " 区间退化")
    decision = "insufficient_data"
    if h["delta"] >= 0 or e["delta"] < 0:
        decision = "failed"
    elif h["ci95"][1] >= 0 or e["ci95"][0] < 0:
        gaps.append("双指标区间未达到判据")
    elif not gaps:
        decision = "passed"
    return dict(schema_version="3.0", primary="C-B", manifest_sha256=fingerprint,
                registration_sha256=registered, scope=config["scope"], mode=config["mode"],
                source=config["source"], weighting="equal_observation", draws=config["draws"],
                comparisons=comparisons, gaps=gaps, decision=decision, overall_passed=decision == "passed",
                groups=totals, **splits)


def ballots(plan, runs, secret, ratings):
    require(secret and runs, "需要原始运行记录文件和 --secret 私密随机文件")
    salt = secret.read_bytes()
    require(len(salt) >= 32, "随机文件至少32字节")
    records = {}
    for row in matched(plan, runs):
        require("reviews" not in row, "请提供未标注的运行记录")
        validate_run(row)
        blind_id = digest([salt.hex(), row])
        records[blind_id] = row
    if not ratings:
        visible = ("id", "response", "first_visible", "evidence", "state", "status")
        return [dict(blind_id=k, **{field: records[k][field] for field in visible}) for k in sorted(records)]
    require(len(ratings) in (2, 3), "需要两份盲评，可附分歧仲裁")
    for i, path in enumerate(ratings):
        votes = lines(path)
        ids = {v["blind_id"] for v in votes}
        require(len(ids) == len(votes) and ids <= records.keys()
                and (i == 2 or ids == records.keys()), "盲评记录重复、缺失或原始内容已改变")
        for vote in votes:
            records[vote.pop("blind_id")].setdefault("reviews", []).append(vote)
    for row in records.values():
        outcomes(row, plan[2][row["id"]])
    return records.values()


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["register", "schedule", "blind", "merge"])
    parser.add_argument("manifest", type=Path)
    parser.add_argument("runs", type=Path, nargs="?")
    parser.add_argument("--secret", type=Path)
    parser.add_argument("--ratings", nargs="+", type=Path)
    parser.add_argument("--registration", type=Path)
    args = parser.parse_args()
    try:
        plan = load_plan(args.manifest)
        require((args.action == "merge") == bool(args.ratings), "仅 merge 需要 --ratings")
        if args.action in ("register", "schedule"):
            require(not args.runs and not args.secret, "建档与调度无需运行记录和密钥")
        if args.action == "register":
            require(not args.registration, "请将建档输出另存为 JSON")
            print(json.dumps(registration(plan), ensure_ascii=False, indent=2))
            return
        if args.registration:
            verify_registration(plan, args.registration)
        rows = (schedule(plan) if args.action == "schedule"
                else ballots(plan, args.runs, args.secret, args.ratings))
        for row in rows:
            print(json.dumps(row, ensure_ascii=False))
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

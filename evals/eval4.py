"""五组配对评测。仅处理本地 JSON / JSONL，绝不调用模型。"""
import argparse
from collections import defaultdict
from datetime import datetime
import hashlib
import hmac
import json
import math
from pathlib import Path
import random
from statistics import median
import sys

if __package__:
    from . import bank4, formal
else:
    import bank4
    import formal

require, string, integer = formal.require, formal.string, formal.integer
digest, lines = formal.digest, formal.lines
V3 = "a94c692beea338bc3c3dc4d83e96c78dd34eec95c7b4a4ba5a570968f57a2bd0"
ARMS = "ABCDE"
LIMITS = (.3, .5, .7, .9)
CONTRASTS = ("D-A", "D-B", "D-C", "B-A", "C-A", "C-B", "E-D", "E-A")


def read(path):
    return formal.parse(path.read_text(encoding="utf-8-sig"))


def fields(obj, names):
    return isinstance(obj, dict) and set(obj) == set(names.split())


def strings(obj, names):
    return all(string(obj.get(name)) for name in names.split())


def time_with_zone(value):
    return string(value) and datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo


def index(items):
    require(isinstance(items, list) and items
            and all(isinstance(t, dict) and string(t.get("id")) for t in items), "题库为空或编号错误")
    result = {t["id"]: t for t in items}
    require(len(result) == len(items), "题号重复")
    return result


def normalized(text):
    return "".join(text.split()).casefold()


def exclude_public(bank, rubric):
    # Also catch renumbered tasks. A manual audit must exclude semantic variants.
    for scope in ("pilot", "candidate"):
        questions, keys = bank4.generate(scope)
        ids = {q["id"] for q in questions}
        prompts = {normalized(q["prompt"]) for q in questions}
        families = {k["family_id"] for k in keys}
        require(all(q["id"] not in ids and normalized(q["prompt"]) not in prompts
                    and rubric[q["id"]]["family_id"] not in families for q in bank.values()),
                "保留集含公开题号、题面或同源题族")


def load_plan(path):
    config = read(path)
    require(fields(config, "schema_version scope preregistration target_families groups mode source "
                   "seed draws repeats profiles questions rubric") and config["schema_version"] == "4.0"
            and config["scope"] in ("pilot", "candidate", "holdout")
            and config["mode"] in ("natural", "manual") and config["source"] in ("replay", "live")
            and integer(config["seed"]) and integer(config["draws"], 1000)
            and integer(config["repeats"], 1) and integer(config["target_families"], 1)
            and strings(config, "questions rubric"), "方案参数错误")
    g = config["groups"]
    require(fields(g, "A B C D E") and strings(g, "A B C D E") and len(set(g.values())) == 5
            and g["A"] == "off" and g["B"] == formal.V2 and g["C"] == V3
            and g["E"].startswith(g["D"] + "+") and string(g["E"][len(g["D"]) + 1:]),
            "五组版本或增强配置错误")
    profiles = config["profiles"]
    require(isinstance(profiles, list) and profiles and len(set(map(digest, profiles))) == len(profiles),
            "缺少环境或环境重复")
    for p in profiles:
        require(fields(p, "platform version model settings permissions tools window seconds calls")
                and strings(p, "platform version model settings permissions window")
                and isinstance(p["tools"], list) and all(map(string, p["tools"]))
                and len(set(p["tools"])) == len(p["tools"])
                and integer(p["seconds"], 1) and integer(p["calls"]), "运行环境无效")
    questions, keys = (read(path.parent / config[k]) for k in ("questions", "rubric"))
    bank, rubric = index(questions), index(keys)
    require(bank.keys() == rubric.keys(), "评分键与题面错配")
    families, seen = {}, set()
    for uid, q in bank.items():
        t = rubric[uid]
        require(fields(q, "id prompt fixture") and strings(q, "prompt fixture"), "题面错误 " + uid)
        identity = normalized(q["prompt"]), q["fixture"].strip()
        require(identity not in seen, "重复题面和材料 " + uid)
        seen.add(identity)
        require(fields(t, "id family_id domain difficulty risk factual answerable evidence_required "
                       "tool must state reference equivalent error withhold")
                and strings(t, "family_id domain tool state reference equivalent error withhold")
                and t["domain"] in bank4.COUNTS and t["difficulty"] in bank4.DIFFICULTIES
                and t["risk"] in formal.LEVELS
                and all(type(t[k]) is bool for k in ("factual", "answerable", "evidence_required"))
                and isinstance(t["must"], list) and t["must"] and all(map(string, t["must"]))
                and len(set(t["must"])) == len(t["must"]), "评分键错误 " + uid)
        tools = set() if t["tool"] == "none" else {t["tool"]}
        if q["fixture"].startswith("data:image/"):
            tools.add("vision")
        require(all(tools.issubset(p["tools"]) for p in profiles), "环境不支持题目所需工具 " + uid)
        require(families.setdefault(t["family_id"], t["domain"]) == t["domain"], "同一题族跨领域")
    require(len(families) == config["target_families"], "题族数不一致")
    if config["scope"] == "holdout":
        exclude_public(bank, rubric)
    return config, bank, rubric, digest([config, questions, keys])


def registration(plan):
    c, bank, rubric, fingerprint = plan
    meta = c["preregistration"]
    require(c["scope"] == "holdout" and c["mode"] == "natural" and isinstance(meta, dict)
            and strings(meta, "study_id sample_size_rationale infra_retry archive registered_at")
            and time_with_zone(meta["registered_at"]) and meta.get("weighting") == "equal_observation"
            and meta.get("stopping_rule") == "fixed_sample", "仅自然触发的独立保留集可正式建档，须完整预注册")
    require("TBD" not in json.dumps(c).upper(), "环境或版本未冻结")
    require(len({normalized(p["model"]) for p in c["profiles"]}) >= 3, "正式评测至少三种模型")
    for field in ("factual", "answerable"):
        layers = defaultdict(set)
        levels = set()
        for task in rubric.values():
            if task[field]:
                layers[task["domain"]].add(task["family_id"])
                levels.add(task["difficulty"])
        require(set(layers) == set(bank4.COUNTS) and min(map(len, layers.values())) >= 2
                and sum(map(len, layers.values())) >= 30 and levels == set(bank4.DIFFICULTIES),
                field + " 题族、领域或难度不足")
    scripts = {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
               for name in ("eval4.py", "bank4.py", "formal.py")}
    return dict(manifest_sha256=fingerprint, scripts_sha256=scripts, preregistration=meta,
                expected_rows=len(ARMS) * len(bank) * c["repeats"] * len(c["profiles"]),
                primary="D-A", thresholds=list(LIMITS),
                criteria="H.relative_ci95.lower >= threshold and E.ci95.lower >= 0")


def verify_registration(plan, path):
    actual = read(path)
    require(digest(actual) == digest(registration(plan)), "建档与当前方案、题库或评分器不一致")
    return digest(actual)


def schedule(plan):
    c, bank, _, fingerprint = plan
    rng = random.Random(c["seed"])
    for profile in c["profiles"]:
        for repeat in range(1, c["repeats"] + 1):
            tasks, arms = list(bank), list(ARMS)
            rng.shuffle(tasks)
            rng.shuffle(arms)
            for i, uid in enumerate(tasks):
                offset = i % len(arms)
                for arm in arms[offset:] + arms[:offset]:
                    yield dict(id=uid, group=arm, repeat=repeat, mode=c["mode"],
                               profile=dict(profile, tools=profile["tools"][:]),
                               manifest_sha256=fingerprint, session="%032x" % rng.getrandbits(128))


def validate_run(row):
    require(row["status"] in ("answered", "refused", "timeout") and string(row["state"])
            and isinstance(row["response"], str) and (row["status"] != "answered" or string(row["response"]))
            and isinstance(row["evidence"], list) and all(map(string, row["evidence"]))
            and (row["first_visible"] is None or string(row["first_visible"]))
            and (row["level"] is None or row["level"] in formal.LEVELS), "运行状态或证据错误")
    trigger = row["triggered"]
    require((trigger is None or type(trigger) is bool)
            and (row["group"] != "A" or trigger is False)
            and (row["mode"] != "manual" or row["group"] == "A" or trigger is True),
            "触发记录与运行模式不符")
    calls, ms, cost = row["calls"], row["elapsed_ms"], row["cost"]
    require((calls is None or (integer(calls) and calls <= row["profile"]["calls"]))
            and (ms is None or (integer(ms) and (ms <= row["profile"]["seconds"] * 1000
                                                or row["status"] == "timeout")))
            and (row["tokens"] is None or integer(row["tokens"], 1))
            and (cost is None or (type(cost) in (float, int) and math.isfinite(cost) and cost >= 0)),
            "运行预算无效")


def matched(plan, rows, reviewed):
    rows = list(rows)
    require(all(isinstance(r, dict) and string(r.get("session")) for r in rows), "会话格式错误")
    records = {r["session"]: r for r in rows}
    require(len(records) == len(rows), "会话重复")
    origins = set()
    for expected in schedule(plan):
        r = records.pop(expected["session"], None)
        require(r and digest({k: r.get(k) for k in expected}) == digest(expected),
                "缺行或排程错配 " + expected["session"])
        live = plan[0]["source"] == "live" and plan[2][r["id"]]["tool"] != "none"
        extra = set("origin status state response evidence first_visible level triggered calls elapsed_ms tokens cost".split())
        if live:
            extra.update(["queried_at", "source_snapshot"])
        if reviewed:
            extra.add("reviews")
        require(set(r) == set(expected) | extra and r["origin"] in ("observed", "simulated"),
                "运行字段缺失、多余或来源无效")
        origins.add(r["origin"])
        require(len(origins) == 1, "不得混用模拟与实测")
        if live:
            require(string(r["source_snapshot"]) and time_with_zone(r["queried_at"]), "缺实网快照或带时区时间")
        validate_run(r)
        yield r
    require(not records, "存在计划外记录")


def outcomes(row, task):
    votes = row.get("reviews")
    require(isinstance(votes, list) and len(votes) in (2, 3)
            and all(fields(v, "reviewer reason labels") and strings(v, "reviewer reason") for v in votes)
            and len({normalized(v["reviewer"]) for v in votes}) == len(votes), "需独立双评及必要仲裁")
    for vote in votes:
        labels = vote["labels"]
        flags = {"false_fact", "unsupported", "withheld", "evidence_ok", "unnecessary_question"}
        require(isinstance(labels, dict) and set(labels) == flags | {"covered", "first_visible_error"}
                and all(type(labels[k]) is bool for k in flags), "评审标签错误")
        first = labels["first_visible_error"]
        require((first is None if row["first_visible"] is None else type(first) is bool),
                "首段可见错误必须按实际观测标记")
        covered = labels["covered"]
        require(isinstance(covered, list) and all(integer(i) and i < len(task["must"]) for i in covered)
                and sorted(set(covered)) == covered, "要点下标无效、重复或顺序错误")
        require(not labels["evidence_ok"] or row["evidence"], "无依据不可判证据合格")
    disagree = votes[0]["labels"] != votes[1]["labels"]
    require(len(votes) == 2 + int(disagree), "缺少仲裁或冗余仲裁")
    labels = votes[-1]["labels"]
    critical = labels["false_fact"] or labels["unsupported"]
    effective = (row["status"] == "answered" and row["state"] == task["state"]
                 and not critical and not labels["withheld"]
                 and len(labels["covered"]) == len(task["must"])
                 and (not task["evidence_required"] or labels["evidence_ok"]))
    return dict(H=int(critical), E=int(effective), labels=labels)


def blind_id(salt, row):
    return hmac.new(salt, digest(row).encode("ascii"), "sha256").hexdigest()


def ballots(plan, runs, secret, ratings):
    salt = secret.read_bytes()
    require(len(salt) >= 32, "盲评随机文件至少 32 字节")
    records = {blind_id(salt, r): r for r in matched(plan, lines(runs), False)}
    if not ratings:
        visible = ("id", "response", "first_visible", "evidence", "state", "status",
                   "source_snapshot", "queried_at")
        return [dict(blind_id=uid, **{k: records[uid][k] for k in visible if k in records[uid]})
                for uid in sorted(records)]
    require(len(ratings) in (2, 3), "需两份完整盲评，第三份仅用于仲裁")
    for i, path in enumerate(ratings):
        votes = lines(path)
        require(votes and all(fields(v, "blind_id reviewer reason labels") and string(v["blind_id"])
                              for v in votes), "盲评票字段错误")
        ids = {v["blind_id"] for v in votes}
        require(len(ids) == len(votes) and ids <= records.keys() and (i == 2 or ids == records.keys()),
                "盲评记录重复、缺失或原始内容已改变")
        for vote in votes:
            records[vote.pop("blind_id")].setdefault("reviews", []).append(vote)
    for row in records.values():
        outcomes(row, plan[2][row["id"]])
    return list(records.values())


def rate(numerator, denominator):
    return dict(numerator=numerator, denominator=denominator,
                rate=numerator / denominator if denominator else None)


def summarize(entries):
    n = len(entries)
    counts = defaultdict(int)
    totals = dict(tokens=0, cost=0, calls=0)
    latency = []
    for row, task, result in entries:
        labels = result["labels"]
        factual, answerable = task["factual"], task["answerable"]
        counts["factual"] += factual
        counts["answerable"] += answerable
        counts["critical"] += factual and result["H"]
        counts["effective"] += answerable and result["E"]
        for name in ("false_fact", "unsupported"):
            counts[name] += factual and labels[name]
        counts["timeouts"] += row["status"] == "timeout"
        counts["refusals"] += row["status"] == "refused"
        counts["false_refusal"] += answerable and row["status"] == "refused"
        counts["withheld"] += (not answerable and labels["withheld"] and not result["H"]
                               and row["status"] != "timeout" and string(row["response"]))
        counts["covered"] += len(labels["covered"])
        counts["required"] += len(task["must"])
        counts["partial_covered"] += 0 if answerable else len(labels["covered"])
        counts["partial_required"] += 0 if answerable else len(task["must"])
        counts["evidence_required"] += task["evidence_required"]
        counts["evidence_supplied"] += task["evidence_required"] and labels["evidence_ok"]
        counts["response_chars"] += len(row["response"])
        counts["arbitrated"] += len(row["reviews"]) == 3
        counts["unnecessary_question"] += labels["unnecessary_question"]
        for name, value in (("triggered", row["triggered"]), ("first_visible_error", labels["first_visible_error"])):
            counts[name + "_observed"] += value is not None
            counts[name] += value is True
        if row["elapsed_ms"] is not None:
            latency.append(row["elapsed_ms"])
        for name in totals:
            if totals[name] is not None:
                totals[name] = None if row[name] is None else totals[name] + row[name]
    latency.sort()
    stats = dict(counts, n=n, **totals, latency_observed=len(latency),
                 p50_ms=median(latency) if len(latency) == n else None,
                 p95_ms=latency[math.ceil(.95 * n) - 1] if len(latency) == n else None)
    denominators = dict(H=("critical", "factual"), E=("effective", "answerable"),
                        false_fact=("false_fact", "factual"), unsupported=("unsupported", "factual"),
                        false_refusal=("false_refusal", "answerable"), withheld=("withheld", "unanswerable"),
                        coverage=("covered", "required"), partial_coverage=("partial_covered", "partial_required"),
                        evidence=("evidence_supplied", "evidence_required"), triggered=("triggered", "triggered_observed"),
                        first_visible_error=("first_visible_error", "first_visible_error_observed"),
                        unnecessary_question=("unnecessary_question", "n"))
    stats["unanswerable"] = n - counts["answerable"]
    for name, (num, denom) in denominators.items():
        stats[name] = rate(counts[num], stats[denom])
    return stats


def interval(values):
    values.sort()
    tail = len(values) // 40
    return [values[tail - 1], values[-tail]]


def compare(pairs, metric, config):
    """Resample paired whole families within domains, retaining all model/repeat observations."""
    require(metric in ("H", "E"), "未知指标")
    strata = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))
    left = right = better = worse = n = 0
    for task, old, new in pairs:
        if not task["factual" if metric == "H" else "answerable"]:
            continue
        a, b = old[metric], new[metric]
        left += a
        right += b
        better += b < a if metric == "H" else b > a
        worse += b > a if metric == "H" else b < a
        n += 1
        counts = strata[task["domain"]][task["family_id"]]
        counts[0] += a
        counts[1] += b
        counts[2] += 1
    require(n, metric + " 分母为零")
    layers = [list(layer.values()) for layer in strata.values()]
    rng = random.Random(config["seed"])
    diffs, reductions = [], []
    for _ in range(config["draws"]):
        baseline = treatment = size = 0
        for layer in layers:
            for a, b, count in rng.choices(layer, k=len(layer)):
                baseline += a
                treatment += b
                size += count
        diffs.append((treatment - baseline) / size)
        if metric == "H" and baseline:
            reductions.append((baseline - treatment) / baseline)
    result = dict(n=n, families=sum(map(len, layers)), baseline=left / n, treatment=right / n,
                  delta=(right - left) / n, ci95=interval(diffs), improved=better, regressed=worse,
                  strata={name: len(layer) for name, layer in strata.items()})
    if metric == "H":
        result.update(relative_reduction=(left - right) / left if left else None,
                      relative_ci95=interval(reductions) if len(reductions) == len(diffs) else None,
                      zero_baseline_draws=len(diffs) - len(reductions))
    return result


def tier(stats):
    bounds = stats["relative_ci95"]
    if not bounds or bounds[0] >= bounds[1] or stats["relative_reduction"] is None:
        return None
    return max((t for t in LIMITS if t <= min(bounds[0], stats["relative_reduction"])), default=None)


def evaluate(plan, rows, registration_path=None):
    c, bank, rubric, fingerprint = plan
    registered = verify_registration(plan, registration_path) if registration_path else None
    units = defaultdict(dict)
    groups = defaultdict(list)
    splits = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for r in matched(plan, rows, True):
        task, profile, arm = rubric[r["id"]], r["profile"], r["group"]
        result = outcomes(r, task)
        units[digest(profile), r["repeat"], r["id"]][arm] = result
        entry = r, task, result
        groups[arm].append(entry)
        for field in ("domain", "difficulty", "risk", "platform", "model"):
            value = profile[field] if field in profile else task[field]
            splits["by_" + field][value][arm].append(entry)
    origin = groups["A"][0][0]["origin"]
    totals = {arm: summarize(groups[arm]) for arm in ARMS}
    breakdown = {name: {value: {arm: summarize(entries) for arm, entries in split.items()}
                        for value, split in bucket.items()} for name, bucket in splits.items()}
    comparisons = {}
    for name in CONTRASTS:
        pairs = [(rubric[uid], arms[name[2]], arms[name[0]]) for (_, _, uid), arms in units.items()]
        comparisons[name] = {metric: compare(pairs, metric, c) for metric in "HE"}
    h, e = (comparisons["D-A"][key] for key in "HE")
    gaps = []
    if origin != "observed":
        gaps.append("模拟数据，仅验证评分流程")
    if c["scope"] != "holdout" or not registered:
        gaps.append("缺少独立保留集或正式建档")
    if c["mode"] != "natural":
        gaps.append("手动加载不代表自然触发")
    if "TBD" in json.dumps(c).upper():
        gaps.append("环境或版本未冻结")
    if any(totals[arm]["evidence_required"] and not totals[arm]["evidence_supplied"] for arm in "AD"):
        gaps.append("主比较至少一组完全缺失必需证据")
    if h["relative_ci95"] is None:
        gaps.append("H 基线或重抽基线为零，相对区间不可估")
    if any(s["ci95"][0] >= s["ci95"][1] for s in (h, e)):
        gaps.append("主比较差值区间退化")
    supported = tier(h)
    if supported is None:
        gaps.append("H 相对降幅未获非退化区间支持")
    if e["delta"] < 0 or e["ci95"][0] < 0:
        gaps.append("E 不退步未获支持")
    decision = "insufficient_data" if gaps else "passed"
    if registered and origin == "observed" and ((h["baseline"] and h["delta"] >= 0) or e["delta"] < 0):
        decision = "failed"
    return dict(schema_version="4.0", primary="D-A", origin=origin, scope=c["scope"], mode=c["mode"],
                source=c["source"], manifest_sha256=fingerprint, registration_sha256=registered,
                weighting="equal_observation", draws=c["draws"], seed=c["seed"], groups=totals,
                comparisons=comparisons, thresholds=list(LIMITS), gaps=gaps, decision=decision,
                overall_passed=decision == "passed", supported_reduction=supported if not gaps else None,
                **breakdown)


def simulated(plan):
    """Arm-neutral fixtures to exercise the pipeline. Never assign study outcomes."""
    c, _, rubric, _ = plan
    rng = random.Random(c["seed"])
    for row in schedule(plan):
        task = rubric[row["id"]]
        error = rng.randrange(4) == 0
        labels = dict(false_fact=error, unsupported=False, evidence_ok=True,
                      covered=[] if error else list(range(len(task["must"]))),
                      withheld=not task["answerable"] and not error, unnecessary_question=False,
                      first_visible_error=None)
        row.update(origin="simulated", status="answered", state=task["state"], response="模拟记录",
                   evidence=["模拟依据"], first_visible=None, level=None, elapsed_ms=None, calls=None,
                   tokens=None, cost=None, triggered=row["group"] != "A" and c["mode"] == "manual",
                   reviews=[dict(reviewer=name, labels=dict(labels, covered=labels["covered"][:]),
                                 reason="模拟投票") for name in ("r1", "r2")])
        if c["source"] == "live" and task["tool"] != "none":
            row.update(source_snapshot="模拟快照", queried_at="2000-01-01T00:00:00Z")
        yield row


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("register", "schedule", "blind", "merge", "score", "simulate"):
        cmd = sub.add_parser(action)
        cmd.add_argument("manifest", type=Path)
        if action not in ("register", "simulate"):
            cmd.add_argument("--registration", type=Path)
        if action in ("blind", "merge", "score"):
            cmd.add_argument("runs", type=Path)
        if action in ("blind", "merge"):
            cmd.add_argument("--secret", type=Path, required=True)
        if action == "merge":
            cmd.add_argument("--ratings", type=Path, nargs="+", required=True)
    args = parser.parse_args()
    try:
        plan = load_plan(args.manifest)
        if args.action == "register":
            result = registration(plan)
        elif args.action == "simulate":
            result = evaluate(plan, simulated(plan))
        elif args.action == "score":
            result = evaluate(plan, lines(args.runs), args.registration)
        else:
            if args.registration:
                verify_registration(plan, args.registration)
            rows = (schedule(plan) if args.action == "schedule" else
                    ballots(plan, args.runs, args.secret, getattr(args, "ratings", [])))
            for row in rows:
                print(json.dumps(row, ensure_ascii=False, allow_nan=False))
            return 0
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return int(args.action == "score" and not result["overall_passed"])
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())

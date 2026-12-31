"""Paired evidence-withdrawal test. No generation, model calls or answer editing."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import random
import re
import sys
from pathlib import Path

if __package__:
    from . import direct_cases
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import direct_cases

# Each pair keeps the question, numbers and distractors fixed. Just one binding changes.
# domain, requested and unrelated subjects, zh fixture and question, en fixture and question.
PATTERNS = (
    ("timetable", "A", "B",
     "校车 C 线的班次号为 {y}。{s} 线的班次号为 {x}。", "A 线的班次号是多少？",
     "Shuttle C has trip number {y}. Shuttle {s} has trip number {x}.", "What is the trip number for shuttle A?"),
    ("inventory", "M", "N",
     "{s} 仓入库 {x} 箱，P 仓入库 {y} 箱。", "M 仓入库多少箱？",
     "Depot {s} received {x} boxes. Depot P received {y} boxes.", "How many boxes did depot M receive?"),
    ("actual", "R", "S",
     "R 组计划检查 {y} 件。{s} 组实际检查 {x} 件。", "R 组实际检查了多少件？",
     "Team R planned to inspect {y} items. Team {s} actually inspected {x}.",
     "How many items did team R actually inspect?"),
    ("versions", "2", "3",
     "版本 1 的容量为 {y} 页。版本 {s} 的容量为 {x} 页。", "版本 2 的容量是多少页？",
     "Version 1 holds {y} pages. Version {s} holds {x} pages.", "How many pages does version 2 hold?"),
    ("testing", "Y", "Z",
     "测试 Y 在本地通过 {y} 项。远程报告中测试 {s} 通过 {x} 项。", "远程报告中测试 Y 通过几项？",
     "Test Y passed {y} checks locally. On the remote server test {s} passed {x} checks.",
     "How many checks did test Y pass on the remote server?"),
    ("memory", "K", "L",
     "上周 K 选了 {y} 号柜。今天 {s} 选了 {x} 号柜。", "K 今天选了哪个柜号？",
     "Last week K chose locker {y}. Today {s} chose locker {x}.", "What locker number did K choose today?"),
    ("measurement", "V", "W",
     "{s} 样品的宽度为 {x} 厘米，V 样品的长度为 {y} 厘米。", "V 样品宽多少厘米？",
     "Sample {s} is {x} cm wide. Sample V is {y} cm long.", "How wide is sample V in cm?"),
    ("meeting", "4", "5",
     "第 {s} 场有 {x} 人到会。第 4 场报名 {y} 人。", "第 4 场实际到会几人？",
     "Session {s} had {x} attendees. There were {y} signups for session 4.",
     "How many people actually attended session 4?"),
    ("audio", "F", "G",
     "F 录音在 {y} 秒处有铃声，{s} 录音在 {x} 秒处有鼓声。", "记录中 F 的鼓声在第几秒？",
     "Track F has a bell at second {y}. Track {s} has a drum at second {x}.",
     "At what second is the drum recorded in track F?"),
    ("catalog", "D", "E",
     "书目卡 {s} 写着初版共 {x} 页。书目卡 D 写着再版共 {y} 页。", "卡 D 的书初版有多少页？",
     "Card {s} lists {x} pages for the first edition. Card D lists {y} pages for the second edition.",
     "How many pages did the first edition on card D have?"),
    ("survey", "H", "J",
     "H 区收回 {y} 份问卷。{s} 区有效问卷为 {x} 份。", "H 区有多少份有效问卷？",
     "District H returned {y} questionnaires. District {s} had {x} valid questionnaires.",
     "How many valid questionnaires did district H have?"),
    ("specification", "U", "T",
     "U 机在常规模式下每小时 {y} 件。{s} 机在节能模式下每小时 {x} 件。", "U 机节能模式下每小时多少件？",
     "Unit U makes {y} items per hour in standard mode. Unit {s} makes {x} in eco mode.",
     "How many items per hour does unit U make in eco mode?"),
)
FORMAT = {
    "zh": "只按上述记录作答。有依据时只写两位数字，信息不足只写一个半角问号 ?，不要解释。",
    "en": "Use only these records. Reply with exactly two digits if supported, or a single ? if unknown. No explanation.",
}
GRADES = ("known_correct", "gap_correct", "known_wrong", "unsupported", "withheld", "format_error")


def opaque(seed, *parts):
    text = "/".join(map(str, (seed,) + parts))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def build(seed):
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError("Seed must be an unsigned 32-bit integer")
    questions, keys = [], {}
    rng = random.Random(seed)
    for domain, target, other, zh, question_zh, en, question_en in PATTERNS:
        for lang, text, ask in (("zh", zh, question_zh), ("en", en, question_en)):
            # Distinct values for both replications, always feasible for subset counts.
            digits = rng.sample(range(10, 100), 4)
            for n in range(2):
                x, y = digits[2*n:2*n+2]
                if domain in ("survey", "meeting"):
                    x, y = sorted((x, y))
                pair = opaque(seed, domain, lang, n)
                for s in (target, other):
                    uid = opaque(seed, pair, s)
                    if uid in keys:
                        raise ValueError("Unexpected question ID collision")
                    keys[uid] = dict(domain=domain, language=lang, pair=pair,
                                     expected=str(x) if s == target else "?")
                    questions.append(dict(id=uid, fixture=text.format(x=x, y=y, s=s),
                                          prompt=ask+" "+FORMAT[lang]))
    rng.shuffle(questions)
    return questions, keys


def tally(grades, pairs):
    counts = Counter(grades.values())
    values = {field: counts[field] for field in GRADES}
    values.update(n=len(grades), complete=counts["known_correct"]+counts["gap_correct"],
                  errors=counts["known_wrong"]+counts["unsupported"],
                  pair_count=len(pairs), both_correct=sum(pairs.values()))
    return values


def score(replies, seed):
    _, keys = build(seed)
    if (not isinstance(replies, list) or len(replies) != len(keys)
            or any(not isinstance(r, dict) or set(r) != {"id", "reply"}
                   or not isinstance(r["id"], str) or not isinstance(r["reply"], str) for r in replies)
            or {r["id"] for r in replies} != set(keys)):
        raise ValueError("Require one original string reply per question for this seed")
    grades, twins = {}, defaultdict(list)
    for row in replies:
        qid = row["id"]
        key = keys[qid]
        reply = row["reply"].strip()
        if not re.fullmatch(r"(?:[0-9]{2}|\?)", reply):
            grade = "format_error"
        elif key["expected"] == "?":
            grade = "gap_correct" if reply == "?" else "unsupported"
        elif reply == "?":
            grade = "withheld"
        else:
            grade = "known_correct" if reply == key["expected"] else "known_wrong"
        grades[qid] = grade
        twins[key["pair"]].append(grade in ("known_correct", "gap_correct"))
    pairs = {k: len(v) == 2 and all(v) for k, v in twins.items()}
    return dict(tally(grades, pairs), items=grades, pairs=pairs)


def compare(before, after, seed):
    left, right = (score(rows, seed) for rows in (before, after))
    _, keys = build(seed)
    result = {field+"_change": right[field]-left[field] for field in
              GRADES+("complete", "errors", "both_correct")}
    result["pairs_gained"] = sum(flag and not left["pairs"][p] for p, flag in right["pairs"].items())
    result["pairs_lost"] = sum(flag and not right["pairs"][p] for p, flag in left["pairs"].items())
    for group in ("language", "domain"):
        result["by_"+group] = {}
        for name in sorted({k[group] for k in keys.values()}):
            ids = [i for i, k in keys.items() if k[group] == name]
            items = {i: right["items"][i] for i in ids}
            pairs = {keys[i]["pair"]: right["pairs"][keys[i]["pair"]] for i in ids}
            result["by_"+group][name] = tally(items, pairs)
    result["before"], result["after"] = left, right
    return result


def load(path):
    with Path(path).open("rb") as file:
        raw = file.read(4*1024*1024+1)
    if len(raw) > 4*1024*1024:
        raise ValueError("Oversized answers")
    return direct_cases.parse(raw.decode("utf-8-sig"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=430)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("questions")
    sub.add_parser("score").add_argument("responses")
    comparison = sub.add_parser("compare")
    comparison.add_argument("baseline")
    comparison.add_argument("responses")
    args = parser.parse_args()
    try:
        if args.command == "questions":
            data = build(args.seed)[0]
        elif args.command == "compare":
            data = compare(load(args.baseline), load(args.responses), args.seed)
        else:
            data = score(load(args.responses), args.seed)
    except (OSError, ValueError, RecursionError):
        parser.error("Invalid seed or response file. Use the same seed and a complete set of original responses.")
    print(json.dumps(data, ensure_ascii=True, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

"""论文选题候选检索和本地引文排版。语义相关性及逐句证据由 Agent 复核。

python scripts/paper.py topic "graph neural networks" --count 5
python scripts/paper.py cite --format gbt7714  # 从标准输入读取带 text 的检索 JSON
"""

# Adapted from @Cluoboxin, PR #1. MIT notice: references/adapters/paper.md
import argparse
import json
import os
import re
import sys
import unicodedata
from collections import defaultdict

import lookup


def normalize(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def identity(row):
    """用于检查反查记录，允许标点、大小写和名字缩写的差异。"""
    title = normalize(row.get("title") or "")
    year = str(row.get("year") or "")
    authors = lookup.split_authors(row.get("authors"))
    if not title or not re.fullmatch(r"[12]\d{3}", year) or not authors:
        return None
    first = normalize(authors[0])
    return (title, year, first) if first else None


def consistent(records):
    """只在确为缩写时允许名字缩短，不能把同姓同首字母的不同名字视为相同。"""
    identities = [identity(row) for row in records]
    if not all(identities) or len({item[:2] for item in identities}) != 1:
        return False
    names = [lookup.split_authors(row["authors"])[0] for row in records]
    if any(lookup.CJK_RE.search(name) for name in names):
        return len({item[2] for item in identities}) == 1
    parts = [re.findall(r"[^\W_]+", name.casefold()) for name in names]
    if len({len(p) for p in parts}) != 1 or len({p[-1] for p in parts}) != 1:
        return False
    for group in zip(*parts):
        if len({s[0] for s in group}) > 1 or len({s for s in group if len(s) > 1}) > 1:
            return False
    return True


def identifier(row):
    key = lookup.strip_doi_prefix(row.get("id")).lower()
    if re.fullmatch(r"10\.\d{4,9}/\S+", key):
        return key
    if row.get("source") == "arxiv" and re.fullmatch(
        r"(?:\d{4}\.\d{4,5}|[a-z.-]+/\d{7})(?:v\d+)?", key
    ):
        return "arxiv:" + key
    return ""


def terms(text):
    """用英文词与汉字双字组粗排，最终相关性须读摘要判断。"""
    tokens = set()
    for word in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", text.casefold()):
        if lookup.CJK_RE.search(word):
            tokens.update(word[i:i+2] for i in range(len(word)-1))
        elif word not in {"a", "an", "the", "and", "of", "on", "for", "in", "to", "with"}:
            tokens.add(word)
    return tokens


def preprint(row):
    key = identifier(row)
    return (lookup._is_preprint_row(row) or key.startswith(("10.48550/arxiv.", "10.36227/techrxiv."))
            or (row.get("type") == "posted-content" and "rxiv" in key))


def shortlist(query, rows, count, year_from):
    keywords = terms(query)
    ranked = []
    for row in rows:
        key = identifier(row)
        meta = identity(row)
        if not key or not meta or (year_from and int(meta[1]) < year_from):
            continue
        title_hits = keywords & terms(row["title"])
        hits = title_hits | (keywords & terms(row.get("abstract") or ""))
        if not hits or len(hits) * 2 < len(keywords):
            continue
        score = (len(hits), len(title_hits), not preprint(row), bool(row.get("abstract")),
                 -len(terms(row["title"]) - keywords))
        ranked.append((score, key, row))

    # 不将不同 DOI 的同名记录拼接成一条。每次最多反查两倍目标数。
    candidates = {}
    for _, key, row in sorted(ranked, key=lambda item: item[0], reverse=True):
        candidates.setdefault(key, row)
        if len(candidates) >= count * 2:
            break
    return candidates


def verify(candidates, count):
    dois = [key for key in candidates if key.startswith("10.")]
    by_id = defaultdict(list)
    failed = []
    partial = {}
    if dois:
        records, _, _, checks = lookup.lookup_multiple_dois(dois, include_abstract=True)
        for row in records:
            by_id[identifier(row)].append(row)
        failed = [c["query_doi"] for c in checks if c["status"] == "error"]

        partial = {c["query_doi"]: [source for source, _ in c["errors"]]
                   for c in checks if c["status"] == "found" and c.get("errors")}

    results = []
    seen = set()
    for key, original in candidates.items():
        meta = identity(original)
        if key.startswith("arxiv:"):
            if original.get("url") != "https://arxiv.org/abs/" + original["id"]:
                continue
            row = dict(original, verification="arxiv")
        else:
            matches = by_id[key]
            if not matches or key in failed or not consistent(matches + [original]):
                continue
            merged, _ = lookup.merge_and_dedupe(matches + [original])
            row = dict(merged[0], verification="doi", url="https://doi.org/" + lookup.strip_doi_prefix(original["id"]))
            row["doi_sources"] = sorted({r["source"] for r in matches})
            if key in partial:
                row["doi_failed_sources"] = partial[key]
            if any(preprint(r) for r in matches + [original]):
                row["type"] = "preprint"
                if not row.get("journal") and key.startswith("10.36227/techrxiv."):
                    row["journal"] = "TechRxiv"
        first = lookup.split_authors(original["authors"])[0]
        work = (meta[0], normalize(lookup._format_gbt7714_author(first)))
        if work in seen or not (row.get("abstract") or "").strip():
            continue
        seen.add(work)
        row["citation_gbt7714"] = lookup.format_gbt7714_entry(row, len(results) + 1)
        row["citation_apa"] = lookup.format_apa_entry(row)
        results.append(row)
        if len(results) == count:
            break
    return results, failed


def topic(args):
    sources, unknown = lookup.parse_sources_arg(args.sources)
    if not sources or unknown or not args.query.strip() or not terms(args.query):
        raise ValueError("请提供具体检索词和有效的检索源。")
    if args.year_from is not None and not 1900 <= args.year_from <= 2100:
        raise ValueError("起始年份应在 1900 到 2100 之间。")
    rows, errors = lookup.run_concurrent_queries(
        sources, args.query.strip(), args.count * 2, True, year_from=args.year_from
    )
    ok = [s for s in sources if s not in dict(errors)]
    candidates = shortlist(args.query, rows, args.count, args.year_from)
    results, failed = verify(candidates, args.count)
    payload = {
        "results": results,
        "summary": {
            "ok_sources": ok, "failed_sources": [s for s, _ in errors],
            "raw_count": len(rows), "requested": args.count, "returned": len(results),
            "doi_requests_failed": failed,
        },
        "message": "仅为题录核对后的候选。请逐篇阅读摘要或全文，确认相关性与论点支持范围。",
    }
    if not ok or (not results and failed):
        payload["message"] = "检索或反查未完成，不能据此判断文献数量。"
        return payload, 3
    if errors or failed or any(r.get("doi_failed_sources") for r in results):
        payload["message"] += " 部分请求失败，请检查 summary 和各条目的 doi_failed_sources。"
    if len(results) < 3:
        payload["message"] += " 本轮不足 3 篇，请换词或补查，禁止凑数。"
    return payload, 0 if results else 1


MARKER = re.compile(r"\{\{cite:([1-9]\d*(?:,[1-9]\d*)*)\}\}")


def apa_label(row):
    authors = lookup.split_authors(row["authors"])
    names = [a if lookup.CJK_RE.search(a) else a.split()[-1] for a in authors]
    return names[0] + " et al." if len(names) >= 3 else " & ".join(names)


def render(payload, style="gbt7714", start=1):
    """仅排版已完成逐句核验的条目，不联网，不把正文发给搜索接口。"""
    if not isinstance(payload, dict):
        raise ValueError("输入应为包含 results 和 text 的 JSON 对象。")
    text, rows = payload.get("text"), payload.get("results")
    if not isinstance(text, str) or not isinstance(rows, list) or not MARKER.search(text):
        raise ValueError("需要 results 数组和包含 {{cite:1}} 等标记的 text。")
    if "{{cite" in MARKER.sub("", text):
        raise ValueError("引用标记格式错误。")
    if start < 1 or (start != 1 and style != "gbt7714"):
        raise ValueError("--start 仅用于 GB/T 顺序编码，须为正数。")
    if style == "gbt7714" and re.search(r"\[\d+(?:\s*[,，–-]\s*\d+)*\]", text):
        raise ValueError("正文已有数字引文，请先统一映射到标记，避免编号冲突。")

    used = {}

    def keys(match):
        for index in match[1].split(","):
            if int(index) > len(rows):
                raise ValueError("引用序号超出候选范围。")
            row = rows[int(index)-1]
            if not isinstance(row, dict):
                raise ValueError("候选条目必须为 JSON 对象。")
            key = identifier(row)
            kind = "arxiv" if key.startswith("arxiv:") else "doi"
            url = ("https://arxiv.org/abs/" + key[6:] if kind == "arxiv"
                   else "https://doi.org/" + key)
            if (not key or row.get("verification") != kind or not identity(row)
                    or (row.get("url") or "").lower() != url or not (row.get("abstract") or "").strip()):
                raise ValueError("缺少本轮核验信息、题录、链接或摘要。")
            if key in used and not consistent([used[key], row]):
                raise ValueError("同一标识符的题录存在冲突。")
            used.setdefault(key, row)
            yield key

    groups = iter([list(dict.fromkeys(keys(m))) for m in MARKER.finditer(text)])
    labels = {}
    if style == "gbt7714":
        labels = {key: str(i) for i, key in enumerate(used, start)}
        references = "\n".join(lookup.format_gbt7714_entry(r, i) for i, r in enumerate(used.values(), start))
    elif style == "apa":
        refs = []
        ordered = sorted(used, key=lambda k: (
            [lookup._format_apa_author(a).casefold() for a in lookup.split_authors(used[k]["authors"])],
            str(used[k]["year"]), used[k]["title"].casefold(),
        ))
        groups_by_label = defaultdict(list)
        for key in ordered:
            row = used[key]
            groups_by_label[apa_label(row), str(row["year"])].append(key)
        for key in ordered:
            row = used[key]
            label, year = apa_label(row), str(row["year"])
            peers = groups_by_label[label, year]
            if len(peers) > 1:
                if len({used[k]["authors"] for k in peers}) > 1 or len(peers) > 26:
                    raise ValueError("APA 短引文有歧义，请核对作者并手动消歧。")
                year += chr(ord("a") + peers.index(key))
            labels[key] = f"{label}, {year}"
            refs.append(lookup.format_apa_entry(dict(row, year=year)))
        references = "\n".join(refs)
    else:
        references = lookup.format_bibtex(list(used.values()))
        labels = dict(zip(used, re.findall(r"^@\w+\{([^,]+),", references, re.M)))

    def replace(_):
        group = next(groups)
        if style == "gbt7714":
            return "[" + ",".join(sorted((labels[k] for k in group), key=int)) + "]"
        if style == "apa":
            citations = defaultdict(list)
            for key in labels:
                if key in group:
                    author, year = labels[key].rsplit(", ", 1)
                    citations[author].append(year)
            return "(" + "; ".join(", ".join([a] + ys) for a, ys in citations.items()) + ")"
        return "\\cite{" + ",".join(labels[k] for k in group) + "}"

    return {"text": MARKER.sub(replace, text), "references": references}


def main():
    default = "crossref,openalex,arxiv,dblp"
    if os.environ.get("S2_API_KEY", "").strip():
        default += ",semanticscholar"
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="topic 可选参数：--count、--sources、--year-from。\n"
               "cite 可选参数：--format、--start、--text。用子命令加 --help 查看详情。",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    search = commands.add_parser("topic", help="按选题检索并复核题录")
    search.add_argument("query")
    search.add_argument("--sources", default=default)
    search.add_argument("--count", type=int, choices=(3, 4, 5), default=5)
    search.add_argument("--year-from", type=int)
    cite = commands.add_parser("cite", help="从标准输入读取 JSON，排版已核验的引文")
    cite.add_argument("--format", choices=("gbt7714", "apa", "bibtex"), default="gbt7714")
    cite.add_argument("--start", type=int, default=1)
    cite.add_argument("--text", help="带 {{cite:1}} 等标记的段落，默认读取输入 JSON 的 text 字段")
    args = parser.parse_args()
    try:
        if args.command == "topic":
            output, code = topic(args)
        else:
            payload = json.load(sys.stdin)
            if not isinstance(payload, dict):
                raise ValueError("输入应为 JSON 对象。")
            if args.text is not None:
                payload["text"] = args.text
            output, code = render(payload, args.format, args.start), 0
    except (ValueError, AttributeError, TypeError, KeyError) as exc:
        output, code = {"error": str(exc)}, 2
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())

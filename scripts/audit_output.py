"""source-first v4.0 交付审计引擎（可选 --task、--live-check）。

用法：
    python scripts/audit_output.py --draft draft.md --evidence ev1.json --evidence ev2.json --level L3 --json
    python scripts/audit_output.py --draft - --level L2 --workspace . --json
    python scripts/audit_output.py --draft draft.md --live-check --max-live 10 --json

仅使用 Python >= 3.8 标准库，严格只读（不写文件、不读凭据文件、不起子进程）。
兼容直接运行与包导入（from scripts import audit_output）。

退出码：
    0  PASS（无 error 级违规）
    1  FAIL（存在 >= 1 条 error 级违规）
    2  参数错误（草稿不存在、证据 JSON 非法、参数越界或冲突）
    3  仅 --live-check 模式下所有在线兜底源均失败且存在未登记实体无法完成核验
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
import urllib.parse

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
try:
    from . import _evidence
except ImportError:
    if _SCRIPT_DIR not in sys.path:
        sys.path.insert(0, _SCRIPT_DIR)
    import _evidence

TOOL_NAME = "audit_output"
DEFAULT_LEVEL = "L3"
DEFAULT_MAX_LIVE = 10
MIN_MAX_LIVE = 1
MAX_MAX_LIVE = 20

VALID_LEVELS = ("L1", "L2", "L3", "L4")

# 严格对齐执行文档 §5.6 严重度映射
RULE_SEVERITY: dict[str, dict[str, str]] = {
    "R01": {"L1": "warn", "L2": "error", "L3": "error"},
    "R02": {"L1": "off", "L2": "warn", "L3": "error"},
    "R03": {"L1": "off", "L2": "warn", "L3": "error"},
    "R04": {"L1": "off", "L2": "warn", "L3": "warn"},
    "R05": {"L1": "warn", "L2": "error", "L3": "error"},
    "R06": {"L1": "off", "L2": "warn", "L3": "error"},
    "R07": {"L1": "warn", "L2": "error", "L3": "error"},
    "R08": {"L1": "warn", "L2": "error", "L3": "error"},
}

# 懒加载兄弟模块，确保零网络/纯静态模式下无额外导入开销
def _import_sibling(name: str):
    try:
        pkg = __package__
        if pkg:
            return __import__(f"{pkg}.{name}", fromlist=[name])
    except Exception:
        pass
    if _SCRIPT_DIR not in sys.path:
        sys.path.insert(0, _SCRIPT_DIR)
    return __import__(name)


# --- 通用正则与常量 ---

_FENCE_OPEN_RE = re.compile(r"^\s*(```+|~~~+)")
_INLINE_CODE_RE = re.compile(r"`[^`\r\n]*`")
_MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\([^)]+\)")
_CHECKBOX_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+\[[ xX]\]")

_URL_RE = re.compile(r"https?://[^\s<>\"'`\)\]}，。；；！？」』）】]+", re.IGNORECASE)
_DOI_RE = re.compile(r"(?<![A-Za-z0-9/])(10\.\d{4,9}/[^\s<>\"'`\)\]}，。；！？」』）】]+)")
_ARXIV_PREFIX_RE = re.compile(
    r"\barxiv:\s*((?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z]{2})?/\d{7})(?:v\d+)?)\b",
    re.IGNORECASE,
)
_ARXIV_BARE_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])((?:0[7-9]|[12]\d)(?:0[1-9]|1[0-2])\.\d{4,5}(?:v\d+)?)(?![A-Za-z0-9_.-])"
)
_GITHUB_URL_PATH_RESERVED = frozenset(
    {
        "about",
        "account",
        "apps",
        "collections",
        "contact",
        "enterprise",
        "events",
        "explore",
        "features",
        "issues",
        "login",
        "logout",
        "marketplace",
        "new",
        "notifications",
        "organizations",
        "orgs",
        "pricing",
        "pulls",
        "search",
        "security",
        "settings",
        "signup",
        "site",
        "sponsors",
        "stars",
        "teams",
        "topics",
        "trending",
        "users",
        "wiki",
    }
)
_LOCAL_DIR_PREFIXES = frozenset(
    {
        "src",
        "scripts",
        "docs",
        "tests",
        "test",
        "references",
        "evals",
        "assets",
        "images",
        "img",
        "static",
        "public",
        "dist",
        "build",
        "lib",
        "app",
        "components",
        "pages",
        "utils",
        "config",
        "data",
        "node_modules",
        "application",
        "text",
        "image",
        "audio",
        "video",
        "multipart",
        "font",
        "model",
        "message",
    }
)
_FILE_EXT_RE = re.compile(
    r"\.(?:py|pyi|js|jsx|ts|tsx|mjs|cjs|md|txt|json|jsonl|yml|yaml|toml|ini|cfg|conf|xml|html|htm|css|scss|csv|tsv|pdf|png|jpg|jpeg|gif|webp|svg|sh|bash|ps1|bat|cmd|go|rs|java|kt|c|cpp|h|hpp|sql|env|lock|zip|gz|tar)$",
    re.IGNORECASE,
)
_REPO_CONTEXT_RE = re.compile(r"(?:github|仓库|开源仓|repo(?:sitory)?)", re.IGNORECASE)
_BARE_REPO_RE = re.compile(
    r"(?<![A-Za-z0-9_./:@-])([A-Za-z0-9][A-Za-z0-9_.-]{0,38}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99})(?![A-Za-z0-9_./-])"
)

# 安装指令抽取
_PIP_INSTALL_RE = re.compile(r"\b(?:python\d?\s+-m\s+)?pip3?\s+install\s+([^\r\n;&|`。；，！？）》”’]+)", re.IGNORECASE)
_NPM_INSTALL_RE = re.compile(r"\bnpm\s+(?:install|i|add)\s+([^\r\n;&|`。；，！？）》”’]+)", re.IGNORECASE)
_CARGO_ADD_RE = re.compile(r"\bcargo\s+add\s+([^\r\n;&|`。；，！？）》”’]+)", re.IGNORECASE)
_GO_GET_RE = re.compile(r"\bgo\s+get\s+([^\r\n;&|`。；，！？）》”’]+)", re.IGNORECASE)
_MVN_ARTIFACT_RE = re.compile(
    r"-Dartifact=([A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+(?::[A-Za-z0-9_.-]+)?)", re.IGNORECASE
)
_MVN_DEP_BLOCK_RE = re.compile(
    r"<dependency>.*?<groupId>\s*([^<\s]+)\s*</groupId>.*?<artifactId>\s*([^<\s]+)\s*</artifactId>(?:.*?<version>\s*([^<\s]+)\s*</version>)?.*?</dependency>",
    re.IGNORECASE | re.DOTALL,
)

# 占位符与豁免
_EXEMPT_HOSTS = frozenset({"example.com", "example.org", "example.net", "localhost", "127.0.0.1", "0.0.0.0", "::1"})
_PLACEHOLDER_TOKEN_RE = re.compile(
    r"(?:YOUR_TOKEN|YOUR_API_KEY|YOUR_[A-Z_]+|<[^<>]+>|\{[A-Za-z_][A-Za-z0-9_]*\}|\$\{?[A-Za-z_][A-Za-z0-9_]*\}?)",
    re.IGNORECASE,
)
_EXEMPT_MARKER_RE = re.compile(
    r"^\s*(?:[\s，,;；、。)\]`\"'*]*)(?:\[未核验/检索失败\]|\[未核验\]|（示例）|\(示例\))"
)
_LINE_EXEMPT_LOCAL_RE = re.compile(r"(?:拟新建|示例路径|（示例）|\(示例\)|新建文件)")

# R02
_REF_HEADING_RE = re.compile(
    r"^\s*(?:#{1,6}\s*(?:参考文献|References)\b|(?:\*\*)?(?:参考文献|References)(?:\*\*)?\s*[:：]?\s*$)",
    re.IGNORECASE,
)
_ANY_HEADING_RE = re.compile(r"^\s*(#{1,6})\s+\S")
_REF_ITEM_RE = re.compile(r"^\s*(?:[-*+]\s+)?\[(\d+)\](?!\()")
_CITE_SINGLE_RE = re.compile(r"(?<![A-Za-z0-9_])\[(\d+)\](?!\()")
_CITE_MULTI_CLUSTER_RE = re.compile(r"(?:\[\d+\](?:\s*[,，]?\s*)){4,}")

# R03
_VAGUE_AUTHORITY_PATTERNS = (
    "研究表明",
    "有学者指出",
    "大量文献证实",
    "权威数据显示",
    "业内公认",
    "实验证明",
    "据统计",
    "official docs state",
    "studies show",
    "research proves",
)
_VAGUE_AUTHORITY_RE = re.compile(
    "|".join(re.escape(p) for p in _VAGUE_AUTHORITY_PATTERNS),
    re.IGNORECASE,
)
_SOURCE_ANCHOR_RE = re.compile(
    r"(?:\[\d+\]|\[[^\]]+\]\([^)]+\)|https?://|\[(?:已实证|仅摘要/片段|推断/建议|未核验/检索失败)\]|《[^》]+》)"
)
_QUOTED_SPAN_RE = re.compile(
    r"(?:`[^`\r\n]*`|“[^”\r\n]*”|‘[^’\r\n]*’|「[^」\r\n]*」|『[^』\r\n]*』|\"[^\"\r\n]*\"|'[^'\r\n]*')"
)

# R04
_QUANT_METRIC_RE = re.compile(
    r"(?:"
    r"(?P<pct>\d+(?:\.\d+)?%)"
    r"|(?P<mult>\d+(?:\.\d+)?\s*倍)"
    r"|(?:提升|降低|加速|节省|准确率|精确率|召回率|F1|BLEU|ROUGE)[^。；;\n]{0,12}?(?P<val>\d+(?:\.\d+)?%?)"
    r")",
    re.IGNORECASE,
)
_QUANT_EXEMPT_RE = re.compile(
    r"(?:\[推断/建议\]|粗估|大约|约为|约\s*\d|示例|例子|假设|端口号?|监听端口|示例配置)"
)
_DATE_OR_VER_LINE_RE = re.compile(
    r"^\s*(?:[-*+]\s+)?(?:日期|时间|版本|核验日期|Date|Version|Port)\s*[:：]",
    re.IGNORECASE,
)
_TABLE_SEP_RE = re.compile(r"^\s*\|?[\s:|-]+\|[\s:|-]*$")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")

# R05
_NEGATIVE_CLAIM_PATTERNS = (
    "公开文献很少",
    "研究空白",
    "没有相关研究",
    "缺乏相关研究",
    "尚无研究",
    "没有这个包",
    "该包不存在",
    "包不存在",
    "仓库已删除",
    "仓库不存在",
    "无开源实现",
    "没有开源实现",
)
_NEGATIVE_CLAIM_RE = re.compile("|".join(re.escape(p) for p in _NEGATIVE_CLAIM_PATTERNS))
_NEGATIVE_EXEMPT_RE = re.compile(
    r"(?:不能断言|不能认定|不足以证明|无法断定|不能据此|不代表|本轮未完成检索|未完成检索|因限流|离线未核验|离线状态|未联网|检索失败|无法核验|未能完成核验|网络异常|网络失败)"
)

# R06
_COVERAGE_HEADING_RE = re.compile(
    r"(?:覆盖说明|核验边界|局限性?|Coverage|Limitations?)",
    re.IGNORECASE,
)
_COVERAGE_SECTION_LINE_RE = re.compile(
    r"^\s*(?:#{1,6}\s*|\*{2}\s*)(?:[^\r\n]*?(?:覆盖说明|核验边界|局限性?|Coverage|Limitations?)[^\r\n]*)",
    re.IGNORECASE,
)
_COVERAGE_SOURCE_TOKEN_RE = re.compile(
    r"(?:crossref|openalex|arxiv|dblp|doaj|semanticscholar|semantic\s+scholar|github|pypi|npm|maven|crates(?:\.io)?|go\s*proxy|pkg\.go\.dev|url_verify|local_verify|local_fs|http|知网|万方|维普|离线|未核验|未完成检索|本地文件)",
    re.IGNORECASE,
)
_ZH_REVIEW_KW_RE = re.compile(r"(?:文献综述|研究现状|国内外研究|开题报告|中文综述|研究进展综述)")
_ZH_DB_NOTE_RE = re.compile(
    r"(?:知网|万方|维普|CNKI|中文订阅库|中文库|SU\s*=|TI\s*=|KY\s*=|TKA\s*=|检索式)",
    re.IGNORECASE,
)

# R08
_FAKE_SIMILARITY_RE = re.compile(r"相似度\s*(?:为|约|达|高达|约为|大约)?\s*\d+(?:\.\d+)?%")
_SIMILARITY_NEG_RE = re.compile(r"(?:无法给出|不能给出|不提供|不会给出|禁止输出|切勿输出|避免输出|未计算)")
_FAKE_ZH_DB_CLAIM_RE = re.compile(
    r"(?:已(?:经)?(?:检索|查询|查阅|调用|通过)(?:了)?\s*(?:知网|万方|维普|CNKI)|(?:知网|万方|维普|CNKI)\s*已(?:经)?检索)"
)
_ZH_DB_NEG_RE = re.compile(r"(?:未检索|没有检索|无法访问|不能访问|不支持|未覆盖|不可用|不能检索|无法检索|未覆盖知网|未覆盖万方)")
_FAKE_GITEE_API_RE = re.compile(
    r"(?:已(?:经)?调用\s*Gitee\s*API|通过\s*Gitee\s*API\s*获取|调用了?\s*Gitee\s*接口)",
    re.IGNORECASE,
)
_GITEE_NEG_RE = re.compile(r"(?:未调用|无法调用|不能调用|不支持|没有调用|不可用|无公开|不提供)")
_SECRET_LEAK_RE = re.compile(
    r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,})\b"
)

_SENTENCE_SPLIT_RE = re.compile(r"[。；;！!？?\n]")
_PEP503_RE = re.compile(r"[-_.]+")


def _normalize_pkg_name(ecosystem: str, name: str) -> str:
    eco = (ecosystem or "").strip().lower()
    raw = (name or "").strip()
    if eco == "pypi":
        return _PEP503_RE.sub("-", raw).lower()
    return raw if eco in ("go", "maven") else raw.lower()


def _package_identity(text, eco):
    if eco == "pypi" and "==" in text:
        name, version = text.split("==", 1)
    elif "@" in text[1:]:
        name, version = text.rsplit("@", 1)
    else:
        name, version = text, ""
    return _normalize_pkg_name(eco, name), version.strip()


def _normalize_arxiv_id(raw: str) -> str:
    s = (raw or "").strip().lower()
    if s.startswith("arxiv:"):
        s = s[6:].strip()
    if s.endswith(".pdf"):
        s = s[:-4]
    return s.rstrip(".,;)>]}")


def _strip_arxiv_version(arxiv_id: str) -> str:
    return re.sub(r"v\d+$", "", arxiv_id, flags=re.IGNORECASE)


def _arxiv_from_url(url: str) -> str:
    try:
        parts = urllib.parse.urlsplit(url.strip())
    except ValueError:
        return ""
    if parts.hostname not in ("arxiv.org", "www.arxiv.org", "export.arxiv.org"):
        return ""
    match = re.fullmatch(r"/(?:abs|pdf)/([^/]+(?:/[^/]+)?)/?", parts.path, re.I)
    if not match:
        return ""
    aid = _normalize_arxiv_id(match[1])
    return aid if _ARXIV_PREFIX_RE.fullmatch("arxiv:"+aid) else ""


def _extract_github_owner_repo(url: str) -> str:
    """从 GitHub URL 中提取小写 owner/repo；非仓库路径返回空串。"""
    try:
        parts = urllib.parse.urlsplit(url.strip())
    except Exception:
        return ""
    host = (parts.hostname or "").lower()
    if host not in ("github.com", "www.github.com"):
        return ""
    segs = [s for s in parts.path.strip("/").split("/") if s]
    if len(segs) != 2:
        return ""
    owner, repo = segs[0], segs[1]
    if owner.lower() in _GITHUB_URL_PATH_RESERVED:
        return ""
    if repo.lower().endswith(".git"):
        repo = repo[:-4]
    if not owner or not repo:
        return ""
    return f"{owner}/{repo}".lower()


def _clean_extracted_token(raw: str) -> str:
    return (raw or "").strip().rstrip(".,;:!?)]}>\"'`")


def _is_exempt_host(host: str) -> bool:
    h = (host or "").strip().lower().rstrip(".")
    if not h:
        return False
    if h in _EXEMPT_HOSTS:
        return True
    if h.endswith(".example.com") or h.endswith(".example.org") or h.endswith(".example.net"):
        return True
    if h.endswith(".localhost") or h.endswith(".local"):
        return True
    return False


def _sanitize_snippet(text: str, max_len: int = 180) -> str:
    cleaned = _evidence.sanitize_secret_text(" ".join((text or "").split()))
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3] + "..."


def _make_finding(
    *,
    rule_id: str,
    severity: str,
    line: int,
    snippet: str,
    entity: str,
    status: str,
    message: str,
    fix_hint: str,
) -> dict[str, Any]:
    return {
        "rule_id": rule_id,
        "severity": severity,
        "line": max(1, int(line)),
        "snippet": _sanitize_snippet(snippet),
        "entity": _evidence.sanitize_secret_text(str(entity or "")),
        "status": str(status or ""),
        "message": _evidence.sanitize_secret_text(str(message or "")),
        "fix_hint": str(fix_hint or ""),
    }


def _compute_fenced_mask(lines: list[str]) -> list[bool]:
    """标记每一行是否位于围栏代码块（```/~~~）内部（含围栏行本身）。"""
    in_fence = False
    fence_char = ""
    fence_len = 0
    mask: list[bool] = []
    for line in lines:
        m = _FENCE_OPEN_RE.match(line)
        if m:
            tok = m.group(1)
            if not in_fence:
                in_fence = True
                fence_char = tok[0]
                fence_len = len(tok)
                mask.append(True)
                continue
            if tok[0] == fence_char and len(tok) >= fence_len and line.strip() == tok:
                mask.append(True)
                in_fence = False
                fence_char = ""
                fence_len = 0
                continue
        mask.append(in_fence)
    return mask


def _sentence_bounds(line: str, pos: int) -> tuple[int, int]:
    """返回 line 中包含 pos 的子句区间 [start, end)。"""
    start = 0
    for m in _SENTENCE_SPLIT_RE.finditer(line, 0, max(0, pos)):
        start = m.end()
    end_m = _SENTENCE_SPLIT_RE.search(line, max(0, pos))
    end = end_m.start() if end_m else len(line)
    return start, end


def _is_inside_spans(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    for s, e in spans:
        if start >= s and end <= e:
            return True
    return False


def _overlaps_any(start: int, end: int, spans: list[tuple[int, int]]) -> bool:
    for s, e in spans:
        if start < e and end > s:
            return True
    return False


# --- Evidence 加载与索引 ---

class EvidenceIndex:
    """汇总多个前置脚本 Evidence JSON，供 R01/R04/R05/R06 快速查验。"""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []
        self.evidence_loaded: int = 0
        self.verified_dois: set[str] = set()
        self.verified_arxiv: set[str] = set()
        self.verified_urls: set[str] = set()
        self.verified_repos: set[str] = set()
        self.verified_packages: set[tuple[str, str]] = set()
        self.verified_package_versions: set[tuple[str, str, str]] = set()
        self.record_by_doi: dict[str, dict[str, Any]] = {}
        self.record_by_arxiv: dict[str, dict[str, Any]] = {}
        self.record_by_url: dict[str, dict[str, Any]] = {}
        self.record_by_repo: dict[str, dict[str, Any]] = {}
        self.has_verified_cjk_paper: bool = False

        self.all_ok_sources: set[str] = set()
        self.failed_envelopes: list[dict[str, Any]] = []
        self.has_failed_without_ok: bool = False
        self.unresolved = []
        self.failed_sources_detail: list[str] = []

    def add_record(self, rec: dict[str, Any]) -> None:
        for field in ("evidence_id", "source", "locator", "canonical_url", "status",
                      "entity_type", "title", "version_or_date", "excerpt", "checked_at"):
            if field in rec and not isinstance(rec[field], str):
                raise ValueError("Invalid evidence field " + field)
        if not isinstance(rec.get("raw_ref", {}), dict):
            raise ValueError("Invalid raw_ref")
        if rec.get("status") not in _evidence.VALID_STATUSES:
            raise ValueError("Invalid evidence status")
        self.records.append(rec)
        self.evidence_loaded += 1

        status = str(rec.get("status") or "").strip().lower()
        etype = str(rec.get("entity_type") or "").strip().lower()
        eid = str(rec.get("evidence_id") or "").strip()
        locator = str(rec.get("locator") or "").strip()
        canonical_url = str(rec.get("canonical_url") or "").strip()
        source = str(rec.get("source") or "").strip().lower()
        raw_ref = rec.get("raw_ref") if isinstance(rec.get("raw_ref"), dict) else {}

        if status == "verified" and source:
            self.all_ok_sources.add(source)

        # 建立实体查找表（供 R04 核对 excerpt）
        if etype == "paper":
            doi = ""
            if eid.startswith("paper:doi:"):
                doi = _evidence.normalize_doi(eid[len("paper:doi:"):])
            elif locator.lower().startswith("10.") or "doi.org/" in locator.lower():
                doi = _evidence.normalize_doi(locator)
            elif "doi.org/" in canonical_url.lower():
                doi = _evidence.normalize_doi(canonical_url)
            if doi:
                self.record_by_doi[doi] = rec
                if status == "verified":
                    self.verified_dois.add(doi)

            aid = ""
            if eid.startswith("paper:arxiv:"):
                aid = _normalize_arxiv_id(eid[len("paper:arxiv:"):])
            elif _ARXIV_PREFIX_RE.search(locator):
                aid = _normalize_arxiv_id(locator)
            else:
                aid = _arxiv_from_url(canonical_url)
            if aid:
                self.record_by_arxiv[aid] = rec
                self.record_by_arxiv[_strip_arxiv_version(aid)] = rec
                if status == "verified":
                    self.verified_arxiv.add(aid)
                    self.verified_arxiv.add(_strip_arxiv_version(aid))

            if status == "verified" and _CJK_RE.search(str(rec.get("title") or "")):
                self.has_verified_cjk_paper = True

        if etype == "repo":
            repo_key = ""
            if eid.startswith("repo:github:") and not eid.startswith("repo:github:query:"):
                repo_key = eid[len("repo:github:"):].strip().lower()
            elif "/" in locator and " " not in locator and not locator.lower().startswith("http"):
                repo_key = locator.strip("/").lower()
            elif canonical_url:
                repo_key = _extract_github_owner_repo(canonical_url)
            if repo_key:
                self.record_by_repo[repo_key] = rec
                if status == "verified":
                    self.verified_repos.add(repo_key)

        if etype == "package":
            parts = eid.split(":", 2) if eid.startswith("pkg:") else []
            id_eco = parts[1].strip().lower() if len(parts) == 3 else ""
            eco = str(raw_ref.get("ecosystem") or id_eco or source).strip().lower()
            id_name, id_ver = _package_identity(parts[2], eco) if id_eco else ("", "")
            loc_name, loc_ver = _package_identity(locator, eco)
            norm_name = id_name or loc_name
            ecosystems = {e for e in (eco, id_eco, source) if e in ("pypi", "crates", "npm", "go", "maven")}
            same_package = not id_name or not loc_name or id_name == loc_name
            if eco and norm_name and status == "verified" and same_package and len(ecosystems) <= 1:
                self.verified_packages.add((eco, norm_name))
                # Never substitute a query, an evidence ID or a "latest" field for an observed version.
                version = str(rec.get("version_or_date") or "").strip()
                requested = raw_ref.get("requested_version")
                if (version and raw_ref.get("version_exists", True) is True
                        and requested in (None, "", version) and id_ver in ("", version)
                        and loc_ver in ("", version)):
                    self.verified_package_versions.add((eco, norm_name, version))

        for u_cand in (canonical_url, locator if locator.lower().startswith(("http://", "https://")) else ""):
            if u_cand:
                uk = _evidence.normalize_url_key(u_cand)
                if uk:
                    self.record_by_url[uk] = rec
                    if status == "verified":
                        self.verified_urls.add(uk)
                gh = _extract_github_owner_repo(u_cand)
                if gh:
                    self.record_by_repo[gh] = rec
                    if status == "verified":
                        self.verified_repos.add(gh)
                if "doi.org/" in u_cand.lower():
                    d = _evidence.normalize_doi(u_cand)
                    if d.startswith("10."):
                        self.record_by_doi[d] = rec
                        if status == "verified":
                            self.verified_dois.add(d)

        if status in ("source_failed", "blocked"):
            self.failed_sources_detail.append(f"{source or etype}:{status}")

    def add_payload(self, data: Any) -> None:
        if isinstance(data, list):
            for item in data:
                if not isinstance(item, dict):
                    raise ValueError("Evidence 数组元素必须为 JSON 对象")
                self.add_payload(item)
            return

        if not isinstance(data, dict):
            raise ValueError("Evidence JSON 顶层必须为对象或数组")

        # 标准 v2.0 envelope
        if "evidence" in data:
            ev_list = data.get("evidence")
            if not isinstance(ev_list, list):
                raise ValueError("Evidence JSON 中 'evidence' 字段必须为数组")
            ss = data.get("source_status") if isinstance(data.get("source_status"), dict) else {}
            ok_list = [str(s).strip().lower() for s in (ss.get("ok") or []) if str(s).strip()]
            failed_list = ss.get("failed") or []
            exit_code = data.get("exit_code")
            for s in ok_list:
                self.all_ok_sources.add(s)
            if (exit_code == _evidence.EXIT_SOURCE_FAILED or failed_list) and not ok_list and not ev_list:
                self.failed_envelopes.append(
                    {"exit_code": exit_code, "ok": ok_list, "failed": failed_list}
                )
            for item in ev_list:
                if not isinstance(item, dict):
                    raise ValueError("'evidence' 数组内元素必须为对象")
                self.add_record(item)
            return

        # 单条 Evidence 记录
        if "evidence_id" in data or ("entity_type" in data and "status" in data):
            self.add_record(data)
            return

        raise ValueError("无法识别的 Evidence JSON 结构（缺少 'evidence' 或 'evidence_id'/'entity_type'）")

    def finalize_source_status(self) -> None:
        # Do not let a success for a different locator erase a failed query.
        def key(r):
            return (r.get("source"), r.get("entity_type"), r.get("locator"),
                    (r.get("raw_ref") or {}).get("requested_version"),
                    r.get("evidence_id"))

        # A failed observation stays unresolved until a *later* result for
        # the same version. Unordered or undated records cannot prove recovery.
        def instant(r):
            try:
                t = datetime.fromisoformat(str(r.get("checked_at", "")).replace("Z", "+00:00"))
                return t if t.tzinfo is not None else None
            except ValueError:
                return None

        resolved = {}
        for r in self.records:
            if r.get("status") in ("verified", "not_found") and r.get("locator"):
                t = instant(r)
                if t:
                    resolved[key(r)] = max(t, resolved.get(key(r), t))
        self.unresolved = []
        for r in self.records:
            if r.get("status") in ("source_failed", "blocked"):
                t = instant(r)
                if not t or resolved.get(key(r), t) <= t:
                    self.unresolved.append(r)
        self.has_failed_without_ok = bool(self.failed_envelopes or self.unresolved)

    def failure_applies(self, sentence):
        if not self.has_failed_without_ok:
            return False
        if self.unresolved:
            packages = [r for r in self.unresolved if r.get("entity_type") == "package"]
            mentioned = [r for r in self.records if r.get("entity_type") == "package"
                         and r.get("title") and re.search(
                             r"(?<![\w.-])" + re.escape(r["title"]) + r"(?![\w-]|\.[a-z0-9])",
                             sentence, re.I | re.ASCII)]
            if mentioned or "包" in sentence:
                return bool(packages) and (not mentioned or any(r in packages for r in mentioned))
        return True

    def is_doi_verified(self, doi: str) -> bool:
        return _evidence.normalize_doi(doi) in self.verified_dois

    def is_arxiv_verified(self, arxiv_id: str) -> bool:
        norm = _normalize_arxiv_id(arxiv_id)
        return norm in self.verified_arxiv

    def is_url_verified(self, url: str) -> bool:
        uk = _evidence.normalize_url_key(url)
        return bool(uk and uk in self.verified_urls)

    def is_repo_verified(self, repo: str) -> bool:
        return (repo or "").strip().lower() in self.verified_repos

    def is_package_verified(self, ecosystem: str, name: str, version: str | None = None) -> bool:
        eco = (ecosystem or "").strip().lower()
        norm = _normalize_pkg_name(eco, name)
        if version:
            return (eco, norm, version.strip()) in self.verified_package_versions
        return (eco, norm) in self.verified_packages


def load_evidence_files(paths: list[str]) -> EvidenceIndex:
    idx = EvidenceIndex()
    for path_str in paths:
        p = Path(path_str)
        if not p.exists() or not p.is_file():
            raise FileNotFoundError(f"Evidence 文件不存在: {path_str}")
        try:
            text = p.read_text(encoding="utf-8-sig")
            data = json.loads(text)
        except Exception as exc:
            raise ValueError(f"Evidence JSON 解析失败 ({path_str}): {exc}") from exc
        idx.add_payload(data)
    idx.finalize_source_status()
    return idx


# --- R01 实体抽取 ---

def _extract_install_packages(line: str) -> list[dict[str, Any]]:
    """从单行安装指令中抽取生态、包名与可选精确版本。"""
    found: list[dict[str, Any]] = []

    def _split_flags_and_specs(raw: str) -> list[str]:
        tokens = raw.strip().split()
        out: list[str] = []
        skip_next = False
        value_flags = {
            "-r", "--requirement", "-c", "--constraint", "-i", "--index-url",
            "--extra-index-url", "-f", "--find-links", "-t", "--target",
            "--prefix", "--root", "--src", "--features", "-F", "--path",
            "--registry", "--tag",
        }
        for tok in tokens:
            if skip_next:
                skip_next = False
                continue
            cleaned = tok.strip("\"'`,;")
            if not cleaned:
                continue
            if cleaned.startswith("#"):
                break
            if cleaned in value_flags:
                skip_next = True
                continue
            if cleaned.startswith("-"):
                continue
            if cleaned in (".", "./", "..", "\\"):
                continue
            if _PLACEHOLDER_TOKEN_RE.search(cleaned) or "<" in cleaned or ">" in cleaned:
                continue
            if cleaned.startswith(("http://", "https://", "git+", "file:")):
                continue
            out.append(cleaned.rstrip(".,)"))
        return out

    # pip install
    for m in _PIP_INSTALL_RE.finditer(line):
        for spec in _split_flags_and_specs(m.group(1)):
            if spec.endswith((".whl", ".txt", ".tar.gz", ".zip")) or "/" in spec or "\\" in spec:
                continue
            # 处理 extras 如 uvicorn[standard]==0.29.0
            ver = None
            name = spec
            if "==" in spec:
                name, ver = spec.split("==", 1)
                ver = ver.strip()
            else:
                name = re.split(r"[><=~!]", spec, maxsplit=1)[0]
            name = re.sub(r"\[.*\]$", "", name).strip()
            if name and re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$", name):
                found.append(
                    {
                        "kind": "package",
                        "ecosystem": "pypi",
                        "name": name,
                        "version": ver or None,
                        "entity": f"pypi:{name}=={ver}" if ver else f"pypi:{name}",
                        "start": m.start(),
                        "end": m.end(),
                    }
                )

    # npm install / i / add
    for m in _NPM_INSTALL_RE.finditer(line):
        for spec in _split_flags_and_specs(m.group(1)):
            if spec.endswith(".tgz"):
                continue
            name = spec
            ver = None
            at_idx = spec.rfind("@", 1)
            if at_idx > 0:
                name, ver = spec[:at_idx], spec[at_idx + 1:]
            if name.startswith("@"):
                if "/" not in name:
                    continue
                valid = bool(re.match(r"^@[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", name))
            else:
                valid = bool(re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$", name))
            if valid:
                # 排除 ^ / ~ / latest 等范围标签作为精确版本
                exact_ver = ver if (ver and re.match(r"^\d", ver)) else None
                found.append(
                    {
                        "kind": "package",
                        "ecosystem": "npm",
                        "name": name,
                        "version": exact_ver,
                        "entity": f"npm:{name}@{exact_ver}" if exact_ver else f"npm:{name}",
                        "start": m.start(),
                        "end": m.end(),
                    }
                )

    # cargo add
    for m in _CARGO_ADD_RE.finditer(line):
        for spec in _split_flags_and_specs(m.group(1)):
            name = spec
            ver = None
            if "@" in spec:
                name, ver = spec.split("@", 1)
            if re.match(r"^[A-Za-z0-9][A-Za-z0-9_-]*$", name):
                exact_ver = ver if (ver and re.match(r"^\d", ver)) else None
                found.append(
                    {
                        "kind": "package",
                        "ecosystem": "crates",
                        "name": name,
                        "version": exact_ver,
                        "entity": f"crates:{name}@{exact_ver}" if exact_ver else f"crates:{name}",
                        "start": m.start(),
                        "end": m.end(),
                    }
                )

    # go get
    for m in _GO_GET_RE.finditer(line):
        for spec in _split_flags_and_specs(m.group(1)):
            name = spec
            ver = None
            at_idx = spec.rfind("@", 1)
            if at_idx > 0:
                name, ver = spec[:at_idx], spec[at_idx + 1:]
            if "/" in name and re.match(r"^[A-Za-z0-9.-]+/[A-Za-z0-9_./-]+$", name):
                exact_ver = ver if (ver and ver.lower() != "latest" and ver.startswith("v")) else None
                found.append(
                    {
                        "kind": "package",
                        "ecosystem": "go",
                        "name": name,
                        "version": exact_ver,
                        "entity": f"go:{name}@{exact_ver}" if exact_ver else f"go:{name}",
                        "start": m.start(),
                        "end": m.end(),
                    }
                )

    # mvn -Dartifact=group:artifact[:version]
    for m in _MVN_ARTIFACT_RE.finditer(line):
        parts = m.group(1).split(":")
        if len(parts) >= 2:
            gav_name = f"{parts[0]}:{parts[1]}"
            ver = parts[2] if len(parts) >= 3 and parts[2] else None
            found.append(
                {
                    "kind": "package",
                    "ecosystem": "maven",
                    "name": gav_name,
                    "version": ver,
                    "entity": f"maven:{gav_name}:{ver}" if ver else f"maven:{gav_name}",
                    "start": m.start(),
                    "end": m.end(),
                }
            )

    return found


def _marker_only(line: str, tail: str) -> bool:
    # Explicit examples and lists of unverified IDs are allowed. A trailing
    # label cannot confer verified status or excuse a recommendation.
    marker = _EXEMPT_MARKER_RE.match(tail)
    if re.search(r"请引用|推荐使用|建议安装|已实证|已经核实|verified source", line, re.I):
        return False
    return bool(marker and ("示例" in marker[0] or
                re.match(r"^\s*(?:明确)?未核验[：:]", line)))


def _negative_reference(ent, idx):
    if ent["kind"] != "url":
        return False
    line = ent["snippet"]
    key = _evidence.normalize_url_key(ent["entity"])
    records = [r for r in idx.records if any(
        _evidence.normalize_url_key(u) == key for u in
        (r.get("canonical_url"), r.get("locator")) if u and u.startswith(("https://", "http://")))]
    if not records or any(r.get("status") == "verified" for r in records):
        return False
    if re.search(r"推荐使用|已实证|请引用|建议安装", line):
        return False
    # Keep denials local to this reference. Avoid exempting an entire list.
    if len(_URL_RE.findall(line)) != 1:
        return False
    if re.search(r"404|未找到|未命中", line):
        return all(r.get("status") == "not_found" for r in records)
    return (bool(re.search(r"无法核验|访问受限|被拦截|超时", line)) and
            all(r.get("status") in ("source_failed", "blocked") for r in records))


def _extract_entities_from_draft(lines: list[str], fenced_mask: list[bool]) -> list[dict[str, Any]]:
    """按优先级从草稿抽取外部实体并去重避免同一出现重复计错。"""
    entities: list[dict[str, Any]] = []

    for idx, line in enumerate(lines):
        line_no = idx + 1
        in_fence = fenced_mask[idx]
        inline_spans = [m.span() for m in _INLINE_CODE_RE.finditer(line)]
        consumed: list[tuple[int, int]] = []

        # 1. URL（包含 GitHub URL / DOI URL / arXiv URL 的归一，避免同一次出现重复计数）
        for m in _URL_RE.finditer(line):
            start, end = m.span()
            raw_url = _clean_extracted_token(m.group(0))
            tail = line[end:]

            if _marker_only(line, tail):
                consumed.append((start, end))
                continue

            in_code = in_fence or _is_inside_spans(start, end, inline_spans)
            raw_token_end = end
            while raw_token_end < len(line) and line[raw_token_end] not in " \t\r\n`'\"()[]":
                raw_token_end += 1
            full_url_token = line[start:raw_token_end]
            if in_code and (
                "<" in full_url_token
                or ">" in full_url_token
                or "{" in full_url_token
                or "}" in full_url_token
            ):
                consumed.append((start, raw_token_end))
                continue
            if _PLACEHOLDER_TOKEN_RE.search(full_url_token):
                consumed.append((start, raw_token_end))
                continue

            try:
                parsed = urllib.parse.urlsplit(raw_url)
                host = (parsed.hostname or "").lower()
            except Exception:
                host = ""
            if _is_exempt_host(host):
                consumed.append((start, end))
                continue

            consumed.append((start, end))

            if host in ("doi.org", "dx.doi.org"):
                norm_doi = _evidence.normalize_doi(raw_url)
                if norm_doi.startswith("10."):
                    entities.append(
                        {
                            "kind": "doi",
                            "entity": norm_doi,
                            "line": line_no,
                            "snippet": line,
                        }
                    )
                continue

            if host in ("github.com", "www.github.com") and _extract_github_owner_repo(raw_url):
                repo_key = _extract_github_owner_repo(raw_url)
                if repo_key:
                    entities.append(
                        {
                            "kind": "repo",
                            "entity": repo_key,
                            "line": line_no,
                            "snippet": line,
                        }
                    )
                continue

            if host in ("arxiv.org", "www.arxiv.org", "export.arxiv.org"):
                aid = _arxiv_from_url(raw_url)
                if aid:
                    entities.append(
                        {
                            "kind": "arxiv",
                            "entity": aid,
                            "line": line_no,
                            "snippet": line,
                        }
                    )
                    continue

            entities.append(
                {
                    "kind": "url",
                    "entity": raw_url,
                    "line": line_no,
                    "snippet": line,
                }
            )

        # 2. 裸 DOI（排除已被 URL 消费的区间）
        for m in _DOI_RE.finditer(line):
            start, end = m.span(1)
            if _overlaps_any(start, end, consumed):
                continue
            raw_doi = _clean_extracted_token(m.group(1))
            tail = line[end:]
            if _marker_only(line, tail) or _PLACEHOLDER_TOKEN_RE.search(raw_doi):
                consumed.append((start, end))
                continue
            norm_doi = _evidence.normalize_doi(raw_doi)
            if norm_doi.startswith("10."):
                consumed.append((start, end))
                entities.append(
                    {
                        "kind": "doi",
                        "entity": norm_doi,
                        "line": line_no,
                        "snippet": line,
                    }
                )

        # 3. 裸 arXiv ID
        for pattern in (_ARXIV_PREFIX_RE, _ARXIV_BARE_RE):
            for m in pattern.finditer(line):
                start, end = m.span(1)
                if _overlaps_any(start, end, consumed):
                    continue
                if in_fence:
                    continue
                tail = line[end:]
                if _marker_only(line, tail):
                    consumed.append((start, end))
                    continue
                aid = _normalize_arxiv_id(m.group(1))
                consumed.append((start, end))
                entities.append(
                    {
                        "kind": "arxiv",
                        "entity": aid,
                        "line": line_no,
                        "snippet": line,
                    }
                )

        # 4. 裸 GitHub owner/repo（仅在存在仓库语境或明确反引号时抽取，避免误判本地路径/MIME）
        if not in_fence and _REPO_CONTEXT_RE.search(line):
            for m in _BARE_REPO_RE.finditer(line):
                start, end = m.span(1)
                if _overlaps_any(start, end, consumed):
                    continue
                cand = m.group(1).strip()
                owner, repo = cand.split("/", 1)
                if owner.lower() in _LOCAL_DIR_PREFIXES or owner.lower() in _GITHUB_URL_PATH_RESERVED:
                    continue
                if _FILE_EXT_RE.search(repo):
                    continue
                if owner.isdigit() or repo.isdigit():
                    continue
                tail = line[end:]
                if _marker_only(line, tail) or _PLACEHOLDER_TOKEN_RE.search(cand):
                    continue
                consumed.append((start, end))
                entities.append(
                    {
                        "kind": "repo",
                        "entity": cand.lower(),
                        "line": line_no,
                        "snippet": line,
                    }
                )

        # 5. 安装指令包名（围栏代码块与正文均需扫描）
        for pkg_ent in _extract_install_packages(line):
            tail = line[pkg_ent["end"]:]
            if _marker_only(line, tail):
                continue
            pkg_ent["line"] = line_no
            pkg_ent["snippet"] = line
            entities.append(pkg_ent)

    # 6. 多行 Maven <dependency> 块
    full_text = "\n".join(lines)
    for m in _MVN_DEP_BLOCK_RE.finditer(full_text):
        g, a, v = m.group(1).strip(), m.group(2).strip(), (m.group(3) or "").strip()
        if _PLACEHOLDER_TOKEN_RE.search(g) or _PLACEHOLDER_TOKEN_RE.search(a):
            continue
        if v and _PLACEHOLDER_TOKEN_RE.search(v):
            v = ""
        line_no = full_text.count("\n", 0, m.start()) + 1
        snippet = lines[line_no - 1] if 0 <= line_no - 1 < len(lines) else m.group(0)
        entities.append(
            {
                "kind": "package",
                "ecosystem": "maven",
                "name": f"{g}:{a}",
                "version": v or None,
                "entity": f"maven:{g}:{a}:{v}" if v else f"maven:{g}:{a}",
                "line": line_no,
                "snippet": snippet,
            }
        )

    return entities


def _is_entity_verified(ent: dict[str, Any], idx: EvidenceIndex) -> bool:
    kind = ent["kind"]
    if kind == "doi":
        return idx.is_doi_verified(ent["entity"])
    if kind == "arxiv":
        return idx.is_arxiv_verified(ent["entity"])
    if kind == "url":
        return idx.is_url_verified(ent["entity"])
    if kind == "repo":
        return idx.is_repo_verified(ent["entity"])
    if kind == "package":
        return idx.is_package_verified(ent["ecosystem"], ent["name"], ent.get("version"))
    return False


def _live_check_entity(ent: dict[str, Any]) -> tuple[str, str]:
    """调用兄弟脚本只读复核单个未登记实体。

    返回 (status, detail)，status 取值:
        'verified' | 'not_found' | 'ambiguous' | 'source_failed'
    """
    kind = ent["kind"]
    if kind == "doi":
        lookup_mod = _import_sibling("lookup")
        try:
            results, errors = lookup_mod.lookup_by_doi(ent["entity"], include_abstract=False)
        except Exception as exc:
            return "source_failed", _evidence.sanitize_secret_text(f"{type(exc).__name__}: {exc}")
        if results:
            return "verified", "live lookup_by_doi 命中"
        if not errors:
            return "not_found", "live lookup_by_doi 返回 404/未命中"
        return "source_failed", "; ".join(f"{s}:{e}" for s, e in errors)

    if kind == "arxiv":
        lookup_mod = _import_sibling("lookup")
        target = _normalize_arxiv_id(ent["entity"])
        try:
            rows = lookup_mod.query_arxiv(f"id:{target}", 1, False)
        except Exception as exc:
            return "source_failed", _evidence.sanitize_secret_text(f"{type(exc).__name__}: {exc}")
        for r in rows or []:
            rid = _normalize_arxiv_id(str(r.get("id") or "")) or _arxiv_from_url(str(r.get("url") or ""))
            if target in (rid, _strip_arxiv_version(rid)):
                return "verified", "live query_arxiv 命中"
            if _strip_arxiv_version(rid) == _strip_arxiv_version(target):
                return "ambiguous", "找到同一编号，指定版本未核实"
        return "not_found", "live query_arxiv 未命中"

    if kind == "url":
        url_mod = _import_sibling("url_verify")
        try:
            records, _, _, _ = url_mod.verify_urls([ent["entity"]], excerpt_chars=400, timeout=12)
        except Exception as exc:
            return "source_failed", _evidence.sanitize_secret_text(f"{type(exc).__name__}: {exc}")
        if not records:
            return "source_failed", "verify_urls 返回空"
        st = str(records[0].get("status") or "source_failed")
        return st, f"live url_verify status={st}"

    if kind == "repo":
        gh_mod = _import_sibling("github_lookup")
        try:
            _, items = gh_mod.inspect_single_repo(
                ent["entity"], check_files=False, fetch_readme=False
            )
        except Exception as exc:
            return "source_failed", _evidence.sanitize_secret_text(f"{type(exc).__name__}: {exc}")
        if items:
            if any(str(r.get("full_name") or "").lower() == ent["entity"].lower() for r in items):
                return "verified", "live inspect_single_repo 命中"
            return "ambiguous", "返回的仓库与目标不一致"
        return "not_found", "live inspect_single_repo 返回 404"

    if kind == "package":
        pkg_mod = _import_sibling("pkg_lookup")
        eco = ent["ecosystem"]
        name = ent["name"]
        ver = ent.get("version")
        try:
            records, _, _, _ = pkg_mod.lookup_packages(
                [name], eco, version=ver, timeout=15
            )
        except Exception as exc:
            return "source_failed", _evidence.sanitize_secret_text(f"{type(exc).__name__}: {exc}")
        if not records:
            return "source_failed", "lookup_packages 返回空"
        st = str(records[0].get("status") or "source_failed")
        if st == "verified":
            local = EvidenceIndex()
            local.add_record(records[0])
            if not local.is_package_verified(eco, name, ver):
                return "ambiguous", "返回的包名、生态或版本不匹配"
        return st, f"live pkg_lookup status={st}"

    return "source_failed", f"未知实体类型: {kind}"


def _run_r01(
    lines: list[str],
    fenced_mask: list[bool],
    idx: EvidenceIndex,
    severity: str,
    live_check: bool,
    max_live: int,
) -> tuple[list[dict[str, Any]], int, int, bool]:
    findings: list[dict[str, Any]] = []
    live_checked = 0
    live_failed = 0
    live_cap_reached = False
    live_cache: dict[tuple[str, str], tuple[str, str]] = {}

    extracted = _extract_entities_from_draft(lines, fenced_mask)
    seen_reported: set[tuple[str, str]] = set()

    for ent in extracted:
        if _is_entity_verified(ent, idx) or _negative_reference(ent, idx):
            continue

        dedup_key = (ent["kind"], ent["entity"])
        if dedup_key in seen_reported:
            continue

        if live_check:
            if dedup_key in live_cache:
                live_st, live_detail = live_cache[dedup_key]
            elif live_checked < max_live:
                live_checked += 1
                live_st, live_detail = _live_check_entity(ent)
                live_cache[dedup_key] = (live_st, live_detail)
                if live_st in ("source_failed", "blocked"):
                    live_failed += 1
            else:
                live_cap_reached = True
                live_st, live_detail = "unverified", f"已达 --max-live={max_live} 熔断上限，未发起在线复核"

            if live_st == "verified":
                continue

            seen_reported.add(dedup_key)
            if live_st == "not_found":
                msg = f"草稿包含未登记且实时复核未命中的外部实体（{ent['kind']}）: {ent['entity']}"
                hint = "删除该不存在或伪造的实体，或更换为前置核验脚本已确认的真实实体"
            elif live_st in ("source_failed", "blocked"):
                msg = f"草稿包含未登记实体且在线兜底复核失败（{live_detail}）: {ent['entity']}"
                hint = "网络/限流导致无法复核，请先标注 [未核验/检索失败] 或待恢复后调用前置脚本补核"
            else:
                msg = f"草稿包含未登记的外部实体（{live_detail}）: {ent['entity']}"
                hint = "删除该未核验实体，或调用对应前置脚本取得 verified 证据后重审"

            findings.append(
                _make_finding(
                    rule_id="R01",
                    severity=severity,
                    line=ent["line"],
                    snippet=ent["snippet"],
                    entity=ent["entity"],
                    status=live_st,
                    message=msg,
                    fix_hint=hint,
                )
            )
        else:
            seen_reported.add(dedup_key)
            findings.append(
                _make_finding(
                    rule_id="R01",
                    severity=severity,
                    line=ent["line"],
                    snippet=ent["snippet"],
                    entity=ent["entity"],
                    status="unverified",
                    message=f"草稿包含未在 --evidence 中登记且已核实的外部实体（{ent['kind']}）: {ent['entity']}",
                    fix_hint="删除该未核验实体，或调用对应前置脚本取得 verified 证据后重审",
                )
            )

    return findings, live_checked, live_failed, live_cap_reached


# --- R02 参考文献与正文编号一致性 ---

def _run_r02(lines: list[str], fenced_mask: list[bool], severity: str) -> list[dict[str, Any]]:
    if severity == "off":
        return []
    findings: list[dict[str, Any]] = []

    ref_idx: int | None = None
    ref_heading_level = 0
    for i, line in enumerate(lines):
        if fenced_mask[i]:
            continue
        if _REF_HEADING_RE.match(line):
            ref_idx = i
            hm = _ANY_HEADING_RE.match(line)
            ref_heading_level = len(hm.group(1)) if hm else 0
            break

    if ref_idx is None:
        return []

    ref_end = len(lines)
    for i in range(ref_idx + 1, len(lines)):
        if fenced_mask[i]:
            continue
        hm = _ANY_HEADING_RE.match(lines[i])
        if hm and (ref_heading_level == 0 or len(hm.group(1)) <= ref_heading_level):
            ref_end = i
            break

    # 收集文末参考文献编号
    ref_nums: dict[int, tuple[int, str]] = {}
    for i in range(ref_idx + 1, ref_end):
        if fenced_mask[i]:
            continue
        m = _REF_ITEM_RE.match(lines[i])
        if m:
            num = int(m.group(1))
            ref_nums.setdefault(num, (i + 1, lines[i]))

    # 收集正文引用编号 & 连续堆砌 >=4 个 [n]
    body_nums: dict[int, tuple[int, str]] = {}
    for i in range(0, ref_idx):
        if fenced_mask[i]:
            continue
        raw_line = lines[i]
        if _CHECKBOX_RE.match(raw_line):
            raw_line = re.sub(r"\[[ xX]\]", "   ", raw_line, count=1)
        cleaned = _INLINE_CODE_RE.sub("", raw_line)
        cleaned = _MD_LINK_RE.sub("", cleaned)

        for cm in _CITE_MULTI_CLUSTER_RE.finditer(cleaned):
            findings.append(
                _make_finding(
                    rule_id="R02",
                    severity="warn",
                    line=i + 1,
                    snippet=lines[i],
                    entity=cm.group(0).strip(),
                    status="clustered_citations",
                    message="单句连续堆砌 4 个及以上文献编号，建议拆句挂具体出处",
                    fix_hint="拆分笼统长句，为每个具体论断挂对应的单个或少量编号",
                )
            )

        for m in _CITE_SINGLE_RE.finditer(cleaned):
            num = int(m.group(1))
            body_nums.setdefault(num, (i + 1, lines[i]))

    # 悬空引用：正文有、文末无
    for num in sorted(set(body_nums) - set(ref_nums)):
        ln, snip = body_nums[num]
        findings.append(
            _make_finding(
                rule_id="R02",
                severity=severity,
                line=ln,
                snippet=snip,
                entity=f"[{num}]",
                status="dangling_citation",
                message=f"正文引用了 [{num}]，但文末参考文献列表缺少该编号",
                fix_hint="补齐文末对应参考文献条目，或删除正文悬空编号",
            )
        )

    # 凑数未引条目：文末有、正文无
    for num in sorted(set(ref_nums) - set(body_nums)):
        ln, snip = ref_nums[num]
        findings.append(
            _make_finding(
                rule_id="R02",
                severity=severity,
                line=ln,
                snippet=snip,
                entity=f"[{num}]",
                status="unused_reference",
                message=f"文末参考文献列出了 [{num}]，但正文从未引用",
                fix_hint="在正文中实际引用该文献，或删除未被引用的凑数条目",
            )
        )

    return findings


# --- R03 空泛无主权威话术 ---

def _run_r03(lines: list[str], fenced_mask: list[bool], severity: str) -> list[dict[str, Any]]:
    if severity == "off":
        return []
    findings: list[dict[str, Any]] = []

    for i, line in enumerate(lines):
        if fenced_mask[i]:
            continue
        if line.lstrip().startswith("#") and not line.lstrip().startswith("# "):
            continue
        quoted_spans = [m.span() for m in _QUOTED_SPAN_RE.finditer(line)]
        for m in _VAGUE_AUTHORITY_RE.finditer(line):
            if m[0] == "据统计" and line[:m.start()].endswith("证"):
                continue
            start, end = m.span()
            if _is_inside_spans(start, end, quoted_spans):
                continue
            s_start, s_end = _sentence_bounds(line, start)
            sentence = line[s_start:s_end]
            if _SOURCE_ANCHOR_RE.search(sentence):
                continue
            findings.append(
                _make_finding(
                    rule_id="R03",
                    severity=severity,
                    line=i + 1,
                    snippet=sentence.strip() or line,
                    entity=m.group(0),
                    status="unanchored_authority",
                    message=f"检测到空泛无主权威话术“{m.group(0)}”，同句缺少编号/链接/证据标签或材料名",
                    fix_hint="补充具体出处编号/链接，或改为 [推断/建议] 并删除权威背书词",
                )
            )
    return findings


# --- R04 量化指标与数字溯源提示 ---

def _build_ref_line_map(lines: list[str], fenced_mask: list[bool]) -> dict[int, str]:
    ref_idx: int | None = None
    for i, line in enumerate(lines):
        if not fenced_mask[i] and _REF_HEADING_RE.match(line):
            ref_idx = i
            break
    if ref_idx is None:
        return {}
    ref_map: dict[int, str] = {}
    for i in range(ref_idx + 1, len(lines)):
        if fenced_mask[i]:
            continue
        m = _REF_ITEM_RE.match(lines[i])
        if m:
            ref_map[int(m.group(1))] = lines[i]
    return ref_map


def _find_evidence_for_sentence(
    sentence: str, ref_map: dict[int, str], idx: EvidenceIndex
) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    seen_ids: set[int] = set()

    def _add(rec: dict[str, Any] | None) -> None:
        if rec is not None and id(rec) not in seen_ids:
            seen_ids.add(id(rec))
            matched.append(rec)

    def _scan_text(txt: str) -> None:
        for dm in _DOI_RE.finditer(txt):
            d = _evidence.normalize_doi(dm.group(1))
            _add(idx.record_by_doi.get(d))
        for um in _URL_RE.finditer(txt):
            raw_u = _clean_extracted_token(um.group(0))
            _add(idx.record_by_url.get(_evidence.normalize_url_key(raw_u)))
            if "doi.org/" in raw_u.lower():
                _add(idx.record_by_doi.get(_evidence.normalize_doi(raw_u)))
        for am in _ARXIV_PREFIX_RE.finditer(txt):
            aid = _normalize_arxiv_id(am.group(1))
            _add(idx.record_by_arxiv.get(aid))

    _scan_text(sentence)
    for cm in _CITE_SINGLE_RE.finditer(sentence):
        num = int(cm.group(1))
        ref_line = ref_map.get(num, "")
        if ref_line:
            _scan_text(ref_line)
    return matched


def _run_r04(
    lines: list[str], fenced_mask: list[bool], idx: EvidenceIndex, severity: str
) -> list[dict[str, Any]]:
    if severity == "off":
        return []
    findings: list[dict[str, Any]] = []
    ref_map = _build_ref_line_map(lines, fenced_mask)

    for i, line in enumerate(lines):
        if fenced_mask[i]:
            continue
        stripped = line.strip()
        if not stripped or _TABLE_SEP_RE.match(stripped) or _DATE_OR_VER_LINE_RE.match(stripped):
            continue
        if stripped.startswith("|") and not re.search(r"(?:提升|降低|加速|节省|准确率|精确率|召回率|F1|BLEU|ROUGE|倍|%)", stripped):
            continue
        if _REF_HEADING_RE.match(line):
            break

        cleaned = _INLINE_CODE_RE.sub("", line)
        seen_sent: set[tuple[int, int]] = set()
        for m in _QUANT_METRIC_RE.finditer(cleaned):
            s_start, s_end = _sentence_bounds(cleaned, m.start())
            if (s_start, s_end) in seen_sent:
                continue
            sentence = cleaned[s_start:s_end].strip()
            if not sentence or _QUANT_EXEMPT_RE.search(sentence):
                continue

            metric_str = (m.group("pct") or m.group("mult") or m.group("val") or m.group(0)).strip()
            # 跳过纯小版本号或端口语境
            if re.fullmatch(r"\d+\.\d+", metric_str) and re.search(r"\bv" + re.escape(metric_str), sentence, re.IGNORECASE):
                continue

            seen_sent.add((s_start, s_end))
            has_anchor = bool(_SOURCE_ANCHOR_RE.search(sentence))
            if not has_anchor:
                findings.append(
                    _make_finding(
                        rule_id="R04",
                        severity="warn",
                        line=i + 1,
                        snippet=sentence,
                        entity=metric_str,
                        status="untraced_number",
                        message=f"量化指标/数字“{metric_str}”所在陈述句缺少明确出处",
                        fix_hint="核对原文补充引用编号/链接；如系估计请标注 [推断/建议] 或“粗估/约”",
                    )
                )
                continue

            # 若关联证据均为 abstract/excerpt，检查数字字符串是否出现在 excerpt 中
            ev_recs = _find_evidence_for_sentence(sentence, ref_map, idx)
            partial_recs = [
                r for r in ev_recs if str(r.get("evidence_scope") or "") in ("abstract", "excerpt")
            ]
            if ev_recs and len(partial_recs) == len(ev_recs):
                num_core = re.sub(r"\s*倍$", "", metric_str).strip()
                num_bare = num_core.rstrip("%")
                normalize = _import_sibling("number_normalize").normalize
                found_in_excerpt = any(
                    (normalize(num_core) in normalize(str(r.get("excerpt") or "")))
                    or (num_bare and num_bare in str(r.get("excerpt") or ""))
                    for r in partial_recs
                )
                if not found_in_excerpt:
                    findings.append(
                        _make_finding(
                            rule_id="R04",
                            severity="warn",
                            line=i + 1,
                            snippet=sentence,
                            entity=metric_str,
                            status="number_not_in_excerpt",
                            message=f"所引证据仅包含摘要/片段（abstract/excerpt），且未在摘录中找到数字“{metric_str}”",
                            fix_hint="核对全文确认该数字真实存在；若摘要未提及，请删去并改写",
                        )
                    )

    return findings


# --- R05 否定性“空白/不存在”前提校验 ---

def _run_r05(
    lines: list[str], fenced_mask: list[bool], idx: EvidenceIndex, severity: str
) -> list[dict[str, Any]]:
    if severity == "off" or not idx.has_failed_without_ok:
        return []
    findings: list[dict[str, Any]] = []

    for i, line in enumerate(lines):
        if fenced_mask[i]:
            continue
        quoted_spans = [m.span() for m in _QUOTED_SPAN_RE.finditer(line)]
        for m in _NEGATIVE_CLAIM_RE.finditer(line):
            start, end = m.span()
            if _is_inside_spans(start, end, quoted_spans):
                continue
            s_start, s_end = _sentence_bounds(line, start)
            sentence = line[s_start:s_end]
            if (_NEGATIVE_EXEMPT_RE.search(sentence) or not idx.failure_applies(sentence)
                    or _import_sibling("scope_check").HEDGE.search(line[s_start:start])):
                continue
            findings.append(
                _make_finding(
                    rule_id="R05",
                    severity=severity,
                    line=i + 1,
                    snippet=sentence.strip() or line,
                    entity=m.group(0),
                    status="source_failed_negative_claim",
                    message=f"对应查询仍有失败或限流记录，严禁断言“{m.group(0)}”",
                    fix_hint="将否定性结论改为如实报告“本轮未完成检索/因限流或离线未核验”及失败源",
                )
            )
    return findings


# --- R06 覆盖边界与时效声明检查 ---

def _run_r06(
    lines: list[str], fenced_mask: list[bool], idx: EvidenceIndex, severity: str
) -> list[dict[str, Any]]:
    if severity == "off":
        return []
    findings: list[dict[str, Any]] = []

    cov_idx: int | None = None
    for i, line in enumerate(lines):
        if fenced_mask[i]:
            continue
        if _COVERAGE_SECTION_LINE_RE.match(line):
            cov_idx = i

    if cov_idx is None:
        findings.append(
            _make_finding(
                rule_id="R06",
                severity=severity,
                line=len(lines) if lines else 1,
                snippet=lines[-1] if lines else "",
                entity="coverage_section",
                status="missing_coverage",
                message="草稿缺少“覆盖说明 / 核验边界 / 局限 / Coverage / Limitations”小节",
                fix_hint="在末尾补充覆盖说明（已查源、命中/采用数、未覆盖范围、核验日期）",
            )
        )
    else:
        cov_level = 0
        hm = _ANY_HEADING_RE.match(lines[cov_idx])
        if hm:
            cov_level = len(hm.group(1))
        sec_lines: list[str] = [lines[cov_idx]]
        for j in range(cov_idx + 1, len(lines)):
            if fenced_mask[j]:
                continue
            jm = _ANY_HEADING_RE.match(lines[j])
            if jm and cov_level > 0 and len(jm.group(1)) <= cov_level:
                break
            sec_lines.append(lines[j])
        sec_text = "\n".join(sec_lines)
        if not _COVERAGE_SOURCE_TOKEN_RE.search(sec_text):
            findings.append(
                _make_finding(
                    rule_id="R06",
                    severity=severity,
                    line=cov_idx + 1,
                    snippet=lines[cov_idx],
                    entity="coverage_sources",
                    status="missing_coverage_source",
                    message="覆盖边界小节未列出任何检索源名，也未说明离线/未核验状态",
                    fix_hint="明确列出至少一个已查源名（如 crossref/openalex/github/pypi）或离线/未核验说明",
                )
            )

    # 中文综述关键词检查
    non_fenced_text = "\n".join(line for line, mf in zip(lines, fenced_mask) if not mf)
    if _ZH_REVIEW_KW_RE.search(non_fenced_text) and not idx.has_verified_cjk_paper:
        if not _ZH_DB_NOTE_RE.search(non_fenced_text):
            findings.append(
                _make_finding(
                    rule_id="R06",
                    severity=severity,
                    line=cov_idx + 1 if cov_idx is not None else max(1, len(lines)),
                    snippet=lines[cov_idx] if cov_idx is not None else (lines[0] if lines else ""),
                    entity="zh_subscription_coverage",
                    status="missing_zh_db_disclosure",
                    message="草稿含中文综述内容且无已核实中文 DOI/PDF，但未注明中文订阅库未覆盖或附知网检索式",
                    fix_hint="在覆盖说明中注明未检索知网/万方/维普等中文订阅库，或附上可执行的知网检索式",
                )
            )

    return findings


# --- R07 本地路径/行号/符号实证校验 ---

def _run_r07(
    draft_text: str,
    lines: list[str],
    workspace: str | None,
    severity: str,
) -> list[dict[str, Any]]:
    if not workspace or severity == "off":
        return []
    local_mod = _import_sibling("local_verify")
    records = local_mod.verify_markdown_local_refs(draft_text, workspace)
    findings: list[dict[str, Any]] = []

    for rec in records:
        st = str(rec.get("status") or "").strip().lower()
        if st not in ("not_found", "blocked"):
            continue
        locator = str(rec.get("locator") or "").strip()
        if not locator:
            continue

        # 定位引用所在行以支持规划行豁免与精确行号报告
        matched_line_no = 1
        matched_snippet = locator
        exempt = False
        for i, line in enumerate(lines):
            if locator in line:
                matched_line_no = i + 1
                matched_snippet = line
                if _LINE_EXEMPT_LOCAL_RE.search(line):
                    exempt = True
                break
        if exempt:
            continue

        # 外部绝对路径且无 '..' 穿越时降级为 warn
        is_abs = locator.startswith(("/", "file://")) or bool(re.match(r"^[A-Za-z]:[\\/]", locator))
        has_traversal = ".." in locator.replace("\\", "/").split("/")
        eff_severity = "warn" if (st == "blocked" and is_abs and not has_traversal) else severity

        raw_ref = rec.get("raw_ref") if isinstance(rec.get("raw_ref"), dict) else {}
        reason = str(raw_ref.get("reason") or st)
        findings.append(
            _make_finding(
                rule_id="R07",
                severity=eff_severity,
                line=matched_line_no,
                snippet=matched_snippet,
                entity=locator,
                status=st,
                message=f"本地路径/行号/符号校验未通过（{reason}）: {locator}",
                fix_hint="修正错误的路径/行号/符号，或删去不存在的引用；若为新文件规划请标注“拟新建”",
            )
        )

    return findings


# --- R08 伪造精确指标与禁止承诺检查 ---

def _run_r08(lines: list[str], fenced_mask: list[bool], severity: str) -> list[dict[str, Any]]:
    if severity == "off":
        return []
    findings: list[dict[str, Any]] = []

    for i, line in enumerate(lines):
        # 密钥泄漏扫描在代码块内外都要执行，且输出必须脱敏
        for sm in _SECRET_LEAK_RE.finditer(line):
            raw_tok = sm.group(0)
            masked_tok = raw_tok[:4] + "***"
            safe_snip = _evidence.sanitize_secret_text(line)
            findings.append(
                _make_finding(
                    rule_id="R08",
                    severity=severity,
                    line=i + 1,
                    snippet=safe_snip,
                    entity=masked_tok,
                    status="secret_leak",
                    message="检测到疑似明文 API Key/令牌泄漏，严禁在交付文本中输出密钥",
                    fix_hint="立即移除并脱敏该令牌，并建议轮换已泄漏的密钥",
                )
            )

        if fenced_mask[i]:
            continue

        # 虚假相似度百分比
        for fm in _FAKE_SIMILARITY_RE.finditer(line):
            s_start, s_end = _sentence_bounds(line, fm.start())
            sentence = line[s_start:s_end]
            if _SIMILARITY_NEG_RE.search(sentence):
                continue
            findings.append(
                _make_finding(
                    rule_id="R08",
                    severity=severity,
                    line=i + 1,
                    snippet=sentence.strip() or line,
                    entity=fm.group(0),
                    status="fake_similarity_metric",
                    message=f"禁止在关键词检索场景输出无实测依据的精确指标“{fm.group(0)}”",
                    fix_hint="删除虚假相似度百分比，改为定性说明重合维度或标注无法给出相似度百分比",
                )
            )

        # 声称已检索知网/万方/维普
        for zm in _FAKE_ZH_DB_CLAIM_RE.finditer(line):
            s_start, s_end = _sentence_bounds(line, zm.start())
            sentence = line[s_start:s_end]
            if _ZH_DB_NEG_RE.search(sentence):
                continue
            findings.append(
                _make_finding(
                    rule_id="R08",
                    severity=severity,
                    line=i + 1,
                    snippet=sentence.strip() or line,
                    entity=zm.group(0),
                    status="forbidden_source_claim",
                    message=f"虚假检索声明：“{zm.group(0)}”（本工具无法直接检索中文订阅库）",
                    fix_hint="更正为“未检索知网/万方/维普”，必要时改附手工检索式",
                )
            )

        # 声称已调用 Gitee API
        for gm in _FAKE_GITEE_API_RE.finditer(line):
            s_start, s_end = _sentence_bounds(line, gm.start())
            sentence = line[s_start:s_end]
            if _GITEE_NEG_RE.search(sentence):
                continue
            findings.append(
                _make_finding(
                    rule_id="R08",
                    severity=severity,
                    line=i + 1,
                    snippet=sentence.strip() or line,
                    entity=gm.group(0),
                    status="forbidden_source_claim",
                    message=f"虚假检索声明：“{gm.group(0)}”（本工具无公开 Gitee API 检索能力）",
                    fix_hint="更正为“未调用 Gitee API”，仅提供网页检索替代路径",
                )
            )

    return findings


# --- 主审计入口（可供外部导入与 CLI 调用）---

def audit_draft(
    draft_text: str,
    *,
    evidence_index: EvidenceIndex | None = None,
    workspace: str | None = None,
    level: str = DEFAULT_LEVEL,
    live_check: bool = False,
    max_live: int = DEFAULT_MAX_LIVE,
    generated_at: str | None = None,
    claims: dict | None = None,
    review: dict | None = None,
    task: dict | None = None,
    materials: dict | None = None,
    coverage: dict | None = None,
) -> dict[str, Any]:
    """Keep legacy static gates distinct from the opt-in delivery decision."""
    requested_level = level
    if level == "L4":
        level = "L3"
        if claims is None:
            raise ValueError("L4 requires --claims")
    if review is not None and claims is None:
        raise ValueError("--review requires --claims")
    draft_text = draft_text.replace("\r\n", "\n")
    if level not in VALID_LEVELS:
        raise ValueError(f"非法 --level: {level}（可选: {', '.join(VALID_LEVELS)}）")
    if not isinstance(max_live, int) or max_live < MIN_MAX_LIVE or max_live > MAX_MAX_LIVE:
        raise ValueError(f"--max-live 必须在 {MIN_MAX_LIVE}-{MAX_MAX_LIVE} 范围内")

    # A material packet is a closed, explicitly supplied context. It cannot
    # grant permission for live lookups or authenticate host/tool observations.
    supplied = []
    context = None
    coverage_result = None
    if coverage is not None and materials is None:
        raise ValueError("--coverage requires --materials")
    if materials is not None:
        if live_check or level == "L1" or (evidence_index is not None and evidence_index.records):
            raise ValueError("--materials requires L2+ offline checks without external evidence")
        handoff = _import_sibling("prepare_review").prepare(materials)
        for other in (task, claims):
            if other is not None and (not isinstance(other, dict) or any(
                    other.get(k) != materials[k] for k in ("run_id", "turn_id"))):
                raise ValueError("Material run_id/turn_id mismatch")
        by_id = {m["id"]: m["text"] for m in materials["materials"]}
        if claims is not None:
            for obs in _import_sibling("_claims").rows(claims, "observations"):
                key = _import_sibling("_claims").identifier(obs, "observation_id")
                if key not in by_id or obs.get("text") != by_id[key] or "evidence_id" in obs:
                    raise ValueError("Material observation missing, external or changed")
        else:
            supplied = [dict(status="verified", evidence_scope="excerpt", excerpt=t,
                             entity_type="material") for t in by_id.values()]
        context = dict(count=len(by_id), packet_id=handoff["packet_id"])
        coverage_result = _import_sibling("coverage_check").check(draft_text, handoff, coverage, claims)
    idx = evidence_index if evidence_index is not None else EvidenceIndex()
    lines = draft_text.splitlines()
    fenced_mask = _compute_fenced_mask(lines)

    findings: list[dict[str, Any]] = []

    r01_findings, live_checked, live_failed, live_cap_reached = _run_r01(
        lines,
        fenced_mask,
        idx,
        RULE_SEVERITY["R01"][level],
        live_check=live_check,
        max_live=max_live,
    )
    findings.extend(r01_findings)
    findings.extend(_run_r02(lines, fenced_mask, RULE_SEVERITY["R02"][level]))
    findings.extend(_run_r03(lines, fenced_mask, RULE_SEVERITY["R03"][level]))
    findings.extend(_run_r04(lines, fenced_mask, idx, RULE_SEVERITY["R04"][level]))
    findings.extend(_run_r05(lines, fenced_mask, idx, RULE_SEVERITY["R05"][level]))
    findings.extend(_run_r06(lines, fenced_mask, idx, RULE_SEVERITY["R06"][level]))
    findings.extend(_run_r07(draft_text, lines, workspace, RULE_SEVERITY["R07"][level]))
    findings.extend(_run_r08(lines, fenced_mask, RULE_SEVERITY["R08"][level]))

    if level != "L1":
        checks = _import_sibling("_checks")
        refs = _build_ref_line_map(lines, fenced_mask)
        for i, line in enumerate(lines):
            records = _find_evidence_for_sentence(line, refs, idx)
            for rule, target, status, message in checks.checks(
                line, fenced_mask[i], records, idx, workspace, lambda: _import_sibling("local_verify"),
                structured=claims is not None, materials=supplied
            ):
                findings.append(_make_finding(
                    rule_id=rule, severity="error", line=i + 1, snippet=line,
                    entity=target, status=status, message=message, fix_hint=message))

    if coverage_result and coverage_result["unresolved"]:
        findings.append(_make_finding(
            rule_id="R22", severity="error", line=1, snippet="", entity="required_fields",
            status="incomplete_coverage", message="必答项缺失或回答与对应材料不一致",
            fix_hint="按 coverage.unresolved 的零基序号核对问题、原文与草稿位置"))
    static_passed = not any(f["severity"] == "error" for f in findings)
    protocol = _import_sibling("_claims")
    delivery = {"scope": "material_only" if supplied else "static_only", "ready": None,
                "draft_revision": protocol.revision(draft_text)}
    task_result = None
    if task is not None:
        if not isinstance(task, dict) or task.get("phase") != "deliver":
            raise ValueError("--task requires phase=deliver")
        if task.get("draft_revision") != delivery["draft_revision"]:
            raise ValueError("Stale task draft_revision")
        if claims is not None and (not isinstance(claims, dict) or
                                   any(task.get(k) != claims.get(k) for k in ("run_id", "turn_id"))):
            raise ValueError("Task and claims run_id/turn_id mismatch")
        task_result = _import_sibling("task_check").evaluate(task)
        if task_result["level"] > requested_level:
            task_result["ready"] = False
            task_result["issues"].append(dict(action="verify", code="audit_level_too_low"))
            if task_result["action"] == "proceed":
                task_result["action"] = "verify"
        if not task_result["ready"]:
            findings.append(_make_finding(
                rule_id="R20", severity="error", line=1, snippet="", entity="task",
                status="task_unresolved", message="任务交付条件未满足",
                fix_hint="核对 task.issues 中的未解决项"))
    if claims is not None:
        delivery = protocol.assess(draft_text, claims, review, idx.records,
                                   requested_level, blocked=not static_passed or (
                                       task_result is not None and not task_result["ready"]))

        def reject(rule, line, entity, status, message):
            findings.append(_make_finding(
                rule_id=rule, severity="error", line=line, snippet="", entity=entity,
                status=status, message=message, fix_hint="核对证据、明确保留意见或停止本轮"))

        # Suppress an untraced-number hint only when all metrics on that
        # exact line have already been checked as structured observations.
        ok_ids = {item["claim_id"] for item in delivery["results"]
                  if item["verdict"] == "supported"}
        traced = [c["span"] for c in claims["claims"] if c["claim_id"] in ok_ids]
        verified_lines = set()
        offset = 0
        for number, line in enumerate(draft_text.splitlines(keepends=True), 1):
            amounts = list(_import_sibling("number_normalize").CHINESE.finditer(line))
            if amounts and all(any(a <= offset+m.start() and b >= offset+m.end()
                                   for a, b in traced) for m in amounts):
                verified_lines.add(number)
            offset += len(line)
        findings = [f for f in findings if not (f["status"] == "untraced_number"
                    and f["line"] in verified_lines)]
        for item in delivery["results"]:
            if item["verdict"] != "supported":
                reject("R13", item["line"], item["claim_id"], item["verdict"],
                       "关键陈述缺少充分一致的依据")
        for line_no in delivery["unmapped_lines"]:
            reject("R14", line_no, "span", "unmapped", "关键内容未关联陈述")
        if delivery["action"] == "stop":
            reject("R15", 1, "run", "cancelled", "任务已取消")

    if task_result is not None and not task_result["ready"]:
        delivery["ready"] = False
        if delivery.get("action") != "stop":
            delivery["action"] = task_result["action"]
    error_count = sum(1 for f in findings if f["severity"] == "error")
    warn_count = sum(1 for f in findings if f["severity"] == "warn")

    # 退出码 3：仅 --live-check 模式且所有在线兜底源均失败，同时存在未登记实体无法完成核验
    if live_check and live_checked > 0 and live_failed == live_checked:
        exit_code = _evidence.EXIT_SOURCE_FAILED
        passed = False
    elif error_count > 0:
        exit_code = _evidence.EXIT_NOT_FOUND
        passed = False
    else:
        exit_code = _evidence.EXIT_OK
        passed = True

    return {
        "schema_version": _evidence.SCHEMA_VERSION,
        "tool": TOOL_NAME,
        "generated_at": generated_at or _evidence.utc_now_iso(),
        "level": level,
        "requested_level": requested_level,
        **({"coverage": coverage_result} if coverage_result is not None else {}),
        **({"materials": context} if context is not None else {}),
        **({"task": task_result} if task_result is not None else {}),
        "static_passed": static_passed,
        "delivery": delivery,
        "passed": passed,
        "exit_code": exit_code,
        "summary": {
            "error_count": error_count,
            "warn_count": warn_count,
            "evidence_loaded": idx.evidence_loaded,
            "live_checked": live_checked,
            "live_failed": live_failed,
            "live_cap_reached": live_cap_reached,
        },
        "findings": findings,
    }


def _format_human_report(report: dict[str, Any]) -> str:
    s = report["summary"]
    verdict = "PASS" if report["passed"] else "FAIL"
    if report["exit_code"] == _evidence.EXIT_SOURCE_FAILED:
        verdict = "INCONCLUSIVE(EXIT 3)"
    lines = [
        f"审计结论: {verdict} | level={report['level']} | errors={s['error_count']} | warns={s['warn_count']} | evidence={s['evidence_loaded']}"
    ]
    lines.append("检查范围 " + report["delivery"]["scope"] + " " + report["delivery"].get("action", ""))
    if s["live_checked"] or s["live_cap_reached"]:
        lines.append(
            f"在线复核: checked={s['live_checked']} | failed={s['live_failed']} | cap_reached={s['live_cap_reached']}"
        )
    for f in report["findings"]:
        lines.append(
            f"[{f['severity'].upper()}] {f['rule_id']} L{f['line']} ({f['status']}): {f['message']}"
        )
        if f.get("fix_hint"):
            lines.append(f"  修复建议: {f['fix_hint']}")
    return "\n".join(lines)


def _emit_arg_error(message: str, as_json: bool) -> int:
    safe_msg = _evidence.sanitize_secret_text(message)
    if as_json:
        payload = {
            "schema_version": _evidence.SCHEMA_VERSION,
            "tool": TOOL_NAME,
            "generated_at": _evidence.utc_now_iso(),
            "level": DEFAULT_LEVEL,
            "passed": False,
            "exit_code": _evidence.EXIT_ARG_ERROR,
            "error": safe_msg,
            "summary": {
                "error_count": 0,
                "warn_count": 0,
                "evidence_loaded": 0,
                "live_checked": 0,
                "live_failed": 0,
                "live_cap_reached": False,
            },
            "findings": [],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"参数错误: {safe_msg}", file=sys.stderr)
    return _evidence.EXIT_ARG_ERROR


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="source-first v4.0 后置确定性审计引擎（可选 --task、--live-check）"
    )
    parser.add_argument(
        "--draft",
        required=True,
        help="待审计草稿 Markdown 文件路径，或 '-' 从 stdin 读取 UTF-8",
    )
    parser.add_argument(
        "--evidence",
        action="append",
        default=[],
        help="前置核验脚本输出的 Evidence JSON 文件路径（可重复传参）",
    )
    parser.add_argument(
        "--workspace",
        default=None,
        help="工作区根目录路径（传入时激活 R07 本地路径/行号/符号实证校验）",
    )
    parser.add_argument(
        "--level",
        choices=VALID_LEVELS,
        default=DEFAULT_LEVEL,
        help="审计严格度（默认 L3）",
    )
    parser.add_argument(
        "--live-check",
        action="store_true",
        help="对草稿中未登记在 --evidence 的外部实体发起在线兜底复核",
    )
    parser.add_argument(
        "--max-live",
        type=int,
        default=DEFAULT_MAX_LIVE,
        help=f"--live-check 最大外呼实体数上限（默认 {DEFAULT_MAX_LIVE}，范围 {MIN_MAX_LIVE}-{MAX_MAX_LIVE}）",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="输出结构化审计报告 JSON",
    )
    parser.add_argument("--claims", help="v3/v4 陈述与观察记录 JSON")
    parser.add_argument("--materials", help="仅用所给材料检查，格式与 prepare_review.py 一致，不允许 --live-check")
    parser.add_argument("--coverage", help="将预先声明的 required_fields 与当前草稿和材料逐项绑定")
    parser.add_argument("--task", help="绑定当前修订号的 v4 交付阶段任务 JSON")
    parser.add_argument("--review", help="与稿件修订号匹配的复核 JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    _evidence.configure_utf8_stdio()
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else _evidence.EXIT_ARG_ERROR
        return _evidence.EXIT_ARG_ERROR if code != 0 else 0

    if args.max_live < MIN_MAX_LIVE or args.max_live > MAX_MAX_LIVE:
        return _emit_arg_error(
            f"--max-live 必须在 {MIN_MAX_LIVE}-{MAX_MAX_LIVE} 范围内，当前为 {args.max_live}",
            args.json,
        )

    if args.workspace is not None:
        ws_path = Path(args.workspace)
        if not ws_path.exists() or not ws_path.is_dir():
            return _emit_arg_error(f"--workspace 不存在或不是目录: {args.workspace}", args.json)

    # 读取草稿
    if args.draft == "-":
        draft_text = sys.stdin.read()
    else:
        draft_path = Path(args.draft)
        if not draft_path.exists() or not draft_path.is_file():
            return _emit_arg_error(f"草稿文件不存在: {args.draft}", args.json)
        try:
            draft_text = draft_path.read_text(encoding="utf-8-sig")
        except Exception as exc:
            return _emit_arg_error(f"读取草稿失败: {exc}", args.json)

    # 加载证据
    try:
        ev_idx = load_evidence_files(args.evidence)
    except (FileNotFoundError, ValueError) as exc:
        return _emit_arg_error(str(exc), args.json)

    try:
        def packet(path):
            if path is None:
                return None
            obj = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            if not isinstance(obj, dict):
                raise ValueError("Expected JSON object")
            return obj
        report = audit_draft(
            draft_text, evidence_index=ev_idx, workspace=args.workspace,
            level=args.level, live_check=bool(args.live_check), max_live=args.max_live,
            claims=packet(args.claims), review=packet(args.review), task=packet(args.task),
            materials=packet(args.materials), coverage=packet(args.coverage))
    except (OSError, ValueError, RecursionError) as exc:
        return _emit_arg_error(str(exc), args.json)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(_format_human_report(report))

    return int(report["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())

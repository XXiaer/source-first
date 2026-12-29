"""source-first v2.0 共享证据协议、安全脱敏与只读 HTTP 辅助模块。

仅使用 Python >= 3.8 标准库，严格只读（不写文件、不读凭据文件、不起子进程）。
不作为独立 CLI 入口，仅供 scripts/ 下的核验与审计脚本导入复用。
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

EXIT_OK = 0
EXIT_NOT_FOUND = 1
EXIT_ARG_ERROR = 2
EXIT_SOURCE_FAILED = 3

SCHEMA_VERSION = "2.0"
MAX_EXCERPT_CHARS = 500
REPO_HOMEPAGE = "https://github.com/XXiaer/source-first"
SECRET_ENV_NAMES = ("GITHUB_TOKEN", "OPENALEX_API_KEY", "S2_API_KEY")

VALID_ENTITY_TYPES = frozenset(
    {"paper", "repo", "package", "url", "local_path", "local_symbol"}
)
VALID_STATUSES = frozenset(
    {"verified", "not_found", "ambiguous", "blocked", "source_failed"}
)
VALID_EVIDENCE_SCOPES = frozenset(
    {"fulltext", "abstract", "excerpt", "metadata", "none"}
)

_API_KEY_PARAM_RE = re.compile(
    r"([?&](?:api_key|token|access_token)=)[^&\s\"']+", re.IGNORECASE
)
_INLINE_TOKEN_RE = re.compile(
    r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,})\b"
)
_DOI_PREFIX_RE = re.compile(
    r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.IGNORECASE
)


def configure_utf8_stdio() -> None:
    """将 stdin/stdout/stderr 安全切换为 UTF-8（防 Windows GBK 乱码）。"""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def utc_now_iso() -> str:
    """返回标准 ISO-8601 UTC 时间戳（秒级）。"""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sanitize_secret_text(text: str) -> str:
    """脱敏文本中的 URL 密钥参数、常见令牌格式与已配置的敏感环境变量值。"""
    cleaned = str(text or "")
    cleaned = _API_KEY_PARAM_RE.sub(r"\1***", cleaned)
    cleaned = _INLINE_TOKEN_RE.sub("***", cleaned)
    for name in SECRET_ENV_NAMES:
        val = os.environ.get(name, "").strip()
        if val:
            cleaned = cleaned.replace(val, "***")
    return cleaned


def make_user_agent(
    tool: str,
    version: str = "2.0.0",
    contact_env: str = "CROSSREF_MAILTO",
) -> str:
    """构造合规只读 User-Agent；如配置联系邮箱则附加 mailto 礼貌池信息。"""
    contact = os.environ.get(contact_env, "").strip()
    if not contact and contact_env != "SOURCE_FIRST_CONTACT":
        contact = os.environ.get("SOURCE_FIRST_CONTACT", "").strip()
    if contact:
        return f"source-first-{tool}/{version} ({REPO_HOMEPAGE}; mailto:{contact}; read-only)"
    return f"source-first-{tool}/{version} ({REPO_HOMEPAGE}; read-only)"


def sha1_short(text: str, length: int = 12) -> str:
    """计算确定性小写 SHA-1 截断摘要。"""
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()[: max(4, length)]


def normalize_doi(raw: str) -> str:
    """规范化 DOI：去除协议前缀与尾部标点并转为小写。"""
    s = (raw or "").strip()
    s = _DOI_PREFIX_RE.sub("", s).strip()
    s = s.rstrip(".,;)>]}")
    return s.lower()


def normalize_url_key(url: str) -> str:
    """将 HTTP(S) URL 归一化为可用于台账比对的键。"""
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parts = urllib.parse.urlsplit(raw)
    except Exception:
        return raw.rstrip("/")
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    try:
        port = parts.port
    except ValueError:
        return ""
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        port = None
    netloc = f"{host}:{port}" if port else host
    path = parts.path or "/"
    if path != "/":
        path = path.rstrip("/")
    query = parts.query
    return urllib.parse.urlunsplit((scheme, netloc, path, query, ""))


def truncate_excerpt(text: str, max_chars: int = MAX_EXCERPT_CHARS) -> str:
    """折叠空白并按上限截断摘要文本。"""
    collapsed = " ".join((text or "").split())
    if len(collapsed) <= max_chars:
        return collapsed
    return collapsed[:max_chars]


def make_evidence_record(
    *,
    evidence_id: str,
    entity_type: str,
    locator: str,
    canonical_url: str,
    status: str,
    source: str,
    title: str = "",
    version_or_date: str = "",
    excerpt: str = "",
    evidence_scope: str = "none",
    risk_flags: list[str] | None = None,
    raw_ref: dict | None = None,
    checked_at: str | None = None,
) -> dict:
    """构造严格符合 schema_version 2.0 的单条 Evidence 记录。"""
    if entity_type not in VALID_ENTITY_TYPES:
        raise ValueError(f"非法 entity_type: {entity_type}")
    if status not in VALID_STATUSES:
        raise ValueError(f"非法 status: {status}")
    if evidence_scope not in VALID_EVIDENCE_SCOPES:
        raise ValueError(f"非法 evidence_scope: {evidence_scope}")

    dedup_flags: list[str] = []
    for flag in risk_flags or []:
        f_str = str(flag).strip()
        if f_str and f_str not in dedup_flags:
            dedup_flags.append(f_str)

    return {
        "evidence_id": str(evidence_id),
        "entity_type": entity_type,
        "locator": str(locator or ""),
        "canonical_url": str(canonical_url or ""),
        "status": status,
        "source": str(source or ""),
        "checked_at": checked_at or utc_now_iso(),
        "title": str(title or ""),
        "version_or_date": str(version_or_date or ""),
        "excerpt": truncate_excerpt(excerpt, MAX_EXCERPT_CHARS),
        "evidence_scope": evidence_scope,
        "risk_flags": dedup_flags,
        "raw_ref": dict(raw_ref) if isinstance(raw_ref, dict) else {},
    }


def build_envelope(
    *,
    tool: str,
    exit_code: int,
    evidence: list[dict],
    wanted_sources: list[str],
    ok_sources: list[str],
    failed_sources: list[list[str]],
    warnings: list[str] | None = None,
    extra: dict | None = None,
    generated_at: str | None = None,
) -> dict:
    """构建统一 v2.0 顶层 JSON 封装；支持合并 extra 保留 v1.6 兼容字段。"""
    payload: dict = {
        "schema_version": SCHEMA_VERSION,
        "tool": tool,
        "generated_at": generated_at or utc_now_iso(),
        "exit_code": int(exit_code),
        "evidence": list(evidence),
        "source_status": {
            "wanted": list(wanted_sources),
            "ok": list(ok_sources),
            "failed": [
                [str(item[0]), sanitize_secret_text(str(item[1]))]
                if isinstance(item, (list, tuple)) and len(item) >= 2
                else [str(item), ""]
                for item in failed_sources
            ],
        },
        "warnings": list(warnings or []),
    }
    if extra:
        for k, v in extra.items():
            if k not in payload:
                payload[k] = v
    return payload


def read_limited_bytes(stream, max_bytes: int = 512 * 1024) -> tuple[bytes, bool]:
    """按块读取流并在超过 max_bytes 时截断，返回 (data, truncated)。"""
    chunks: list[bytes] = []
    remaining = max(1, int(max_bytes))
    truncated = False
    while remaining > 0:
        chunk = stream.read(min(16384, remaining))
        if not chunk:
            break
        if len(chunk) > remaining:
            chunks.append(chunk[:remaining])
            truncated = True
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    if not truncated and remaining == 0:
        probe = stream.read(1)
        if probe:
            truncated = True
    return b"".join(chunks), truncated


def http_get_bytes(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: int = 20,
    max_bytes: int = 512 * 1024,
    reject_oversize: bool = False,
    retries: int = 1,
    retry_delay: float = 1.0,
) -> tuple[int, dict[str, str], bytes, str]:
    """发送只读 HTTP GET 请求并返回 (status_code, lower_headers, body_bytes, final_url)。

    仅对 429/500/502/503/504 执行最多 retries 次短退避重试；按 max_bytes 分块读取防 OOM。
    """
    req_headers = {"User-Agent": make_user_agent("http")}
    if headers:
        req_headers.update(headers)

    attempts = max(1, int(retries) + 1)
    for attempt in range(attempts):
        req = urllib.request.Request(url, headers=req_headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = getattr(resp, "status", None) or resp.getcode() or 200
                lower_headers = {k.lower(): v for k, v in resp.headers.items()}
                length = lower_headers.get("content-length")
                if reject_oversize and length and length.isdecimal() and int(length) > max_bytes:
                    raise OverflowError("Content-Length exceeds read budget")
                body, _ = read_limited_bytes(resp, max_bytes=max_bytes)
                final_url = resp.geturl() or url
                return int(status), lower_headers, body, final_url
        except urllib.error.HTTPError as exc:
            if attempt < attempts - 1 and exc.code in (429, 500, 502, 503, 504):
                if retry_delay > 0:
                    time.sleep(retry_delay)
                continue
            raise
    raise RuntimeError("http_get_bytes exceeded retry loop")

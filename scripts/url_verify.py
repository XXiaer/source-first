"""source-first v2.0 网页与官方文档只读核验脚本（SSRF 防护 + 摘录 + 反爬/Soft-404 识别）。

仅使用 Python >= 3.8 标准库，严格只读（不写文件、不读凭据文件、不起子进程）。
支持直接 CLI 调用与作为模块导入调用 `verify_urls()` / `validate_url_ssrf()`。
"""

from __future__ import annotations

import argparse
import codecs
from html.parser import HTMLParser
import ipaddress
import json
from pathlib import Path
import re
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request

try:
    from . import _evidence as ev
except ImportError:
    _SCRIPTS_DIR = str(Path(__file__).resolve().parent)
    if _SCRIPTS_DIR not in sys.path:
        sys.path.insert(0, _SCRIPTS_DIR)
    import _evidence as ev

TOOL_NAME = "url_verify"
TOOL_VERSION = "2.0.0"

MAX_URLS = 10
MAX_BODY_BYTES = 262144  # 256KB
MAX_REDIRECTS = 5
DEFAULT_EXCERPT_CHARS = 400
MAX_EXCERPT_CHARS = 800
DEFAULT_TIMEOUT = 12
MIN_PARAGRAPH_CHARS = 15

ALLOWED_SCHEMES = frozenset({"http", "https"})
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
CHALLENGE_STATUSES = frozenset({403, 429, 503})
NOT_FOUND_STATUSES = frozenset({404, 410})
READABLE_APPLICATION_TYPES = frozenset({"application/xhtml+xml", "application/json"})

_IGNORED_TAGS = frozenset({"script", "style", "noscript", "footer", "nav"})
_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

_CHALLENGE_PATTERNS = (
    "just a moment...",
    "enable javascript and cookies",
    "attention required! | cloudflare",
    "verify you are human",
    "人机验证",
)

_SOFT_404_PATTERNS = (
    "404 not found",
    "page not found",
    "页面不存在",
    "找不到该页面",
    "该内容已被删除",
)

_CHARSET_HEADER_RE = re.compile(r"charset\s*=\s*['\"]?([A-Za-z0-9._-]+)", re.IGNORECASE)
_META_CHARSET_RE = re.compile(
    r"<meta[^>]+charset\s*=\s*['\"]?([A-Za-z0-9._-]+)", re.IGNORECASE
)
_META_CONTENT_TYPE_RE = re.compile(
    r"<meta[^>]+http-equiv\s*=\s*['\"]?content-type['\"]?[^>]*content\s*=\s*['\"][^'\"]*charset\s*=\s*([A-Za-z0-9._-]+)",
    re.IGNORECASE,
)


class SSRFError(ValueError):
    """URL 因 scheme 或 SSRF 安全策略被拒绝时抛出的异常。"""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """禁止 urllib 自动跟随 HTTP 30x 重定向，交由手动校验循环处理。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_TUN_FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")


def _is_tun_fake_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """判断是否为常见本地 TUN 代理使用的 RFC 2544 Fake-IP 地址段（198.18.0.0/15）。"""
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        return ip_obj.ipv4_mapped in _TUN_FAKE_IP_NET
    return isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _TUN_FAKE_IP_NET


def _is_blocked_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """判断单个 IPv4/IPv6 地址是否属于禁止访问的内部或保留地址段。"""
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        if _is_blocked_ip(ip_obj.ipv4_mapped):
            return True
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _strip_ipv6_scope(addr: str) -> str:
    return addr.split("%", 1)[0].strip()


def validate_url_ssrf(url: str, resolver=socket.getaddrinfo) -> list[str]:
    """校验 URL 仅使用 http/https 且解析出的全部 IP 均为公网可路由地址。

    - 拦截非 http/https scheme（如 file://、ftp://、gopher://、javascript:、data:）
    - 拦截 localhost 与 .local / .localhost 主机名
    - 拦截私有、回环、链路本地、多播、保留及未指定地址（IPv4/IPv6 双栈）

    返回通过校验的 IP 字符串列表；若被 SSRF/scheme 策略拒绝则抛出 SSRFError。
    """
    raw = (url or "").strip()
    if not raw:
        raise SSRFError("URL 为空")
    if any(ch in raw for ch in ("\r", "\n", "\t", "\x00")):
        raise SSRFError("URL 含非法控制字符")

    try:
        parts = urllib.parse.urlsplit(raw)
    except Exception as exc:
        raise SSRFError(f"URL 解析失败: {exc}") from exc

    scheme = parts.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise SSRFError(f"禁止的 URL scheme: {scheme or '(empty)'}")

    hostname = (parts.hostname or "").strip()
    if not hostname:
        raise SSRFError("URL 缺少主机名")

    host_norm = hostname.lower().rstrip(".")
    if (
        host_norm == "localhost"
        or host_norm.endswith(".localhost")
        or host_norm.endswith(".local")
    ):
        raise SSRFError(f"禁止访问本地主机名: {hostname}")

    # 直接 IP 字面量校验
    ip_literal_text = _strip_ipv6_scope(host_norm)
    try:
        ip_obj = ipaddress.ip_address(ip_literal_text)
    except ValueError:
        ip_obj = None

    if ip_obj is not None:
        if _is_blocked_ip(ip_obj):
            raise SSRFError(f"禁止访问非公网 IP 地址: {ip_literal_text}")
        return [str(ip_obj)]

    # 域名通过 DNS 解析全部 IP 并逐一校验
    try:
        port = parts.port
    except ValueError as exc:
        raise SSRFError(f"URL 端口非法: {exc}") from exc
    if port is None:
        port = 443 if scheme == "https" else 80

    addr_infos = resolver(host_norm, port, type=socket.SOCK_STREAM)
    if not addr_infos:
        raise socket.gaierror(f"DNS 未返回任何地址: {host_norm}")

    resolved_ips: list[str] = []
    allow_tun_fake_ip = "." in host_norm
    for info in addr_infos:
        sockaddr = info[4]
        raw_ip = _strip_ipv6_scope(str(sockaddr[0]))
        try:
            candidate_ip = ipaddress.ip_address(raw_ip)
        except ValueError as exc:
            raise SSRFError(f"DNS 返回非法 IP 地址: {raw_ip}") from exc
        if _is_blocked_ip(candidate_ip):
            if allow_tun_fake_ip and _is_tun_fake_ip(candidate_ip):
                ip_str = str(candidate_ip)
                if ip_str not in resolved_ips:
                    resolved_ips.append(ip_str)
                continue
            raise SSRFError(
                f"域名 {host_norm} 解析到非公网 IP 地址: {candidate_ip}"
            )
        ip_str = str(candidate_ip)
        if ip_str not in resolved_ips:
            resolved_ips.append(ip_str)

    if not resolved_ips:
        raise socket.gaierror(f"DNS 未返回有效地址: {host_norm}")
    return resolved_ips


def _is_readable_text_type(media_type: str) -> bool:
    mt = (media_type or "").split(";", 1)[0].strip().lower()
    return mt.startswith("text/") or mt in READABLE_APPLICATION_TYPES


def _canonical_charset(name: str) -> str | None:
    cleaned = (name or "").strip().strip("'\"").lower()
    if not cleaned:
        return None
    if cleaned in ("gb2312", "gbk"):
        cleaned = "gb18030"
    try:
        codecs.lookup(cleaned)
        return cleaned
    except LookupError:
        return None


def _decode_bytes(
    body_bytes: bytes, content_type_header: str, truncated: bool = False
) -> tuple[str, str]:
    """按 Content-Type -> meta charset -> utf-8 -> gb18030 顺序解码正文。"""
    if not body_bytes:
        return "", "utf-8"

    # 1. HTTP Content-Type charset
    m = _CHARSET_HEADER_RE.search(content_type_header or "")
    if m:
        cs = _canonical_charset(m.group(1))
        if cs:
            return body_bytes.decode(cs, errors="replace"), cs

    # 2. HTML <meta charset> 嗅探前 4KB
    head_ascii = body_bytes[:4096].decode("latin-1", errors="ignore")
    for pattern in (_META_CHARSET_RE, _META_CONTENT_TYPE_RE):
        mm = pattern.search(head_ascii)
        if mm:
            cs = _canonical_charset(mm.group(1))
            if cs:
                return body_bytes.decode(cs, errors="replace"), cs

    # 3. 优先 UTF-8（严格检测；截断时避开末尾可能被切半的多字节字符）
    sample = body_bytes[:-4] if (truncated and len(body_bytes) > 4) else body_bytes
    try:
        sample.decode("utf-8")
        return body_bytes.decode("utf-8", errors="replace"), "utf-8"
    except UnicodeDecodeError:
        pass

    # 4. 兜底 GB18030（兼容中文老站点）
    return body_bytes.decode("gb18030", errors="replace"), "gb18030"


class _PageTextExtractor(HTMLParser):
    """纯标准库 HTML 提取器：忽略 script/style/noscript/footer/nav。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._ignored_depth = 0
        self._in_title = False
        self._in_p = False
        self._in_article = False

        self.title_parts: list[str] = []
        self.meta_description: str = ""
        self.og_description: str = ""
        self._current_p: list[str] = []
        self.paragraphs: list[str] = []
        self.article_parts: list[str] = []
        self.visible_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in _IGNORED_TAGS:
            self._ignored_depth += 1
            return

        if t == "meta":
            attr_map = {k.lower(): (v or "").strip() for k, v in attrs if k}
            name_val = attr_map.get("name", "").lower()
            prop_val = attr_map.get("property", "").lower()
            content_val = attr_map.get("content", "")
            if content_val:
                if name_val == "description" and not self.meta_description:
                    self.meta_description = content_val
                elif prop_val == "og:description" and not self.og_description:
                    self.og_description = content_val
            return

        if t in _VOID_TAGS or self._ignored_depth > 0:
            return

        if t == "title":
            self._in_title = True
        elif t == "p":
            self._in_p = True
            self._current_p = []
        elif t == "article":
            self._in_article = True

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in _IGNORED_TAGS:
            if self._ignored_depth > 0:
                self._ignored_depth -= 1
            return
        if t in _VOID_TAGS:
            return
        if t == "title":
            self._in_title = False
        elif t == "p":
            if self._in_p:
                text = " ".join("".join(self._current_p).split())
                if text:
                    self.paragraphs.append(text)
                self._current_p = []
                self._in_p = False
        elif t == "article":
            self._in_article = False

    def handle_data(self, data: str) -> None:
        if not data or self._ignored_depth > 0:
            return
        if self._in_title:
            self.title_parts.append(data)
            return
        if self._in_p:
            self._current_p.append(data)
        if self._in_article:
            self.article_parts.append(data)
        self.visible_parts.append(data)

    def extract(self, excerpt_chars: int) -> dict[str, str]:
        if self._in_p and self._current_p:
            text = " ".join("".join(self._current_p).split())
            if text:
                self.paragraphs.append(text)
            self._current_p = []

        title = " ".join("".join(self.title_parts).split())
        meta_desc = " ".join((self.meta_description or self.og_description).split())
        article_text = " ".join("".join(self.article_parts).split())
        visible_text = " ".join("".join(self.visible_parts).split())

        meaningful_p = ""
        for p in self.paragraphs:
            if len(p) >= MIN_PARAGRAPH_CHARS:
                meaningful_p = p
                break
        if not meaningful_p and self.paragraphs:
            meaningful_p = self.paragraphs[0]

        body_excerpt = meaningful_p or article_text
        if body_excerpt:
            excerpt = body_excerpt[:excerpt_chars]
            scope = "excerpt"
        elif meta_desc:
            excerpt = meta_desc[:excerpt_chars]
            scope = "metadata"
        else:
            excerpt = ""
            scope = "metadata" if title else "none"

        return {
            "title": title,
            "meta_description": meta_desc,
            "excerpt": excerpt,
            "evidence_scope": scope,
            "visible_prefix": visible_text[:300],
        }


def _extract_html_info(html_text: str, excerpt_chars: int) -> dict[str, str]:
    parser = _PageTextExtractor()
    try:
        parser.feed(html_text)
        parser.close()
    except Exception:
        pass
    return parser.extract(excerpt_chars)


def _detect_challenge(
    status_code: int, lower_headers: dict[str, str], text_sample: str
) -> bool:
    if status_code not in CHALLENGE_STATUSES:
        return False
    if lower_headers.get("cf-mitigated", "").strip():
        return True
    haystack = (text_sample or "").lower()
    return any(pat in haystack for pat in _CHALLENGE_PATTERNS)


def _detect_soft_404(title: str, visible_prefix: str) -> bool:
    haystack = f"{title}\n{visible_prefix[:300]}".lower()
    return any(pat in haystack for pat in _SOFT_404_PATTERNS)


def _default_opener_factory():
    return urllib.request.build_opener(_NoRedirectHandler())


def _read_limited_bytes(stream, max_bytes: int = MAX_BODY_BYTES) -> tuple[bytes, bool]:
    """按块读取流并精确检测是否超出 max_bytes（规避 max_bytes 为块长整数倍时的漏判）。"""
    limit = max(1, int(max_bytes))
    chunks: list[bytes] = []
    remaining = limit
    while remaining > 0:
        chunk = stream.read(min(16384, remaining))
        if not chunk:
            return b"".join(chunks), False
        chunks.append(chunk)
        remaining -= len(chunk)
    # 已读满 limit 字节，再探测 1 字节以判断是否截断
    extra = stream.read(1)
    return b"".join(chunks), bool(extra)


def _safe_close(obj) -> None:
    if obj is None:
        return
    try:
        obj.close()
    except Exception:
        pass


def _parse_content_length(lower_headers: dict[str, str]) -> int | None:
    raw = lower_headers.get("content-length", "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _make_url_record(
    *,
    original_url: str,
    canonical_url: str,
    status: str,
    title: str = "",
    version_or_date: str = "",
    excerpt: str = "",
    evidence_scope: str = "none",
    risk_flags: list[str] | None = None,
    raw_ref: dict | None = None,
) -> dict:
    key = ev.normalize_url_key(original_url) or original_url
    return ev.make_evidence_record(
        evidence_id=f"url:{ev.sha1_short(key, 12)}",
        entity_type="url",
        locator=original_url,
        canonical_url=canonical_url,
        status=status,
        source="http",
        title=title,
        version_or_date=version_or_date,
        excerpt=excerpt,
        evidence_scope=evidence_scope,
        risk_flags=risk_flags or [],
        raw_ref=raw_ref or {},
    )


def _build_response_record(
    *,
    original_url: str,
    final_url: str,
    status_code: int,
    lower_headers: dict[str, str],
    body_bytes: bytes,
    truncated: bool,
    redirect_chain: list[str],
    excerpt_chars: int,
) -> dict:
    content_type = lower_headers.get("content-type", "")
    media_type = content_type.split(";", 1)[0].strip().lower()
    last_modified = lower_headers.get("last-modified", "").strip()
    content_length = _parse_content_length(lower_headers)

    risk_flags: list[str] = []
    if redirect_chain:
        risk_flags.append("redirected")

    raw_ref: dict = {
        "http_status": int(status_code),
        "content_type": content_type,
        "truncated": bool(truncated),
        "redirect_chain": list(redirect_chain),
    }
    if content_length is not None:
        raw_ref["content_length"] = content_length

    is_text = _is_readable_text_type(media_type)
    if not is_text:
        if status_code in CHALLENGE_STATUSES and _detect_challenge(
            status_code, lower_headers, ""
        ):
            risk_flags.append("challenge_page")
            return _make_url_record(
                original_url=original_url,
                canonical_url=final_url,
                status="blocked",
                version_or_date=last_modified,
                evidence_scope="none",
                risk_flags=risk_flags,
                raw_ref=raw_ref,
            )
        if status_code in NOT_FOUND_STATUSES:
            return _make_url_record(
                original_url=original_url,
                canonical_url=final_url,
                status="not_found",
                version_or_date=last_modified,
                evidence_scope="none",
                risk_flags=risk_flags,
                raw_ref=raw_ref,
            )
        if status_code in CHALLENGE_STATUSES or status_code == 401:
            rec_status = "blocked" if status_code in (401, 403) else "source_failed"
            return _make_url_record(
                original_url=original_url,
                canonical_url=final_url,
                status=rec_status,
                version_or_date=last_modified,
                evidence_scope="none",
                risk_flags=risk_flags,
                raw_ref=raw_ref,
            )
        if status_code >= 500 or status_code >= 400:
            return _make_url_record(
                original_url=original_url,
                canonical_url=final_url,
                status="source_failed",
                version_or_date=last_modified,
                evidence_scope="none",
                risk_flags=risk_flags,
                raw_ref=raw_ref,
            )

        risk_flags.append("binary_skipped")
        raw_ref["binary_skipped"] = True
        return _make_url_record(
            original_url=original_url,
            canonical_url=final_url,
            status="verified",
            version_or_date=last_modified,
            evidence_scope="metadata",
            risk_flags=risk_flags,
            raw_ref=raw_ref,
        )

    decoded, charset = _decode_bytes(body_bytes, content_type, truncated=truncated)
    raw_ref["charset"] = charset

    # 先判断反爬挑战页（403/429/503）
    if _detect_challenge(status_code, lower_headers, decoded[:8192]):
        risk_flags.append("challenge_page")
        return _make_url_record(
            original_url=original_url,
            canonical_url=final_url,
            status="blocked",
            version_or_date=last_modified,
            evidence_scope="none",
            risk_flags=risk_flags,
            raw_ref=raw_ref,
        )

    if status_code in NOT_FOUND_STATUSES:
        return _make_url_record(
            original_url=original_url,
            canonical_url=final_url,
            status="not_found",
            version_or_date=last_modified,
            evidence_scope="none",
            risk_flags=risk_flags,
            raw_ref=raw_ref,
        )

    if status_code in (401, 403):
        return _make_url_record(
            original_url=original_url,
            canonical_url=final_url,
            status="blocked",
            version_or_date=last_modified,
            evidence_scope="none",
            risk_flags=risk_flags,
            raw_ref=raw_ref,
        )

    if status_code in (429, 503) or status_code >= 500 or status_code >= 400:
        return _make_url_record(
            original_url=original_url,
            canonical_url=final_url,
            status="source_failed",
            version_or_date=last_modified,
            evidence_scope="none",
            risk_flags=risk_flags,
            raw_ref=raw_ref,
        )

    # 2xx 可读正文解析
    if media_type in ("text/html", "application/xhtml+xml"):
        info = _extract_html_info(decoded, excerpt_chars)
        if info["meta_description"]:
            raw_ref["meta_description"] = info["meta_description"]
        title = info["title"]
        excerpt = info["excerpt"]
        scope = info["evidence_scope"]
        visible_prefix = info["visible_prefix"]
    elif media_type == "application/json":
        title = ""
        collapsed = " ".join(decoded.split())
        excerpt = collapsed[:excerpt_chars]
        scope = "excerpt" if excerpt else "none"
        visible_prefix = collapsed[:300]
    else:
        title = ""
        collapsed = " ".join(decoded.split())
        excerpt = collapsed[:excerpt_chars]
        scope = "excerpt" if excerpt else "none"
        visible_prefix = collapsed[:300]

    rec_status = "verified"
    if _detect_soft_404(title, visible_prefix):
        rec_status = "ambiguous"
        risk_flags.append("soft_404")

    return _make_url_record(
        original_url=original_url,
        canonical_url=final_url,
        status=rec_status,
        title=title,
        version_or_date=last_modified,
        excerpt=excerpt,
        evidence_scope=scope,
        risk_flags=risk_flags,
        raw_ref=raw_ref,
    )


def verify_single_url(
    url: str,
    *,
    excerpt_chars: int = DEFAULT_EXCERPT_CHARS,
    timeout: int = DEFAULT_TIMEOUT,
    resolver=socket.getaddrinfo,
    opener_factory=None,
) -> tuple[dict, bool, str]:
    """核验单个 URL，返回 (evidence_record, ssrf_rejected, error_reason)。"""
    original_url = (url or "").strip()
    clamped_excerpt = max(1, min(int(excerpt_chars), MAX_EXCERPT_CHARS))
    headers = {
        "User-Agent": ev.make_user_agent("url-verify", TOOL_VERSION),
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.5",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }

    current_url = original_url
    redirect_chain: list[str] = []
    via_tun_fake_ip = False
    opener = (opener_factory or _default_opener_factory)()

    for hop in range(MAX_REDIRECTS + 1):
        try:
            resolved_ips = validate_url_ssrf(current_url, resolver=resolver)
            for ip_text in resolved_ips:
                try:
                    if _is_tun_fake_ip(ipaddress.ip_address(ip_text)):
                        via_tun_fake_ip = True
                        break
                except ValueError:
                    pass
        except SSRFError as exc:
            reason = ev.sanitize_secret_text(str(exc))
            is_initial = hop == 0
            canonical = "" if is_initial else current_url
            risk_flags = [] if not redirect_chain else ["redirected"]
            rec = _make_url_record(
                original_url=original_url,
                canonical_url=canonical,
                status="blocked",
                evidence_scope="none",
                risk_flags=risk_flags,
                raw_ref={
                    "ssrf_blocked": True,
                    "blocked_reason": reason,
                    "redirect_chain": list(redirect_chain),
                    "truncated": False,
                },
            )
            return rec, True, reason
        except (socket.gaierror, OSError) as exc:
            reason = ev.sanitize_secret_text(f"DNS 解析失败: {exc}")
            risk_flags = [] if not redirect_chain else ["redirected"]
            rec = _make_url_record(
                original_url=original_url,
                canonical_url=current_url,
                status="source_failed",
                evidence_scope="none",
                risk_flags=risk_flags,
                raw_ref={
                    "error": reason,
                    "redirect_chain": list(redirect_chain),
                    "truncated": False,
                },
            )
            return rec, False, reason

        req = urllib.request.Request(current_url, headers=headers, method="GET")
        try:
            with opener.open(req, timeout=timeout) as resp:
                status_code = int(
                    getattr(resp, "status", None) or resp.getcode() or 200
                )
                lower_headers = {k.lower(): v for k, v in resp.headers.items()}
                content_type = lower_headers.get("content-type", "")
                if _is_readable_text_type(content_type):
                    body_bytes, truncated = _read_limited_bytes(
                        resp, max_bytes=MAX_BODY_BYTES
                    )
                else:
                    body_bytes, truncated = b"", False

                rec = _build_response_record(
                    original_url=original_url,
                    final_url=current_url,
                    status_code=status_code,
                    lower_headers=lower_headers,
                    body_bytes=body_bytes,
                    truncated=truncated,
                    redirect_chain=redirect_chain,
                    excerpt_chars=clamped_excerpt,
                )
                if via_tun_fake_ip:
                    rec["raw_ref"]["via_tun_fake_ip"] = True
                err_msg = ""
                if rec["status"] in ("blocked", "source_failed"):
                    err_msg = f"HTTP {status_code}"
                    if "challenge_page" in rec["risk_flags"]:
                        err_msg += " (challenge_page)"
                return rec, False, err_msg
        except urllib.error.HTTPError as exc:
            status_code = int(exc.code)
            lower_headers = (
                {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
            )
            if status_code in REDIRECT_STATUSES:
                location = lower_headers.get("location", "").strip()
                _safe_close(exc)
                if not location:
                    reason = f"HTTP {status_code} 缺少 Location 头"
                    rec = _make_url_record(
                        original_url=original_url,
                        canonical_url=current_url,
                        status="source_failed",
                        evidence_scope="none",
                        risk_flags=["redirected"] if redirect_chain else [],
                        raw_ref={
                            "http_status": status_code,
                            "error": reason,
                            "redirect_chain": list(redirect_chain),
                            "truncated": False,
                        },
                    )
                    return rec, False, reason

                if not redirect_chain:
                    redirect_chain.append(original_url)
                next_url = urllib.parse.urljoin(current_url, location)
                redirect_chain.append(next_url)

                if hop >= MAX_REDIRECTS:
                    reason = f"重定向次数超过上限 ({MAX_REDIRECTS})"
                    rec = _make_url_record(
                        original_url=original_url,
                        canonical_url=current_url,
                        status="source_failed",
                        evidence_scope="none",
                        risk_flags=["redirected"],
                        raw_ref={
                            "http_status": status_code,
                            "error": reason,
                            "redirect_chain": list(redirect_chain),
                            "truncated": False,
                        },
                    )
                    return rec, False, reason

                current_url = next_url
                continue

            # 非重定向 HTTP 错误：若为可读文本则有限读取正文以识别挑战页
            content_type = lower_headers.get("content-type", "")
            body_bytes = b""
            truncated = False
            if _is_readable_text_type(content_type) and status_code in CHALLENGE_STATUSES:
                try:
                    body_bytes, truncated = _read_limited_bytes(
                        exc, max_bytes=MAX_BODY_BYTES
                    )
                except Exception:
                    body_bytes, truncated = b"", False
            _safe_close(exc)

            rec = _build_response_record(
                original_url=original_url,
                final_url=current_url,
                status_code=status_code,
                lower_headers=lower_headers,
                body_bytes=body_bytes,
                truncated=truncated,
                redirect_chain=redirect_chain,
                excerpt_chars=clamped_excerpt,
            )
            if via_tun_fake_ip:
                rec["raw_ref"]["via_tun_fake_ip"] = True
            err_msg = ""
            if rec["status"] in ("blocked", "source_failed"):
                err_msg = f"HTTP {status_code}"
                if "challenge_page" in rec["risk_flags"]:
                    err_msg += " (challenge_page)"
            return rec, False, err_msg
        except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
            reason = ev.sanitize_secret_text(f"请求失败: {exc}")
            rec = _make_url_record(
                original_url=original_url,
                canonical_url=current_url,
                status="source_failed",
                evidence_scope="none",
                risk_flags=["redirected"] if redirect_chain else [],
                raw_ref={
                    "error": reason,
                    "redirect_chain": list(redirect_chain),
                    "truncated": False,
                },
            )
            return rec, False, reason

    reason = f"重定向次数超过上限 ({MAX_REDIRECTS})"
    rec = _make_url_record(
        original_url=original_url,
        canonical_url=current_url,
        status="source_failed",
        evidence_scope="none",
        risk_flags=["redirected"],
        raw_ref={
            "error": reason,
            "redirect_chain": list(redirect_chain),
            "truncated": False,
        },
    )
    return rec, False, reason


def verify_urls(
    urls: list[str],
    excerpt_chars: int = DEFAULT_EXCERPT_CHARS,
    timeout: int = DEFAULT_TIMEOUT,
    *,
    resolver=socket.getaddrinfo,
    opener_factory=None,
) -> tuple[list[dict], list[str], list[list[str]], int]:
    """批量核验 URL，返回 (evidence, ok_sources, failed_sources, exit_code)。

    退出码语义：
      - 0: 至少 1 条 verified 或 ambiguous
      - 1: 全部 not_found
      - 2: 参数为空/超限，或全部因 SSRF/scheme 被拒
      - 3: 全部 blocked/source_failed（或无 verified/ambiguous 且含 failed/blocked）
    """
    cleaned = [str(u).strip() for u in (urls or []) if str(u).strip()]
    if not cleaned or len(cleaned) > MAX_URLS:
        reason = "未提供 URL" if not cleaned else f"URL 数量超过上限 {MAX_URLS}"
        return [], [], [["http", reason]], ev.EXIT_ARG_ERROR

    clamped_excerpt = max(1, min(int(excerpt_chars), MAX_EXCERPT_CHARS))
    evidence: list[dict] = []
    failed_sources: list[list[str]] = []
    ssrf_rejected_count = 0
    has_ok_response = False

    for url in cleaned:
        rec, ssrf_rejected, err_reason = verify_single_url(
            url,
            excerpt_chars=clamped_excerpt,
            timeout=timeout,
            resolver=resolver,
            opener_factory=opener_factory,
        )
        evidence.append(rec)
        if ssrf_rejected:
            ssrf_rejected_count += 1
            failed_sources.append(["http", f"{url}: {err_reason}"])
        elif rec["status"] in ("verified", "ambiguous", "not_found"):
            has_ok_response = True
        else:
            failed_sources.append(["http", f"{url}: {err_reason or rec['status']}"])

    ok_sources = ["http"] if has_ok_response else []

    statuses = [rec["status"] for rec in evidence]
    if any(s in ("verified", "ambiguous") for s in statuses):
        exit_code = ev.EXIT_OK
    elif ssrf_rejected_count == len(evidence):
        exit_code = ev.EXIT_ARG_ERROR
    elif all(s == "not_found" for s in statuses):
        exit_code = ev.EXIT_NOT_FOUND
    else:
        exit_code = ev.EXIT_SOURCE_FAILED

    return evidence, ok_sources, failed_sources, exit_code


def _format_human(evidence: list[dict], failed_sources: list[list[str]], exit_code: int) -> str:
    lines: list[str] = []
    for rec in evidence:
        flags = f" flags={','.join(rec['risk_flags'])}" if rec["risk_flags"] else ""
        http_st = rec.get("raw_ref", {}).get("http_status")
        st_part = f" http={http_st}" if http_st is not None else ""
        lines.append(
            f"[{rec['status']}] {rec['locator']}{st_part}{flags}"
        )
        if rec["canonical_url"] and rec["canonical_url"] != rec["locator"]:
            lines.append(f"  final: {rec['canonical_url']}")
        if rec["title"]:
            lines.append(f"  title: {rec['title']}")
        if rec["excerpt"]:
            lines.append(f"  excerpt ({rec['evidence_scope']}): {rec['excerpt']}")
        if rec.get("raw_ref", {}).get("truncated"):
            lines.append("  note: 正文超过 256KB 已截断")
        blocked_reason = rec.get("raw_ref", {}).get("blocked_reason")
        if blocked_reason:
            lines.append(f"  blocked: {blocked_reason}")
        err = rec.get("raw_ref", {}).get("error")
        if err:
            lines.append(f"  error: {err}")

    if not lines and failed_sources:
        for src, msg in failed_sources:
            lines.append(f"[error] {src}: {msg}")
    lines.append(f"exit_code={exit_code}")
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="只读核验网页与官方文档 URL（含 SSRF 防护、256KB 截断、反爬与 Soft-404 识别）"
    )
    parser.add_argument("urls", nargs="*", help="待核验的 HTTP/HTTPS URL（最多 10 个）")
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="从标准输入每行读取一个 URL（上限 10 个）",
    )
    parser.add_argument(
        "--excerpt-chars",
        type=int,
        default=DEFAULT_EXCERPT_CHARS,
        help=f"首段正文摘录最大字符数（默认 {DEFAULT_EXCERPT_CHARS}，上限 {MAX_EXCERPT_CHARS}）",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"单请求超时秒数（默认 {DEFAULT_TIMEOUT}）",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="输出 schema_version 2.0 统一 Evidence JSON",
    )
    return parser


def _emit_error(msg: str, as_json: bool) -> int:
    if as_json:
        payload = ev.build_envelope(
            tool=TOOL_NAME,
            exit_code=ev.EXIT_ARG_ERROR,
            evidence=[],
            wanted_sources=["http"],
            ok_sources=[],
            failed_sources=[["http", msg]],
            warnings=[msg],
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"参数错误: {msg}", file=sys.stderr)
    return ev.EXIT_ARG_ERROR


def main(argv: list[str] | None = None) -> int:
    ev.configure_utf8_stdio()
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else ev.EXIT_ARG_ERROR
        return ev.EXIT_ARG_ERROR if code != 0 else 0

    if args.excerpt_chars < 1:
        return _emit_error("--excerpt-chars 必须 >= 1", args.json)
    if args.timeout < 1:
        return _emit_error("--timeout 必须 >= 1", args.json)

    urls: list[str] = [u.strip() for u in (args.urls or []) if u.strip()]
    if args.stdin:
        for line in sys.stdin.read().splitlines():
            stripped = line.strip()
            if stripped:
                urls.append(stripped)

    if not urls:
        return _emit_error("未提供任何待核验 URL（请传位置参数或 --stdin）", args.json)
    if len(urls) > MAX_URLS:
        return _emit_error(f"单次最多核验 {MAX_URLS} 个 URL，当前 {len(urls)} 个", args.json)

    warnings: list[str] = []
    excerpt_chars = args.excerpt_chars
    if excerpt_chars > MAX_EXCERPT_CHARS:
        warnings.append(
            f"--excerpt-chars={excerpt_chars} 超过上限，已截断至 {MAX_EXCERPT_CHARS}"
        )
        excerpt_chars = MAX_EXCERPT_CHARS

    evidence, ok_sources, failed_sources, exit_code = verify_urls(
        urls,
        excerpt_chars=excerpt_chars,
        timeout=args.timeout,
    )

    if args.json:
        payload = ev.build_envelope(
            tool=TOOL_NAME,
            exit_code=exit_code,
            evidence=evidence,
            wanted_sources=["http"],
            ok_sources=ok_sources,
            failed_sources=failed_sources,
            warnings=warnings,
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(_format_human(evidence, failed_sources, exit_code))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

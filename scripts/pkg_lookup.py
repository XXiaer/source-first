"""5 大生态软件包只读核验脚本（PyPI / npm / Maven Central / crates.io / Go Proxy）。

用法：
    python scripts/pkg_lookup.py pydantic --ecosystem pypi --json
    python scripts/pkg_lookup.py pydantic --ecosystem pypi --version 2.10.0 --json
    python scripts/pkg_lookup.py @types/node@20.11.0 --ecosystem npm --json
    python scripts/pkg_lookup.py org.slf4j:slf4j-api --ecosystem maven --version 2.0.12 --json
    python scripts/pkg_lookup.py serde --ecosystem crates --json
    python scripts/pkg_lookup.py github.com/BurntSushi/toml --ecosystem go --json
    python scripts/pkg_lookup.py requests flask nonexistent-xyz --ecosystem pypi --batch --json

仅使用 Python >= 3.8 标准库，严格只读（不写文件、不读凭据文件、不起子进程）。
退出码：
    0  至少一个包返回 verified
    1  所有请求的包均由注册表正常返回 404 / 0 命中（not_found）
    2  参数错误（包名为空、超过 10 个包、Maven 缺冒号、多包同时传 --version 等）
    3  全部请求失败（网络异常/超时/429/5xx，或无 verified 且存在失败）
"""

from __future__ import annotations

import argparse
import concurrent.futures
from datetime import datetime, timezone
from http.client import IncompleteRead
import json
import os
import re
import socket
import sys
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET

try:
    from . import _evidence
except ImportError:
    _SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    if _SCRIPT_DIR not in sys.path:
        sys.path.insert(0, _SCRIPT_DIR)
    import _evidence

VALID_ECOSYSTEMS = ("pypi", "npm", "maven", "crates", "go")
MAX_BATCH_SIZE = 10
DEFAULT_TIMEOUT = 15
NEW_PACKAGE_DAYS = 30
_MAX_WORKERS = 5
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024

_PEP503_RE = re.compile(r"[-_.]+")
_GO_UPPER_RE = re.compile(r"[A-Z]")
_ISO_TZ_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})?$"
)
_REPO_URL_KEYS = (
    "source",
    "source code",
    "repository",
    "repo",
    "github",
    "gitlab",
    "code",
    "homepage",
    "home",
)
_URL_SCHEME_RE = re.compile(r"^(?:git\+)?(?:https?|ssh|git)://", re.IGNORECASE)


def normalize_pypi_name(name: str) -> str:
    """按 PEP 503 规范化 PyPI 包名：转小写，连续 [-_.] 折叠为单个 '-'。"""
    return _PEP503_RE.sub("-", (name or "").strip()).lower()


def encode_npm_package(name: str) -> str:
    """编码 npm 包名：scoped 包保留开头 '@' 并将 '/' 编码为 '%2F'。"""
    pkg = (name or "").strip()
    if pkg.startswith("@") and "/" in pkg:
        scope, rest = pkg[1:].split("/", 1)
        return f"@{urllib.parse.quote(scope, safe='')}%2F{urllib.parse.quote(rest, safe='')}"
    return urllib.parse.quote(pkg, safe="")


def escape_go_module(mod: str) -> str:
    """按 Go module proxy 规范转义大写字母：A-Z -> '!' + 小写。"""
    return _GO_UPPER_RE.sub(lambda m: f"!{m.group(0).lower()}", (mod or "").strip())


def parse_package_spec(
    raw: str,
    explicit_version: str | None = None,
    ecosystem: str | None = None,
) -> tuple[str, str | None]:
    """解析包名与可选版本号，兼容 name==ver / name@ver（保留 npm scoped 开头 '@'）。"""
    spec = (raw or "").strip()
    if not spec:
        raise ValueError("包名不能为空")

    inline_ver: str | None = None
    name = spec

    if "==" in spec:
        parts = spec.split("==", 1)
        name = parts[0].strip()
        inline_ver = parts[1].strip()
        if not name or not inline_ver:
            raise ValueError(f"非法的包版本格式: {raw}")
    else:
        # 从索引 1 开始查找 '@'，避免误拆 npm scoped 包（如 @types/node）开头的 '@'
        at_idx = spec.rfind("@", 1)
        if at_idx > 0:
            name = spec[:at_idx].strip()
            inline_ver = spec[at_idx + 1 :].strip()
            if not name or not inline_ver:
                raise ValueError(f"非法的包版本格式: {raw}")

    if ecosystem == "maven" and inline_ver is None and name.count(":") == 2:
        g, a, v = (part.strip() for part in name.split(":"))
        if g and a and v:
            name = f"{g}:{a}"
            inline_ver = v

    exp_ver = explicit_version.strip() if isinstance(explicit_version, str) else None
    if exp_ver == "":
        exp_ver = None

    if exp_ver is not None and inline_ver is not None and exp_ver != inline_ver:
        raise ValueError(
            f"内联版本 ({inline_ver}) 与 --version ({exp_ver}) 不一致: {raw}"
        )

    final_ver = exp_ver if exp_ver is not None else inline_ver
    if ecosystem == "maven":
        group, artifact = _split_maven_coords(name)
        if any(not re.fullmatch(r"[a-zA-Z0-9_-]+", part) for part in group.split(".")):
            raise ValueError("Maven groupId 格式非法")
        if not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", artifact):
            raise ValueError("Maven artifactId 格式非法")
    if ecosystem == "npm" and not re.fullmatch(r"(?:@[\w~-][\w.~-]*/)?[\w~-][\w.~-]*", name):
        raise ValueError("npm 包名格式非法")
    if ecosystem in ("maven", "npm") and final_ver and not re.fullmatch(r"[\w][\w.+~-]*", final_ver):
        raise ValueError("请提供确切版本号")
    return name, final_ver


def _split_maven_coords(name: str) -> tuple[str, str]:
    """校验并拆分 Maven groupId:artifactId 坐标。"""
    if ":" not in name:
        raise ValueError(f"Maven 坐标必须为 groupId:artifactId 格式，缺少冒号: {name}")
    parts = name.split(":")
    if len(parts) != 2:
        raise ValueError(f"Maven 坐标格式非法（仅支持 groupId:artifactId）: {name}")
    group_id, artifact_id = parts[0].strip(), parts[1].strip()
    if not group_id or not artifact_id:
        raise ValueError(f"Maven groupId 或 artifactId 不能为空: {name}")
    if any(ch.isspace() for ch in group_id) or any(ch.isspace() for ch in artifact_id):
        raise ValueError(f"Maven 坐标不允许包含空白字符: {name}")
    return group_id, artifact_id


def _parse_iso_datetime(value: str | None) -> datetime | None:
    """兼容 Python 3.8 解析 ISO-8601 UTC/带偏移时间戳。"""
    if not value or not isinstance(value, str):
        return None
    s = value.strip()
    m = _ISO_TZ_RE.match(s)
    if not m:
        return None
    dt_part = f"{m.group(1)}T{m.group(2)}"
    tz_part = m.group(3) or "Z"
    try:
        dt = datetime.strptime(dt_part, "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None
    if tz_part == "Z":
        return dt.replace(tzinfo=timezone.utc)
    sign = 1 if tz_part[0] == "+" else -1
    digits = tz_part[1:].replace(":", "")
    hours, minutes = int(digits[:2]), int(digits[2:4])
    if hours > 23 or minutes > 59:
        return None
    from datetime import timedelta

    return dt.replace(tzinfo=timezone(timedelta(hours=sign * hours, minutes=sign * minutes)))


def _ms_to_utc_iso(ts_ms) -> str:
    """将毫秒时间戳转为 ISO-8601 UTC 字符串。"""
    if ts_ms is None or ts_ms == "":
        return ""
    try:
        seconds = float(ts_ms) / 1000.0
        return datetime.fromtimestamp(seconds, tz=timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
    except (ValueError, TypeError, OverflowError, OSError):
        return ""


def _is_new_package(first_published: datetime | None, now: datetime | None = None) -> bool:
    """判断首次发布时间距当前是否不足 30 天。"""
    if first_published is None:
        return False
    ref = now or datetime.now(timezone.utc)
    delta_days = (ref - first_published.astimezone(timezone.utc)).total_seconds() / 86400.0
    return 0 <= delta_days < NEW_PACKAGE_DAYS


def _normalize_repo_url(raw) -> str:
    """从字符串或 dict 中提取仓库/主页 URL。"""
    if isinstance(raw, dict):
        raw = raw.get("url") or ""
    if not isinstance(raw, str):
        return ""
    text = raw.strip()
    if not text:
        return ""
    if _URL_SCHEME_RE.match(text):
        return text
    return ""


def _extract_pypi_repo_url(info: dict) -> str:
    """从 PyPI info 中尽力提取公开源码仓或主页 URL。"""
    project_urls = info.get("project_urls")
    if isinstance(project_urls, dict):
        # 优先源码仓关键词
        for target_key in _REPO_URL_KEYS:
            for k, v in project_urls.items():
                if isinstance(k, str) and target_key in k.lower():
                    url = _normalize_repo_url(v)
                    if url:
                        return url
        for v in project_urls.values():
            url = _normalize_repo_url(v)
            if url:
                return url
    for field in ("home_page", "project_url"):
        url = _normalize_repo_url(info.get(field))
        if url:
            return url
    return ""


def _extract_license_text(raw) -> str:
    """统一提取字符串或 dict 形式的许可证名称。"""
    if isinstance(raw, dict):
        return str(raw.get("type") or raw.get("name") or "").strip()
    if isinstance(raw, str):
        return raw.strip()
    return ""


def _make_evidence_id(ecosystem: str, name: str, version: str | None = None) -> str:
    if version:
        return f"pkg:{ecosystem}:{name}@{version}"
    return f"pkg:{ecosystem}:{name}"


class _TruncatedResponse(ValueError):
    """响应超出本地读取预算或短于服务器声明的长度。"""


def _fetch_bytes(
    url: str, headers: dict[str, str] | None, timeout: int
) -> tuple[bytes, int, dict[str, str]]:
    # 共享 HTTP 函数未返回截断标记，多取一个探测字节，不把它交给解析器。
    try:
        status, resp_headers, body, _ = _evidence.http_get_bytes(
            url, headers=headers, timeout=timeout, max_bytes=_MAX_RESPONSE_BYTES + 1, reject_oversize=True,
            retries=1, retry_delay=0.5,
        )
    except OverflowError as exc:
        raise _TruncatedResponse("truncated: oversized Content-Length") from exc
    except IncompleteRead as exc:
        raise _TruncatedResponse("truncated: incomplete HTTP transfer") from exc
    if len(body) > _MAX_RESPONSE_BYTES:
        raise _TruncatedResponse(f"truncated: exceeded {_MAX_RESPONSE_BYTES} bytes")
    length = resp_headers.get("content-length")
    if status == 206 or (length and int(length) > len(body)):
        raise _TruncatedResponse("truncated: incomplete HTTP response")
    return body, status, resp_headers


def _unique_registry_fields(pairs):
    data = dict(pairs)
    if len(pairs) != len(data):
        raise ValueError("duplicate registry JSON field")
    return data


def _invalid_constant(_):
    raise ValueError("invalid registry number")


def _fetch_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> tuple[dict | list, int, dict[str, str]]:
    """发送只读 GET 并解析 JSON 响应。"""
    body, status, resp_headers = _fetch_bytes(url, headers, timeout)
    try:
        data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_registry_fields,
                          parse_constant=_invalid_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid JSON: {exc}") from exc
    return data, status, resp_headers


def _make_failed_record(
    ecosystem: str,
    name: str,
    canonical_url: str,
    req_ver: str | None,
    status: str,
    error_msg: str,
    raw_ref: dict | None = None,
) -> dict:
    ref = dict(raw_ref or {})
    ref.setdefault("ecosystem", ecosystem)
    if req_ver is not None:
        ref.setdefault("requested_version", req_ver)
    if error_msg:
        ref["error"] = _evidence.sanitize_secret_text(error_msg)
    return _evidence.make_evidence_record(
        evidence_id=_make_evidence_id(ecosystem, name, req_ver),
        entity_type="package",
        locator=f"{name}@{req_ver}" if req_ver else name,
        canonical_url=canonical_url,
        status=status,
        source=ecosystem,
        title=name,
        version_or_date=req_ver or "",
        excerpt="",
        evidence_scope="none",
        risk_flags=[],
        raw_ref=ref,
    )


def _registry_text(value):
    """Reject absent and non-string identity fields instead of echoing the query."""
    return value.strip() if isinstance(value, str) else ""


def _pypi_info(data, norm):
    info = data.get("info") if isinstance(data, dict) else None
    if not isinstance(info, dict) or normalize_pypi_name(_registry_text(info.get("name"))) != norm:
        return {}
    return info


def _lookup_pypi(name: str, req_ver: str | None, timeout: int) -> tuple[dict, str | None]:
    norm = normalize_pypi_name(name)
    encoded = urllib.parse.quote(norm, safe="")
    if req_ver:
        url = f"https://pypi.org/pypi/{encoded}/{urllib.parse.quote(req_ver, safe='')}/json"
        canonical_fallback = f"https://pypi.org/project/{norm}/{req_ver}/"
    else:
        url = f"https://pypi.org/pypi/{encoded}/json"
        canonical_fallback = f"https://pypi.org/project/{norm}/"

    headers = {"User-Agent": _evidence.make_user_agent("pkg-lookup", "2.0.0")}
    try:
        data, _, _ = _fetch_json(url, headers=headers, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return (
                _make_failed_record(
                    "pypi", norm, canonical_fallback, req_ver, "not_found", "",
                    {"normalized_name": norm, "version_exists": False},
                ),
                None,
            )
        reason = _evidence.sanitize_secret_text(f"HTTP {exc.code}: {exc.reason}")
        return (
            _make_failed_record(
                "pypi", norm, canonical_fallback, req_ver, "source_failed", reason,
                {"normalized_name": norm},
            ),
            reason,
        )
    except Exception as exc:
        reason = _evidence.sanitize_secret_text(f"{type(exc).__name__}: {exc}")
        return (
            _make_failed_record(
                "pypi", norm, canonical_fallback, req_ver, "source_failed", reason,
                {"normalized_name": norm},
            ),
            reason,
        )

    if not isinstance(data, dict):
        reason = "PyPI 返回非 JSON 对象"
        return (
            _make_failed_record("pypi", norm, canonical_fallback, req_ver, "source_failed", reason),
            reason,
        )

    info = _pypi_info(data, norm)
    resolved_ver = _registry_text(info.get("version"))
    if not resolved_ver or (req_ver and resolved_ver != req_ver):
        reason = "PyPI 未返回对应包名和请求版本，无法核实"
        return _make_failed_record("pypi", norm, canonical_fallback, req_ver, "source_failed", reason), reason

    releases = data.get("releases") if isinstance(data.get("releases"), dict) else None
    urls_list = data.get("urls") if isinstance(data.get("urls"), list) else []
    latest_version = None if req_ver else resolved_ver
    if req_ver and releases is None:
        try:
            metadata, _, _ = _fetch_json(
                f"https://pypi.org/pypi/{encoded}/json", headers=headers, timeout=timeout
            )
            meta_info = _pypi_info(metadata, norm)
            if meta_info:
                latest_version = _registry_text(meta_info.get("version")) or None
                if isinstance(metadata.get("releases"), dict):
                    releases = metadata["releases"]
        except Exception:
            # An independent project history failure cannot erase a verified release.
            pass

    if not releases or resolved_ver not in releases:
        releases = None
    yanked = info.get("yanked") if type(info.get("yanked")) is bool else None
    files = urls_list or (releases or {}).get(resolved_ver)
    if isinstance(files, list) and files:
        known = [f["yanked"] for f in files if isinstance(f, dict) and type(f.get("yanked")) is bool]
        if len(known) == len(files) and all(known):
            yanked = True
        elif yanked is None and False in known:
            yanked = False

    release_count: int | None = None
    first_dt: datetime | None = None
    first_published_at = ""
    if releases is not None:
        release_count = len(releases)
        for files in releases.values():
            if not isinstance(files, list):
                continue
            for item in files:
                if not isinstance(item, dict):
                    continue
                dt = _parse_iso_datetime(item.get("upload_time_iso_8601") or item.get("upload_time"))
                if dt is not None and (first_dt is None or dt < first_dt):
                    first_dt = dt
        if first_dt is not None:
            first_published_at = first_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    repo_url = _extract_pypi_repo_url(info)
    risk_flags: list[str] = []
    if yanked:
        risk_flags.append("yanked")
    if release_count is not None and release_count <= 1:
        risk_flags.append("single_release")
    if release_count is not None and _is_new_package(first_dt):
        risk_flags.append("new_package")
    if not repo_url:
        risk_flags.append("no_repo_url")

    canonical_url = (
        f"https://pypi.org/project/{norm}/{resolved_ver}/"
        if resolved_ver
        else f"https://pypi.org/project/{norm}/"
    )
    record = _evidence.make_evidence_record(
        evidence_id=_make_evidence_id("pypi", norm, resolved_ver or None),
        entity_type="package",
        locator=f"{name}=={req_ver}" if req_ver else name,
        canonical_url=canonical_url,
        status="verified",
        source="pypi",
        title=str(info.get("name") or norm),
        version_or_date=resolved_ver,
        excerpt=str(info.get("summary") or ""),
        evidence_scope="metadata",
        risk_flags=risk_flags,
        raw_ref={
            "ecosystem": "pypi",
            "normalized_name": norm,
            "latest_version": latest_version,
            "requested_version": req_ver,
            "version_exists": True,
            "license": _extract_license_text(info.get("license")),
            "release_count": release_count,
            "first_published_at": first_published_at,
            "yanked": yanked,
            "unknown_risk_flags": (["yanked"] if yanked is None else [])
                                  + (["single_release"] if release_count is None else [])
                                  + (["new_package"] if first_dt is None else []),
            "repo_url": repo_url,
        },
    )
    return record, None


def _lookup_npm(name: str, req_ver: str | None, timeout: int) -> tuple[dict, str | None]:
    encoded = encode_npm_package(name)
    url = f"https://registry.npmjs.org/{encoded}"
    canonical_base = f"https://www.npmjs.com/package/{name}"
    headers = {"User-Agent": _evidence.make_user_agent("pkg-lookup", "2.0.0")}
    ref = {"encoded_name": encoded, "source_url": url}
    canonical_request = f"{canonical_base}/v/{req_ver}" if req_ver else canonical_base
    exact = req_ver if req_ver != "latest" else None
    compact = False
    try:
        try:
            data, _, _ = _fetch_json(url, headers=headers, timeout=timeout)
        except (_TruncatedResponse, TimeoutError, socket.timeout) as exc:
            compact = True
            target = urllib.parse.quote(exact or "latest", safe="")
            reason = str(exc) if isinstance(exc, _TruncatedResponse) else _evidence.sanitize_secret_text(
                f"{type(exc).__name__}: {exc}"
            )
            ref.update(primary_url=url, fallback_reason=reason, source_url=f"{url}/{target}")
            data, _, _ = _fetch_json(ref["source_url"], headers=headers, timeout=timeout)

        if not isinstance(data, dict) or data.get("name") != name:
            raise ValueError("invalid npm package identity")
        if compact:
            resolved_ver = data.get("version")
            latest_version = None if exact else resolved_ver
            ver_meta = data
            release_count = None
            time_map = {}
        else:
            versions = data.get("versions")
            if not isinstance(versions, dict) or not versions:
                raise ValueError("invalid npm versions")
            dist_tags = data.get("dist-tags")
            latest_version = dist_tags.get("latest") if isinstance(dist_tags, dict) else None
            if exact and exact not in versions:
                return _make_failed_record(
                    "npm", name, canonical_request, req_ver, "not_found", "",
                    {**ref, "package_exists": True, "latest_version": latest_version, "version_exists": False},
                ), None
            resolved_ver = exact or latest_version
            ver_meta = versions.get(resolved_ver) if isinstance(resolved_ver, str) else None
            release_count = len(versions)
            time_map = data.get("time") if isinstance(data.get("time"), dict) else {}

        if (not isinstance(resolved_ver, str) or not resolved_ver.strip()
                or (exact and resolved_ver != exact) or not isinstance(ver_meta, dict)
                or ver_meta.get("version", resolved_ver) != resolved_ver
                or ver_meta.get("name", name) != name):
            raise ValueError("invalid npm version or mismatched package")
    except Exception as exc:
        # latest 标签缺失不能证明包不存在。
        if isinstance(exc, urllib.error.HTTPError) and exc.code == 404 and (exact or not compact):
            return _make_failed_record(
                "npm", name, canonical_request, req_ver, "not_found", "", {**ref, "version_exists": False},
            ), None
        reason = _evidence.sanitize_secret_text(f"{type(exc).__name__}: {exc}")
        return _make_failed_record(
            "npm", name, canonical_request, req_ver, "source_failed", reason, ref,
        ), reason

    deprecated_raw = ver_meta.get("deprecated")
    deprecated_msg = str(deprecated_raw).strip() if deprecated_raw else ""

    first_dt = _parse_iso_datetime(time_map.get("created"))
    if first_dt is None:
        for k, v in time_map.items():
            if k in ("created", "modified"):
                continue
            dt = _parse_iso_datetime(v)
            if dt is not None and (first_dt is None or dt < first_dt):
                first_dt = dt
    first_published_at = first_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if first_dt else ""
    modified_at = str(time_map.get("modified") or "").strip()

    repo_url = (
        _normalize_repo_url(ver_meta.get("repository"))
        or _normalize_repo_url(data.get("repository"))
        or _normalize_repo_url(ver_meta.get("homepage"))
        or _normalize_repo_url(data.get("homepage"))
    )

    risk_flags: list[str] = []
    if deprecated_msg:
        risk_flags.append("deprecated")
    if release_count is not None and release_count <= 1:
        risk_flags.append("single_release")
    if _is_new_package(first_dt):
        risk_flags.append("new_package")
    unknown = []
    if release_count is None:
        unknown.append("single_release")
    if first_dt is None:
        unknown.append("new_package")
    if not repo_url:
        (unknown if compact else risk_flags).append("no_repo_url")
    if compact and deprecated_raw is None:
        unknown.append("deprecated")

    canonical_url = f"{canonical_base}/v/{resolved_ver}" if resolved_ver else canonical_base
    pkg_title = str(data.get("name") or name)
    excerpt = str(ver_meta.get("description") or data.get("description") or "")
    license_text = _extract_license_text(ver_meta.get("license") or data.get("license"))

    record = _evidence.make_evidence_record(
        evidence_id=_make_evidence_id("npm", pkg_title, resolved_ver or None),
        entity_type="package",
        locator=f"{name}@{req_ver}" if req_ver else name,
        canonical_url=canonical_url,
        status="verified",
        source="npm",
        title=pkg_title,
        version_or_date=resolved_ver,
        excerpt=excerpt,
        evidence_scope="metadata",
        risk_flags=risk_flags,
        raw_ref={
            "ecosystem": "npm",
            **ref,
            "unknown_risk_flags": unknown,
            "latest_version": latest_version,
            "requested_version": req_ver,
            "version_exists": True,
            "license": license_text,
            "release_count": release_count,
            "first_published_at": first_published_at or None,
            "modified_at": modified_at or None,
            "deprecated": None if "deprecated" in unknown else bool(deprecated_msg),
            "deprecated_message": deprecated_msg,
            "repo_url": repo_url or None,
        },
    )
    return record, None


def _maven_prerelease(version: str) -> bool | None:
    """只识别常见限定符，未知后缀不能作为稳定版依据。"""
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)*(?:[-.](?:final|ga|release))?", version, re.I):
        return False
    if re.search(r"(?:^|[._-])(?:alpha|beta|rc|cr|milestone|m|snapshot|preview|ea|dev|pre)(?:\d|[._-]|$)", version, re.I):
        return True
    return None


def _maven_versions(body: bytes, group_id: str, artifact_id: str) -> tuple[set[str], str | None, str | None]:
    """读取源站的版本列表。Maven 的 release 也可能是 alpha 或 RC。"""
    text = body.decode("utf-8")
    if "<!DOCTYPE" in text or "<!ENTITY" in text or "\x00" in text:
        raise ValueError("invalid Maven XML: DTD or unsupported encoding")
    root = ET.fromstring(text)
    if (root.tag != "metadata" or root.findtext("groupId") != group_id
            or root.findtext("artifactId") != artifact_id):
        raise ValueError("invalid Maven metadata identity")
    versions = {(node.text or "").strip() for node in root.findall("versioning/versions/version")}
    if not versions or any(not v or len(v) > 256 for v in versions):
        raise ValueError("invalid Maven versions")
    latest = root.findtext("versioning/latest") or root.findtext("versioning/release")
    if latest and latest not in versions:
        raise ValueError("inconsistent Maven version list")
    stable = max(
        (v for v in versions if _maven_prerelease(v) is False),
        key=lambda v: (tuple(map(int, re.findall(r"[0-9]+", v))), v), default=None,
    )
    return versions, latest, stable


def _lookup_maven(name: str, req_ver: str | None, timeout: int) -> tuple[dict, str | None]:
    g, a = _split_maven_coords(name)
    q = (
        f"g:{urllib.parse.quote(g, safe='.')}"
        f"+AND+a:{urllib.parse.quote(a, safe='.-_')}"
    )
    if req_ver:
        q += f"+AND+v:{urllib.parse.quote(req_ver, safe='.-_')}"
    url = f"https://search.maven.org/solrsearch/select?q={q}&rows=5&wt=json"
    canonical_base = f"https://central.sonatype.com/artifact/{g}/{a}"
    canonical_request = f"{canonical_base}/{req_ver}" if req_ver else canonical_base
    headers = {"User-Agent": _evidence.make_user_agent("pkg-lookup", "2.0.0")}
    ref = {"group_id": g, "artifact_id": a, "source_url": url}
    origin = f"https://repo.maven.apache.org/maven2/{g.replace('.', '/')}/{a}/maven-metadata.xml"
    doc = None
    try:
        try:
            data, _, _ = _fetch_json(url, headers=headers, timeout=timeout)
        except (TimeoutError, socket.timeout, urllib.error.URLError) as exc:
            fallback = _evidence.sanitize_secret_text(f"{type(exc).__name__}: {exc}")
        else:
            response = data.get("response") if isinstance(data, dict) else None
            if not isinstance(response, dict) or not isinstance(response.get("docs"), list):
                raise ValueError("invalid Maven search response")
            docs = response["docs"]
            count = response.get("numFound")
            if type(count) is not int or count < len(docs):
                raise ValueError("invalid Maven search count")
            if not docs and count == 0:
                return _make_failed_record(
                    "maven", name, canonical_request, req_ver, "not_found", "",
                    {**ref, "version_exists": False},
                ), None
            if not docs:
                raise ValueError("inconsistent Maven search results")
            doc = docs[0]
            if not isinstance(doc, dict) or doc.get("g") != g or doc.get("a") != a:
                raise ValueError("invalid Maven search identity")
            ver = doc.get("v") if req_ver else doc.get("latestVersion") or doc.get("v")
            if not isinstance(ver, str) or not ver.strip() or (req_ver and ver != req_ver):
                raise ValueError("invalid Maven version or mismatched request")
            latest = doc.get("latestVersion")
            stable = latest if latest and _maven_prerelease(latest) is False else None
            ref.update(latest_version=latest, latest_stable_version=stable)
            fallback = "search result not confirmed stable"

        if doc is None or (not req_ver and _maven_prerelease(ver) is not False):
            ref.update(primary_url=url, source_url=origin, fallback_reason=fallback)
            try:
                body, _, _ = _fetch_bytes(origin, headers, timeout)
                versions, latest, stable = _maven_versions(body, g, a)
                selected = req_ver or stable or latest
                if not selected:
                    raise ValueError("no resolvable Maven version")
            except Exception as exc:
                if doc is None:
                    raise
                # 已核验搜索结果仍有效，但无法从源站补充稳定版信息。
                ref.update(source_url=url, metadata_url=origin,
                           metadata_error=_evidence.sanitize_secret_text(f"{type(exc).__name__}: {exc}"))
            else:
                ref.update(latest_version=latest, latest_stable_version=stable)
                if selected not in versions:
                    return _make_failed_record(
                        "maven", name, canonical_request, req_ver, "not_found", "",
                        {**ref, "version_exists": False},
                    ), None
                ver = selected
                doc = {"versionCount": len(versions), "repositoryId": "central"}
    except Exception as exc:
        reason = _evidence.sanitize_secret_text(f"{type(exc).__name__}: {exc}")
        return _make_failed_record(
            "maven", name, canonical_request, req_ver, "source_failed", reason, ref,
        ), reason
    ts_ms = doc.get("timestamp")
    ts_utc = _ms_to_utc_iso(ts_ms)
    repo_id = str(doc.get("repositoryId") or "").strip()
    packaging = str(doc.get("p") or "").strip()
    version_count = doc.get("versionCount")
    if isinstance(version_count, str) and re.fullmatch(r"[0-9]{1,10}", version_count):
        version_count = int(version_count)
    if type(version_count) is not int or version_count < 1:
        version_count = None

    risk_flags: list[str] = []
    unknown = []
    if version_count is None:
        unknown.append("single_release")
    if version_count != 1 or not ts_utc:
        unknown.append("new_package")
    if version_count == 1:
        risk_flags.append("single_release")
        if _is_new_package(_parse_iso_datetime(ts_utc)):
            risk_flags.append("new_package")

    coord = f"{g}:{a}"
    canonical_url = f"{canonical_base}/{ver}"
    prerelease = _maven_prerelease(ver)
    latest = ref["latest_version"]
    latest_prerelease = _maven_prerelease(latest) if latest else None
    label = {True: "预发布版", False: "稳定版", None: "稳定性未知"}[prerelease]
    excerpt_parts = [f"Maven 构件 {coord}:{ver}（{label}）"]
    if latest_prerelease and latest != ver:
        excerpt_parts.append(f"源站 latest={latest}（预发布版）")
    meta_bits = []
    if packaging:
        meta_bits.append(f"packaging={packaging}")
    if repo_id:
        meta_bits.append(f"repo={repo_id}")
    if ts_utc:
        meta_bits.append(f"published={ts_utc}")
    if meta_bits:
        excerpt_parts.append(f"({', '.join(meta_bits)})")

    record = _evidence.make_evidence_record(
        evidence_id=_make_evidence_id("maven", coord, ver),
        entity_type="package",
        locator=f"{coord}@{req_ver}" if req_ver else coord,
        canonical_url=canonical_url,
        status="verified",
        source="maven",
        title=coord,
        version_or_date=ver,
        excerpt=" ".join(excerpt_parts),
        evidence_scope="metadata",
        risk_flags=risk_flags,
        raw_ref={
            "ecosystem": "maven",
            **ref,
            "is_prerelease": prerelease,
            "latest_is_prerelease": latest_prerelease,
            "unknown_risk_flags": unknown,
            "requested_version": req_ver,
            "version_exists": True,
            "packaging": packaging,
            "repository_id": repo_id,
            "timestamp_ms": ts_ms,
            "timestamp_utc": ts_utc or None,
            "version_count": version_count,
        },
    )
    return record, None


def _lookup_crates(name: str, req_ver: str | None, timeout: int) -> tuple[dict, str | None]:
    encoded = urllib.parse.quote(name, safe="")
    url = f"https://crates.io/api/v1/crates/{encoded}"
    canonical_base = f"https://crates.io/crates/{name}"
    # crates.io API 强制要求包含工具名及仓库/联系信息的合规 User-Agent
    headers = {"User-Agent": _evidence.make_user_agent("pkg-lookup", "2.0.0")}
    try:
        data, _, _ = _fetch_json(url, headers=headers, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return (
                _make_failed_record(
                    "crates", name, canonical_base, req_ver, "not_found", "",
                    {"version_exists": False},
                ),
                None,
            )
        reason = _evidence.sanitize_secret_text(f"HTTP {exc.code}: {exc.reason}")
        return (
            _make_failed_record("crates", name, canonical_base, req_ver, "source_failed", reason),
            reason,
        )
    except Exception as exc:
        reason = _evidence.sanitize_secret_text(f"{type(exc).__name__}: {exc}")
        return (
            _make_failed_record("crates", name, canonical_base, req_ver, "source_failed", reason),
            reason,
        )

    if not isinstance(data, dict):
        reason = "crates.io 返回非 JSON 对象"
        return (
            _make_failed_record("crates", name, canonical_base, req_ver, "source_failed", reason),
            reason,
        )

    crate = data.get("crate") if isinstance(data.get("crate"), dict) else {}
    versions = data.get("versions") if isinstance(data.get("versions"), list) else []
    crate_name = _registry_text(crate.get("name"))
    max_version = _registry_text(crate.get("max_version"))
    max_stable_version = _registry_text(crate.get("max_stable_version"))
    resolved_ver = req_ver or max_stable_version or max_version
    candidates = [v for v in versions if isinstance(v, dict) and _registry_text(v.get("num")) == resolved_ver]
    if (not resolved_ver or crate_name != name or len(candidates) != 1
            or candidates[0].get("crate", name) != name):
        reason = "crates.io 的记录未能唯一确认指定包和版本"
        return _make_failed_record("crates", name, canonical_base, req_ver, "source_failed", reason), reason
    target_ver_obj = candidates[0]
    yanked = target_ver_obj.get("yanked")
    if type(yanked) is not bool:
        yanked = None
    repo_url = _normalize_repo_url(crate.get("repository")) or _normalize_repo_url(
        crate.get("homepage")
    )
    created_at = str(crate.get("created_at") or "").strip()
    updated_at = str(crate.get("updated_at") or "").strip()
    first_dt = _parse_iso_datetime(created_at)

    risk_flags: list[str] = []
    if yanked:
        risk_flags.append("yanked")
    if versions and len(versions) <= 1:
        risk_flags.append("single_release")
    if _is_new_package(first_dt):
        risk_flags.append("new_package")
    if not repo_url:
        risk_flags.append("no_repo_url")

    canonical_url = (
        f"https://crates.io/crates/{crate_name}/{resolved_ver}"
        if resolved_ver
        else f"https://crates.io/crates/{crate_name}"
    )
    record = _evidence.make_evidence_record(
        evidence_id=_make_evidence_id("crates", crate_name, resolved_ver or None),
        entity_type="package",
        locator=f"{name}@{req_ver}" if req_ver else name,
        canonical_url=canonical_url,
        status="verified",
        source="crates",
        title=crate_name,
        version_or_date=resolved_ver,
        excerpt=str(crate.get("description") or ""),
        evidence_scope="metadata",
        risk_flags=risk_flags,
        raw_ref={
            "ecosystem": "crates",
            "max_version": max_version,
            "max_stable_version": max_stable_version,
            "requested_version": req_ver,
            "version_exists": True,
            "downloads": crate.get("downloads"),
            "release_count": len(versions),
            "created_at": created_at,
            "updated_at": updated_at,
            "yanked": yanked,
            "unknown_risk_flags": ["yanked"] if yanked is None else [],
            "repo_url": repo_url,
            "license": _extract_license_text(
                target_ver_obj.get("license") if isinstance(target_ver_obj, dict) else ""
            ),
        },
    )
    return record, None


def _lookup_go(name: str, req_ver: str | None, timeout: int) -> tuple[dict, str | None]:
    escaped = escape_go_module(name)
    if req_ver:
        url = f"https://proxy.golang.org/{escaped}/@v/{urllib.parse.quote(req_ver, safe='.+_-')}.info"
        canonical_fallback = f"https://pkg.go.dev/{name}@{req_ver}"
    else:
        url = f"https://proxy.golang.org/{escaped}/@latest"
        canonical_fallback = f"https://pkg.go.dev/{name}"

    headers = {"User-Agent": _evidence.make_user_agent("pkg-lookup", "2.0.0")}
    try:
        data, _, _ = _fetch_json(url, headers=headers, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code in (404, 410):
            return (
                _make_failed_record(
                    "go", name, canonical_fallback, req_ver, "not_found", "",
                    {"escaped_module": escaped, "version_exists": False},
                ),
                None,
            )
        reason = _evidence.sanitize_secret_text(f"HTTP {exc.code}: {exc.reason}")
        return (
            _make_failed_record(
                "go", name, canonical_fallback, req_ver, "source_failed", reason,
                {"escaped_module": escaped},
            ),
            reason,
        )
    except Exception as exc:
        reason = _evidence.sanitize_secret_text(f"{type(exc).__name__}: {exc}")
        return (
            _make_failed_record(
                "go", name, canonical_fallback, req_ver, "source_failed", reason,
                {"escaped_module": escaped},
            ),
            reason,
        )

    if not isinstance(data, dict):
        reason = "Go Proxy 返回非 JSON 对象"
        return (
            _make_failed_record("go", name, canonical_fallback, req_ver, "source_failed", reason),
            reason,
        )

    resolved_ver = _registry_text(data.get("Version"))
    if not resolved_ver or (req_ver and req_ver != resolved_ver):
        reason = "Go Proxy 未返回可核对的匹配版本"
        return _make_failed_record("go", name, canonical_fallback, req_ver, "source_failed", reason), reason
    published_at = str(data.get("Time") or "").strip()

    # 无版本时辅查 /@v/list 获取版本总数，辅查失败绝不影响主结果
    release_count: int | None = None
    if not req_ver:
        try:
            list_url = f"https://proxy.golang.org/{escaped}/@v/list"
            status, response_headers, body, _ = _evidence.http_get_bytes(
                list_url,
                headers=headers,
                timeout=timeout,
                max_bytes=512 * 1024 + 1,
                reject_oversize=True,
                retries=0,
            )
            length = response_headers.get("content-length")
            lines = {ln.strip() for ln in body.decode("utf-8").splitlines() if ln.strip()}
            if (status == 200 and len(body) <= 512 * 1024 and (not length or int(length) == len(body))
                    and resolved_ver in lines and all(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+[a-zA-Z0-9.+-]*", v)
                                                    for v in lines)):
                release_count = len(lines)
        except Exception:
            release_count = None

    risk_flags: list[str] = []
    if release_count is not None and release_count <= 1:
        risk_flags.append("single_release")
        if _is_new_package(_parse_iso_datetime(published_at)):
            risk_flags.append("new_package")

    canonical_url = f"https://pkg.go.dev/{name}@{resolved_ver}" if resolved_ver else f"https://pkg.go.dev/{name}"
    excerpt = f"Go module {name}@{resolved_ver}" if resolved_ver else f"Go module {name}"
    if published_at:
        excerpt += f" (published={published_at})"

    record = _evidence.make_evidence_record(
        evidence_id=_make_evidence_id("go", name, resolved_ver or None),
        entity_type="package",
        locator=f"{name}@{req_ver}" if req_ver else name,
        canonical_url=canonical_url,
        status="verified",
        source="go",
        title=name,
        version_or_date=resolved_ver or published_at,
        excerpt=excerpt,
        evidence_scope="metadata",
        risk_flags=risk_flags,
        raw_ref={
            "ecosystem": "go",
            "escaped_module": escaped,
            "unknown_risk_flags": ["single_release", "new_package"] if release_count is None else [],
            "latest_version": resolved_ver if not req_ver else "",
            "requested_version": req_ver,
            "version_exists": True,
            "published_at": published_at,
            "release_count": release_count,
        },
    )
    return record, None


_DISPATCH = {
    "pypi": _lookup_pypi,
    "npm": _lookup_npm,
    "maven": _lookup_maven,
    "crates": _lookup_crates,
    "go": _lookup_go,
}


def lookup_packages(
    packages: list[str],
    ecosystem: str,
    version: str | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> tuple[list[dict], list[str], list[list[str]], int]:
    """核验 1–10 个指定生态的软件包。

    返回 (evidence_records, ok_sources, failed_sources, exit_code)。
    供 audit_output.py --live-check 直接导入调用，避免起子进程。
    """
    eco = (ecosystem or "").strip().lower()
    if eco not in VALID_ECOSYSTEMS:
        return (
            [],
            [],
            [["args", f"不支持的生态: {ecosystem}（可选: {', '.join(VALID_ECOSYSTEMS)}）"]],
            _evidence.EXIT_ARG_ERROR,
        )

    if not isinstance(timeout, (int, float)) or timeout <= 0:
        return ([], [], [["args", "timeout 必须为正数"]], _evidence.EXIT_ARG_ERROR)

    raw_list = list(packages or [])
    if not raw_list:
        return ([], [], [["args", "至少需要提供一个包名"]], _evidence.EXIT_ARG_ERROR)

    if len(raw_list) > MAX_BATCH_SIZE:
        return (
            [],
            [],
            [["args", f"单次最多核验 {MAX_BATCH_SIZE} 个包，当前传入 {len(raw_list)} 个"]],
            _evidence.EXIT_ARG_ERROR,
        )

    exp_ver = version.strip() if isinstance(version, str) and version.strip() else None
    if exp_ver is not None and len(raw_list) > 1:
        return (
            [],
            [],
            [["args", "--version 仅支持单包核验，批量模式请改用 name==ver / name@ver"]],
            _evidence.EXIT_ARG_ERROR,
        )

    specs: list[tuple[str, str | None, str]] = []
    for raw in raw_list:
        try:
            name, parsed_ver = parse_package_spec(raw, explicit_version=exp_ver, ecosystem=eco)
        except ValueError as exc:
            return ([], [], [["args", str(exc)]], _evidence.EXIT_ARG_ERROR)
        specs.append((name, parsed_ver, raw.strip()))

    handler = _DISPATCH[eco]
    results: list[tuple[dict, str | None]] = [None] * len(specs)  # type: ignore[list-item]

    if len(specs) == 1:
        name, ver, _ = specs[0]
        results[0] = handler(name, ver, int(timeout))
    else:
        workers = min(_MAX_WORKERS, len(specs))
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            future_map = {
                pool.submit(handler, name, ver, int(timeout)): idx
                for idx, (name, ver, _) in enumerate(specs)
            }
            for future in concurrent.futures.as_completed(future_map):
                idx = future_map[future]
                try:
                    results[idx] = future.result()
                except Exception as exc:
                    name, ver, _ = specs[idx]
                    reason = _evidence.sanitize_secret_text(f"{type(exc).__name__}: {exc}")
                    results[idx] = (
                        _make_failed_record(eco, name, "", ver, "source_failed", reason),
                        reason,
                    )

    evidence_records: list[dict] = []
    failed_sources: list[list[str]] = []
    has_ok_response = False

    for (name, ver, raw_spec), (record, err_reason) in zip(specs, results):
        evidence_records.append(record)
        status = record.get("status")
        if status in ("verified", "not_found"):
            has_ok_response = True
        if err_reason:
            failed_sources.append([f"{eco}:{raw_spec}", err_reason])

    ok_sources = [eco] if has_ok_response else []
    statuses = [rec.get("status") for rec in evidence_records]

    if any(s == "verified" for s in statuses):
        exit_code = _evidence.EXIT_OK
    elif statuses and all(s == "not_found" for s in statuses):
        exit_code = _evidence.EXIT_NOT_FOUND
    else:
        exit_code = _evidence.EXIT_SOURCE_FAILED

    return evidence_records, ok_sources, failed_sources, exit_code


def _format_text_report(
    evidence_records: list[dict],
    ecosystem: str,
    exit_code: int,
    failed_sources: list[list[str]],
) -> str:
    """将核验结果格式化为清晰的中文文本输出。"""
    status_labels = {
        "verified": "[已核实]",
        "not_found": "[未找到]",
        "source_failed": "[请求失败]",
    }
    lines = [f"软件包核验结果（生态：{ecosystem}，共 {len(evidence_records)} 项）"]
    lines.append("-" * 60)
    for rec in evidence_records:
        label = status_labels.get(rec["status"], f"[{rec['status']}]")
        ver = f" {rec['version_or_date']}" if rec.get("version_or_date") else ""
        lines.append(f"{label} {rec['title']}{ver}")
        if rec.get("canonical_url"):
            lines.append(f"  链接: {rec['canonical_url']}")
        if rec.get("excerpt"):
            lines.append(f"  摘要: {rec['excerpt']}")
        if rec.get("risk_flags"):
            lines.append(f"  风险标记: {', '.join(rec['risk_flags'])}")
        ref = rec.get("raw_ref") or {}
        if ref.get("unknown_risk_flags"):
            lines.append(f"  风险未知: {', '.join(ref['unknown_risk_flags'])}")
        if ref.get("source_url"):
            lines.append(f"  来源: {ref['source_url']}")
        if ref.get("fallback_reason"):
            lines.append(f"  回退原因: {ref['fallback_reason']}")
        if ref.get("metadata_error"):
            lines.append(f"  版本列表查询失败: {ref['metadata_error']}")
        err = ref.get("error")
        if err:
            lines.append(f"  错误: {err}")
    if exit_code == _evidence.EXIT_NOT_FOUND:
        lines.append("说明: 所查注册表均正常返回未命中，但仍不可仅凭单一源断言全网绝对不存在。")
    elif exit_code == _evidence.EXIT_SOURCE_FAILED:
        lines.append("说明: 注册表核验未完成，可能是请求失败、身份或版本不符、记录不完整。不能断言包不存在。")
    if failed_sources and exit_code == _evidence.EXIT_OK:
        lines.append(f"部分请求失败: {len(failed_sources)} 项未完成核验。")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="只读核验 PyPI / npm / Maven Central / crates.io / Go Proxy 软件包与版本。"
    )
    parser.add_argument(
        "packages",
        nargs="+",
        help="待核验的包名（支持 name==ver / name@ver；npm scoped 包如 @types/node 或 @types/node@20.11.0）",
    )
    parser.add_argument(
        "--ecosystem",
        required=True,
        choices=VALID_ECOSYSTEMS,
        help="目标包生态（必填）",
    )
    parser.add_argument(
        "--version",
        default=None,
        help="单包模式核验指定版本是否存在",
    )
    parser.add_argument(
        "--batch",
        action="store_true",
        help=f"允许一次传入多个包并发核验（最多 {MAX_BATCH_SIZE} 个）",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"单请求超时时间（秒，默认 {DEFAULT_TIMEOUT}）",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="输出 schema_version 2.0 统一 Evidence JSON",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    _evidence.configure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)

    eco = args.ecosystem
    evidence_records, ok_sources, failed_sources, exit_code = lookup_packages(
        args.packages,
        eco,
        version=args.version,
        timeout=args.timeout,
    )

    warnings: list[str] = []
    if exit_code == _evidence.EXIT_ARG_ERROR:
        msg = failed_sources[0][1] if failed_sources else "参数错误"
        warnings.append(msg)
        if args.json:
            envelope = _evidence.build_envelope(
                tool="pkg_lookup",
                exit_code=exit_code,
                evidence=[],
                wanted_sources=[eco],
                ok_sources=[],
                failed_sources=failed_sources,
                warnings=warnings,
            )
            print(json.dumps(envelope, ensure_ascii=False, indent=2))
        else:
            print(f"参数错误: {msg}", file=sys.stderr)
        return exit_code

    if args.json:
        envelope = _evidence.build_envelope(
            tool="pkg_lookup",
            exit_code=exit_code,
            evidence=evidence_records,
            wanted_sources=[eco],
            ok_sources=ok_sources,
            failed_sources=failed_sources,
            warnings=warnings,
        )
        print(json.dumps(envelope, ensure_ascii=False, indent=2))
    else:
        print(_format_text_report(evidence_records, eco, exit_code, failed_sources))

    return exit_code


if __name__ == "__main__":
    sys.exit(main())

"""工作区本地路径、行号与代码符号只读核验脚本（source-first v2.0）。

用法：
    python local_verify.py --workspace . --paths "README.md,scripts/lookup.py:1-30" --json
    python local_verify.py --workspace . --lines "scripts/lookup.py:1-20" --json
    python local_verify.py --workspace . --symbols "scripts/lookup.py::merge_and_dedupe" --json
    python local_verify.py --workspace . --from-markdown draft.md --json
    python local_verify.py --workspace . --from-markdown - --json

只读。不写文件、不读敏感凭据内容、不起子进程、不联网。
退出码：
    0  全部核验项为 verified 或 ambiguous（无 not_found / 越界 blocked）
    1  存在至少 1 条 not_found 或越界 blocked
    2  参数错误（--workspace 不存在、或参数全空、或 --from-markdown 文件不存在）
    3  I/O 全面异常（全部可读核验均失败）
"""

from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import urllib.parse

try:
    from . import _evidence
except ImportError:
    _SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    if _SCRIPT_DIR not in sys.path:
        sys.path.insert(0, _SCRIPT_DIR)
    import _evidence

TOOL_NAME = "local_verify"
BINARY_HEAD_BYTES = 4096
MAX_TEXT_BYTES = 4 * 1024 * 1024

_BINARY_EXTENSIONS = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".bmp",
        ".ico",
        ".tiff",
        ".tif",
        ".svgz",
        ".pdf",
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
        ".odt",
        ".ods",
        ".odp",
        ".zip",
        ".tar",
        ".gz",
        ".tgz",
        ".bz2",
        ".xz",
        ".7z",
        ".rar",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".bin",
        ".obj",
        ".o",
        ".a",
        ".lib",
        ".pyc",
        ".pyo",
        ".pyd",
        ".class",
        ".jar",
        ".war",
        ".whl",
        ".egg",
        ".wasm",
        ".sqlite",
        ".sqlite3",
        ".db",
        ".mp3",
        ".mp4",
        ".wav",
        ".flac",
        ".ogg",
        ".avi",
        ".mov",
        ".mkv",
        ".webm",
        ".ttf",
        ".otf",
        ".woff",
        ".woff2",
        ".eot",
        ".parquet",
        ".pickle",
        ".pkl",
        ".npy",
        ".npz",
        ".pt",
        ".pth",
        ".onnx",
        ".safetensors",
    }
)

_SENSITIVE_ALLOWED_ENV = frozenset({".env.example", ".env.template"})
_CREDENTIALS_JSON_RE = re.compile(r"^credentials.*\.json$", re.IGNORECASE)

_REGEX_SYMBOL_EXTS = frozenset({".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rs"})

_LINE_SUFFIX_RE = re.compile(r"^(?P<path>.+?):L?(?P<start>-?\d+)(?:-L?(?P<end>-?\d+))?$")
_HASH_LINE_RE = re.compile(r"^(?P<path>.+?)#L(?P<start>\d+)(?:-L?(?P<end>\d+))?$")
_WINDOWS_DRIVE_PREFIX_RE = re.compile(r"^/[A-Za-z]:/")
_WIN_ABS_RE = re.compile(r"^[A-Za-z]:[\\/]")

_FENCED_CODE_RE = re.compile(r"```.*?```|~~~.*?~~~", re.DOTALL)
_MD_FILE_LINK_RE = re.compile(r"\]\((file://[^)\s]+)\)", re.IGNORECASE)
_BARE_FILE_URL_RE = re.compile(r"(?<![(\w])(file://[^\s)>\]\"'`]+)", re.IGNORECASE)
_BACKTICK_RE = re.compile(r"`([^`\r\n]+)`")

_SCHEME_URL_RE = re.compile(r"^(?:https?|ftp|ftps|mailto|data|javascript|ssh|git|ws|wss)://", re.IGNORECASE)
_COMMON_DOMAIN_TLDS = frozenset(
    {
        ".com",
        ".org",
        ".net",
        ".io",
        ".dev",
        ".edu",
        ".gov",
        ".cn",
        ".co",
        ".ai",
        ".app",
        ".me",
        ".info",
        ".biz",
        ".xyz",
        ".uk",
        ".de",
        ".jp",
    }
)
_KNOWN_TEXT_OR_FILE_EXTS = frozenset(
    {
        ".py",
        ".pyi",
        ".pyw",
        ".js",
        ".mjs",
        ".cjs",
        ".ts",
        ".tsx",
        ".jsx",
        ".java",
        ".kt",
        ".kts",
        ".go",
        ".rs",
        ".c",
        ".cc",
        ".cpp",
        ".cxx",
        ".h",
        ".hpp",
        ".cs",
        ".rb",
        ".php",
        ".swift",
        ".scala",
        ".lua",
        ".r",
        ".sql",
        ".sh",
        ".bash",
        ".zsh",
        ".ps1",
        ".psm1",
        ".bat",
        ".cmd",
        ".md",
        ".mdx",
        ".txt",
        ".rst",
        ".json",
        ".jsonl",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".cfg",
        ".conf",
        ".xml",
        ".html",
        ".htm",
        ".css",
        ".scss",
        ".sass",
        ".less",
        ".vue",
        ".svelte",
        ".csv",
        ".tsv",
        ".env",
        ".example",
        ".template",
        ".pem",
        ".key",
        ".p12",
        ".pfx",
        ".lock",
        ".gitignore",
        ".gitattributes",
        ".dockerignore",
        ".editorconfig",
    }
) | _BINARY_EXTENSIONS

_SPECIAL_BASENAMES = frozenset(
    {
        "makefile",
        "dockerfile",
        "license",
        "readme",
        "changelog",
        "contributing",
        "id_rsa",
        "id_ed25519",
        ".env",
        ".gitignore",
        ".gitattributes",
    }
)

_CLI_PREFIXES = frozenset(
    {
        "python",
        "python3",
        "py",
        "pip",
        "pip3",
        "uv",
        "npm",
        "npx",
        "yarn",
        "pnpm",
        "node",
        "deno",
        "bun",
        "git",
        "cd",
        "ls",
        "dir",
        "cat",
        "type",
        "rg",
        "grep",
        "find",
        "curl",
        "wget",
        "pytest",
        "unittest",
        "cargo",
        "rustc",
        "go",
        "mvn",
        "gradle",
        "java",
        "javac",
        "docker",
        "echo",
        "mkdir",
        "rm",
        "cp",
        "mv",
        "chmod",
        "chown",
        "powershell",
        "pwsh",
        "bash",
        "sh",
        "zsh",
    }
)

_MIME_TYPES_RE = re.compile(
    r"^(?:text|application|image|audio|video|font|multipart|model|message)/[a-z0-9.+-]+$",
    re.IGNORECASE,
)


def _split_multi_arg(values: list[str] | None) -> list[str]:
    """合并重复传参与逗号分隔的参数列表。"""
    out: list[str] = []
    for raw in values or []:
        for part in str(raw).split(","):
            item = part.strip()
            if item:
                out.append(item)
    return out


def _strip_file_url(raw: str) -> tuple[str, tuple[int, int] | None]:
    """去除 file:// 前缀、解码百分号编码并提取可能的 #L10-L20 行号锚点。"""
    s = (raw or "").strip()
    if not s.lower().startswith("file://"):
        return s, None
    parts = urllib.parse.urlsplit(s)
    decoded_path = urllib.parse.unquote(parts.path or "")
    # Windows file:///F:/a/b.py -> /F:/a/b.py -> F:/a/b.py
    if _WINDOWS_DRIVE_PREFIX_RE.match(decoded_path):
        decoded_path = decoded_path[1:]
    elif parts.netloc and parts.netloc.lower() != "localhost":
        decoded_path = f"//{parts.netloc}{decoded_path}"
    frag_range: tuple[int, int] | None = None
    frag = (parts.fragment or "").strip()
    if frag:
        m = re.fullmatch(r"L?(\d+)(?:-L?(\d+))?", frag, re.IGNORECASE)
        if m:
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) is not None else start
            frag_range = (start, end)
    return decoded_path, frag_range


def _parse_path_and_lines(raw: str) -> tuple[str, tuple[int, int] | None]:
    """解析路径与可选行号（支持 :10、:10-40、:L10-L40、#L10-L40 与 file://）。"""
    locator, frag_range = _strip_file_url(raw)
    locator = locator.strip()
    if frag_range is not None:
        return locator, frag_range

    m_hash = _HASH_LINE_RE.match(locator)
    if m_hash:
        start = int(m_hash.group("start"))
        end = int(m_hash.group("end")) if m_hash.group("end") is not None else start
        return m_hash.group("path"), (start, end)

    m_line = _LINE_SUFFIX_RE.match(locator)
    if m_line:
        path_part = m_line.group("path")
        # 防止类似 "C:123" 误拆，若 path_part 仅单字母盘符则跳过
        if not (len(path_part) == 1 and path_part.isalpha()):
            start = int(m_line.group("start"))
            end = int(m_line.group("end")) if m_line.group("end") is not None else start
            return path_part, (start, end)

    return locator, None


def _normalize_separators(path_str: str) -> str:
    """将 Windows/POSIX 路径分隔符统一归一化为正斜杠。"""
    return (path_str or "").replace("\\", "/")


def _is_absolute_any_os(path_str: str) -> bool:
    """判断路径在 POSIX 或 Windows 上是否为绝对路径。"""
    return os.path.isabs(path_str) or bool(_WIN_ABS_RE.match(path_str))


def _resolve_candidate(workspace_resolved: Path, raw_path: str) -> Path:
    """基于工作区解析目标路径（兼容 Windows/POSIX 分隔符与相对穿越）。"""
    normalized = _normalize_separators(raw_path)
    if _is_absolute_any_os(raw_path) or _is_absolute_any_os(normalized):
        return Path(raw_path).resolve(strict=False)
    return (workspace_resolved / normalized).resolve(strict=False)


def _is_within_workspace(workspace_resolved: Path, candidate_resolved: Path) -> bool:
    """兼容 Python 3.8 与 Windows 盘符大小写的工作区边界检查。"""
    ws_str = os.path.normcase(str(workspace_resolved))
    cand_str = os.path.normcase(str(candidate_resolved))
    try:
        common = os.path.commonpath([ws_str, cand_str])
    except ValueError:
        return False
    return common == ws_str


def _format_rel_path(workspace_resolved: Path, candidate_resolved: Path) -> str:
    """格式化工作区内相对路径为 POSIX 斜杠风格。"""
    try:
        rel = os.path.relpath(str(candidate_resolved), str(workspace_resolved))
    except ValueError:
        rel = str(candidate_resolved)
    return rel.replace("\\", "/")


def _is_sensitive_file(path: Path) -> bool:
    """判断文件名是否命中敏感凭据黑名单。"""
    name = path.name.lower()
    if name in _SENSITIVE_ALLOWED_ENV:
        return False
    if name == ".env" or name.startswith(".env."):
        return True
    if name.endswith((".pem", ".key", ".p12", ".pfx")):
        return True
    if name.startswith("id_rsa"):
        return True
    if _CREDENTIALS_JSON_RE.match(name):
        return True
    if name.startswith("secrets."):
        return True
    return False


def _has_binary_extension(path: Path) -> bool:
    """根据扩展名判断是否为常见二进制文件。"""
    return path.suffix.lower() in _BINARY_EXTENSIONS


def _format_mtime_iso(stat_result: os.stat_result) -> str:
    """将文件 mtime 转为 ISO-8601 UTC 字符串。"""
    return datetime.fromtimestamp(stat_result.st_mtime, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


def _read_text_or_binary_flag(path: Path) -> tuple[bool, str, str, bool]:
    """安全只读读取文件；返回 (is_binary, text, encoding, truncated)。"""
    if _has_binary_extension(path):
        return True, "", "", False

    chunks: list[bytes] = []
    remaining = MAX_TEXT_BYTES
    truncated = False
    with path.open("rb") as fh:
        head = fh.read(min(BINARY_HEAD_BYTES, remaining))
        if b"\x00" in head:
            return True, "", "", False
        chunks.append(head)
        remaining -= len(head)
        while remaining > 0:
            chunk = fh.read(min(65536, remaining + 1))
            if not chunk:
                break
            if len(chunk) > remaining:
                chunks.append(chunk[:remaining])
                truncated = True
                break
            chunks.append(chunk)
            remaining -= len(chunk)

    raw_bytes = b"".join(chunks)
    for enc in ("utf-8-sig", "utf-8"):
        try:
            return False, raw_bytes.decode(enc), enc, truncated
        except UnicodeDecodeError:
            continue
    return False, raw_bytes.decode("gb18030", errors="replace"), "gb18030", truncated


def _slice_lines(lines: list[str], start: int, end: int) -> str:
    """截取 1-indexed 闭区间行内容（预截断以兼容统一 500 字符摘录上限）。"""
    snippet = "\n".join(lines[max(0, start - 1) : max(0, end)])
    if len(snippet) > _evidence.MAX_EXCERPT_CHARS * 2:
        snippet = snippet[: _evidence.MAX_EXCERPT_CHARS * 2]
    return snippet


def _collect_py_target_names(target: ast.AST) -> list[str]:
    """从赋值左值提取变量名（支持 Name、Tuple/List 解包）。"""
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        names: list[str] = []
        for elt in target.elts:
            names.extend(_collect_py_target_names(elt))
        return names
    return []


def _extract_python_symbols(tree: ast.AST) -> dict[str, dict]:
    """使用 ast 精准提取模块级函数/异步函数/类/变量及类内方法与嵌套符号。"""
    symbols: dict[str, dict] = {}

    def record(qualname: str, kind: str, node: ast.AST) -> None:
        lineno = int(getattr(node, "lineno", 1))
        end_lineno = int(getattr(node, "end_lineno", lineno) or lineno)
        if qualname not in symbols:
            symbols[qualname] = {
                "kind": kind,
                "lineno": lineno,
                "end_lineno": end_lineno,
            }

    def visit_body(body: list[ast.stmt], prefix: str) -> None:
        for node in body:
            if isinstance(node, ast.FunctionDef):
                qname = f"{prefix}.{node.name}" if prefix else node.name
                record(qname, "function", node)
            elif isinstance(node, ast.AsyncFunctionDef):
                qname = f"{prefix}.{node.name}" if prefix else node.name
                record(qname, "async_function", node)
            elif isinstance(node, ast.ClassDef):
                qname = f"{prefix}.{node.name}" if prefix else node.name
                record(qname, "class", node)
                visit_body(node.body, qname)
            elif isinstance(node, ast.Assign):
                kind = "variable" if not prefix else "class_attribute"
                for tgt in node.targets:
                    for name in _collect_py_target_names(tgt):
                        qname = f"{prefix}.{name}" if prefix else name
                        record(qname, kind, node)
            elif isinstance(node, ast.AnnAssign) and node.target is not None:
                kind = "variable" if not prefix else "class_attribute"
                for name in _collect_py_target_names(node.target):
                    qname = f"{prefix}.{name}" if prefix else name
                    record(qname, kind, node)

    if isinstance(tree, ast.Module):
        visit_body(tree.body, "")
    return symbols


def _find_line_number(text: str, offset: int) -> int:
    """将字符偏移转换为 1-indexed 行号。"""
    return text.count("\n", 0, max(0, offset)) + 1


def _regex_find_symbol(ext: str, text: str, lines: list[str], symbol: str) -> dict | None:
    """对 JS/TS/Java/Go/Rust 执行保守正则声明匹配。"""
    parts = [p for p in symbol.split(".") if p]
    if not parts:
        return None
    name = parts[-1]
    owner = parts[-2] if len(parts) >= 2 else ""
    escaped = re.escape(name)
    escaped_owner = re.escape(owner) if owner else ""

    patterns: list[tuple[str, re.Pattern[str]]] = []

    if ext in (".js", ".jsx", ".ts", ".tsx"):
        if not owner:
            patterns.extend(
                [
                    (
                        "function",
                        re.compile(
                            rf"^[ \t]*(?:export[ \t]+(?:default[ \t]+)?)?(?:async[ \t]+)?function\*?[ \t]+{escaped}[ \t]*[(<]",
                            re.MULTILINE,
                        ),
                    ),
                    (
                        "class_or_type",
                        re.compile(
                            rf"^[ \t]*(?:export[ \t]+(?:default[ \t]+)?)?(?:abstract[ \t]+)?(?:class|interface|type|enum)[ \t]+{escaped}\b",
                            re.MULTILINE,
                        ),
                    ),
                    (
                        "variable",
                        re.compile(
                            rf"^[ \t]*(?:export[ \t]+)?(?:const|let|var)[ \t]+{escaped}\b[ \t]*(?::|=)",
                            re.MULTILINE,
                        ),
                    ),
                ]
            )
        else:
            owner_pat = re.compile(
                rf"\b(?:class|interface|const|let|var)\s+{escaped_owner}\b"
            )
            if not owner_pat.search(text):
                return None
            patterns.append(
                (
                    "method",
                    re.compile(
                        rf"^[ \t]*(?:(?:public|private|protected|static|readonly|async|get|set|override)[ \t]+)*{escaped}[ \t]*[(<][^\n;]*\{{",
                        re.MULTILINE,
                    ),
                )
            )
    elif ext == ".java":
        if not owner:
            patterns.append(
                (
                    "type",
                    re.compile(
                        rf"\b(?:class|interface|enum|record)\s+{escaped}\b",
                        re.MULTILINE,
                    ),
                )
            )
        else:
            if not re.search(rf"\b(?:class|interface|enum|record)\s+{escaped_owner}\b", text):
                return None
        patterns.append(
            (
                "method",
                re.compile(
                    rf"^[ \t]*(?:(?:public|private|protected|static|final|abstract|synchronized|native|default)[ \t]+)*(?:<[^>\n]+>[ \t]*)?[\w\[\]<>.,?]+[ \t]+{escaped}[ \t]*\(",
                    re.MULTILINE,
                ),
            )
        )
    elif ext == ".go":
        if owner:
            patterns.append(
                (
                    "method",
                    re.compile(
                        rf"^[ \t]*func[ \t]*\([^)\n]*\*?[ \t]*{escaped_owner}\b[^)\n]*\)[ \t]*{escaped}[ \t]*[([]",
                        re.MULTILINE,
                    ),
                )
            )
        else:
            patterns.extend(
                [
                    (
                        "function",
                        re.compile(
                            rf"^[ \t]*func[ \t]+(?:\([^)\n]*\)[ \t]*)?{escaped}[ \t]*[([]",
                            re.MULTILINE,
                        ),
                    ),
                    (
                        "type",
                        re.compile(rf"^[ \t]*type[ \t]+{escaped}\b", re.MULTILINE),
                    ),
                    (
                        "variable",
                        re.compile(rf"^[ \t]*(?:var|const)[ \t]+{escaped}\b", re.MULTILINE),
                    ),
                ]
            )
    elif ext == ".rs":
        if owner:
            impl_pat = re.compile(rf"\b(?:impl(?:<[^>\n]*>)?\s+(?:\w+\s+for\s+)?|trait\s+){escaped_owner}\b")
            if not impl_pat.search(text):
                return None
        patterns.extend(
            [
                (
                    "function",
                    re.compile(
                        rf"^[ \t]*(?:pub(?:\([^)\n]*\))?[ \t]+)?(?:async[ \t]+|unsafe[ \t]+|const[ \t]+|extern[ \t]+(?:\"[^\"]*\"[ \t]+)?)?fn[ \t]+{escaped}\b",
                        re.MULTILINE,
                    ),
                ),
                (
                    "type_or_item",
                    re.compile(
                        rf"^[ \t]*(?:pub(?:\([^)\n]*\))?[ \t]+)?(?:struct|enum|trait|type|mod|const|static)[ \t]+{escaped}\b",
                        re.MULTILINE,
                    ),
                ),
            ]
        )

    for kind, pat in patterns:
        match = pat.search(text)
        if match:
            lineno = _find_line_number(text, match.start())
            end_lineno = min(len(lines), lineno + 3) if lines else lineno
            return {"kind": kind, "lineno": lineno, "end_lineno": end_lineno}
    return None


def _make_blocked_record(
    *,
    locator: str,
    entity_type: str,
    reason: str,
    symbol: str = "",
    checked_at: str | None = None,
) -> dict:
    """构造越界阻断记录（绝不读取目标文件）。"""
    safe_id = _evidence.sha1_short(locator, 12)
    ev_id = f"local:blocked:{safe_id}"
    if symbol:
        ev_id = f"{ev_id}#{symbol}"
    raw_ref: dict = {"reason": reason, "blocked": True}
    if symbol:
        raw_ref["symbol"] = symbol
    return _evidence.make_evidence_record(
        evidence_id=ev_id,
        entity_type=entity_type,
        locator=locator,
        canonical_url="",
        status="blocked",
        source="local_fs",
        title=locator,
        excerpt="",
        evidence_scope="none",
        risk_flags=[],
        raw_ref=raw_ref,
        checked_at=checked_at,
    )


def _verify_single_path(
    workspace_resolved: Path,
    raw_item: str,
    checked_at: str | None = None,
) -> tuple[dict, bool]:
    """核验单个本地路径（含可选行号范围）。返回 (evidence_record, io_failed)。"""
    raw_path, line_range = _parse_path_and_lines(raw_item)
    if not raw_path:
        return (
            _evidence.make_evidence_record(
                evidence_id=f"local:invalid:{_evidence.sha1_short(raw_item, 8)}",
                entity_type="local_path",
                locator=raw_item,
                canonical_url="",
                status="not_found",
                source="local_fs",
                title=raw_item,
                evidence_scope="none",
                raw_ref={"reason": "empty_path"},
                checked_at=checked_at,
            ),
            False,
        )

    candidate = _resolve_candidate(workspace_resolved, raw_path)
    if not _is_within_workspace(workspace_resolved, candidate):
        return (
            _make_blocked_record(
                locator=raw_item,
                entity_type="local_path",
                reason="path_traversal_blocked",
                checked_at=checked_at,
            ),
            False,
        )

    rel_path = _format_rel_path(workspace_resolved, candidate)
    ev_id = f"local:{rel_path}"
    if line_range is not None:
        ev_id = f"{ev_id}:L{line_range[0]}-L{line_range[1]}"

    try:
        exists = candidate.exists()
    except OSError as exc:
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_path",
                locator=raw_item,
                canonical_url="",
                status="source_failed",
                source="local_fs",
                title=rel_path,
                evidence_scope="none",
                raw_ref={"error": str(exc)},
                checked_at=checked_at,
            ),
            True,
        )

    is_sensitive = _is_sensitive_file(candidate)
    if not exists:
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_path",
                locator=raw_item,
                canonical_url="",
                status="not_found",
                source="local_fs",
                title=rel_path,
                evidence_scope="none",
                risk_flags=["sensitive_skipped"] if is_sensitive else [],
                raw_ref={"exists": False, "sensitive": is_sensitive},
                checked_at=checked_at,
            ),
            False,
        )

    try:
        st = candidate.stat()
    except OSError as exc:
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_path",
                locator=raw_item,
                canonical_url="",
                status="source_failed",
                source="local_fs",
                title=rel_path,
                evidence_scope="none",
                raw_ref={"error": str(exc)},
                checked_at=checked_at,
            ),
            True,
        )

    mtime_iso = _format_mtime_iso(st)
    if is_sensitive:
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_path",
                locator=raw_item,
                canonical_url="",
                status="verified",
                source="local_fs",
                title=rel_path,
                version_or_date=mtime_iso,
                excerpt="",
                evidence_scope="metadata",
                risk_flags=["sensitive_skipped"],
                raw_ref={
                    "exists": True,
                    "sensitive": True,
                    "content_skipped": True,
                    "size_bytes": st.st_size,
                },
                checked_at=checked_at,
            ),
            False,
        )

    if candidate.is_dir():
        if line_range is not None:
            return (
                _evidence.make_evidence_record(
                    evidence_id=ev_id,
                    entity_type="local_path",
                    locator=raw_item,
                    canonical_url="",
                    status="not_found",
                    source="local_fs",
                    title=rel_path,
                    version_or_date=mtime_iso,
                    evidence_scope="metadata",
                    raw_ref={
                        "exists": True,
                        "is_dir": True,
                        "line_count": 0,
                        "reason": "line_range_on_directory",
                    },
                    checked_at=checked_at,
                ),
                False,
            )
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_path",
                locator=raw_item,
                canonical_url="",
                status="verified",
                source="local_fs",
                title=rel_path,
                version_or_date=mtime_iso,
                excerpt="",
                evidence_scope="metadata",
                raw_ref={"exists": True, "is_dir": True},
                checked_at=checked_at,
            ),
            False,
        )

    try:
        is_binary, text, encoding, truncated = _read_text_or_binary_flag(candidate)
    except OSError as exc:
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_path",
                locator=raw_item,
                canonical_url="",
                status="source_failed",
                source="local_fs",
                title=rel_path,
                version_or_date=mtime_iso,
                evidence_scope="none",
                raw_ref={"error": str(exc)},
                checked_at=checked_at,
            ),
            True,
        )

    if is_binary:
        status = "ambiguous" if line_range is not None else "verified"
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_path",
                locator=raw_item,
                canonical_url="",
                status=status,
                source="local_fs",
                title=rel_path,
                version_or_date=mtime_iso,
                excerpt="",
                evidence_scope="metadata",
                risk_flags=["binary_skipped"],
                raw_ref={
                    "exists": True,
                    "is_binary": True,
                    "size_bytes": st.st_size,
                },
                checked_at=checked_at,
            ),
            False,
        )

    lines = text.splitlines()
    line_count = len(lines)
    base_raw: dict = {
        "exists": True,
        "line_count": line_count,
        "size_bytes": st.st_size,
        "encoding": encoding,
    }
    if truncated:
        base_raw["truncated"] = True

    if line_range is not None:
        start, end = line_range
        base_raw["requested_start"] = start
        base_raw["requested_end"] = end
        if start < 1 or end < start or end > line_count:
            base_raw["reason"] = "line_range_out_of_bounds"
            return (
                _evidence.make_evidence_record(
                    evidence_id=ev_id,
                    entity_type="local_path",
                    locator=raw_item,
                    canonical_url="",
                    status="not_found",
                    source="local_fs",
                    title=rel_path,
                    version_or_date=mtime_iso,
                    excerpt="",
                    evidence_scope="metadata",
                    raw_ref=base_raw,
                    checked_at=checked_at,
                ),
                False,
            )
        base_raw["lineno"] = start
        base_raw["end_lineno"] = end
        excerpt = _slice_lines(lines, start, end)
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_path",
                locator=raw_item,
                canonical_url="",
                status="verified",
                source="local_fs",
                title=rel_path,
                version_or_date=mtime_iso,
                excerpt=excerpt,
                evidence_scope="excerpt",
                raw_ref=base_raw,
                checked_at=checked_at,
            ),
            False,
        )

    excerpt = _slice_lines(lines, 1, min(line_count, 20)) if line_count > 0 else ""
    return (
        _evidence.make_evidence_record(
            evidence_id=ev_id,
            entity_type="local_path",
            locator=raw_item,
            canonical_url="",
            status="verified",
            source="local_fs",
            title=rel_path,
            version_or_date=mtime_iso,
            excerpt=excerpt,
            evidence_scope="excerpt" if excerpt else "metadata",
            raw_ref=base_raw,
            checked_at=checked_at,
        ),
        False,
    )


def _verify_single_symbol(
    workspace_resolved: Path,
    raw_spec: str,
    checked_at: str | None = None,
) -> tuple[dict, bool]:
    """核验单个代码符号（path::SymbolName）。返回 (evidence_record, io_failed)。"""
    cleaned_spec = raw_spec.strip()
    if "::" not in cleaned_spec:
        return (
            _evidence.make_evidence_record(
                evidence_id=f"local:invalid_symbol:{_evidence.sha1_short(cleaned_spec, 8)}",
                entity_type="local_symbol",
                locator=raw_spec,
                canonical_url="",
                status="not_found",
                source="local_fs",
                title=raw_spec,
                evidence_scope="none",
                raw_ref={"reason": "missing_symbol_separator"},
                checked_at=checked_at,
            ),
            False,
        )

    raw_path_part, symbol_name = cleaned_spec.split("::", 1)
    raw_path, _ = _strip_file_url(raw_path_part)
    symbol_name = symbol_name.strip()
    if not raw_path or not symbol_name:
        return (
            _evidence.make_evidence_record(
                evidence_id=f"local:invalid_symbol:{_evidence.sha1_short(cleaned_spec, 8)}",
                entity_type="local_symbol",
                locator=raw_spec,
                canonical_url="",
                status="not_found",
                source="local_fs",
                title=raw_spec,
                evidence_scope="none",
                raw_ref={"reason": "empty_path_or_symbol"},
                checked_at=checked_at,
            ),
            False,
        )

    candidate = _resolve_candidate(workspace_resolved, raw_path)
    if not _is_within_workspace(workspace_resolved, candidate):
        return (
            _make_blocked_record(
                locator=raw_spec,
                entity_type="local_symbol",
                reason="path_traversal_blocked",
                symbol=symbol_name,
                checked_at=checked_at,
            ),
            False,
        )

    rel_path = _format_rel_path(workspace_resolved, candidate)
    ev_id = f"local:{rel_path}#{symbol_name}"

    try:
        exists = candidate.exists()
    except OSError as exc:
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_symbol",
                locator=raw_spec,
                canonical_url="",
                status="source_failed",
                source="local_fs",
                title=f"{rel_path}::{symbol_name}",
                evidence_scope="none",
                raw_ref={"symbol": symbol_name, "error": str(exc)},
                checked_at=checked_at,
            ),
            True,
        )

    is_sensitive = _is_sensitive_file(candidate)
    if not exists or candidate.is_dir():
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_symbol",
                locator=raw_spec,
                canonical_url="",
                status="not_found",
                source="local_fs",
                title=f"{rel_path}::{symbol_name}",
                evidence_scope="none",
                risk_flags=["sensitive_skipped"] if is_sensitive else [],
                raw_ref={
                    "exists": exists,
                    "is_dir": candidate.is_dir() if exists else False,
                    "symbol": symbol_name,
                },
                checked_at=checked_at,
            ),
            False,
        )

    try:
        st = candidate.stat()
    except OSError as exc:
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_symbol",
                locator=raw_spec,
                canonical_url="",
                status="source_failed",
                source="local_fs",
                title=f"{rel_path}::{symbol_name}",
                evidence_scope="none",
                raw_ref={"symbol": symbol_name, "error": str(exc)},
                checked_at=checked_at,
            ),
            True,
        )

    mtime_iso = _format_mtime_iso(st)
    if is_sensitive:
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_symbol",
                locator=raw_spec,
                canonical_url="",
                status="ambiguous",
                source="local_fs",
                title=f"{rel_path}::{symbol_name}",
                version_or_date=mtime_iso,
                excerpt="",
                evidence_scope="metadata",
                risk_flags=["sensitive_skipped"],
                raw_ref={
                    "exists": True,
                    "sensitive": True,
                    "content_skipped": True,
                    "symbol": symbol_name,
                    "reason": "sensitive_skipped",
                },
                checked_at=checked_at,
            ),
            False,
        )

    try:
        is_binary, text, encoding, truncated = _read_text_or_binary_flag(candidate)
    except OSError as exc:
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_symbol",
                locator=raw_spec,
                canonical_url="",
                status="source_failed",
                source="local_fs",
                title=f"{rel_path}::{symbol_name}",
                version_or_date=mtime_iso,
                evidence_scope="none",
                raw_ref={"symbol": symbol_name, "error": str(exc)},
                checked_at=checked_at,
            ),
            True,
        )

    if is_binary:
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_symbol",
                locator=raw_spec,
                canonical_url="",
                status="ambiguous",
                source="local_fs",
                title=f"{rel_path}::{symbol_name}",
                version_or_date=mtime_iso,
                excerpt="",
                evidence_scope="metadata",
                risk_flags=["binary_skipped"],
                raw_ref={
                    "exists": True,
                    "is_binary": True,
                    "symbol": symbol_name,
                    "reason": "binary_skipped",
                },
                checked_at=checked_at,
            ),
            False,
        )

    lines = text.splitlines()
    line_count = len(lines)
    ext = candidate.suffix.lower()

    if ext == ".py":
        try:
            tree = ast.parse(text, filename=rel_path)
        except SyntaxError as exc:
            return (
                _evidence.make_evidence_record(
                    evidence_id=ev_id,
                    entity_type="local_symbol",
                    locator=raw_spec,
                    canonical_url="",
                    status="ambiguous",
                    source="local_fs",
                    title=f"{rel_path}::{symbol_name}",
                    version_or_date=mtime_iso,
                    excerpt="",
                    evidence_scope="metadata",
                    raw_ref={
                        "parser": "ast",
                        "symbol": symbol_name,
                        "line_count": line_count,
                        "encoding": encoding,
                        "error": f"SyntaxError: line {exc.lineno}",
                    },
                    checked_at=checked_at,
                ),
                False,
            )

        py_symbols = _extract_python_symbols(tree)
        info = py_symbols.get(symbol_name)
        if info is None:
            return (
                _evidence.make_evidence_record(
                    evidence_id=ev_id,
                    entity_type="local_symbol",
                    locator=raw_spec,
                    canonical_url="",
                    status="not_found",
                    source="local_fs",
                    title=f"{rel_path}::{symbol_name}",
                    version_or_date=mtime_iso,
                    excerpt="",
                    evidence_scope="metadata",
                    raw_ref={
                        "parser": "ast",
                        "symbol": symbol_name,
                        "line_count": line_count,
                        "encoding": encoding,
                        "reason": "symbol_not_found",
                    },
                    checked_at=checked_at,
                ),
                False,
            )

        lineno = info["lineno"]
        end_lineno = info["end_lineno"]
        excerpt = _slice_lines(lines, lineno, end_lineno)
        raw_ref: dict = {
            "parser": "ast",
            "symbol": symbol_name,
            "kind": info["kind"],
            "lineno": lineno,
            "end_lineno": end_lineno,
            "line_count": line_count,
            "encoding": encoding,
        }
        if truncated:
            raw_ref["truncated"] = True
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_symbol",
                locator=raw_spec,
                canonical_url="",
                status="verified",
                source="local_fs",
                title=f"{rel_path}::{symbol_name}",
                version_or_date=mtime_iso,
                excerpt=excerpt,
                evidence_scope="excerpt",
                raw_ref=raw_ref,
                checked_at=checked_at,
            ),
            False,
        )

    if ext in _REGEX_SYMBOL_EXTS:
        hit = _regex_find_symbol(ext, text, lines, symbol_name)
        if hit is None:
            return (
                _evidence.make_evidence_record(
                    evidence_id=ev_id,
                    entity_type="local_symbol",
                    locator=raw_spec,
                    canonical_url="",
                    status="ambiguous",
                    source="local_fs",
                    title=f"{rel_path}::{symbol_name}",
                    version_or_date=mtime_iso,
                    excerpt="",
                    evidence_scope="metadata",
                    raw_ref={
                        "parser": "regex_conservative",
                        "symbol": symbol_name,
                        "line_count": line_count,
                        "encoding": encoding,
                        "reason": "symbol_not_matched_by_regex",
                    },
                    checked_at=checked_at,
                ),
                False,
            )

        lineno = hit["lineno"]
        end_lineno = hit["end_lineno"]
        excerpt = _slice_lines(lines, lineno, end_lineno)
        raw_ref = {
            "parser": "regex_conservative",
            "symbol": symbol_name,
            "kind": hit["kind"],
            "lineno": lineno,
            "end_lineno": end_lineno,
            "line_count": line_count,
            "encoding": encoding,
        }
        if truncated:
            raw_ref["truncated"] = True
        return (
            _evidence.make_evidence_record(
                evidence_id=ev_id,
                entity_type="local_symbol",
                locator=raw_spec,
                canonical_url="",
                status="verified",
                source="local_fs",
                title=f"{rel_path}::{symbol_name}",
                version_or_date=mtime_iso,
                excerpt=excerpt,
                evidence_scope="excerpt",
                raw_ref=raw_ref,
                checked_at=checked_at,
            ),
            False,
        )

    return (
        _evidence.make_evidence_record(
            evidence_id=ev_id,
            entity_type="local_symbol",
            locator=raw_spec,
            canonical_url="",
            status="ambiguous",
            source="local_fs",
            title=f"{rel_path}::{symbol_name}",
            version_or_date=mtime_iso,
            excerpt="",
            evidence_scope="metadata",
            raw_ref={
                "parser": "unsupported",
                "symbol": symbol_name,
                "line_count": line_count,
                "reason": "unsupported_language_extension",
            },
            checked_at=checked_at,
        ),
        False,
    )


def _looks_like_domain_only(token: str) -> bool:
    """判断字符串是否更像纯域名（如 github.com、pypi.org）而非本地文件。"""
    if "/" in token or "\\" in token:
        return False
    lower = token.lower()
    if lower in _SPECIAL_BASENAMES:
        return False
    if lower.startswith("."):
        return False
    ext = Path(lower).suffix
    return ext in _COMMON_DOMAIN_TLDS and lower.count(".") >= 1


def _is_candidate_local_backtick(raw: str) -> tuple[str | None, str]:
    """判定反引号内容是否为本地路径/行号或符号；返回 (kind, cleaned_item)。

    kind: "path" | "symbol" | None
    """
    token = (raw or "").strip()
    if not token or len(token) > 260:
        return None, ""
    if any(ch in token for ch in ("\r", "\n", "*", "?", "<", ">", "{", "}", "|")):
        return None, ""
    if _SCHEME_URL_RE.match(token):
        return None, ""
    if token.lower().startswith("file://"):
        return "path", token
    if "&&" in token or "||" in token or " --" in token or token.startswith("--"):
        return None, ""
    if token.startswith(("$", "%")) or "..." in token:
        return None, ""
    if _MIME_TYPES_RE.match(token):
        return None, ""

    # 跳过明显 CLI 命令片段
    if " " in token:
        first = token.split()[0].lower()
        if first in _CLI_PREFIXES or token.startswith("-"):
            return None, ""
        # 含空格但不是显式路径分隔符/盘符的，视为普通短语
        if "/" not in token and "\\" not in token and "::" not in token:
            return None, ""

    # 符号语法 path::Symbol
    if "::" in token:
        left, right = token.split("::", 1)
        left_clean = left.strip()
        right_clean = right.strip()
        if left_clean and right_clean and not _SCHEME_URL_RE.match(left_clean):
            return "symbol", f"{left_clean}::{right_clean}"
        return None, ""

    # 跳过带版本号的纯包/数字标识
    path_only, _ = _parse_path_and_lines(token)
    path_only = path_only.strip()
    if not path_only:
        return None, ""
    if re.fullmatch(r"v?\d+(?:\.\d+)+", path_only, re.IGNORECASE):
        return None, ""
    if _looks_like_domain_only(path_only):
        return None, ""
    if "@" in path_only and "/" not in path_only and "\\" not in path_only:
        return None, ""

    normalized = _normalize_separators(path_only)
    basename = normalized.rstrip("/").split("/")[-1]
    base_lower = basename.lower()
    ext = Path(base_lower).suffix

    # 显式相对/绝对路径前缀
    if (
        normalized.startswith(("./", "../", "/"))
        or _WIN_ABS_RE.match(path_only)
    ):
        return "path", token

    # 特殊无扩展名文件名或敏感文件
    if base_lower in _SPECIAL_BASENAMES or base_lower.startswith(".env."):
        return "path", token

    # 已知文件扩展名
    if ext in _KNOWN_TEXT_OR_FILE_EXTS:
        # 避免类似 "foo.py" 被误判为包名之外的纯词；有扩展名一律保留
        return "path", token

    return None, ""


def extract_markdown_local_refs(markdown_text: str) -> tuple[list[str], list[str]]:
    """从 Markdown 文本提取本地路径/行号引用与 path::Symbol 符号引用。

    返回 (paths, symbols)，均按出现顺序去重。
    """
    text = markdown_text or ""
    paths: list[str] = []
    symbols: list[str] = []
    seen_paths: set[str] = set()
    seen_symbols: set[str] = set()

    def add_path(item: str) -> None:
        key = item.strip()
        if key and key not in seen_paths:
            seen_paths.add(key)
            paths.append(key)

    def add_symbol(item: str) -> None:
        key = item.strip()
        if key and key not in seen_symbols:
            seen_symbols.add(key)
            symbols.append(key)

    # 先提取 file:// 链接（包含文档中全部位置的显式 file:// 链接）
    no_fenced = _FENCED_CODE_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    for m in _MD_FILE_LINK_RE.finditer(no_fenced):
        add_path(m.group(1).rstrip(".,;"))
    for m in _BARE_FILE_URL_RE.finditer(no_fenced):
        add_path(m.group(1).rstrip(".,;"))

    # 提取 inline 反引号内容（跳过多行围栏代码块中的示例代码）
    for m in _BACKTICK_RE.finditer(no_fenced):
        kind, cleaned = _is_candidate_local_backtick(m.group(1))
        if kind == "path":
            add_path(cleaned)
        elif kind == "symbol":
            add_symbol(cleaned)

    return paths, symbols


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    """保持顺序去除重复字符串。"""
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        s = item.strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _compute_exit_code(evidence: list[dict], io_failures: int) -> int:
    """按 v2.0 §5.5 计算退出码。"""
    if evidence and io_failures == len(evidence):
        return _evidence.EXIT_SOURCE_FAILED
    for rec in evidence:
        if rec.get("status") in ("not_found", "blocked"):
            return _evidence.EXIT_NOT_FOUND
    return _evidence.EXIT_OK


def verify_local_refs(
    workspace: str | Path,
    *,
    paths: list[str] | None = None,
    lines: list[str] | None = None,
    symbols: list[str] | None = None,
    checked_at: str | None = None,
) -> dict:
    """核验指定工作区下的本地路径、行号与代码符号，返回 v2.0 Evidence Envelope。"""
    ws_path = Path(workspace)
    ts = checked_at or _evidence.utc_now_iso()
    warnings: list[str] = []

    if not ws_path.exists() or not ws_path.is_dir():
        return _evidence.build_envelope(
            tool=TOOL_NAME,
            exit_code=_evidence.EXIT_ARG_ERROR,
            evidence=[],
            wanted_sources=["local_fs"],
            ok_sources=[],
            failed_sources=[["local_fs", f"工作区不存在或不是目录: {workspace}"]],
            warnings=[f"工作区不存在或不是目录: {workspace}"],
            generated_at=ts,
        )

    ws_resolved = ws_path.resolve(strict=False)
    merged_paths = _dedupe_preserve_order(list(paths or []) + list(lines or []))
    merged_symbols = _dedupe_preserve_order(list(symbols or []))

    if not merged_paths and not merged_symbols:
        return _evidence.build_envelope(
            tool=TOOL_NAME,
            exit_code=_evidence.EXIT_ARG_ERROR,
            evidence=[],
            wanted_sources=["local_fs"],
            ok_sources=[],
            failed_sources=[],
            warnings=["未提供任何待核验的路径、行号或代码符号"],
            generated_at=ts,
        )

    evidence: list[dict] = []
    io_failures = 0

    for item in merged_paths:
        rec, failed = _verify_single_path(ws_resolved, item, checked_at=ts)
        evidence.append(rec)
        if failed:
            io_failures += 1

    for sym in merged_symbols:
        rec, failed = _verify_single_symbol(ws_resolved, sym, checked_at=ts)
        evidence.append(rec)
        if failed:
            io_failures += 1

    exit_code = _compute_exit_code(evidence, io_failures)
    ok_sources = ["local_fs"] if io_failures < len(evidence) else []
    failed_sources = [["local_fs", "I/O 全部失败"]] if io_failures == len(evidence) else []

    return _evidence.build_envelope(
        tool=TOOL_NAME,
        exit_code=exit_code,
        evidence=evidence,
        wanted_sources=["local_fs"],
        ok_sources=ok_sources,
        failed_sources=failed_sources,
        warnings=warnings,
        generated_at=ts,
    )


def verify_markdown_local_refs(markdown_text: str, workspace: str | Path) -> list[dict]:
    """供 audit_output.py R07 调用：从 Markdown 文本提取并核验全部本地引用。"""
    ws_path = Path(workspace)
    if not ws_path.exists() or not ws_path.is_dir():
        return []
    paths, symbols = extract_markdown_local_refs(markdown_text)
    if not paths and not symbols:
        return []
    envelope = verify_local_refs(ws_path, paths=paths, symbols=symbols)
    return list(envelope.get("evidence", []))


def _format_human_report(envelope: dict) -> str:
    """将 v2.0 Envelope 格式化为简洁可读的中文报告。"""
    ev_list = envelope.get("evidence", [])
    lines: list[str] = []
    for rec in ev_list:
        status = rec.get("status", "")
        locator = rec.get("locator", "")
        flags = rec.get("risk_flags") or []
        raw_ref = rec.get("raw_ref") or {}
        extra_parts: list[str] = []
        if "lineno" in raw_ref:
            end_no = raw_ref.get("end_lineno", raw_ref["lineno"])
            extra_parts.append(f"L{raw_ref['lineno']}-L{end_no}")
        if "line_count" in raw_ref:
            extra_parts.append(f"共{raw_ref['line_count']}行")
        if "parser" in raw_ref:
            extra_parts.append(f"parser={raw_ref['parser']}")
        if flags:
            extra_parts.append(f"flags={','.join(flags)}")
        if raw_ref.get("reason"):
            extra_parts.append(str(raw_ref["reason"]))
        suffix = f" ({'; '.join(extra_parts)})" if extra_parts else ""
        lines.append(f"[{status}] {locator}{suffix}")

    for warn in envelope.get("warnings") or []:
        lines.append(f"[warn] {warn}")
    lines.append(
        f"总计 {len(ev_list)} 条，exit_code={envelope.get('exit_code', 0)}"
    )
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    """构建 CLI 参数解析器。"""
    parser = argparse.ArgumentParser(
        description="工作区本地路径、行号与代码符号只读核验（source-first v2.0）"
    )
    parser.add_argument(
        "--workspace",
        required=True,
        help="工作区根目录路径（严格限制只读边界）",
    )
    parser.add_argument(
        "--paths",
        action="append",
        default=[],
        help="待核验相对路径或带行号路径（逗号分隔或重复传参，兼容 path:10-40 / path:L10-L40）",
    )
    parser.add_argument(
        "--lines",
        action="append",
        default=[],
        help="独立传入的 path:start-end 行号范围（逗号分隔或重复传参，与 --paths 合并）",
    )
    parser.add_argument(
        "--symbols",
        action="append",
        default=[],
        help="待核验代码符号，格式 path::SymbolName（逗号分隔或重复传参）",
    )
    parser.add_argument(
        "--from-markdown",
        default="",
        help="从 Markdown 草稿文件（或 - 表示 stdin）提取反引号路径/行号与 file:// 链接",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="输出 schema_version 2.0 Evidence JSON",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI 主入口。"""
    _evidence.configure_utf8_stdio()
    parser = _build_parser()
    args = parser.parse_args(argv)

    ws_path = Path(args.workspace)
    if not ws_path.exists() or not ws_path.is_dir():
        msg = f"工作区不存在或不是目录: {args.workspace}"
        envelope = _evidence.build_envelope(
            tool=TOOL_NAME,
            exit_code=_evidence.EXIT_ARG_ERROR,
            evidence=[],
            wanted_sources=["local_fs"],
            ok_sources=[],
            failed_sources=[["local_fs", msg]],
            warnings=[msg],
        )
        if args.json:
            print(json.dumps(envelope, ensure_ascii=False, indent=2))
        else:
            print(msg, file=sys.stderr)
        return _evidence.EXIT_ARG_ERROR

    paths = _split_multi_arg(args.paths)
    lines = _split_multi_arg(args.lines)
    symbols = _split_multi_arg(args.symbols)
    md_warnings: list[str] = []
    md_provided = bool(args.from_markdown)

    if md_provided:
        if args.from_markdown == "-":
            md_text = sys.stdin.read()
        else:
            md_file = Path(args.from_markdown)
            if not md_file.exists() or not md_file.is_file():
                msg = f"Markdown 文件不存在: {args.from_markdown}"
                envelope = _evidence.build_envelope(
                    tool=TOOL_NAME,
                    exit_code=_evidence.EXIT_ARG_ERROR,
                    evidence=[],
                    wanted_sources=["local_fs"],
                    ok_sources=[],
                    failed_sources=[["local_fs", msg]],
                    warnings=[msg],
                )
                if args.json:
                    print(json.dumps(envelope, ensure_ascii=False, indent=2))
                else:
                    print(msg, file=sys.stderr)
                return _evidence.EXIT_ARG_ERROR
            md_text = md_file.read_text(encoding="utf-8", errors="replace")

        md_paths, md_symbols = extract_markdown_local_refs(md_text)
        paths.extend(md_paths)
        symbols.extend(md_symbols)
        if not md_paths and not md_symbols and not paths and not lines and not symbols:
            md_warnings.append("未从 Markdown 提取到任何本地路径或符号引用")

    if not paths and not lines and not symbols:
        if md_provided:
            envelope = _evidence.build_envelope(
                tool=TOOL_NAME,
                exit_code=_evidence.EXIT_OK,
                evidence=[],
                wanted_sources=["local_fs"],
                ok_sources=["local_fs"],
                failed_sources=[],
                warnings=md_warnings,
            )
            if args.json:
                print(json.dumps(envelope, ensure_ascii=False, indent=2))
            else:
                print(_format_human_report(envelope))
            return _evidence.EXIT_OK

        msg = "至少需要提供 --paths、--lines、--symbols 或 --from-markdown 之一"
        envelope = _evidence.build_envelope(
            tool=TOOL_NAME,
            exit_code=_evidence.EXIT_ARG_ERROR,
            evidence=[],
            wanted_sources=["local_fs"],
            ok_sources=[],
            failed_sources=[],
            warnings=[msg],
        )
        if args.json:
            print(json.dumps(envelope, ensure_ascii=False, indent=2))
        else:
            print(msg, file=sys.stderr)
        return _evidence.EXIT_ARG_ERROR

    envelope = verify_local_refs(
        ws_path,
        paths=paths,
        lines=lines,
        symbols=symbols,
    )
    if md_warnings:
        envelope["warnings"].extend(md_warnings)

    if args.json:
        print(json.dumps(envelope, ensure_ascii=False, indent=2))
    else:
        print(_format_human_report(envelope))
    return int(envelope["exit_code"])


if __name__ == "__main__":
    sys.exit(main())

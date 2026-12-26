"""local_verify.py 零网络 Mock 单元测试。"""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
SCRIPTS_DIR = str(ROOT_DIR / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import _evidence  # noqa: E402
import local_verify  # noqa: E402

REQUIRED_EVIDENCE_KEYS = frozenset(
    {
        "evidence_id",
        "entity_type",
        "locator",
        "canonical_url",
        "status",
        "source",
        "checked_at",
        "title",
        "version_or_date",
        "excerpt",
        "evidence_scope",
        "risk_flags",
        "raw_ref",
    }
)


def _path_to_file_url(path: Path) -> str:
    """构造跨平台 file:/// URL。"""
    return path.resolve().as_uri()


class TestLocalVerify(unittest.TestCase):
    """覆盖路径穿越、敏感文件、二进制、行号、AST/正则符号、Markdown 提取与退出码。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.ws = self.base / "workspace"
        self.ws.mkdir()
        self.outside_dir = self.base / "workspace_evil"
        self.outside_dir.mkdir()
        self.outside_secret = self.base / "outside_secret.txt"
        self.outside_secret.write_text("TOP_SECRET_OUTSIDE_VALUE", encoding="utf-8")
        self.sibling_secret = self.outside_dir / "leak.txt"
        self.sibling_secret.write_text("SIBLING_SECRET_VALUE", encoding="utf-8")

        # 构造普通文本与源码文件
        (self.ws / "src").mkdir()
        self.py_file = self.ws / "src" / "app.py"
        self.py_file.write_text(
            "\n".join(
                [
                    "MODULE_CONST = 42",
                    "TYPED_VAR: str = 'hello'",
                    "",
                    "def top_func(x):",
                    "    return x + 1",
                    "",
                    "async def async_top(x):",
                    "    return x",
                    "",
                    "class MyClass:",
                    "    CLASS_ATTR = 'v1'",
                    "",
                    "    def run(self):",
                    "        return MODULE_CONST",
                    "",
                    "    async def fetch(self):",
                    "        return TYPED_VAR",
                    "",
                ]
            ),
            encoding="utf-8",
        )

        self.bad_py = self.ws / "src" / "broken.py"
        self.bad_py.write_text("def broken(:\n    pass\n", encoding="utf-8")

        self.empty_file = self.ws / "empty.txt"
        self.empty_file.write_text("", encoding="utf-8")

        self.long_file = self.ws / "long.txt"
        self.long_file.write_text("\n".join(f"line_{i}_" + ("x" * 60) for i in range(1, 21)), encoding="utf-8")

        # 多语言文件
        self.ts_file = self.ws / "src" / "util.ts"
        self.ts_file.write_text(
            "\n".join(
                [
                    "export function greet(name: string): string {",
                    "  return name;",
                    "}",
                    "export class Worker {",
                    "  run() { return 1; }",
                    "}",
                    "export const API_VERSION = '2.0';",
                    "",
                ]
            ),
            encoding="utf-8",
        )

        self.go_file = self.ws / "src" / "server.go"
        self.go_file.write_text(
            "\n".join(
                [
                    "package main",
                    "type Handler struct{}",
                    "func (h *Handler) Serve() error {",
                    "  return nil",
                    "}",
                    "func Helper() {}",
                    "",
                ]
            ),
            encoding="utf-8",
        )

        self.rs_file = self.ws / "src" / "lib.rs"
        self.rs_file.write_text(
            "\n".join(
                [
                    "pub struct Engine;",
                    "impl Engine {",
                    "    pub fn start(&self) {}",
                    "}",
                    "pub async fn run_all() {}",
                    "",
                ]
            ),
            encoding="utf-8",
        )

        self.java_file = self.ws / "src" / "Demo.java"
        self.java_file.write_text(
            "\n".join(
                [
                    "public class Demo {",
                    "    public String compute(int x) {",
                    "        return String.valueOf(x);",
                    "    }",
                    "}",
                    "",
                ]
            ),
            encoding="utf-8",
        )

        # 敏感文件（内含独特密钥标记用于断言不泄露）
        self.secret_marker = "SUPER_SECRET_TOKEN_DO_NOT_LEAK_9988"
        for name in (
            ".env",
            ".env.local",
            ".env.production",
            "id_rsa",
            "id_rsa.pub",
            "server.pem",
            "private.key",
            "cert.p12",
            "cert.pfx",
            "credentials.json",
            "credentials_prod.json",
            "secrets.yaml",
        ):
            (self.ws / name).write_text(f"SECRET={self.secret_marker}\n", encoding="utf-8")

        # 敏感白名单示例文件（允许读取）
        (self.ws / ".env.example").write_text("API_KEY=your_key_here\n", encoding="utf-8")
        (self.ws / ".env.template").write_text("DB_URL=postgres://placeholder\n", encoding="utf-8")

        # 二进制文件
        self.png_file = self.ws / "logo.png"
        self.png_file.write_bytes(b"\x89PNG\r\n\x1a\nFAKE_PNG_DATA")
        self.nul_file = self.ws / "blob.dat"
        self.nul_file.write_bytes(b"HEADER" + b"\x00" + b"BINARY_TAIL")

        # 未知扩展名文件
        self.unknown_file = self.ws / "notes.custom"
        self.unknown_file.write_text("some text\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _assert_valid_envelope(self, envelope: dict):
        self.assertEqual(envelope["schema_version"], "2.0")
        self.assertEqual(envelope["tool"], "local_verify")
        self.assertIn("generated_at", envelope)
        self.assertIn("exit_code", envelope)
        self.assertIn("source_status", envelope)
        self.assertIn("warnings", envelope)
        self.assertIsInstance(envelope["evidence"], list)
        for rec in envelope["evidence"]:
            self.assertEqual(REQUIRED_EVIDENCE_KEYS, set(rec.keys()))
            self.assertIn(rec["entity_type"], _evidence.VALID_ENTITY_TYPES)
            self.assertIn(rec["status"], _evidence.VALID_STATUSES)
            self.assertIn(rec["evidence_scope"], _evidence.VALID_EVIDENCE_SCOPES)
            self.assertIsInstance(rec["risk_flags"], list)
            self.assertIsInstance(rec["raw_ref"], dict)
            self.assertLessEqual(len(rec["excerpt"]), _evidence.MAX_EXCERPT_CHARS)

    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = local_verify.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_package_import_compatible(self):
        from scripts import local_verify as pkg_lv

        env = pkg_lv.verify_local_refs(self.ws, paths=["src/app.py"])
        self._assert_valid_envelope(env)
        self.assertEqual(env["exit_code"], 0)

    def test_path_traversal_blocked_posix_windows_and_file_url(self):
        outside_url = _path_to_file_url(self.outside_secret)
        cases = [
            "../outside_secret.txt",
            "src/../../outside_secret.txt",
            "..\\outside_secret.txt",
            "src\\..\\..\\outside_secret.txt",
            "../workspace_evil/leak.txt",
            outside_url,
            str(self.outside_secret),
        ]
        env = local_verify.verify_local_refs(
            self.ws,
            paths=cases,
            symbols=["../outside_secret.txt::FakeSym"],
        )
        self._assert_valid_envelope(env)
        self.assertEqual(env["exit_code"], 1)
        serialized = json.dumps(env, ensure_ascii=False)
        self.assertNotIn("TOP_SECRET_OUTSIDE_VALUE", serialized)
        self.assertNotIn("SIBLING_SECRET_VALUE", serialized)
        for rec in env["evidence"]:
            self.assertEqual(rec["status"], "blocked")
            self.assertEqual(rec["evidence_scope"], "none")
            self.assertEqual(rec["excerpt"], "")

    def test_sensitive_files_skipped_without_leaking_content(self):
        sensitive_paths = [
            ".env",
            ".env.local",
            ".env.production",
            "id_rsa",
            "id_rsa.pub",
            "server.pem",
            "private.key",
            "cert.p12",
            "cert.pfx",
            "credentials.json",
            "credentials_prod.json",
            "secrets.yaml",
        ]
        env = local_verify.verify_local_refs(
            self.ws,
            paths=sensitive_paths,
            symbols=[".env::SECRET"],
        )
        self._assert_valid_envelope(env)
        self.assertEqual(env["exit_code"], 0)
        serialized = json.dumps(env, ensure_ascii=False)
        self.assertNotIn(self.secret_marker, serialized)

        by_loc = {r["locator"]: r for r in env["evidence"]}
        for p in sensitive_paths:
            rec = by_loc[p]
            self.assertEqual(rec["status"], "verified")
            self.assertEqual(rec["evidence_scope"], "metadata")
            self.assertIn("sensitive_skipped", rec["risk_flags"])
            self.assertEqual(rec["excerpt"], "")

        sym_rec = by_loc[".env::SECRET"]
        self.assertEqual(sym_rec["status"], "ambiguous")
        self.assertEqual(sym_rec["evidence_scope"], "metadata")
        self.assertIn("sensitive_skipped", sym_rec["risk_flags"])
        self.assertEqual(sym_rec["excerpt"], "")

    def test_env_example_and_template_allowed(self):
        env = local_verify.verify_local_refs(
            self.ws,
            paths=[".env.example", ".env.template"],
        )
        self._assert_valid_envelope(env)
        self.assertEqual(env["exit_code"], 0)
        by_loc = {r["locator"]: r for r in env["evidence"]}
        self.assertNotIn("sensitive_skipped", by_loc[".env.example"]["risk_flags"])
        self.assertEqual(by_loc[".env.example"]["evidence_scope"], "excerpt")
        self.assertIn("API_KEY=your_key_here", by_loc[".env.example"]["excerpt"])
        self.assertNotIn("sensitive_skipped", by_loc[".env.template"]["risk_flags"])
        self.assertIn("DB_URL=postgres://placeholder", by_loc[".env.template"]["excerpt"])

    def test_binary_files_skipped(self):
        env = local_verify.verify_local_refs(
            self.ws,
            paths=["logo.png", "blob.dat", "blob.dat:1-2"],
            symbols=["logo.png::Foo"],
        )
        self._assert_valid_envelope(env)
        self.assertEqual(env["exit_code"], 0)
        by_loc = {r["locator"]: r for r in env["evidence"]}
        self.assertEqual(by_loc["logo.png"]["status"], "verified")
        self.assertEqual(by_loc["logo.png"]["evidence_scope"], "metadata")
        self.assertIn("binary_skipped", by_loc["logo.png"]["risk_flags"])
        self.assertEqual(by_loc["blob.dat"]["status"], "verified")
        self.assertIn("binary_skipped", by_loc["blob.dat"]["risk_flags"])
        self.assertEqual(by_loc["blob.dat"]["excerpt"], "")
        self.assertEqual(by_loc["blob.dat:1-2"]["status"], "ambiguous")
        self.assertEqual(by_loc["logo.png::Foo"]["status"], "ambiguous")

    def test_line_range_validation_and_truncation(self):
        env = local_verify.verify_local_refs(
            self.ws,
            paths=[
                "src/app.py:4",
                "src/app.py:L4-L5",
                "src/app.py:0-2",
                "src/app.py:5-2",
                "src/app.py:1-999",
                "empty.txt:1-1",
            ],
            lines=["long.txt:1-20"],
        )
        self._assert_valid_envelope(env)
        self.assertEqual(env["exit_code"], 1)
        by_loc = {r["locator"]: r for r in env["evidence"]}

        self.assertEqual(by_loc["src/app.py:4"]["status"], "verified")
        self.assertEqual(by_loc["src/app.py:4"]["evidence_scope"], "excerpt")
        self.assertIn("def top_func(x):", by_loc["src/app.py:4"]["excerpt"])
        self.assertEqual(by_loc["src/app.py:L4-L5"]["status"], "verified")

        for bad in ("src/app.py:0-2", "src/app.py:5-2", "src/app.py:1-999"):
            self.assertEqual(by_loc[bad]["status"], "not_found")
            self.assertEqual(by_loc[bad]["raw_ref"]["line_count"], 17)

        self.assertEqual(by_loc["empty.txt:1-1"]["status"], "not_found")
        self.assertEqual(by_loc["empty.txt:1-1"]["raw_ref"]["line_count"], 0)

        self.assertEqual(by_loc["long.txt:1-20"]["status"], "verified")
        self.assertEqual(len(by_loc["long.txt:1-20"]["excerpt"]), _evidence.MAX_EXCERPT_CHARS)

    def test_python_ast_symbols(self):
        env = local_verify.verify_local_refs(
            self.ws,
            symbols=[
                "src/app.py::MODULE_CONST",
                "src/app.py::TYPED_VAR",
                "src/app.py::top_func",
                "src/app.py::async_top",
                "src/app.py::MyClass",
                "src/app.py::MyClass.CLASS_ATTR",
                "src/app.py::MyClass.run",
                "src/app.py::MyClass.fetch",
                "src/app.py::MyClass.missing",
                "src/broken.py::broken",
            ],
        )
        self._assert_valid_envelope(env)
        self.assertEqual(env["exit_code"], 1)
        by_loc = {r["locator"]: r for r in env["evidence"]}

        self.assertEqual(by_loc["src/app.py::MODULE_CONST"]["status"], "verified")
        self.assertEqual(by_loc["src/app.py::MODULE_CONST"]["raw_ref"]["lineno"], 1)
        self.assertEqual(by_loc["src/app.py::TYPED_VAR"]["raw_ref"]["lineno"], 2)
        self.assertEqual(by_loc["src/app.py::top_func"]["raw_ref"]["lineno"], 4)
        self.assertEqual(by_loc["src/app.py::async_top"]["raw_ref"]["lineno"], 7)
        self.assertEqual(by_loc["src/app.py::MyClass"]["raw_ref"]["lineno"], 10)
        self.assertEqual(by_loc["src/app.py::MyClass.CLASS_ATTR"]["raw_ref"]["lineno"], 11)
        self.assertEqual(by_loc["src/app.py::MyClass.run"]["raw_ref"]["lineno"], 13)
        self.assertEqual(by_loc["src/app.py::MyClass.run"]["raw_ref"]["end_lineno"], 14)
        self.assertEqual(by_loc["src/app.py::MyClass.fetch"]["raw_ref"]["lineno"], 16)
        self.assertEqual(by_loc["src/app.py::MyClass.run"]["raw_ref"]["parser"], "ast")

        self.assertEqual(by_loc["src/app.py::MyClass.missing"]["status"], "not_found")
        self.assertEqual(by_loc["src/app.py::MyClass.missing"]["raw_ref"]["parser"], "ast")
        self.assertEqual(by_loc["src/broken.py::broken"]["status"], "ambiguous")

    def test_regex_conservative_symbols_multilang(self):
        env = local_verify.verify_local_refs(
            self.ws,
            symbols=[
                "src/util.ts::greet",
                "src/util.ts::Worker",
                "src/util.ts::Worker.run",
                "src/util.ts::API_VERSION",
                "src/util.ts::notMatchedHere",
                "src/server.go::Handler",
                "src/server.go::Handler.Serve",
                "src/server.go::Helper",
                "src/server.go::Handler.Unknown",
                "src/lib.rs::Engine",
                "src/lib.rs::Engine.start",
                "src/lib.rs::run_all",
                "src/Demo.java::Demo.compute",
                "notes.custom::Something",
            ],
        )
        self._assert_valid_envelope(env)
        # 保守正则未命中与不支持扩展名均返回 ambiguous，不返回 not_found
        self.assertEqual(env["exit_code"], 0)
        by_loc = {r["locator"]: r for r in env["evidence"]}

        for hit in (
            "src/util.ts::greet",
            "src/util.ts::Worker",
            "src/util.ts::Worker.run",
            "src/util.ts::API_VERSION",
            "src/server.go::Handler",
            "src/server.go::Handler.Serve",
            "src/server.go::Helper",
            "src/lib.rs::Engine",
            "src/lib.rs::Engine.start",
            "src/lib.rs::run_all",
            "src/Demo.java::Demo.compute",
        ):
            self.assertEqual(by_loc[hit]["status"], "verified", msg=hit)
            self.assertEqual(by_loc[hit]["raw_ref"]["parser"], "regex_conservative")

        for miss in ("src/util.ts::notMatchedHere", "src/server.go::Handler.Unknown"):
            self.assertEqual(by_loc[miss]["status"], "ambiguous", msg=miss)
            self.assertEqual(by_loc[miss]["raw_ref"]["parser"], "regex_conservative")

        self.assertEqual(by_loc["notes.custom::Something"]["status"], "ambiguous")
        self.assertEqual(by_loc["notes.custom::Something"]["raw_ref"]["parser"], "unsupported")

    def test_from_markdown_extraction_and_filtering(self):
        app_uri = _path_to_file_url(self.py_file)
        md = f"""
请查看 `src/app.py:4-5` 和 `src/app.py::MyClass.run`，
以及链接 [应用入口]({app_uri}#L10-L14)。
也要忽略以下非本地路径：
- `https://example.com/docs/a.py`
- `python scripts/app.py --json`
- `pydantic`
- `1.2.3`
- `application/json`
- `hello`
- `github.com`
```python
# 代码块内示例不应误提
example = "nonexistent_in_fence.py"
```
"""
        paths, symbols = local_verify.extract_markdown_local_refs(md)
        self.assertIn("src/app.py:4-5", paths)
        self.assertTrue(any(p.startswith("file://") and "#L10-L14" in p for p in paths))
        self.assertIn("src/app.py::MyClass.run", symbols)
        joined = " | ".join(paths + symbols)
        for skipped in (
            "https://example.com",
            "python scripts/app.py",
            "pydantic",
            "1.2.3",
            "application/json",
            "github.com",
            "nonexistent_in_fence.py",
        ):
            self.assertNotIn(skipped, joined)

        # 测试公共函数 verify_markdown_local_refs
        records = local_verify.verify_markdown_local_refs(md, self.ws)
        self.assertGreaterEqual(len(records), 3)
        self.assertTrue(all(r["status"] == "verified" for r in records))

        # Windows 盘符大小写差异兼容测试
        if os.name == "nt" and app_uri.startswith("file:///") and len(app_uri) > 9:
            swapped_drive = (
                app_uri[:8]
                + app_uri[8].swapcase()
                + app_uri[9:]
            )
            env_case = local_verify.verify_local_refs(self.ws, paths=[swapped_drive])
            self.assertEqual(env_case["exit_code"], 0)
            self.assertEqual(env_case["evidence"][0]["status"], "verified")

        # 测试 CLI --from-markdown - 从 stdin 读取
        with mock.patch("sys.stdin", io.StringIO(md)):
            code, out, _ = self._run_cli(
                ["--workspace", str(self.ws), "--from-markdown", "-", "--json"]
            )
        self.assertEqual(code, 0)
        parsed = json.loads(out)
        self._assert_valid_envelope(parsed)

    def test_cli_exit_codes_and_text_output(self):
        # 退出码 0（JSON）
        code, out, _ = self._run_cli(
            [
                "--workspace",
                str(self.ws),
                "--paths",
                "src/app.py:4-5,src/util.ts",
                "--symbols",
                "src/app.py::MyClass.run",
                "--json",
            ]
        )
        self.assertEqual(code, 0)
        self._assert_valid_envelope(json.loads(out))

        # 退出码 0（可读文本模式）
        code_txt, out_txt, _ = self._run_cli(
            ["--workspace", str(self.ws), "--paths", "src/app.py:4-5"]
        )
        self.assertEqual(code_txt, 0)
        self.assertIn("[verified]", out_txt)

        # 退出码 1（含 not_found）
        code_nf, out_nf, _ = self._run_cli(
            ["--workspace", str(self.ws), "--paths", "src/missing.py", "--json"]
        )
        self.assertEqual(code_nf, 1)
        self.assertEqual(json.loads(out_nf)["evidence"][0]["status"], "not_found")

        # 退出码 2（workspace 不存在）
        code_bad_ws, out_bad_ws, _ = self._run_cli(
            ["--workspace", str(self.base / "nope"), "--paths", "a.py", "--json"]
        )
        self.assertEqual(code_bad_ws, 2)
        self.assertEqual(json.loads(out_bad_ws)["exit_code"], 2)

        # 退出码 2（参数全空）
        code_empty, _, _ = self._run_cli(["--workspace", str(self.ws), "--json"])
        self.assertEqual(code_empty, 2)

        # 退出码 2（Markdown 文件不存在）
        code_bad_md, _, _ = self._run_cli(
            ["--workspace", str(self.ws), "--from-markdown", str(self.base / "no.md"), "--json"]
        )
        self.assertEqual(code_bad_md, 2)

        # 退出码 0（Markdown 存在但未提取到引用）
        empty_md = self.base / "empty.md"
        empty_md.write_text("只是一段纯文本说明。\n", encoding="utf-8")
        code_md_empty, out_md_empty, _ = self._run_cli(
            ["--workspace", str(self.ws), "--from-markdown", str(empty_md), "--json"]
        )
        self.assertEqual(code_md_empty, 0)
        self.assertEqual(json.loads(out_md_empty)["evidence"], [])

        # 退出码 3（模拟全面 I/O 异常）
        real_exists = Path.exists

        def selective_exists(self_path):
            if self_path.name == "app.py":
                raise OSError("disk error")
            return real_exists(self_path)

        with mock.patch.object(Path, "exists", selective_exists):
            env_io = local_verify.verify_local_refs(self.ws, paths=["src/app.py"])
        self.assertEqual(env_io["exit_code"], 3)
        self.assertEqual(env_io["evidence"][0]["status"], "source_failed")


if __name__ == "__main__":
    unittest.main()

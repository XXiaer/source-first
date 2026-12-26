"""url_verify.py 零网络 Mock 单元测试。"""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import socket
import sys
import unittest
from unittest import mock
import urllib.error

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = str(ROOT_DIR / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import _evidence  # noqa: E402
import url_verify  # noqa: E402


def _make_addrinfo(ip: str, port: int = 80):
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    sockaddr = (ip, port, 0, 0) if family == socket.AF_INET6 else (ip, port)
    return [(family, socket.SOCK_STREAM, 6, "", sockaddr)]


def _public_resolver(host, port, type=0):
    return _make_addrinfo("93.184.216.34", port)


class _FakeResponse:
    """模拟 urllib HTTP 响应上下文管理器。"""

    def __init__(
        self,
        body: bytes,
        *,
        status: int = 200,
        headers: dict[str, str] | None = None,
        url: str = "https://example.org/",
    ) -> None:
        self._stream = io.BytesIO(body)
        self.status = status
        self.headers = dict(headers or {})
        self._url = url
        self.read_called = False

    def read(self, size: int = -1) -> bytes:
        self.read_called = True
        return self._stream.read(size)

    def getcode(self) -> int:
        return self.status

    def geturl(self) -> str:
        return self._url

    def close(self) -> None:
        self._stream.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


class _FakeOpener:
    """按顺序或按 URL 返回响应/异常的 Mock Opener。"""

    def __init__(self, handler) -> None:
        self._handler = handler
        self.requested_urls: list[str] = []

    def open(self, req, timeout=12):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        self.requested_urls.append(url)
        result = self._handler(url, timeout)
        if isinstance(result, BaseException):
            raise result
        return result


def _make_http_error(
    url: str,
    code: int,
    msg: str = "Error",
    headers: dict[str, str] | None = None,
    body: bytes = b"",
) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url=url,
        code=code,
        msg=msg,
        hdrs=headers or {},
        fp=io.BytesIO(body),
    )


class TestSSRFProtection(unittest.TestCase):
    """SSRF 与 scheme 防护测试。"""

    def test_rejects_disallowed_schemes(self):
        bad_urls = [
            "file:///etc/passwd",
            "ftp://example.org/file.txt",
            "gopher://127.0.0.1:70/_",
            "javascript:alert(1)",
            "data:text/html,<h1>hi</h1>",
        ]
        for bad in bad_urls:
            with self.subTest(url=bad):
                with self.assertRaises(url_verify.SSRFError):
                    url_verify.validate_url_ssrf(bad, resolver=_public_resolver)

    def test_rejects_localhost_and_dot_local(self):
        for host in (
            "http://localhost/",
            "http://LOCALHOST:8080/api",
            "http://service.localhost/x",
            "http://printer.local/status",
        ):
            with self.subTest(url=host):
                with self.assertRaises(url_verify.SSRFError):
                    url_verify.validate_url_ssrf(host, resolver=_public_resolver)

    def test_rejects_private_loopback_link_local_and_ipv6_literals(self):
        blocked = [
            "http://127.0.0.1/admin",
            "http://10.0.0.1/internal",
            "http://192.168.1.1/router",
            "http://169.254.169.254/latest/meta-data/",
            "http://[::1]/secret",
            "http://0.0.0.0/",
            "http://[::ffff:127.0.0.1]/",
        ]
        for url in blocked:
            with self.subTest(url=url):
                with self.assertRaises(url_verify.SSRFError):
                    url_verify.validate_url_ssrf(url, resolver=_public_resolver)

    def test_rejects_domain_resolving_to_private_ip(self):
        def evil_resolver(host, port, type=0):
            return _make_addrinfo("93.184.216.34", port) + _make_addrinfo("10.0.0.5", port)

        with self.assertRaises(url_verify.SSRFError):
            url_verify.validate_url_ssrf("https://evil.example.org/", resolver=evil_resolver)

    def test_allows_public_ip_and_domain(self):
        ips = url_verify.validate_url_ssrf(
            "https://docs.python.org/3/", resolver=_public_resolver
        )
        self.assertEqual(ips, ["93.184.216.34"])

    def test_redirect_to_internal_ip_blocked(self):
        def handler(url, timeout):
            if url == "https://public.example.org/start":
                return _make_http_error(
                    url,
                    302,
                    "Found",
                    headers={"Location": "http://127.0.0.1:8080/internal"},
                )
            raise AssertionError(f"不应请求内网重定向目标: {url}")

        opener = _FakeOpener(handler)
        evidence, ok_sources, failed_sources, exit_code = url_verify.verify_urls(
            ["https://public.example.org/start"],
            resolver=_public_resolver,
            opener_factory=lambda: opener,
        )
        self.assertEqual(exit_code, _evidence.EXIT_ARG_ERROR)
        self.assertEqual(ok_sources, [])
        self.assertEqual(len(failed_sources), 1)
        rec = evidence[0]
        self.assertEqual(rec["status"], "blocked")
        self.assertIn("redirected", rec["risk_flags"])
        self.assertTrue(rec["raw_ref"]["ssrf_blocked"])
        self.assertEqual(
            rec["raw_ref"]["redirect_chain"],
            [
                "https://public.example.org/start",
                "http://127.0.0.1:8080/internal",
            ],
        )
        self.assertEqual(opener.requested_urls, ["https://public.example.org/start"])


class TestContentExtractionAndLimits(unittest.TestCase):
    """正文提取、截断、编码、二进制与反爬/Soft-404 识别测试。"""

    def test_html_extraction_ignores_noise_tags(self):
        html = """<!doctype html>
        <html>
        <head>
          <title>  Python Docs  </title>
          <meta name="description" content="Official Python documentation overview.">
          <style>.hidden { color: red; }</style>
          <script>var secret = "should not appear";</script>
        </head>
        <body>
          <nav>Home | Docs | Download</nav>
          <noscript>Please enable JS</noscript>
          <article>
            <p>Short</p>
            <p>This is the first meaningful paragraph about Python standard library modules.</p>
          </article>
          <footer>Copyright 2026</footer>
        </body>
        </html>
        """.encode("utf-8")

        opener = _FakeOpener(
            lambda url, timeout: _FakeResponse(
                html,
                headers={"Content-Type": "text/html; charset=utf-8"},
                url=url,
            )
        )
        evidence, ok_sources, failed_sources, exit_code = url_verify.verify_urls(
            ["https://docs.python.org/3/"],
            resolver=_public_resolver,
            opener_factory=lambda: opener,
        )
        self.assertEqual(exit_code, _evidence.EXIT_OK)
        self.assertEqual(ok_sources, ["http"])
        self.assertEqual(failed_sources, [])
        rec = evidence[0]
        self.assertEqual(rec["status"], "verified")
        self.assertEqual(rec["title"], "Python Docs")
        self.assertEqual(rec["evidence_scope"], "excerpt")
        self.assertIn("first meaningful paragraph", rec["excerpt"])
        self.assertEqual(
            rec["raw_ref"]["meta_description"],
            "Official Python documentation overview.",
        )
        for noise in ("should not appear", "color: red", "Home | Docs", "Copyright 2026", "enable JS"):
            self.assertNotIn(noise, rec["excerpt"])

    def test_title_and_meta_only_has_metadata_scope(self):
        html = (
            '<html><head><title>Meta Only</title>'
            '<meta property="og:description" content="Only metadata description here.">'
            "</head><body><nav>Menu</nav></body></html>"
        ).encode("utf-8")

        opener = _FakeOpener(
            lambda url, timeout: _FakeResponse(
                html,
                headers={"Content-Type": "text/html"},
                url=url,
            )
        )
        evidence, _, _, exit_code = url_verify.verify_urls(
            ["https://example.org/meta"],
            resolver=_public_resolver,
            opener_factory=lambda: opener,
        )
        self.assertEqual(exit_code, _evidence.EXIT_OK)
        rec = evidence[0]
        self.assertEqual(rec["title"], "Meta Only")
        self.assertEqual(rec["evidence_scope"], "metadata")
        self.assertEqual(rec["excerpt"], "Only metadata description here.")

    def test_256kb_truncation_flag(self):
        prefix = "<html><head><title>Big Page</title></head><body><p>".encode("utf-8")
        filler = b"A" * (url_verify.MAX_BODY_BYTES + 20000)
        suffix = b"</p></body></html>"
        body = prefix + filler + suffix

        opener = _FakeOpener(
            lambda url, timeout: _FakeResponse(
                body,
                headers={"Content-Type": "text/html; charset=utf-8"},
                url=url,
            )
        )
        evidence, _, _, exit_code = url_verify.verify_urls(
            ["https://example.org/big"],
            resolver=_public_resolver,
            opener_factory=lambda: opener,
        )
        self.assertEqual(exit_code, _evidence.EXIT_OK)
        rec = evidence[0]
        self.assertEqual(rec["status"], "verified")
        self.assertTrue(rec["raw_ref"]["truncated"])
        self.assertEqual(rec["title"], "Big Page")

    def test_gb18030_chinese_decoding(self):
        html = (
            "<html><head><title>中文老站标题</title></head>"
            "<body><p>这是一个采用 GB18030 编码保存的中文网页正文段落。</p></body></html>"
        ).encode("gb18030")

        opener = _FakeOpener(
            lambda url, timeout: _FakeResponse(
                html,
                headers={"Content-Type": "text/html"},
                url=url,
            )
        )
        evidence, _, _, exit_code = url_verify.verify_urls(
            ["https://legacy.example.org/"],
            resolver=_public_resolver,
            opener_factory=lambda: opener,
        )
        self.assertEqual(exit_code, _evidence.EXIT_OK)
        rec = evidence[0]
        self.assertEqual(rec["title"], "中文老站标题")
        self.assertIn("GB18030", rec["excerpt"])
        self.assertEqual(rec["raw_ref"]["charset"], "gb18030")

    def test_cloudflare_challenge_page_blocked(self):
        cf_html = (
            "<html><head><title>Just a moment...</title></head>"
            "<body>Enable JavaScript and cookies to continue</body></html>"
        ).encode("utf-8")

        opener = _FakeOpener(
            lambda url, timeout: _make_http_error(
                url,
                403,
                "Forbidden",
                headers={
                    "Content-Type": "text/html; charset=utf-8",
                    "cf-mitigated": "challenge",
                },
                body=cf_html,
            )
        )
        evidence, ok_sources, failed_sources, exit_code = url_verify.verify_urls(
            ["https://protected.example.org/"],
            resolver=_public_resolver,
            opener_factory=lambda: opener,
        )
        self.assertEqual(exit_code, _evidence.EXIT_SOURCE_FAILED)
        self.assertEqual(ok_sources, [])
        self.assertEqual(len(failed_sources), 1)
        rec = evidence[0]
        self.assertEqual(rec["status"], "blocked")
        self.assertIn("challenge_page", rec["risk_flags"])

    def test_soft_404_detected_as_ambiguous(self):
        html = (
            "<html><head><title>页面不存在 - 示例站点</title></head>"
            "<body><p>抱歉，找不到该页面，可能已被移动或删除。</p></body></html>"
        ).encode("utf-8")

        opener = _FakeOpener(
            lambda url, timeout: _FakeResponse(
                html,
                status=200,
                headers={"Content-Type": "text/html; charset=utf-8"},
                url=url,
            )
        )
        evidence, ok_sources, _, exit_code = url_verify.verify_urls(
            ["https://example.org/missing-soft"],
            resolver=_public_resolver,
            opener_factory=lambda: opener,
        )
        self.assertEqual(exit_code, _evidence.EXIT_OK)
        self.assertEqual(ok_sources, ["http"])
        rec = evidence[0]
        self.assertEqual(rec["status"], "ambiguous")
        self.assertIn("soft_404", rec["risk_flags"])

    def test_binary_response_metadata_only_without_reading_body(self):
        fake_resp = _FakeResponse(
            b"%PDF-1.7 binary content...",
            headers={
                "Content-Type": "application/pdf",
                "Content-Length": "12345",
                "Last-Modified": "Mon, 01 Jan 2026 00:00:00 GMT",
            },
            url="https://example.org/paper.pdf",
        )
        opener = _FakeOpener(lambda url, timeout: fake_resp)
        evidence, _, _, exit_code = url_verify.verify_urls(
            ["https://example.org/paper.pdf"],
            resolver=_public_resolver,
            opener_factory=lambda: opener,
        )
        self.assertEqual(exit_code, _evidence.EXIT_OK)
        self.assertFalse(fake_resp.read_called)
        rec = evidence[0]
        self.assertEqual(rec["status"], "verified")
        self.assertEqual(rec["evidence_scope"], "metadata")
        self.assertIn("binary_skipped", rec["risk_flags"])
        self.assertEqual(rec["raw_ref"]["content_type"], "application/pdf")
        self.assertEqual(rec["raw_ref"]["content_length"], 12345)
        self.assertEqual(rec["excerpt"], "")


class TestExitCodesAndSchema(unittest.TestCase):
    """退出码矩阵、重定向记录、CLI 与 JSON Schema 合规测试。"""

    def test_real_404_returns_exit_1(self):
        opener = _FakeOpener(
            lambda url, timeout: _make_http_error(
                url, 404, "Not Found", headers={"Content-Type": "text/html"}
            )
        )
        evidence, ok_sources, failed_sources, exit_code = url_verify.verify_urls(
            ["https://example.org/nope"],
            resolver=_public_resolver,
            opener_factory=lambda: opener,
        )
        self.assertEqual(exit_code, _evidence.EXIT_NOT_FOUND)
        self.assertEqual(ok_sources, ["http"])
        self.assertEqual(failed_sources, [])
        self.assertEqual(evidence[0]["status"], "not_found")

    def test_all_ssrf_rejected_returns_exit_2(self):
        evidence, ok_sources, failed_sources, exit_code = url_verify.verify_urls(
            ["file:///etc/passwd", "http://192.168.1.1/"],
            resolver=_public_resolver,
            opener_factory=lambda: _FakeOpener(lambda u, t: None),
        )
        self.assertEqual(exit_code, _evidence.EXIT_ARG_ERROR)
        self.assertEqual(ok_sources, [])
        self.assertEqual(len(failed_sources), 2)
        self.assertTrue(all(rec["status"] == "blocked" for rec in evidence))

    def test_all_source_failed_returns_exit_3(self):
        opener = _FakeOpener(
            lambda url, timeout: urllib.error.URLError("connection timed out")
        )
        evidence, ok_sources, failed_sources, exit_code = url_verify.verify_urls(
            ["https://down.example.org/"],
            resolver=_public_resolver,
            opener_factory=lambda: opener,
        )
        self.assertEqual(exit_code, _evidence.EXIT_SOURCE_FAILED)
        self.assertEqual(ok_sources, [])
        self.assertEqual(len(failed_sources), 1)
        self.assertEqual(evidence[0]["status"], "source_failed")

    def test_valid_redirect_recorded(self):
        def handler(url, timeout):
            if url == "https://example.org/old":
                return _make_http_error(
                    url,
                    301,
                    "Moved Permanently",
                    headers={"Location": "https://example.org/new"},
                )
            return _FakeResponse(
                b"<html><head><title>New Page</title></head><body><p>Welcome to the new page location.</p></body></html>",
                headers={"Content-Type": "text/html; charset=utf-8"},
                url=url,
            )

        opener = _FakeOpener(handler)
        evidence, _, _, exit_code = url_verify.verify_urls(
            ["https://example.org/old"],
            resolver=_public_resolver,
            opener_factory=lambda: opener,
        )
        self.assertEqual(exit_code, _evidence.EXIT_OK)
        rec = evidence[0]
        self.assertEqual(rec["status"], "verified")
        self.assertEqual(rec["canonical_url"], "https://example.org/new")
        self.assertIn("redirected", rec["risk_flags"])
        self.assertEqual(
            rec["raw_ref"]["redirect_chain"],
            ["https://example.org/old", "https://example.org/new"],
        )

    def test_cli_json_schema_and_stdin(self):
        fake_evidence = [
            _evidence.make_evidence_record(
                evidence_id="url:1234567890ab",
                entity_type="url",
                locator="https://example.org/docs",
                canonical_url="https://example.org/docs",
                status="verified",
                source="http",
                title="Docs",
                excerpt="Documentation body text.",
                evidence_scope="excerpt",
                risk_flags=[],
                raw_ref={"http_status": 200, "truncated": False, "redirect_chain": []},
            )
        ]
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        with mock.patch.object(
            url_verify,
            "verify_urls",
            return_value=(fake_evidence, ["http"], [], _evidence.EXIT_OK),
        ) as patched, mock.patch.object(
            sys, "stdin", io.StringIO("https://example.org/docs\n\n")
        ):
            with redirect_stdout(stdout_buf), redirect_stderr(stderr_buf):
                rc = url_verify.main(["--stdin", "--json", "--excerpt-chars", "999"])

        self.assertEqual(rc, 0)
        patched.assert_called_once_with(
            ["https://example.org/docs"], excerpt_chars=800, timeout=12
        )
        payload = json.loads(stdout_buf.getvalue())
        self.assertEqual(payload["schema_version"], "2.0")
        self.assertEqual(payload["tool"], "url_verify")
        self.assertIn("generated_at", payload)
        self.assertEqual(payload["exit_code"], 0)
        self.assertEqual(payload["source_status"]["wanted"], ["http"])
        self.assertEqual(payload["source_status"]["ok"], ["http"])
        self.assertEqual(payload["source_status"]["failed"], [])
        self.assertTrue(payload["warnings"])
        self.assertEqual(len(payload["evidence"]), 1)

        rec = payload["evidence"][0]
        required_keys = {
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
        self.assertTrue(required_keys.issubset(rec.keys()))
        self.assertEqual(rec["entity_type"], "url")
        self.assertIn(rec["status"], _evidence.VALID_STATUSES)
        self.assertIn(rec["evidence_scope"], _evidence.VALID_EVIDENCE_SCOPES)

    def test_cli_no_args_returns_exit_2_json(self):
        stdout_buf = io.StringIO()
        with redirect_stdout(stdout_buf):
            rc = url_verify.main(["--json"])
        self.assertEqual(rc, _evidence.EXIT_ARG_ERROR)
        payload = json.loads(stdout_buf.getvalue())
        self.assertEqual(payload["schema_version"], "2.0")
        self.assertEqual(payload["exit_code"], 2)

    def test_tun_fake_ip_allowed_only_for_public_domain_and_flagged(self):
        # 1) 直接 IP 字面量访问 198.18.0.97 仍必须拦截
        with self.assertRaises(url_verify.SSRFError):
            url_verify.validate_url_ssrf("http://198.18.0.97/", resolver=_public_resolver)

        # 2) 无点号主机名或解析出真实内网 IP 时仍必须拦截
        def mixed_private_resolver(host, port, type=0):
            return _make_addrinfo("198.18.0.97", port) + _make_addrinfo("10.0.0.5", port)

        with self.assertRaises(url_verify.SSRFError):
            url_verify.validate_url_ssrf(
                "https://docs.python.org/3/library/ast.html",
                resolver=mixed_private_resolver,
            )

        # 3) 公网域名仅解析到 198.18.0.0/15（TUN Fake-IP）时放行并标记 via_tun_fake_ip
        def tun_resolver(host, port, type=0):
            return _make_addrinfo("198.18.0.97", port)

        opener = _FakeOpener(
            lambda url, timeout: _FakeResponse(
                b"<html><head><title>ast</title></head><body><p>Abstract Syntax Trees module documentation.</p></body></html>",
                status=200,
                headers={"Content-Type": "text/html; charset=utf-8"},
                url=url,
            )
        )
        evidence, ok_sources, failed, rc = url_verify.verify_urls(
            ["https://docs.python.org/3/library/ast.html"],
            resolver=tun_resolver,
            opener_factory=lambda: opener,
        )
        self.assertEqual(rc, 0)
        self.assertEqual(ok_sources, ["http"])
        self.assertEqual(failed, [])
        self.assertEqual(evidence[0]["status"], "verified")
        self.assertTrue(evidence[0]["raw_ref"].get("via_tun_fake_ip"))


if __name__ == "__main__":
    unittest.main()

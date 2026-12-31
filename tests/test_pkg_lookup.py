"""pkg_lookup.py 的零网络依赖 Mock 单元测试。

覆盖：5 大生态转义与解析、yanked/deprecated/Slopsquatting 风险标记、
crates.io 合规 User-Agent、Maven 缺冒号参数错、批量混合与退出码 0/1/2/3、
以及 v2.0 Evidence JSON Schema 合规性。
"""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock
import urllib.error

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = str(ROOT_DIR / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import _evidence  # noqa: E402
import pkg_lookup  # noqa: E402


def _json_response(payload: dict | list, status: int = 200, url: str = "https://example.invalid"):
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return status, {"content-type": "application/json"}, raw, url


def _http_error(code: int, msg: str = "Error", url: str = "https://example.invalid"):
    return urllib.error.HTTPError(url, code, msg, hdrs=None, fp=None)


def _recent_iso(days_ago: int = 5) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _old_iso(days_ago: int = 400) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


class TestPkgHelpers(unittest.TestCase):
    """测试纯函数规范化、编码与版本拆分。"""

    def test_normalize_pypi_name_pep503(self):
        self.assertEqual(pkg_lookup.normalize_pypi_name("My_Package.Name--Pro"), "my-package-name-pro")
        self.assertEqual(pkg_lookup.normalize_pypi_name("  PyYAML  "), "pyyaml")
        self.assertEqual(pkg_lookup.normalize_pypi_name("zope._interface"), "zope-interface")

    def test_encode_npm_package_scoped_and_regular(self):
        self.assertEqual(pkg_lookup.encode_npm_package("@types/node"), "@types%2Fnode")
        self.assertEqual(pkg_lookup.encode_npm_package("@babel/core"), "@babel%2Fcore")
        self.assertEqual(pkg_lookup.encode_npm_package("lodash"), "lodash")

    def test_escape_go_module_uppercase(self):
        self.assertEqual(
            pkg_lookup.escape_go_module("github.com/BurntSushi/toml"),
            "github.com/!burnt!sushi/toml",
        )
        self.assertEqual(
            pkg_lookup.escape_go_module("github.com/Azure/azure-sdk-for-go"),
            "github.com/!azure/azure-sdk-for-go",
        )
        self.assertEqual(
            pkg_lookup.escape_go_module("golang.org/x/mod"),
            "golang.org/x/mod",
        )

    def test_parse_package_spec_scoped_npm_and_versions(self):
        self.assertEqual(pkg_lookup.parse_package_spec("@types/node", ecosystem="npm"), ("@types/node", None))
        self.assertEqual(
            pkg_lookup.parse_package_spec("@types/node@20.11.0", ecosystem="npm"),
            ("@types/node", "20.11.0"),
        )
        self.assertEqual(
            pkg_lookup.parse_package_spec("@types/node", explicit_version="20.11.0", ecosystem="npm"),
            ("@types/node", "20.11.0"),
        )
        self.assertEqual(
            pkg_lookup.parse_package_spec("pydantic==2.10.0", ecosystem="pypi"),
            ("pydantic", "2.10.0"),
        )
        self.assertEqual(
            pkg_lookup.parse_package_spec("lodash@4.17.21", ecosystem="npm"),
            ("lodash", "4.17.21"),
        )
        with self.assertRaises(ValueError):
            pkg_lookup.parse_package_spec("@types/node@20.11.0", explicit_version="18.0.0", ecosystem="npm")
        with self.assertRaises(ValueError):
            pkg_lookup.parse_package_spec("slf4j-api", ecosystem="maven")


class TestEcosystemLookups(unittest.TestCase):
    """覆盖 5 大生态解析与风险标记。"""

    def assertEvidenceSchema(self, rec: dict):
        required = {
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
        self.assertEqual(set(rec.keys()), required)
        self.assertEqual(rec["entity_type"], "package")
        self.assertIn(rec["status"], _evidence.VALID_STATUSES)
        self.assertIn(rec["evidence_scope"], _evidence.VALID_EVIDENCE_SCOPES)
        self.assertIsInstance(rec["risk_flags"], list)
        self.assertIsInstance(rec["raw_ref"], dict)

    def test_pypi_normalized_and_yanked_version(self):
        calls: list[str] = []

        def fake_get(url, **kwargs):
            calls.append(url)
            if url.endswith("/my-pkg/1.0.0/json"):
                return _json_response(
                    {
                        "info": {
                            "name": "My_Pkg",
                            "version": "1.0.0",
                            "summary": "A test package",
                            "license": "MIT",
                            "yanked": True,
                            "project_urls": {"Source": "https://github.com/org/my-pkg"},
                        },
                        "urls": [{"yanked": True, "upload_time_iso_8601": _old_iso(200)}],
                    },
                    url=url,
                )
            return _json_response(
                {
                    "info": {"name": "my-pkg", "version": "1.2.0"},
                    "releases": {
                        "1.0.0": [{"upload_time_iso_8601": _old_iso(200)}],
                        "1.2.0": [{"upload_time_iso_8601": _old_iso(100)}],
                    },
                },
                url=url,
            )

        with mock.patch.object(_evidence, "http_get_bytes", side_effect=fake_get):
            recs, ok, failed, code = pkg_lookup.lookup_packages(["My_Pkg"], "pypi", version="1.0.0")

        self.assertEqual(code, 0)
        self.assertEqual(ok, ["pypi"])
        self.assertEqual(failed, [])
        self.assertIn("https://pypi.org/pypi/my-pkg/1.0.0/json", calls[0])
        rec = recs[0]
        self.assertEvidenceSchema(rec)
        self.assertEqual(rec["status"], "verified")
        self.assertEqual(rec["evidence_scope"], "metadata")
        self.assertIn("yanked", rec["risk_flags"])
        self.assertNotIn("no_repo_url", rec["risk_flags"])
        self.assertNotIn("single_release", rec["risk_flags"])
        self.assertNotIn("new_package", rec["risk_flags"])
        self.assertEqual(rec["raw_ref"]["latest_version"], "1.2.0")

    def test_npm_scoped_encoding_and_deprecated(self):
        seen_urls: list[str] = []

        def fake_get(url, **kwargs):
            seen_urls.append(url)
            return _json_response(
                {
                    "name": "@types/node",
                    "description": "TypeScript definitions for Node.js",
                    "dist-tags": {"latest": "20.11.0"},
                    "time": {
                        "created": _old_iso(800),
                        "modified": _recent_iso(2),
                        "20.11.0": _old_iso(100),
                    },
                    "versions": {
                        "20.11.0": {
                            "description": "TypeScript definitions for Node.js",
                            "license": "MIT",
                            "deprecated": "Use 20.12.0 instead",
                            "repository": {"type": "git", "url": "git+https://github.com/DefinitelyTyped/DefinitelyTyped.git"},
                        },
                        "20.12.0": {"license": "MIT"},
                    },
                },
                url=url,
            )

        with mock.patch.object(_evidence, "http_get_bytes", side_effect=fake_get):
            recs, ok, failed, code = pkg_lookup.lookup_packages(["@types/node@20.11.0"], "npm")

        self.assertEqual(code, 0)
        self.assertEqual(seen_urls, ["https://registry.npmjs.org/@types%2Fnode"])
        self.assertEqual(ok, ["npm"])
        self.assertEqual(failed, [])
        rec = recs[0]
        self.assertEvidenceSchema(rec)
        self.assertEqual(rec["status"], "verified")
        self.assertEqual(rec["version_or_date"], "20.11.0")
        self.assertIn("deprecated", rec["risk_flags"])
        self.assertNotIn("no_repo_url", rec["risk_flags"])
        self.assertEqual(rec["canonical_url"], "https://www.npmjs.com/package/@types/node/v/20.11.0")

    def test_npm_slopsquatting_risk_flags(self):
        def fake_get(url, **kwargs):
            return _json_response(
                {
                    "name": "fastapi-jwt-ultra-pro",
                    "description": "Suspicious brand new pkg",
                    "dist-tags": {"latest": "0.0.1"},
                    "time": {"created": _recent_iso(3)},
                    "versions": {"0.0.1": {"description": "Suspicious brand new pkg"}},
                },
                url=url,
            )

        with mock.patch.object(_evidence, "http_get_bytes", side_effect=fake_get):
            recs, _, _, code = pkg_lookup.lookup_packages(["fastapi-jwt-ultra-pro"], "npm")

        self.assertEqual(code, 0)
        flags = recs[0]["risk_flags"]
        self.assertIn("single_release", flags)
        self.assertIn("new_package", flags)
        self.assertIn("no_repo_url", flags)

    def test_npm_oversize_falls_back_to_requested_version_or_latest(self):
        for requested, target in ((None, "latest"), ("3.23.8", "3.23.8")):
            version = requested or "4.6.7"
            url = "https://registry.npmjs.org/zod/" + target
            responses = [
                (200, {}, b"x" * (2 * 1024 * 1024 + 1), ""),
                _json_response({"name": "zod", "version": version}, url=url),
            ]
            with self.subTest(requested=requested), mock.patch.object(
                _evidence, "http_get_bytes", side_effect=responses
            ) as get:
                records, ok, failed, code = pkg_lookup.lookup_packages(["zod"], "npm", requested)
                self.assertEqual((ok, failed, code), (["npm"], [], 0))
                self.assertEqual(get.call_args.args[0], url)
                self.assertEqual(records[0]["version_or_date"], version)
                self.assertEqual(records[0]["risk_flags"], [])
                ref = records[0]["raw_ref"]
                self.assertEqual(ref["source_url"], url)
                self.assertIn("truncated", ref["fallback_reason"])
                self.assertIsNone(ref["release_count"])
                self.assertIsNone(ref["first_published_at"])
                self.assertIn("single_release", ref["unknown_risk_flags"])
                self.assertIn("new_package", ref["unknown_risk_flags"])
                self.assertEqual(ref["latest_version"], None if requested else version)

    def test_npm_invalid_and_mismatched_data_never_prove_absence_or_presence(self):
        short = (200, {"content-length": "100"}, b"{}", "")
        for responses in (
            [(200, {}, b"{", "")], [_json_response({})],
            [_json_response({"name": "zod", "versions": {"3.0.0": None}})],
            [short, _json_response({"name": "zod", "version": "4.6.7"})],
            [short, _json_response({"name": "other", "version": "3.0.0"})],
            [short, short], [short, TimeoutError()],
        ):
            with self.subTest(reply=responses[-1]), mock.patch.object(
                _evidence, "http_get_bytes", side_effect=responses
            ):
                records, _, failed, code = pkg_lookup.lookup_packages(["zod@3.0.0"], "npm")
                self.assertEqual((code, records[0]["status"]), (3, "source_failed"))
                self.assertTrue(failed)
                ref = records[0]["raw_ref"]
                if len(responses) == 2:
                    self.assertIn("truncated", ref["fallback_reason"])
                else:
                    self.assertNotIn("fallback_reason", ref)
                    self.assertIn("invalid", ref["error"])

    def test_npm_version_404_after_truncation_is_scoped_to_that_version(self):
        with mock.patch.object(_evidence, "http_get_bytes", side_effect=[
            (206, {}, b"{}", ""), _http_error(404)
        ]):
            records, _, _, code = pkg_lookup.lookup_packages(["@types/node@0.0.9"], "npm")
        self.assertEqual(code, 1)
        self.assertEqual(records[0]["canonical_url"], "https://www.npmjs.com/package/@types/node/v/0.0.9")
        self.assertEqual(records[0]["raw_ref"]["source_url"], "https://registry.npmjs.org/@types%2Fnode/0.0.9")

    def test_maven_origin_separates_stable_and_prerelease_and_checks_exact_membership(self):
        xml = b"""<metadata><groupId>org.slf4j</groupId><artifactId>slf4j-api</artifactId>
          <versioning><latest>2.1.0-alpha1</latest><release>2.1.0-alpha1</release><versions>
          <version>2.0.12</version><version>2.0.9</version><version>2.1.0-alpha1</version>
          </versions></versioning></metadata>"""
        origin = "https://repo.maven.apache.org/maven2/org/slf4j/slf4j-api/maven-metadata.xml"
        for requested, expected, code, prerelease in (
            (None, "2.0.12", 0, False), ("2.0.9", "2.0.9", 0, False),
            ("2.1.0-alpha1", "2.1.0-alpha1", 0, True), ("2.1.0", "2.1.0", 1, None),
        ):
            with self.subTest(requested=requested), mock.patch.object(
                _evidence, "http_get_bytes",
                side_effect=[TimeoutError("read timed out"), (200, {}, xml, origin)],
            ) as get:
                records, ok, failed, rc = pkg_lookup.lookup_packages(["org.slf4j:slf4j-api"], "maven", requested)
                self.assertEqual((rc, ok, failed), (code, ["maven"], []))
                self.assertEqual(get.call_args.args[0], origin)
                self.assertEqual(records[0]["version_or_date"], expected)
                ref = records[0]["raw_ref"]
                self.assertEqual(ref["latest_version"], "2.1.0-alpha1")
                self.assertEqual(ref["latest_stable_version"], "2.0.12")
                self.assertEqual(ref["source_url"], origin)
                self.assertIn("TimeoutError", ref["fallback_reason"])
                self.assertEqual(ref["version_exists"], code == 0)
                if code == 0:
                    self.assertIs(ref["is_prerelease"], prerelease)
                    self.assertIn("new_package", ref["unknown_risk_flags"])
                    self.assertEqual(ref["version_count"], 3)
                    self.assertIsNone(ref["timestamp_ms"])

    def test_maven_search_prerelease_triggers_stable_lookup_without_fabricating_metadata(self):
        url = "https://repo.maven.apache.org/maven2/test/pkg/maven-metadata.xml"
        search = _json_response({"response": {"numFound": 1, "docs": [
            {"g": "test", "a": "pkg", "latestVersion": "3.0-RC1", "timestamp": 1710000000000},
        ]}})
        xml = b"""<metadata><groupId>test</groupId><artifactId>pkg</artifactId>
        <versioning><latest>3.0-RC1</latest><versions><version>3.0-RC1</version>
        <version>2.2.Final</version><version>3.0-M2</version></versions></versioning></metadata>"""
        for origin, expected in (((200, {}, xml, url), "2.2.Final"), (TimeoutError(), "3.0-RC1")):
            with self.subTest(expected=expected), mock.patch.object(
                _evidence, "http_get_bytes", side_effect=[search, origin],
            ):
                records, _, _, code = pkg_lookup.lookup_packages(["test:pkg"], "maven")
                self.assertEqual(code, 0)
                self.assertEqual(records[0]["version_or_date"], expected)
                ref = records[0]["raw_ref"]
                if expected == "2.2.Final":
                    self.assertIsNone(ref["timestamp_ms"])
                    self.assertEqual(ref["source_url"], url)
                    self.assertIn("稳定版", records[0]["excerpt"])
                else:
                    self.assertIsNone(ref["latest_stable_version"])
                    self.assertIn("TimeoutError", ref["metadata_error"])
                    self.assertIn("预发布", records[0]["excerpt"])

    def test_maven_invalid_search_and_incomplete_origin_never_prove_absence(self):
        for replies in (
            [_json_response({"response": {"numFound": 1, "docs": []}})],
            [_json_response({"response": {"docs": [{"g": "g", "a": "a", "v": "2"}]}})],
            [_json_response({"response": {"docs": [{"g": "g", "a": "bad", "v": "1"}]}})],
            [TimeoutError(), (200, {}, b"<!DOCTYPE metadata><metadata/>", "")],
            [TimeoutError(), (200, {}, b"<metadata></metadata>", "")],
            [TimeoutError(), (206, {}, b"<metadata>", "")],
            [TimeoutError(), TimeoutError()],
        ):
            with self.subTest(reply=replies[-1]), mock.patch.object(
                _evidence, "http_get_bytes", side_effect=replies,
            ):
                records, _, failed, code = pkg_lookup.lookup_packages(["g:a:1"], "maven")
                self.assertEqual((code, records[0]["status"]), (3, "source_failed"))
                self.assertTrue(failed)
                self.assertNotIn("version_exists", records[0]["raw_ref"])
                if len(replies) == 2:
                    self.assertIn("TimeoutError", records[0]["raw_ref"]["fallback_reason"])

    def test_registry_path_and_query_inputs_are_rejected_before_fetch(self):
        for eco, package in (("maven", "x:../x"), ("maven", "x:y:1*"),
                             ("npm", "zod@.."), ("npm", "../other")):
            with self.subTest(package=package), mock.patch.object(_evidence, "http_get_bytes") as get:
                self.assertEqual(pkg_lookup.lookup_packages([package], eco)[3], 2)
                get.assert_not_called()

    def test_npm_partial_transfer_and_missing_risk_fields(self):
        from http.client import IncompleteRead

        for error in (IncompleteRead(b"broken"), TimeoutError("read timeout")):
            with self.subTest(error=error), mock.patch.object(
                _evidence, "http_get_bytes",
                side_effect=[error, _json_response({"name": "zod", "version": "4.0.0"})],
            ):
                records, _, _, code = pkg_lookup.lookup_packages(["zod"], "npm")
                self.assertEqual(code, 0)
                ref = records[0]["raw_ref"]
                self.assertIsNone(ref["deprecated"])
                self.assertIsNone(ref["repo_url"])
                self.assertIn("deprecated", ref["unknown_risk_flags"])
                self.assertIn("no_repo_url", ref["unknown_risk_flags"])

    def test_maven_text_output_shows_origin_and_unavailable_risk(self):
        xml = b"""<metadata><groupId>g</groupId><artifactId>a</artifactId>
        <versioning><latest>2-beta</latest><versions><version>1</version>
        <version>2-beta</version></versions></versioning></metadata>"""
        buf = io.StringIO()
        with redirect_stdout(buf), mock.patch.object(
            _evidence, "http_get_bytes", side_effect=[TimeoutError("timeout"), (200, {}, xml, "")],
        ):
            self.assertEqual(pkg_lookup.main(["g:a", "--ecosystem", "maven"]), 0)
        for detail in ("稳定版", "2-beta", "预发布", "repo.maven.apache.org", "TimeoutError", "new_package"):
            self.assertIn(detail, buf.getvalue())

    def test_npm_exact_limit_is_not_truncation_and_bad_dates_are_unknown(self):
        raw = _json_response({
            "name": "pkg", "dist-tags": {"latest": "1.0.0"}, "versions": {"1.0.0": {}},
            "time": {"created": "2026-01-02T03:00:00+99:00"},
        })[2].ljust(2 * 1024 * 1024)
        with mock.patch.object(_evidence, "http_get_bytes", return_value=(200, {}, raw, "")):
            records, _, _, code = pkg_lookup.lookup_packages(["pkg"], "npm")
            self.assertEqual(code, 0)
            self.assertNotIn("fallback_reason", records[0]["raw_ref"])
            self.assertIn("new_package", records[0]["raw_ref"]["unknown_risk_flags"])

    def test_maven_search_zero_hits_and_mismatched_versions(self):
        for count, docs, expected in (
            (0, [], 1),
            (1, [{"g": "g", "a": "a", "v": "2"}], 3),
            (1, [{"g": "g", "a": "bad", "v": "1"}], 3),
            (1, [{"g": "g", "a": "a", "latestVersion": "1"}], 3),
            (1, [{"g": "g", "a": "a", "v": "1", "versionCount": -2}], 0),
        ):
            reply = _json_response({"response": {"numFound": count, "docs": docs}})
            with self.subTest(docs=docs), mock.patch.object(_evidence, "http_get_bytes", return_value=reply):
                records, _, _, code = pkg_lookup.lookup_packages(["g:a:1"], "maven")
                self.assertEqual(code, expected)
                if code == 0:
                    self.assertIsNone(records[0]["raw_ref"]["version_count"])
                    self.assertIn("single_release", records[0]["raw_ref"]["unknown_risk_flags"])

    def test_maven_missing_colon_returns_exit_2(self):
        buf_err = io.StringIO()
        with redirect_stderr(buf_err):
            code = pkg_lookup.main(["slf4j-api", "--ecosystem", "maven"])
        self.assertEqual(code, 2)
        self.assertIn("冒号", buf_err.getvalue())

    def test_maven_timestamp_conversion(self):
        ts_ms = 1700000000000  # 2023-11-14T22:13:20Z
        seen_urls: list[str] = []

        def fake_get(url, **kwargs):
            seen_urls.append(url)
            return _json_response(
                {
                    "response": {
                        "numFound": 1,
                        "docs": [
                            {
                                "g": "org.slf4j",
                                "a": "slf4j-api",
                                "v": "2.0.12",
                                "latestVersion": "2.0.12",
                                "timestamp": ts_ms,
                                "repositoryId": "central",
                                "p": "jar",
                                "versionCount": 50,
                            }
                        ],
                    }
                },
                url=url,
            )

        with mock.patch.object(_evidence, "http_get_bytes", side_effect=fake_get):
            recs, ok, failed, code = pkg_lookup.lookup_packages(
                ["org.slf4j:slf4j-api"], "maven", version="2.0.12"
            )

        self.assertEqual(code, 0)
        self.assertEqual(ok, ["maven"])
        self.assertEqual(failed, [])
        self.assertIn("q=g:org.slf4j+AND+a:slf4j-api+AND+v:2.0.12", seen_urls[0])
        rec = recs[0]
        self.assertEvidenceSchema(rec)
        self.assertEqual(rec["raw_ref"]["timestamp_utc"], "2023-11-14T22:13:20Z")
        self.assertEqual(rec["title"], "org.slf4j:slf4j-api")
        self.assertEqual(rec["version_or_date"], "2.0.12")
        self.assertIn("2023-11-14T22:13:20Z", rec["excerpt"])

    def test_crates_compliant_user_agent_and_yanked(self):
        captured_headers: list[dict] = []

        def fake_get(url, headers=None, **kwargs):
            captured_headers.append(dict(headers or {}))
            return _json_response(
                {
                    "crate": {
                        "name": "serde",
                        "description": "A generic serialization/deserialization framework",
                        "max_version": "1.0.210",
                        "max_stable_version": "1.0.210",
                        "repository": "https://github.com/serde-rs/serde",
                        "created_at": _old_iso(1000),
                        "updated_at": _recent_iso(10),
                        "downloads": 123456789,
                    },
                    "versions": [
                        {"num": "1.0.210", "yanked": True, "license": "MIT OR Apache-2.0"},
                        {"num": "1.0.209", "yanked": False, "license": "MIT OR Apache-2.0"},
                    ],
                },
                url=url,
            )

        with mock.patch.dict(os.environ, {"CROSSREF_MAILTO": "dev@example.org"}, clear=False):
            with mock.patch.object(_evidence, "http_get_bytes", side_effect=fake_get):
                recs, ok, _, code = pkg_lookup.lookup_packages(["serde"], "crates")

        self.assertEqual(code, 0)
        self.assertEqual(ok, ["crates"])
        ua = captured_headers[0].get("User-Agent", "")
        self.assertIn("source-first", ua)
        self.assertIn("https://github.com/XXiaer/source-first", ua)
        self.assertIn("mailto:dev@example.org", ua)
        rec = recs[0]
        self.assertEvidenceSchema(rec)
        self.assertIn("yanked", rec["risk_flags"])

    def test_go_proxy_uppercase_escape_and_list_failure_nonfatal(self):
        seen_urls: list[str] = []

        def fake_get(url, **kwargs):
            seen_urls.append(url)
            if url.endswith("/@latest"):
                return _json_response({"Version": "v1.4.0", "Time": _recent_iso(5)}, url=url)
            if url.endswith("/@v/list"):
                raise _http_error(500, "Server Error", url)
            raise AssertionError(f"Unexpected URL: {url}")

        with mock.patch.object(_evidence, "http_get_bytes", side_effect=fake_get):
            recs, ok, failed, code = pkg_lookup.lookup_packages(["github.com/BurntSushi/toml"], "go")

        self.assertEqual(code, 0)
        self.assertEqual(ok, ["go"])
        self.assertEqual(failed, [])
        self.assertEqual(seen_urls[0], "https://proxy.golang.org/github.com/!burnt!sushi/toml/@latest")
        self.assertEqual(seen_urls[1], "https://proxy.golang.org/github.com/!burnt!sushi/toml/@v/list")
        rec = recs[0]
        self.assertEvidenceSchema(rec)
        self.assertEqual(rec["status"], "verified")
        self.assertEqual(rec["canonical_url"], "https://pkg.go.dev/github.com/BurntSushi/toml@v1.4.0")
        self.assertIsNone(rec["raw_ref"]["release_count"])
        # 辅查失败未知版本总数时不误标 new_package
        self.assertNotIn("new_package", rec["risk_flags"])


class TestBatchExitCodesAndJson(unittest.TestCase):
    """测试批量混合、全 404、全失败、超限与 JSON 信封格式。"""

    def test_batch_mixed_hit_and_404_returns_0(self):
        def fake_get(url, **kwargs):
            if "/requests/" in url:
                return _json_response(
                    {
                        "info": {
                            "name": "requests",
                            "version": "2.32.0",
                            "summary": "Python HTTP for Humans.",
                            "project_urls": {"Source": "https://github.com/psf/requests"},
                        },
                        "releases": {
                            "2.31.0": [{"upload_time_iso_8601": _old_iso(400)}],
                            "2.32.0": [{"upload_time_iso_8601": _old_iso(100)}],
                        },
                    },
                    url=url,
                )
            raise _http_error(404, "Not Found", url)

        buf = io.StringIO()
        with mock.patch.object(_evidence, "http_get_bytes", side_effect=fake_get):
            with redirect_stdout(buf):
                code = pkg_lookup.main(["requests", "no-such-pkg-xyz", "--ecosystem", "pypi", "--batch", "--json"])

        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["schema_version"], "2.0")
        self.assertEqual(payload["tool"], "pkg_lookup")
        self.assertEqual(payload["exit_code"], 0)
        self.assertEqual(payload["source_status"]["wanted"], ["pypi"])
        self.assertEqual(payload["source_status"]["ok"], ["pypi"])
        self.assertEqual(payload["source_status"]["failed"], [])
        self.assertEqual(len(payload["evidence"]), 2)
        statuses = {e["title"]: e["status"] for e in payload["evidence"]}
        self.assertEqual(statuses["requests"], "verified")
        self.assertEqual(statuses["no-such-pkg-xyz"], "not_found")

    def test_all_404_returns_1_with_valid_json(self):
        buf = io.StringIO()
        with mock.patch.object(_evidence, "http_get_bytes", side_effect=_http_error(404, "Not Found")):
            with redirect_stdout(buf):
                code = pkg_lookup.main(["fake-a", "fake-b", "--ecosystem", "pypi", "--batch", "--json"])

        self.assertEqual(code, 1)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["schema_version"], "2.0")
        self.assertEqual(payload["exit_code"], 1)
        self.assertEqual(payload["source_status"]["ok"], ["pypi"])
        self.assertTrue(all(e["status"] == "not_found" for e in payload["evidence"]))

    def test_all_network_failed_returns_3_and_sanitizes_secret(self):
        secret = "ghp_superSecretTokenValue1234567890"
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": secret}, clear=False):
            with mock.patch.object(
                _evidence,
                "http_get_bytes",
                side_effect=urllib.error.URLError(f"boom with {secret}"),
            ):
                with redirect_stdout(buf):
                    code = pkg_lookup.main(["requests", "--ecosystem", "pypi", "--json"])

        self.assertEqual(code, 3)
        raw_out = buf.getvalue()
        self.assertNotIn(secret, raw_out)
        payload = json.loads(raw_out)
        self.assertEqual(payload["schema_version"], "2.0")
        self.assertEqual(payload["exit_code"], 3)
        self.assertEqual(payload["source_status"]["ok"], [])
        self.assertEqual(len(payload["source_status"]["failed"]), 1)
        self.assertEqual(payload["evidence"][0]["status"], "source_failed")

    def test_exceed_max_batch_size_returns_2(self):
        too_many = [f"pkg-{i}" for i in range(11)]
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = pkg_lookup.main(too_many + ["--ecosystem", "pypi", "--batch", "--json"])
        self.assertEqual(code, 2)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["exit_code"], 2)
        self.assertTrue(payload["warnings"])


if __name__ == "__main__":
    unittest.main()

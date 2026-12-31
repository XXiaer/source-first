"""Prevent incomplete lookups from inventing repository facts or source coverage."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import urllib.error
from unittest import TestCase, mock

from scripts import github_lookup as github

ROOT = Path(__file__).resolve().parents[1]


def error(code, body=b""):
    return urllib.error.HTTPError("https://api.github.com/repos/office/item", code, "test", {}, io.BytesIO(body))


class RepositoryFacts(TestCase):
    def cli(self, args, replies):
        data = io.StringIO()
        with mock.patch.object(github, "fetch_json", side_effect=replies), \
                mock.patch.object(github, "fetch_text", return_value="Guide"), \
                mock.patch.object(sys, "argv", ["github_lookup.py", *args]), redirect_stdout(data):
            result = github.main()
        return result, data.getvalue()

    def test_fallback_search_cannot_fabricate_an_http_404(self):
        for result in (error(422), {"items": [], "total_count": 0},
                       {"items": [{"full_name": "office/other"}], "total_count": 1}):
            with self.subTest(result=result):
                rc, text = self.cli(["--repo", "office/item", "--json"], [error(403, b"rate limit"), result])
                self.assertEqual(rc, 3)
                payload = json.loads(text)
                self.assertEqual(payload["source_status"]["ok"], [])
                self.assertEqual(payload["evidence"][0]["status"], "source_failed")
                self.assertNotIn("404", text)
                if isinstance(result, urllib.error.HTTPError):
                    self.assertIn("422", text)

    def test_record_not_found_only_for_an_observed_404(self):
        rc, text = self.cli(["--repo", "office/item", "--json"], [error(404)])
        self.assertEqual(rc, 1)
        evidence = json.loads(text)["evidence"][0]
        self.assertEqual(evidence["status"], "not_found")
        self.assertEqual(evidence["raw_ref"]["http_status"], 404)

    def test_invalid_or_partial_search_is_not_a_complete_negative(self):
        for malformed in ({}, {"items": [], "total_count": 3}, {"items": [{}], "total_count": 1},
                          {"items": [], "total_count": 0, "incomplete_results": True}):
            with self.subTest(reply=malformed):
                rc, text = self.cli(["demo", "--json"], [malformed])
                self.assertEqual(rc, 3)
                self.assertEqual(json.loads(text)["evidence"][0]["status"], "source_failed")
        rc, text = self.cli(["demo", "--json"], [{"items": [], "total_count": 0}])
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(text)["evidence"], [])

    def test_incomplete_matches_remain_usable_with_an_explicit_warning(self):
        response = {"total_count": 1, "items": [{"full_name": "office/item"}], "incomplete_results": True}
        rc, text = self.cli(["demo", "--json"], [response])
        self.assertEqual(rc, 0)
        result = json.loads(text)
        self.assertTrue(result["warnings"])
        self.assertTrue(result["evidence"][0]["raw_ref"]["incomplete_results"])
        self.assertEqual(result["evidence"][0]["locator"], "office/item")

    def test_absent_fields_cannot_turn_into_defaults(self):
        item = github.normalize_repo_item({"full_name": "office/item"})
        for field in ("size_kb", "size_mb", "stars", "default_branch", "fork", "archived"):
            self.assertIsNone(item[field], field)
        self.assertFalse(item["too_small"])
        self.assertNotIn("too_small", github._build_repo_risk_flags(item))
        self.assertEqual(item["license_risk"], "manual_check")
        self.assertIsNone(item["license"])
        with mock.patch.object(github, "inspect_repo_files") as probe:
            github.enrich_repo_items([item], True, False, 1)
        probe.assert_not_called()
        self.assertIn("key_files_error", item)
        real_zero = github.normalize_repo_item({"full_name": "office/item", "size": 0,
                                                "stargazers_count": 0, "fork": False, "archived": False})
        self.assertTrue(real_zero["too_small"])
        self.assertEqual(real_zero["stars"], 0)
        self.assertIs(real_zero["archived"], False)

    def test_unknown_license_is_never_assumed_permissive(self):
        for name in ("LicenseRef-Internal", "Unknown-GPL-ish", "NOASSERTION", "BSD-3-Clause OR GPL-3.0"):
            self.assertEqual(github.classify_license({"spdx_id": name}), (name, "manual_check"))
        self.assertEqual(github.classify_license({"spdx_id": "MIT"}), ("MIT", "permissive"))
        self.assertEqual(github.classify_license({"spdx_id": "GPL-3.0-only"})[1], "copyleft")
        self.assertIsNone(github.classify_license(None)[0])

    def test_push_time_is_labeled_as_such(self):
        rc, text = self.cli(["demo"], [{"total_count": 1, "items": [
            {"full_name": "office/item", "pushed_at": "2026-12-01T10:00:00Z"}]}])
        self.assertEqual(rc, 0)
        self.assertIn("推送", text)
        self.assertIn("2026-12-01", text)
        for fragment in ("提交", "0.0MB", "无许可证", "None"):
            self.assertNotIn(fragment, text)

    def test_readme_of_another_branch_cannot_fill_missing_records(self):
        attempts = []

        def fake(req, timeout):
            attempts.append(req.full_url)
            raise error(404)

        with mock.patch.object(github.urllib.request, "urlopen", side_effect=fake):
            info = github.fetch_raw_readme("office/item", "stable")
        self.assertEqual(info["readme_excerpt"], "")
        self.assertTrue(attempts)
        self.assertTrue(all("/stable/" in u for u in attempts))


class GuideCommands(TestCase):
    def test_no_dangling_advice_and_all_documented_flags_exist(self):
        tools = {}
        for doc in (ROOT / "references").rglob("*.md"):
            text = doc.read_text("utf8")
            self.assertNotRegex(text, r"若脚本支持独立|primitives\.md` 模板 A|output-templates\.md` 附录 B")
            for script, args in re.findall(r"(?:^|`)python (?:<skill_dir>/)?scripts/([\w-]+\.py)\b([^\n`]*)", text, re.M):
                self.assertTrue((ROOT / "scripts" / script).is_file(), script)
                tools.setdefault(script, set()).update(re.findall(r"--[a-z][a-z0-9-]*", args))
        self.assertTrue({"local_verify.py", "lookup_rows.py", "pkg_lookup.py", "url_verify.py"} <= set(tools))
        for script, flags in tools.items():
            with self.subTest(command=script):
                help_text = subprocess.check_output([sys.executable, "-B", "scripts/"+script, "--help"], cwd=ROOT,
                                                    timeout=25).decode("utf8", errors="replace")
                self.assertFalse(flags-set(re.findall(r"--[a-z][a-z0-9-]*", help_text)))

class PackageFacts(TestCase):
    def lookup(self, source, name, version, body, metadata=None):
        from scripts import pkg_lookup as pkgs
        replies = [(body, None, None)]
        if metadata is not None:
            replies.append((metadata, None, None))
        with mock.patch.object(pkgs, "_fetch_json", side_effect=replies), \
                mock.patch.object(pkgs._evidence, "http_get_bytes", side_effect=AssertionError("unexpected fetch")):
            rows, _, _, code = pkgs.lookup_packages([name], source, version=version)
        self.assertEqual(len(rows), 1)
        return code, rows[0]

    def test_missing_identity_or_manually_requested_version_does_not_count(self):
        for eco, name, ver, invalid in (
            ("pypi", "bright-tree", "1.0", [{"info": {}}, {"info": {"name": "bright-tree"}},
                                          {"info": {"version": "1.0"}},
                                          {"info": {"name": "other", "version": "1.0"}},
                                          {"info": {"name": "bright-tree", "version": "2.0"}}]),
            ("go", "example.org/demo", "v1.5.0", [{}, {"Version": "v1.4.9"}, {"Version": 17}]),
            ("crates", "forest", "1.0.0", [{}, {"crate": {"name": "forest"}},
                                           {"crate": {"name": "forest"}, "versions": []},
                                           {"crate": {"name": "other"}, "versions": [{"num": "1.0.0"}]},
                                           {"crate": {"name": "forest"}, "versions": [{"num": "1.1.0"}]}])):
            for item in invalid:
                with self.subTest(source=eco, item=item):
                    code, row = self.lookup(eco, name, ver, item)
                    self.assertEqual(code, 3)
                    self.assertEqual(row["status"], "source_failed")
                    self.assertNotIn("version_exists", row["raw_ref"])
                    self.assertEqual(row["raw_ref"]["requested_version"], ver)

    def test_missing_or_unrelated_pypi_history_does_not_establish_latest(self):
        supplied = {"info": {"name": "Bright.Tree", "version": "1.0"},
                    "urls": [{"upload_time": "2025-06-02T00:00:00Z"}]}
        for metadata in (None, {"info": {"name": "other", "version": "4.0"}, "releases": {"4.0": []}},
                         {"info": {"version": "2.0"}}, {}):
            code, row = self.lookup("pypi", "bright_tree", "1.0", supplied, metadata)
            self.assertEqual(code, 0)
            self.assertEqual(row["version_or_date"], "1.0")
            self.assertIsNone(row["raw_ref"]["latest_version"])
            self.assertFalse(row["raw_ref"]["first_published_at"])
            self.assertIsNone(row["raw_ref"]["release_count"])
            self.assertIn("yanked", row["raw_ref"]["unknown_risk_flags"])

    def test_crate_needs_the_selected_release_and_a_matching_source(self):
        for reply in ({"crate": {"name": "forest", "max_version": "9.0.0"}, "versions": [{"num": "1.0.0"}]},
                      {"crate": {"name": "forest"}, "versions": [{"num": "1.0.0"}]},
                      {"crate": {"name": "forest", "max_version": "1.0.0"},
                       "versions": [{"num": "1.0.0", "crate": "other"}]}):
            self.assertEqual(self.lookup("crates", "forest", None, reply)[0], 3)
        ok = {"crate": {"name": "forest", "max_version": "1.0.0"}, "versions": [{"num": "1.0.0"}]}
        code, row = self.lookup("crates", "forest", None, ok)
        self.assertEqual(code, 0)
        self.assertIsNone(row["raw_ref"]["yanked"])
        self.assertIn("yanked", row["raw_ref"]["unknown_risk_flags"])

    def test_true_positive_py_and_go_with_matching_versions(self):
        code, row = self.lookup("go", "example.org/demo", "v1.5.0", {"Version": "v1.5.0"})
        self.assertEqual((code, row["version_or_date"]), (0, "v1.5.0"))
        code, row = self.lookup("pypi", "Bright_Tree", "2.0", {"info": {"name": "bright.tree",
                              "version": "2.0", "yanked": False}}, {"info": {"name": "Bright-Tree", "version": "3.0"}})
        self.assertEqual(code, 0)
        self.assertEqual(row["raw_ref"]["latest_version"], "3.0")
        self.assertIs(row["raw_ref"]["yanked"], False)

    def test_invalid_go_history_does_not_manufacture_a_single_release(self):
        from scripts import pkg_lookup as pkgs
        primary = ({"Version": "v1.5.0", "Time": "2026-12-01T10:00:00Z"}, 200, {})
        for code, raw in ((200, b""), (200, b"v1.4.0\n"), (206, b"v1.5.0\n"), (200, b"<html>wait</html>")):
            with mock.patch.object(pkgs, "_fetch_json", return_value=primary), \
                    mock.patch.object(pkgs._evidence, "http_get_bytes", return_value=(code, {}, raw, {})):
                row, err = pkgs._lookup_go("example.org/demo", None, 5)
            self.assertIsNone(err)
            self.assertEqual(row["status"], "verified")
            self.assertIsNone(row["raw_ref"]["release_count"])
            self.assertNotIn("single_release", row["risk_flags"])
            self.assertIn("single_release", row["raw_ref"]["unknown_risk_flags"])

    def test_duplicate_and_nonfinite_registry_json_rejected(self):
        from scripts import pkg_lookup as pkgs
        for raw in (b'{"name":"other","name":"forest"}', b'{"foo": NaN}',
                    b'{"info":{"version":"1","version":"2"}}'):
            with mock.patch.object(pkgs, "_fetch_bytes", return_value=(raw, 200, {})):
                with self.assertRaises(ValueError):
                    pkgs._fetch_json("https://example.org")

class ExactVersionEvidence(TestCase):
    def test_do_not_verify_a_pin_from_query_text_or_conflicting_fields(self):
        from scripts.audit_output import EvidenceIndex
        common = dict(evidence_id="pkg:npm:demo@1.0", entity_type="package", source="npm",
                      status="verified", locator="demo@1.0", version_or_date="1.0")
        for updates in (dict(version_or_date=""), dict(version_or_date="1.2"),
                        dict(locator="demo@9.0"), dict(locator="other@1.0"),
                        dict(raw_ref={"version_exists": 0}), dict(raw_ref={"version_exists": "false"}),
                        dict(raw_ref={"ecosystem": "pypi"}), dict(raw_ref={"requested_version": "1.1"})):
            with self.subTest(changes=updates):
                index = EvidenceIndex()
                index.add_record(dict(common, **updates))
                for ecosystem in ("npm", "pypi"):
                    for v in ("1.0", "1.2"):
                        self.assertFalse(index.is_package_verified(ecosystem, "demo", v))

    def test_distinct_identifiers_preserve_case_and_scope(self):
        from scripts.audit_output import EvidenceIndex
        for eco, name, version, alternate in (("go", "example.com/Demo", "v1.2.3", "example.com/demo"),
                                               ("maven", "test:LIB", "2.0.1", "test:lib"),
                                               ("npm", "@team/lib", "3.0", "@other/lib")):
            index = EvidenceIndex()
            index.add_record(dict(evidence_id=f"pkg:{eco}:{name}@{version}", entity_type="package",
                                  source=eco, status="verified", locator=name, version_or_date=version))
            self.assertTrue(index.is_package_verified(eco, name, version))
            self.assertFalse(index.is_package_verified(eco, alternate, version))
        index = EvidenceIndex()
        index.add_record(dict(evidence_id="pkg:pypi:x-test@1.0", entity_type="package", source="pypi",
                              locator="X_Test==1.0", version_or_date="1.0", status="verified"))
        self.assertTrue(index.is_package_verified("pypi", "X.test", "1.0"))

    def test_one_arxiv_revision_does_not_attest_to_another(self):
        from scripts.audit_output import EvidenceIndex
        for suffix in ("", "v1", "v3"):
            identifier = "2501.12345"+suffix
            index = EvidenceIndex()
            index.add_record(dict(evidence_id="paper:arxiv:"+identifier, entity_type="paper", source="arxiv",
                                  locator=identifier, status="verified"))
            self.assertTrue(index.is_arxiv_verified("2501.12345"))
            self.assertTrue(index.is_arxiv_verified(identifier))
            self.assertFalse(index.is_arxiv_verified("2501.12345v2"))

    def test_live_check_does_not_accept_url_substrings_or_other_revisions(self):
        from scripts import audit_output as audit
        for rid, url, ok in (("2501.12345v4", "https://arxiv.org/abs/2501.12345v4", True),
                             ("2501.12345v3", "https://arxiv.org/abs/2501.12345v3", False),
                             ("2501.12345", "https://arxiv.org/abs/2501.12345", False),
                             ("", "https://example.org/?next=2501.12345v4", False),
                             ("", "https://arxiv.org/abs/2501.12345v44", False)):
            runner = mock.Mock()
            runner.query_arxiv.return_value = [dict(id=rid, url=url)]
            with mock.patch.object(audit, "_import_sibling", return_value=runner):
                verdict, _ = audit._live_check_entity({"kind": "arxiv", "entity": "2501.12345v4"})
            self.assertEqual(verdict == "verified", ok)
            self.assertIn("v4", runner.query_arxiv.call_args[0][0])

    def test_the_specific_repository_cannot_be_substituted(self):
        from scripts import audit_output as audit
        with mock.patch.object(github, "fetch_json", return_value={"full_name": "office/news"}):
            with self.assertRaises(ValueError):
                github.inspect_single_repo("office/items", check_files=False, fetch_readme=False)
        module = mock.Mock()
        module.inspect_single_repo.return_value = (1, [{"full_name": "office/news"}])
        with mock.patch.object(audit, "_import_sibling", return_value=module):
            verdict, _ = audit._live_check_entity(dict(kind="repo", entity="office/items"))
        self.assertNotEqual(verdict, "verified")

    def test_the_specific_package_cannot_be_substituted(self):
        from scripts import audit_output as audit
        module = mock.Mock()
        record = dict(entity_type="package", status="verified", source="npm", locator="example",
                      evidence_id="pkg:npm:example@2.0", version_or_date="2.0")
        module.lookup_packages.return_value = ([record], [], [], 0)
        with mock.patch.object(audit, "_import_sibling", return_value=module):
            for name, version, expected in (("example", "2.0", True), ("example", "1.0", False),
                                            ("example2", "2.0", False)):
                verdict, _ = audit._live_check_entity(dict(kind="package", name=name, version=version,
                                                           entity=name, ecosystem="npm"))
                self.assertEqual(verdict == "verified", expected)

    def test_old_style_ids_preserve_category_and_version(self):
        from scripts import audit_output as audit
        for url in ("https://arxiv.org/abs/math.GT/0309136v2", "https://arxiv.org/pdf/math.GT/0309136v2.pdf"):
            self.assertEqual(audit._arxiv_from_url(url), "math.gt/0309136v2")
        for url in ("https://site.example/arxiv.org/abs/2501.12345", "https://arxiv.org/abs/no-such-id"):
            self.assertFalse(audit._arxiv_from_url(url))

    def test_live_mixed_source_failure_is_not_a_negative_doi_finding(self):
        from scripts import audit_output as audit
        module = mock.Mock()
        module.lookup_by_doi.return_value = ([], [("index", "lookup failed")])
        with mock.patch.object(audit, "_import_sibling", return_value=module):
            verdict, _ = audit._live_check_entity(dict(kind="doi", entity="10.1234/unit"))
        self.assertEqual(verdict, "source_failed")

class IdentifierLookup(TestCase):
    def query(self, names, handler):
        from scripts import lookup
        buf = io.StringIO()
        with mock.patch.object(lookup, "fetch", side_effect=handler), \
                mock.patch.object(sys, "argv", ["lookup.py", "--doi", names, "--json"]), redirect_stdout(buf):
            rc = lookup.main()
        return rc, json.loads(buf.getvalue())

    def test_malformed_or_unrelated_work_does_not_validate_an_id(self):
        for reply in ({}, {"message": {"title": ["missing"]}},
                      {"message": {"DOI": "10.1234/another", "title": ["mismatch"]}}):
            def handler(url):
                if "crossref.org" in url:
                    return json.dumps(reply).encode()
                raise error(404)
            status, result = self.query("10.1234/target", handler)
            self.assertEqual(status, 3)
            self.assertEqual(result["doi_checks"][0]["status"], "error")
            self.assertEqual(result["evidence"][0]["status"], "source_failed")
            self.assertEqual(result["results"], [])

    def test_batch_keeps_each_failed_query_and_genuine_match(self):
        def handler(url):
            if "crossref.org" in url:
                if "good" in url:
                    return b'{"message":{"DOI":"10.1234/GOOD","title":["Good paper"]}}'
                if "slow" in url:
                    raise TimeoutError()
            raise error(404)

        status, result = self.query("10.1234/good,10.1234/slow,10.1234/absent", handler)
        self.assertEqual(status, 0)
        checks = {s["query_doi"]: s["status"] for s in result["doi_checks"]}
        self.assertEqual(checks, {"10.1234/good": "found", "10.1234/absent": "not_found", "10.1234/slow": "error"})
        known = {row["locator"].lower(): row["status"] for row in result["evidence"]}
        self.assertEqual(known["10.1234/good"], "verified")
        self.assertEqual(known["10.1234/absent"], "not_found")
        self.assertEqual(known["10.1234/slow"], "source_failed")

class InlineInstallExamples(TestCase):
    def test_markdown_and_punctuation_terminate_inline_install_commands(self):
        from scripts.audit_output import _extract_install_packages
        for text, name, version in [
            ("运行 `pip install Demo_Pkg==1.0rc2`。", "Demo_Pkg", "1.0rc2"),
            ("Use `npm i @org/demo@1.2.3` and then restart.", "@org/demo", "1.2.3"),
            ("请执行 cargo add lib@2.3.0，然后执行构建。", "lib", "2.3.0"),
            ("运行 `go get example.org/X@v1.2.3` 再构建。", "example.org/X", "v1.2.3"),
            ("Check pip install x==1.0.", "x", "1.0"),
            ("执行 `pip install 'x[fast]==2.0+cuda'`。", "x", "2.0+cuda"),
        ]:
            with self.subTest(text=text):
                data = _extract_install_packages(text)
                self.assertEqual([(v["name"], v["version"]) for v in data], [(name, version)])
        both = _extract_install_packages("`pip install a==1.2.3` 和 `pip install b==2.0`")
        self.assertEqual([v["name"] for v in both], ["a", "b"])

"""audit_output.py 零网络 Mock 单元测试（覆盖 R01-R08、L1-L3、--live-check、R07、脱敏与退出码）。"""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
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
import audit_output  # noqa: E402
import github_lookup  # noqa: E402
import lookup  # noqa: E402
import pkg_lookup  # noqa: E402
import url_verify  # noqa: E402

REQUIRED_TOP_KEYS = frozenset(
    {
        "schema_version",
        "tool",
        "generated_at",
        "level",
        "passed",
        "exit_code",
        "summary",
        "findings",
    }
)
REQUIRED_SUMMARY_KEYS = frozenset(
    {
        "error_count",
        "warn_count",
        "evidence_loaded",
        "live_checked",
        "live_failed",
        "live_cap_reached",
    }
)
REQUIRED_FINDING_KEYS = frozenset(
    {
        "rule_id",
        "severity",
        "line",
        "snippet",
        "entity",
        "status",
        "message",
        "fix_hint",
    }
)


def _make_envelope(
    evidence: list[dict],
    *,
    tool: str = "lookup",
    exit_code: int = 0,
    ok: list[str] | None = None,
    failed: list[list[str]] | None = None,
) -> dict:
    return _evidence.build_envelope(
        tool=tool,
        exit_code=exit_code,
        evidence=evidence,
        wanted_sources=list(ok or ["crossref"]),
        ok_sources=list(ok if ok is not None else ["crossref"]),
        failed_sources=list(failed or []),
    )


def _paper_ev(
    doi: str = "10.1145/1234567",
    *,
    title: str = "Sample Paper",
    excerpt: str = "",
    evidence_scope: str = "metadata",
    status: str = "verified",
    source: str = "crossref",
) -> dict:
    return _evidence.make_evidence_record(
        evidence_id=f"paper:doi:{_evidence.normalize_doi(doi)}",
        entity_type="paper",
        locator=doi,
        canonical_url=f"https://doi.org/{_evidence.normalize_doi(doi)}",
        status=status,
        source=source,
        title=title,
        version_or_date="2025",
        excerpt=excerpt,
        evidence_scope=evidence_scope,
    )


def _repo_ev(full_name: str = "owner/demo", status: str = "verified") -> dict:
    return _evidence.make_evidence_record(
        evidence_id=f"repo:github:{full_name.lower()}",
        entity_type="repo",
        locator=full_name,
        canonical_url=f"https://github.com/{full_name}",
        status=status,
        source="github",
        title=full_name,
        version_or_date="2026-01-01",
        excerpt="demo repo",
        evidence_scope="metadata",
    )


def _pkg_ev(eco: str, name: str, version: str = "2.10.0", status: str = "verified") -> dict:
    return _evidence.make_evidence_record(
        evidence_id=f"pkg:{eco}:{name}@{version}",
        entity_type="package",
        locator=f"{name}@{version}",
        canonical_url=f"https://pypi.org/project/{name}/{version}/",
        status=status,
        source=eco,
        title=name,
        version_or_date=version,
        excerpt="pkg desc",
        evidence_scope="metadata",
        raw_ref={"ecosystem": eco, "latest_version": version, "requested_version": version},
    )


def _url_ev(url: str, *, excerpt: str = "", scope: str = "excerpt", status: str = "verified") -> dict:
    return _evidence.make_evidence_record(
        evidence_id=f"url:{_evidence.sha1_short(url, 12)}",
        entity_type="url",
        locator=url,
        canonical_url=url,
        status=status,
        source="http",
        title="Docs",
        version_or_date="",
        excerpt=excerpt,
        evidence_scope=scope,
    )


class TestAuditOutputRules(unittest.TestCase):
    """验证 R01-R08 正例、豁免反例及 L1/L2/L3 严重度升降。"""

    def _coverage_footer(self) -> str:
        return "\n\n## 覆盖说明\n本轮已检索 crossref 与 github，核验日期 2026-12-26。\n"

    def _audit(
        self,
        draft: str,
        *,
        envelopes: list[dict] | None = None,
        level: str = "L3",
        workspace: str | None = None,
        live_check: bool = False,
        max_live: int = 10,
    ) -> dict:
        idx = audit_output.EvidenceIndex()
        for env in envelopes or []:
            idx.add_payload(env)
        idx.finalize_source_status()
        return audit_output.audit_draft(
            draft,
            evidence_index=idx,
            workspace=workspace,
            level=level,
            live_check=live_check,
            max_live=max_live,
        )

    def _findings_by_rule(self, report: dict, rule_id: str) -> list[dict]:
        return [f for f in report["findings"] if f["rule_id"] == rule_id]

    # --- R01 ---
    def test_r01_unregistered_entities_and_no_double_count(self):
        draft = (
            "参考 https://doi.org/10.9999/fake.doi.2025 与 https://github.com/evil/fake-repo。\n"
            "另见 arXiv:2401.12345 和 https://docs.real-site.dev/guide。\n"
            "```bash\n"
            "pip install fake-pkg==1.2.3\n"
            "npm i @scope/bad-pkg@2.0.0\n"
            "cargo add bad-crate\n"
            "go get github.com/foo/bar@v1.0.0\n"
            "mvn dependency:get -Dartifact=org.fake:bad-lib:1.0.0\n"
            "```\n"
            + self._coverage_footer()
        )
        report = self._audit(draft, level="L3")
        r01 = self._findings_by_rule(report, "R01")
        entities = [f["entity"] for f in r01]

        # DOI URL 和 GitHub URL 各只计 1 次，不能同时作为 url 再报一次
        self.assertEqual(entities.count("10.9999/fake.doi.2025"), 1)
        self.assertEqual(entities.count("evil/fake-repo"), 1)
        self.assertIn("2401.12345", entities)
        self.assertIn("https://docs.real-site.dev/guide", entities)
        self.assertIn("pypi:fake-pkg==1.2.3", entities)
        self.assertIn("npm:@scope/bad-pkg@2.0.0", entities)
        self.assertIn("crates:bad-crate", entities)
        self.assertIn("go:github.com/foo/bar@v1.0.0", entities)
        self.assertIn("maven:org.fake:bad-lib:1.0.0", entities)
        self.assertNotIn("https://doi.org/10.9999/fake.doi.2025", entities)
        self.assertNotIn("https://github.com/evil/fake-repo", entities)
        self.assertTrue(all(f["severity"] == "error" for f in r01))
        self.assertEqual(report["exit_code"], 1)

    def test_r01_verified_and_exemptions_pass(self):
        env = _make_envelope(
            [
                _paper_ev("10.1145/1234567"),
                _repo_ev("XXiaer/source-first"),
                _pkg_ev("pypi", "pydantic", "2.10.0"),
                _url_ev("https://docs.pydantic.dev/latest"),
            ]
        )
        draft = (
            "已核验文献：https://doi.org/10.1145/1234567 与仓库 https://github.com/xxiaer/source-first 。\n"
            "文档地址：https://docs.pydantic.dev/latest/ 。\n"
            "安装命令：`pip install pydantic==2.10.0`\n"
            "示例豁免：https://example.com/demo http://localhost:8000 http://127.0.0.1:9000\n"
            "占位符：https://api.service.io/v1?token=YOUR_TOKEN\n"
            "模板：`https://pypi.org/pypi/<pkg>/json`\n"
            "明确未核验：10.5555/unverified.001 [未核验/检索失败]\n"
            "示例仓库：https://github.com/demo/placeholder （示例）\n"
            "```bash\n"
            "curl https://api.vendor.com/<resource_id>\n"
            "```\n"
            + self._coverage_footer()
        )
        report = self._audit(draft, envelopes=[env], level="L3")
        self.assertEqual(self._findings_by_rule(report, "R01"), [])
        self.assertEqual(report["exit_code"], 0)
        self.assertTrue(report["passed"])

    # --- R02 ---
    def test_r02_mismatch_and_cluster_warn(self):
        draft = (
            "结论见相关工作 [1][2][3][4]，另有悬空引用 [5]。\n\n"
            "## 参考文献\n"
            "[1] Paper A.\n"
            "[2] Paper B.\n"
            "[3] Paper C.\n"
            "[4] Paper D.\n"
            "[6] Unused Paper.\n"
            + self._coverage_footer()
        )
        report = self._audit(draft, level="L3")
        r02 = self._findings_by_rule(report, "R02")
        statuses = {(f["entity"], f["status"], f["severity"]) for f in r02}
        self.assertIn(("[5]", "dangling_citation", "error"), statuses)
        self.assertIn(("[6]", "unused_reference", "error"), statuses)
        self.assertTrue(any(f["status"] == "clustered_citations" and f["severity"] == "warn" for f in r02))

    def test_r02_exempts_checkbox_code_and_links(self):
        draft = (
            "- [ ] 待办事项\n"
            "- [x] 已完成事项\n"
            "数组下标示例 `arr[0]` 和 [说明文档](https://example.com/doc) 不算引用。\n"
            "```python\n"
            "x = items[9]\n"
            "```\n"
            "正文正式引用 [1]。\n\n"
            "## References\n"
            "[1] Valid Ref.\n"
            + self._coverage_footer()
        )
        report = self._audit(draft, level="L3")
        self.assertEqual(self._findings_by_rule(report, "R02"), [])

    # --- R03 ---
    def test_r03_vague_authority_positive_and_exemptions(self):
        draft = (
            "研究表明该方法效果很好。\n"
            "不要写“研究表明”，也不要在反引号里写 `权威数据显示`。\n"
            "研究表明该方法有效 [1]。\n"
            "据统计该结论来自《2025年开发者报告》。\n"
            "```text\n"
            "studies show something inside code fence\n"
            "```\n"
            + self._coverage_footer()
        )
        report = self._audit(draft, level="L3")
        r03 = self._findings_by_rule(report, "R03")
        self.assertEqual(len(r03), 1)
        self.assertEqual(r03[0]["line"], 1)
        self.assertEqual(r03[0]["entity"], "研究表明")
        self.assertEqual(r03[0]["severity"], "error")

    # --- R04 ---
    def test_r04_quant_untraced_and_not_in_excerpt(self):
        env = _make_envelope(
            [
                _paper_ev(
                    "10.1145/2222222",
                    excerpt="Our method achieves 78.4% accuracy on the benchmark dataset.",
                    evidence_scope="abstract",
                )
            ]
        )
        draft = (
            "该方案整体准确率提升 35.2%。\n"
            "实验报告 F1 达到 91.5% [1]。\n"
            "论文摘要实测准确率 78.4% [1]。\n"
            "粗估改造工作量约 2 倍 [推断/建议]。\n"
            "版本: v2.0.0\n"
            "日期: 2026-12-26\n"
            "| 维度 | 说明 |\n"
            "| --- | --- |\n"
            "| 端口 | 8080 |\n\n"
            "## 参考文献\n"
            "[1] https://doi.org/10.1145/2222222\n"
            + self._coverage_footer()
        )
        report = self._audit(draft, envelopes=[env], level="L3")
        r04 = self._findings_by_rule(report, "R04")
        statuses = [(f["line"], f["status"], f["severity"]) for f in r04]
        self.assertIn((1, "untraced_number", "warn"), statuses)
        self.assertIn((2, "number_not_in_excerpt", "warn"), statuses)
        # 第 3 行 78.4% 在 excerpt 中，第 4 行带估计词与 [推断/建议]，均不应报警
        self.assertFalse(any(ln in (3, 4, 5, 6, 9) for ln, _, _ in statuses))

    # --- R05 ---
    def test_r05_negative_claim_with_source_failed(self):
        failed_env = _make_envelope(
            [
                _paper_ev(
                    "10.1145/3333333",
                    status="source_failed",
                    source="crossref",
                )
            ],
            exit_code=3,
            ok=[],
            failed=[["crossref", "timeout"]],
        )
        bad_draft = "当前该方向属于研究空白，没有相关研究。\n" + self._coverage_footer()
        rep_bad = self._audit(bad_draft, envelopes=[failed_env], level="L3")
        r05_bad = self._findings_by_rule(rep_bad, "R05")
        self.assertGreaterEqual(len(r05_bad), 1)
        self.assertTrue(all(f["severity"] == "error" for f in r05_bad))

        # 豁免：同句注明本轮未完成检索/因限流
        ok_draft = "因限流本轮未完成检索，暂不能判断是否为研究空白。\n" + self._coverage_footer()
        rep_ok = self._audit(ok_draft, envelopes=[failed_env], level="L3")
        self.assertEqual(self._findings_by_rule(rep_ok, "R05"), [])

    # --- R06 ---
    def test_r06_missing_coverage_and_zh_review(self):
        draft_no_cov = "这是一份中文文献综述，讨论大语言模型对齐方法。\n"
        rep = self._audit(draft_no_cov, level="L3")
        r06 = self._findings_by_rule(rep, "R06")
        statuses = {f["status"] for f in r06}
        self.assertIn("missing_coverage", statuses)
        self.assertIn("missing_zh_db_disclosure", statuses)

        # 合规版本：有覆盖说明且列出检索源和中文订阅库说明
        draft_ok = (
            "这是一份中文文献综述。\n\n"
            "## 覆盖说明\n"
            "已检索 crossref、openalex；未检索知网/万方等中文订阅库。\n"
        )
        rep_ok = self._audit(draft_ok, level="L3")
        self.assertEqual(self._findings_by_rule(rep_ok, "R06"), [])

    # --- R07 ---
    def test_r07_local_verify_with_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "src").mkdir()
            (ws / "src" / "real.py").write_text("def hello():\n    return 1\n", encoding="utf-8")
            draft = (
                "已存在文件：`src/real.py` 与符号 `src/real.py::hello`。\n"
                "缺失文件：`src/missing.py`。\n"
                "拟新建文件：`src/planned.py`（拟新建）。\n"
                "越界引用：`../outside.txt`。\n"
                + self._coverage_footer()
            )
            rep = self._audit(draft, workspace=str(ws), level="L3")
            r07 = self._findings_by_rule(rep, "R07")
            entities = {f["entity"] for f in r07}
            self.assertIn("src/missing.py", entities)
            self.assertIn("../outside.txt", entities)
            self.assertNotIn("src/real.py", entities)
            self.assertNotIn("src/planned.py", entities)
            self.assertTrue(all(f["severity"] == "error" for f in r07))

    # --- R08 ---
    def test_r08_fake_metrics_forbidden_claims_and_secret_redaction(self):
        fake_ghp = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1L2"
        fake_sk = "sk-" + "z9Y8x7W6v5U4t3S2r1Q0p9O8"
        draft = (
            "该选题查重相似度 12.5%。\n"
            "已检索知网并整理了结果。\n"
            "已调用 Gitee API 获取仓库列表。\n"
            f"调试令牌：{fake_ghp} 以及 {fake_sk}\n"
            "豁免：本报告无法给出相似度百分比，未检索知网，也未调用 Gitee API。\n"
            + self._coverage_footer()
        )
        rep = self._audit(draft, level="L3")
        r08 = self._findings_by_rule(rep, "R08")
        statuses = [f["status"] for f in r08]
        self.assertEqual(statuses.count("fake_similarity_metric"), 1)
        self.assertEqual(statuses.count("forbidden_source_claim"), 2)
        self.assertEqual(statuses.count("secret_leak"), 2)

        # 确保完整明文密钥绝不出现在任何序列化 JSON 输出中
        raw_json = json.dumps(rep, ensure_ascii=False)
        self.assertNotIn(fake_ghp, raw_json)
        self.assertNotIn(fake_sk, raw_json)

    # --- L1 / L2 / L3 严重度升降 ---
    def test_severity_levels_l1_l2_l3(self):
        draft = (
            "研究表明结果显著提升 20%。\n"
            "参见不存在文献 10.9999/fake.001 [9]。\n"
            "相似度 15%。\n\n"
            "## 参考文献\n"
            "[1] Only One.\n"
        )
        rep_l1 = self._audit(draft, level="L1")
        rep_l2 = self._audit(draft, level="L2")
        rep_l3 = self._audit(draft, level="L3")

        def _sev_map(rep: dict) -> dict[str, set[str]]:
            out: dict[str, set[str]] = {}
            for f in rep["findings"]:
                out.setdefault(f["rule_id"], set()).add(f["severity"])
            return out

        m1, m2, m3 = _sev_map(rep_l1), _sev_map(rep_l2), _sev_map(rep_l3)
        # L1: R01/R08 为 warn；R02/R03/R04/R06 关闭；整体 PASS (exit_code=0)
        self.assertEqual(m1.get("R01"), {"warn"})
        self.assertEqual(m1.get("R08"), {"warn"})
        for off_rule in ("R02", "R03", "R04", "R06"):
            self.assertNotIn(off_rule, m1)
        self.assertEqual(rep_l1["exit_code"], 0)
        self.assertTrue(rep_l1["passed"])

        # L2: R01/R08 error；R02/R03/R04/R06 warn
        self.assertEqual(m2.get("R01"), {"error"})
        self.assertEqual(m2.get("R08"), {"error"})
        self.assertEqual(m2.get("R02"), {"warn"})
        self.assertEqual(m2.get("R03"), {"warn"})
        self.assertEqual(m2.get("R04"), {"warn"})
        self.assertEqual(m2.get("R06"), {"warn"})
        self.assertEqual(rep_l2["exit_code"], 1)

        # L3: R01/R02/R03/R06/R08 error；R04 warn
        self.assertEqual(m3.get("R01"), {"error"})
        self.assertEqual(m3.get("R02"), {"error"})
        self.assertEqual(m3.get("R03"), {"error"})
        self.assertEqual(m3.get("R04"), {"warn"})
        self.assertEqual(m3.get("R06"), {"error"})
        self.assertEqual(m3.get("R08"), {"error"})
        self.assertEqual(rep_l3["exit_code"], 1)


class TestAuditOutputLiveCheckAndCLI(unittest.TestCase):
    """验证 --live-check 复核/熔断/EXIT 3、JSON schema 与 CLI stdin/退出码 0/1/2/3。"""

    def _coverage_footer(self) -> str:
        return "\n\n## 覆盖说明\n已检索 crossref。\n"

    def test_live_check_verified_passes(self):
        draft = (
            "参考 10.1145/9999999 、https://github.com/octocat/hello-world 、"
            "https://valid.docs.dev/page 和 `pip install requests==2.32.3`。\n"
            + self._coverage_footer()
        )
        with (
            mock.patch.object(lookup, "lookup_by_doi", return_value=([{"title": "Real"}], [])),
            mock.patch.object(github_lookup, "inspect_single_repo", return_value=(1, [{"full_name": "octocat/hello-world"}])),
            mock.patch.object(url_verify, "verify_urls", return_value=([_url_ev("https://valid.docs.dev/page")], ["http"], [], 0)),
            mock.patch.object(pkg_lookup, "lookup_packages", return_value=([_pkg_ev("pypi", "requests", "2.32.3")], ["pypi"], [], 0)),
        ):
            rep = audit_output.audit_draft(draft, level="L3", live_check=True, max_live=10)

        self.assertEqual(rep["exit_code"], 0)
        self.assertTrue(rep["passed"])
        self.assertEqual(rep["summary"]["live_checked"], 4)
        self.assertEqual(rep["summary"]["live_failed"], 0)
        self.assertFalse(rep["summary"]["live_cap_reached"])
        self.assertEqual(rep["findings"], [])

    def test_live_check_fake_doi_fails(self):
        draft = "参见假论文 10.9999/not-real.2025。\n" + self._coverage_footer()
        with mock.patch.object(lookup, "lookup_by_doi", return_value=([], [])):
            rep = audit_output.audit_draft(draft, level="L3", live_check=True, max_live=5)

        self.assertEqual(rep["exit_code"], 1)
        self.assertFalse(rep["passed"])
        self.assertEqual(rep["summary"]["live_checked"], 1)
        self.assertEqual(rep["summary"]["live_failed"], 0)
        self.assertEqual(rep["findings"][0]["status"], "not_found")
        self.assertEqual(rep["findings"][0]["severity"], "error")

    def test_live_check_max_live_cap(self):
        draft = (
            "DOI 10.1145/1000001 与 10.1145/1000002 与 10.1145/1000003。\n"
            + self._coverage_footer()
        )
        with mock.patch.object(lookup, "lookup_by_doi", return_value=([{"title": "OK"}], [])) as m_doi:
            rep = audit_output.audit_draft(draft, level="L3", live_check=True, max_live=2)

        self.assertEqual(m_doi.call_count, 2)
        self.assertEqual(rep["summary"]["live_checked"], 2)
        self.assertTrue(rep["summary"]["live_cap_reached"])
        self.assertEqual(rep["exit_code"], 1)
        self.assertEqual(len(rep["findings"]), 1)
        self.assertEqual(rep["findings"][0]["entity"], "10.1145/1000003")

    def test_live_check_all_sources_failed_returns_exit_3(self):
        draft = "未登记论文 10.1145/7777777 与仓库 https://github.com/a/b。\n" + self._coverage_footer()
        with (
            mock.patch.object(
                lookup,
                "lookup_by_doi",
                return_value=([], [("crossref", "timeout"), ("openalex", "timeout")]),
            ),
            mock.patch.object(
                github_lookup,
                "inspect_single_repo",
                side_effect=RuntimeError("network down"),
            ),
        ):
            rep = audit_output.audit_draft(draft, level="L3", live_check=True, max_live=5)

        self.assertEqual(rep["exit_code"], 3)
        self.assertFalse(rep["passed"])
        self.assertEqual(rep["summary"]["live_checked"], 2)
        self.assertEqual(rep["summary"]["live_failed"], 2)

    def test_cli_stdin_json_schema_and_exit_codes(self):
        valid_draft = "简洁正文内容。\n\n## 覆盖说明\n已核验本地文件。\n"
        out_buf = io.StringIO()
        with (
            mock.patch.object(sys, "stdin", io.StringIO(valid_draft)),
            redirect_stdout(out_buf),
        ):
            rc = audit_output.main(["--draft", "-", "--level", "L3", "--json"])

        self.assertEqual(rc, 0)
        payload = json.loads(out_buf.getvalue())
        self.assertTrue(REQUIRED_TOP_KEYS.issubset(payload.keys()))
        self.assertEqual(payload["schema_version"], "2.0")
        self.assertEqual(payload["tool"], "audit_output")
        self.assertEqual(payload["exit_code"], 0)
        self.assertTrue(payload["passed"])
        self.assertTrue(REQUIRED_SUMMARY_KEYS.issubset(payload["summary"].keys()))

        # 参数错：草稿不存在 -> EXIT 2
        err_buf = io.StringIO()
        with redirect_stdout(err_buf):
            rc2 = audit_output.main(["--draft", "/definitely/missing/draft.md", "--json"])
        self.assertEqual(rc2, 2)
        self.assertEqual(json.loads(err_buf.getvalue())["exit_code"], 2)

        # 参数错：--max-live 越界 -> EXIT 2
        err_buf2 = io.StringIO()
        with redirect_stdout(err_buf2):
            rc3 = audit_output.main(["--draft", "-", "--max-live", "99", "--json"])
        self.assertEqual(rc3, 2)

        # 参数错：非法 JSON 证据文件 -> EXIT 2
        with tempfile.TemporaryDirectory() as tmp:
            bad_ev = Path(tmp) / "bad.json"
            bad_ev.write_text("{not valid json", encoding="utf-8")
            ev_err_buf = io.StringIO()
            with (
                mock.patch.object(sys, "stdin", io.StringIO(valid_draft)),
                redirect_stdout(ev_err_buf),
            ):
                rc4 = audit_output.main(["--draft", "-", "--evidence", str(bad_ev), "--json"])
            self.assertEqual(rc4, 2)

    def test_finding_schema_completeness(self):
        draft = "参见 10.9999/schema.check。\n" + self._coverage_footer()
        rep = audit_output.audit_draft(draft, level="L3")
        self.assertGreaterEqual(len(rep["findings"]), 1)
        for f in rep["findings"]:
            self.assertTrue(REQUIRED_FINDING_KEYS.issubset(f.keys()))


if __name__ == "__main__":
    unittest.main()

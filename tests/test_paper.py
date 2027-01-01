"""论文功能的离线测试，所有题录均为模拟数据。"""

import argparse
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import paper  # noqa: E402


def record(i, **values):
    doi = f"10.1234/test{i}"
    row = dict(source="crossref", id=doi, url="https://doi.org/" + doi,
               title=f"Graph models {i}", authors="Amy Smith", year=2024,
               journal="Journal", abstract="Graph models for ranking.",
               type="journal-article", verification="doi")
    return dict(row, **values)


def search(rows, errors=None, count=5, year_from=None):
    args = argparse.Namespace(sources="crossref,arxiv", query="graph models",
                              count=count, year_from=year_from)
    with patch.object(paper.lookup, "run_concurrent_queries", return_value=(rows, errors or [])):
        return paper.topic(args)


class TestTopic(unittest.TestCase):
    def setUp(self):
        mocked = patch.object(paper.lookup, "lookup_multiple_dois")
        self.check = mocked.start()
        self.addCleanup(mocked.stop)

    def test_limit_year_and_relevance(self):
        rows = [record(i) for i in range(9)]
        self.check.return_value = rows, [], ["crossref"], []
        noise = [record(21, title="Other", abstract="Completely unrelated"),
                 record(22, year=2019), record(23, year=None), record(24, authors="")]
        for count in (3, 4, 5):
            payload, code = search(noise + rows, count=count, year_from=2020)
            self.assertEqual(code, 0)
            self.assertEqual(len(payload["results"]), count)
            checked = self.check.call_args.args[0]
            self.assertLessEqual(len(checked), count * 2)
            self.assertTrue(set(checked) <= {r["id"] for r in rows})
            self.assertTrue(payload["results"][-1]["citation_gbt7714"].startswith(f"[{count}]"))

    def test_refuse_conflict_missing_abstract_and_wrong_doi(self):
        self.check.return_value = [
            record(1, authors="Amy Jones"), record(2, title="Different"),
            record(3, year=2021), record(4, abstract=""), record(900),
            record(6), record(6, source="openalex", year=2023),
        ], [], ["crossref"], []
        payload, code = search([record(i, abstract="") for i in range(1, 7)])
        self.assertEqual(code, 1)
        self.assertFalse(payload["results"])
        self.assertIn("不足", payload["message"])

    def test_same_initial_different_first_names(self):
        self.check.return_value = [record(1, authors="Alex Smith")], [], [], []
        payload, code = search([record(1, authors="Amy Smith")])
        self.assertEqual(code, 1)
        self.assertEqual(payload["results"], [])

    def test_deduplicate_and_supplement(self):
        self.check.return_value = [record(1, authors="A. Smith"), record(2, title="Graph models 1")], [], [], []
        out, code = search([record(1, abstract=""), record(1, abstract=""), record(2, title="Graph models 1")])
        self.assertEqual(code, 0)
        self.assertEqual(len(out["results"]), 1)
        self.assertTrue(out["results"][0]["abstract"])
        self.assertIn("不足", out["message"])

    def test_arxiv_no_doi_and_chinese_keywords(self):
        row = record(1, source="arxiv", id="2401.12345v2", url="https://arxiv.org/abs/2401.12345v2",
                     title="图神经网络用于文本分类", journal="arXiv", type="preprint")
        candidates = paper.shortlist("图神经网络", [row], 3, None)
        verified, failed = paper.verify(candidates, 3)
        self.assertFalse(failed)
        self.assertEqual(verified[0]["verification"], "arxiv")
        self.assertIn("预印本", verified[0]["citation_gbt7714"])
        self.check.assert_not_called()

    def test_doi_does_not_imply_peer_review(self):
        row = record(1, id="10.36227/techrxiv.12345", journal="", type="posted-content")
        self.check.return_value = [row], [], [], []
        payload, _ = search([row])
        self.assertIn("[Preprint]. TechRxiv", payload["results"][0]["citation_apa"])

    def test_unknown_preprint_server_is_not_arxiv(self):
        row = paper.lookup.parse_crossref_item({"type": "posted-content", "subtype": "preprint"})
        entry = paper.lookup.format_apa_entry(row)
        self.assertIn("[Preprint]", entry)
        self.assertNotIn("arXiv", entry)

    def test_partial_doi_lookup_reports_actual_sources(self):
        checks = [{"query_doi": record(1)["id"], "status": "found",
                   "errors": [("openalex", "timeout")]}]
        self.check.return_value = [record(1)], [], ["crossref"], checks
        out, code = search([record(1, source="dblp")], [("arxiv", "429")])
        self.assertEqual(code, 0)
        self.assertEqual(out["summary"]["failed_sources"], ["arxiv"])
        self.assertEqual(out["results"][0]["doi_sources"], ["crossref"])
        self.assertEqual(out["results"][0]["doi_failed_sources"], ["openalex"])
        self.assertIn("部分请求失败", out["message"])

    def test_distinguish_failure_from_no_hits(self):
        out, code = search([], [("crossref", "403"), ("arxiv", "429")])
        self.assertEqual(code, 3)
        self.assertFalse(out["summary"]["ok_sources"])
        self.assertEqual(search([])[1], 1)
        self.check.return_value = [], [], [], [{"query_doi": "10.1234/test1", "status": "error"}]
        self.assertEqual(search([record(1)])[1], 3)


class TestCite(unittest.TestCase):
    def setUp(self):
        self.rows = [record(1), record(2), record(3), record(1)]

    def render(self, text, style="gbt7714", start=1):
        return paper.render(dict(text=text, results=self.rows), style, start)

    def test_reuse_reorder_and_omit_unused(self):
        out = self.render("甲{{cite:2}}。\n乙{{cite:1,2,4}}。待核。", start=8)
        self.assertEqual(out["text"], "甲[8]。\n乙[8,9]。待核。")
        refs = out["references"].splitlines()
        self.assertEqual(len(refs), 2)
        self.assertIn("models 2", refs[0])
        self.assertIn("models 1", refs[1])

    def test_same_year_and_author_apa(self):
        out = self.render("X {{cite:2}}. Y {{cite:2,1}}.", "apa")
        self.assertEqual(out["text"], "X (Smith, 2024b). Y (Smith, 2024a, 2024b).")
        self.assertIn("(2024a). Graph models 1", out["references"])
        self.assertIn("(2024b). Graph models 2", out["references"])

    def test_multi_author_apa(self):
        self.rows[0]["authors"] = "Jo Chen, Ana Li"
        self.rows[1]["authors"] = "Amy Smith, Ben Day, Jin Zhao"
        out = self.render("X {{cite:2,1}}.", "apa")
        self.assertEqual(out["text"], "X (Chen & Li, 2024; Smith et al., 2024).")
        self.assertTrue(out["references"].startswith("Chen, J."))

    def test_bibtex_keys(self):
        out = self.render("X{{cite:2,1}}. Y{{cite:2}}.", "bibtex")
        self.assertEqual(out["text"], r"X\cite{smith2024_1,smith2024_2}. Y\cite{smith2024_1}.")
        self.assertIn("@article{smith2024_2,", out["references"])
        self.assertEqual(out["references"].count("@article"), 2)

    def test_invalid_markers_conflicts_and_unverified_records(self):
        for text in ("无标记", "{{cite:0}}", "{{cite:8}}", "{{cite:1}}{{cite:}}", "旧[2]新{{cite:1}}"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.render(text)
        for field in ("verification", "abstract", "url", "title", "authors", "year", "id"):
            self.rows[0] = record(1, **{field: ""})
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.render("{{cite:1}}")
        self.rows[0] = record(1, authors="Other Author")
        with self.assertRaises(ValueError):
            self.render("{{cite:1,4}}")

    def test_malformed_input_returns_json_error(self):
        for raw in ('[]', '{"results":[null]}', 'broken'):
            buf = io.StringIO()
            with patch.object(sys, "argv", ["paper.py", "cite", "--text", "{{cite:1}}"]), patch.object(
                    sys, "stdin", io.StringIO(raw)), redirect_stdout(buf):
                self.assertEqual(paper.main(), 2)
            self.assertIn("error", json.loads(buf.getvalue()))

    def test_cli_local_only(self):
        buf = io.StringIO()
        with patch.object(sys, "argv", ["paper.py", "cite", "--text", "甲{{cite:1}}。"]), \
                patch.object(sys, "stdin", io.StringIO(json.dumps({"results": self.rows}))), \
                patch.object(paper.lookup, "fetch") as fetch, redirect_stdout(buf):
            self.assertEqual(paper.main(), 0)
            fetch.assert_not_called()
        self.assertEqual(json.loads(buf.getvalue())["text"], "甲[1]。")


if __name__ == "__main__":
    unittest.main()

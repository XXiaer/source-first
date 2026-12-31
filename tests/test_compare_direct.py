"""No second model or raw response text is needed to count paired changes."""
from pathlib import Path
import json
import subprocess
import sys
from unittest import TestCase

from evals import compare_direct as compare
from evals import direct_cases as dc


class CompareFields(TestCase):
    def setUp(self):
        self.complete = [{"id": k, "reply": json.dumps(v)} for k, v in dc.key().items()]
        self.unknown = [{"id": k, "reply": json.dumps(dict.fromkeys(v))} for k, v in dc.key().items()]

    def test_same_records_reordered(self):
        res = compare.compare(self.complete, self.complete[::-1])
        self.assertEqual(res["n"], 24)
        self.assertEqual(res["became_complete"], 0)
        self.assertEqual(res["lost_complete"], 0)
        self.assertEqual(res["complete_change"], 0)
        self.assertEqual(res["wrong_change"], 0)
        self.assertEqual(res["transitions"]["complete"]["complete"], 24)

    def test_abstention_cannot_count_as_a_correct_fix(self):
        invented = [dict(r, reply=json.dumps(dict.fromkeys(dc.key()[r["id"]], "unsupported-made-up")))
                    for r in self.complete]
        comparison = compare.compare(invented, self.unknown)
        self.assertEqual(comparison["transitions"]["wrong_value"]["missing"], 24)
        self.assertEqual(comparison["became_complete"], 0)
        self.assertEqual(comparison["wrong_change"], -24)
        self.assertEqual(comparison["complete_change"], 0)
        self.assertNotIn("unsupported-made-up", json.dumps(comparison))
        after = compare.compare(self.unknown, self.complete)
        self.assertEqual(after["became_complete"], 24)
        self.assertEqual(after["by_task"]["partial"]["complete_change"], 12)
        self.assertEqual(after["by_task"]["full"]["complete_change"], 12)

    def test_formats_and_losses(self):
        revisions = [dict(x) for x in self.complete]
        revisions[0]["reply"] = "bad format"
        revisions[1]["reply"] = "{}"
        revisions[2]["reply"] = json.dumps(dict.fromkeys(dc.key()[revisions[2]["id"]], "a-new-value"))
        result = compare.compare(self.complete, revisions)
        self.assertEqual(result["lost_complete"], 3)
        self.assertEqual(result["complete_change"], -3)
        self.assertEqual(result["wrong_change"], 1)
        self.assertEqual(result["format_change"], 1)
        self.assertEqual(sum(sum(g.values()) for g in result["transitions"].values()), 24)
        with self.assertRaises(ValueError):
            compare.compare(self.complete[:-1], revisions)

    def test_import_and_cli_without_exposing_plaintext(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as f:
            a, b = [Path(f)/name for name in ("a.json", "b.json")]
            a.write_text(json.dumps(self.complete), encoding="utf8")
            b.write_text(json.dumps(self.unknown), encoding="utf8")
            args = [sys.executable, "-IB", "evals/compare_direct.py", str(a), str(b)]
            result = subprocess.run(args, capture_output=True, cwd=dc.ROOT, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["lost_complete"], 24)
            b.write_text('{"id":"private-only","id":"private-only"}', encoding="utf8")
            result = subprocess.run(args, capture_output=True, cwd=dc.ROOT, timeout=20)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn(b"private-only", result.stderr)

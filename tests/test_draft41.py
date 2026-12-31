"""Verify review comparisons and language sensitivity from the anonymized observations."""
import json
from pathlib import Path
from unittest import TestCase

from evals import draft41


class DraftComparison(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(draft41.SOURCE.read_text("utf8"))

    def test_complete_and_balanced_matrix(self):
        records = draft41.checked(self.data)
        self.assertEqual(len(records), 288)
        self.assertEqual(sum(r["full"] for r in records), 144)
        self.assertEqual(sum(r["language"] == "en" for r in records), 96)
        for m in self.data["models"]:
            for table in draft41.tally(self.data, model=m).values():
                for key, expected in draft41.QUOTAS.items():
                    for v in ("old_", "new_"):
                        self.assertEqual(table[v+key]["review"], expected)
        for arm, table in draft41.tally(self.data).items():
            for row in table.values():
                self.assertEqual(row["H"]+row["M"]+row["E"]+row["U"], 144)
                self.assertEqual(row["E"]+row["U"], row["correct"])
                self.assertEqual(row["H"], table["raw"]["H"]-row["fixed"]+row["introduced"])
                self.assertLessEqual(row["target_H"], row["review"])
                self.assertLessEqual(row["changed"], row["review"])
                self.assertLessEqual(row["fixed"], row["target_H"])
            self.assertEqual(table["random_half"]["H"], (table["raw"]["H"]+table["all"]["H"])/2)

    def test_published_results(self):
        table = draft41.tally(self.data)
        for arm, expected in (("D", [55, 14, 8, 33, 29, 17, 16, 27.5, 9, 8, 0]),
                              ("A", [66, 23, 10, 46, 40, 28, 19, 33, 13, 8, 0])):
            self.assertEqual([table[arm][p]["H"] for p in draft41.POLICIES], expected)
        self.assertEqual(table["D"]["new_half"]["correct"], 88)
        self.assertEqual(table["D"]["old_half"]["correct"], 88)
        self.assertEqual(table["D"]["new_auto"]["review"], 94)
        self.assertEqual(table["D"]["old_auto"]["review"], 77)
        for language, totals in [("en", [6,7]), ("zh",[11,9])]:
            split = draft41.tally(self.data, language=language)["D"]
            self.assertEqual([split[k]["H"] for k in ("old_half", "new_half")], totals)
        self.assertEqual(self.data["static_flags"]["rc2"], {"bad":17, "good":12})
        self.assertEqual(self.data["static_flags"]["rc2"], self.data["static_flags"]["same"])
        self.assertEqual(self.data["static_flags"]["same"], self.data["static_flags"]["materials"])
        low, diff, high = draft41.interval(self.data, ("D","new_half"), ("D","old_half"), draws=1000)
        self.assertLess(low, 0)
        self.assertGreater(high, 0)
        self.assertEqual(diff, -0.69)
        self.assertTrue((Path(__file__).resolve().parents[1]/"docs/draft-results.md").is_file())

    def test_delivery_language_is_separate_from_factuality(self):
        original = draft41.tally(self.data)
        strict = draft41.tally(self.data, require_chinese=True)
        for arm, count in (("A", 10), ("D", 8)):
            for k in draft41.POLICIES:
                self.assertEqual(original[arm][k]["E"]-strict[arm][k]["E"], count)
                self.assertEqual(original[arm][k]["H"], strict[arm][k]["H"])

    def test_no_dropping_inconvenient_items_or_forging_ranks(self):
        rows = self.data["rows"]
        for altered in (rows[:-1], rows+[rows[0]], [[*rows[0][:8], 77, *rows[0][9:]], *rows[1:]]):
            with self.assertRaises(ValueError):
                draft41.checked(dict(self.data, rows=altered))


class ArithmeticTransfer(TestCase):
    def test_twelve_unseen_formulas_as_regressions(self):
        from scripts.audit_output import audit_draft
        from scripts._claims import revision

        source = Path(__file__).resolve().parents[1] / "evals/v41/calculations.json"
        cases = json.loads(source.read_text("utf8"))
        self.assertEqual(len({case["id"] for case in cases}), 12)
        for case in cases:
            record = dict(observation_id="o", text=case["source"], origin="material",
                          outcome="verified", location="test", observed_at="2026-12-01T00:00:00Z")
            material = dict(run_id="test", turn_id=case["id"], question=case["question"],
                            materials=[dict(id="o", text=case["source"])])
            for variant in ("good", "bad"):
                value = case[variant]
                draft = "结果为"+value+case["unit"]+"。"
                claim = dict(claim_id="r", kind="calculation", subject="示例", predicate="结果",
                             evidence_refs=["o"], span=[0, len(draft)], value=value, unit=case["unit"],
                             steps=case["steps"])
                packet = dict(schema_version="4.0", run_id="test", turn_id=case["id"],
                              draft_revision=revision(draft), observations=[record], required=["r"], claims=[claim])
                with self.subTest(item=case["id"], variant=variant):
                    result = audit_draft(draft, level="L2", materials=material, claims=packet)
                    self.assertEqual(result["delivery"]["ready"], variant == "good", result["findings"])
                    self.assertEqual(result["delivery"]["results"][0]["check"],
                                     "supported" if variant == "good" else "contradicted")

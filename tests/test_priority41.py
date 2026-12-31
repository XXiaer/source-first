"""Offline consistency of paired, equal-budget results."""
import json
from pathlib import Path
import unittest
from evals import priority41 as study


class Counterfactuals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(study.SOURCE.read_text("utf8"))

    def test_eligible_coverage_and_totals(self):
        self.assertEqual(self.data["schema"], list(study.FIELDS))
        self.assertEqual(self.data["models"], ["0.5", "1.5"])
        self.assertEqual(len(self.data["tasks"]), 48)
        self.assertEqual(len({(t["domain"], t["difficulty"], t["answerable"])
                              for t in self.data["tasks"]}), 48)
        self.assertEqual(len({t["domain"] for t in self.data["tasks"]}), 12)
        self.assertEqual(sum(t["answerable"] for t in self.data["tasks"]), 24)
        self.assertEqual(len(list(study.examples(self.data))), 192)
        for arm, table in study.summary(self.data).items():
            original = table["raw"]
            self.assertEqual(original["review"], 0)
            self.assertEqual(table["all"]["review"], 96)
            for policy, row in table.items():
                self.assertEqual(sum(row[k] for k in "HEUM"), 96)
                self.assertLessEqual(row["E"], 48)
                self.assertLessEqual(row["U"], 48)
                self.assertEqual(row["H"], original["H"] - row["fixed"] + row["introduced"])
                self.assertLessEqual(row["changed"], row["review"])
                if policy.endswith("_half"):
                    self.assertEqual(row["review"], 48)
                    for m in self.data["models"]:
                        self.assertEqual(study.summary(self.data, m)[arm][policy]["review"], 24)
            for key in ("H", "E", "U", "M", "review"):
                self.assertEqual(table["random_half"][key], (original[key] + table["all"][key])/2)

    def test_announced_comparisons(self):
        table = study.summary(self.data)
        self.assertEqual([table["D"][p]["H"] for p in study.POLICIES], [56, 33, 17, 27, 26, 28, 0])
        self.assertEqual([table["A"][p]["H"] for p in study.POLICIES], [63, 38, 20, 31, 28, 31.5, 0])
        self.assertEqual([table["D"]["new_auto"][k] for k in ("review", "E", "U", "M")], [61, 32, 34, 13])
        self.assertEqual(self.data["static_flags"]["materials"], self.data["static_flags"]["same"])
        self.assertEqual(self.data["static_flags"]["same"], {"bad": 17, "good": 10})
        lo, mid, hi = study.paired_interval(self.data, ("D", "new_half"), ("D", "old_half"), samples=1000)
        self.assertEqual(mid, -1.04)
        self.assertLess(lo, 0)
        self.assertGreater(hi, 0)
        self.assertTrue((Path(__file__).resolve().parents[1]/"docs/priority-results.md").is_file())

    def test_no_silent_drops(self):
        for rows in [self.data["rows"][:-1], self.data["rows"] + [self.data["rows"][0]]]:
            with self.assertRaises(ValueError):
                study.summary(dict(self.data, rows=rows))

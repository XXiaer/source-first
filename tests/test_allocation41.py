"""Reconstruct selection by source language on separate, fixed holdout questions."""
import copy
import json
from unittest import TestCase

from evals import allocation41 as bench


class Allocation(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(bench.SOURCE.read_text("utf8"))

    def test_selections_match_operational_budget(self):
        rows = bench.checked(self.data)
        self.assertEqual(len(rows), 256)
        for model in ["0.5", "1.5"]:
            for arm in ["A", "D"]:
                cells = [x for x in rows if x["model"] == model and x["arm"] == arm]
                for rev in ("new", "old"):
                    self.assertEqual(sum(r[rev+"_pooled"] for r in cells),
                                     min(32, sum(r[rev+"_auto"] for r in cells)))
                    for lang in ("zh", "en"):
                        subset = [r for r in cells if r["language"] == lang]
                        self.assertEqual(len(subset), 32)
                        self.assertEqual(sum(r[rev+"_split"] for r in subset),
                                         min(16, sum(r[rev+"_auto"] for r in subset)))
                        for row in subset:
                            self.assertFalse(row[rev+"_split"] and not row[rev+"_auto"])

    def test_fixed_selection_without_one_ambiguous_prompt(self):
        d = bench.tally(self.data, omit_id=15)["D"]
        self.assertEqual([(d[k]["review"], d[k]["H"], d[k]["correct"])
                          for k in ("new_pooled", "new_split")], [(63, 18, 81), (63, 21, 81)])

    def test_no_unregistered_language_or_duplicate(self):
        for key in ("language", "repeat", "drop"):
            data = copy.deepcopy(self.data)
            if key == "language":
                data["tasks"][0]["language"] = "fr"
            elif key == "repeat":
                data["rows"][0] = data["rows"][1]
            else:
                data["rows"].pop()
            with self.assertRaises(ValueError):
                bench.checked(data)

    def test_result_consistency(self):
        table = bench.tally(self.data)
        self.assertEqual(table, self.data["expected"])
        for arm, obj in table.items():
            for row in obj.values():
                self.assertEqual(row["H"] + row["M"] + row["correct"], 128)
                self.assertEqual(row["E"] + row["U"], row["correct"])
                self.assertEqual(row["H"], obj["raw"]["H"] - row["fixed"] + row["introduced"])
                self.assertEqual(row["review"], row["zh"] + row["en"])
                self.assertLessEqual(row["fixed"], row["target_H"])
        d = table["D"]
        for metric in ("H", "correct"):
            actual = d["new_split"][metric] - d["new_pooled"][metric]
            self.assertEqual(bench.interval(self.data, metric, draws=500)[1], round(100*actual/128, 2))

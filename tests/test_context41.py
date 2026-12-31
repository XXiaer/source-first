"""RC4 cross-language study. Check denominators and replay both sides of every pair."""
import copy
import json
from unittest import TestCase
from evals import context41 as trial


class StaticComparison(TestCase):
    def test_held_contrast_decisions_match_export(self):
        decisions = trial.contrast_replay()
        self.assertEqual(decisions["raw"]["both"], 10)
        self.assertEqual(decisions["rank72"], {"reviews": 72, "good": 0, "bad": 42, "both": 42, "derived": 21})
        self.assertEqual(decisions["all"]["both"], 72)
        self.assertEqual(decisions["rank144"]["reviews"], 103)

    def test_live_replay(self):
        result = trial.static_replay()
        self.assertEqual(result["all"], {"n": 72, "good": 12, "bad": 18, "both": 10})
        self.assertEqual(result["en"]["both"], 4)
        self.assertEqual(result["zh"]["both"], 6)
        self.assertEqual(result["direct"]["both"], 10)
        self.assertEqual(result["derived"]["both"], 0)
        self.assertEqual(result["en"]["n"], 36)
        self.assertEqual(result["derived"]["n"], 36)


class ReviewComparison(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(trial.SOURCE.read_text("utf-8-sig"))

    def test_design_and_accounting(self):
        self.assertEqual(len(trial.checked(self.data)), 384)
        for arm, items in trial.tally(self.data).items():
            for key, row in items.items():
                self.assertEqual(row["H"] + row["M"] + row["correct"], 192)
                self.assertEqual(row["E"] + row["U"], row["correct"])
                self.assertEqual(row["H"], items["raw"]["H"] - row["fixed"] + row["introduced"])
                self.assertLessEqual(row["target_H"], row["review"])
                self.assertLessEqual(row["fixed"], row["target_H"])
                self.assertLessEqual(row["lost"], row["changed"])
            for case, values in (("model", ("0.5", "1.5")), ("difficulty", ("basic", "complex")),
                                 ("language", ("zh", "en"))):
                splits = [trial.tally(self.data, **{case: v})[arm] for v in values]
                for key, row in items.items():
                    for field in row:
                        self.assertEqual(row[field], sum(s[key][field] for s in splits))
            for model in self.data["models"]:
                for stem, limit in trial.QUOTAS.items():
                    for version in ("old_", "new_"):
                        self.assertEqual(trial.tally(self.data, model=model)[arm][version+stem]["review"], limit)

    def test_published_comparisons_and_uncertainty(self):
        for arm, expected in (("D", [73, 9, 3, 38, 37, 19, 21, 36.5, 7, 9, 0]),
                              ("A", [104, 16, 5, 63, 63, 30, 30, 52, 11, 8, 0])):
            t = trial.tally(self.data)[arm]
            self.assertEqual([t[k]["H"] for k in trial.POLICIES], expected)
        d = trial.tally(self.data)["D"]
        self.assertEqual([d[k]["correct"] for k in ("raw", "old_half", "new_half", "old_auto", "new_auto")],
                         [36, 119, 119, 135, 172])
        self.assertEqual([d[k]["review"] for k in ("old_auto", "new_auto")], [123, 166])
        self.assertEqual([d[k]["target_H"] for k in ("old_half", "new_half")], [54, 52])
        self.assertEqual(trial.tally(self.data, require_chinese=True)["D"]["new_half"]["correct"], 103)
        self.assertEqual(self.data["judge"], {"distinct": 450, "agree": 447, "resolved": 3})
        lo, estimate, hi = trial.interval(self.data, ("D", "new_half"), ("D", "old_half"), draws=1000)
        self.assertLessEqual(lo, 0)
        self.assertEqual(estimate, 1.04)
        self.assertGreater(hi, 0)
        self.assertTrue(trial.SOURCE.with_name("context-results.md").is_file())

    def test_mutations_fail_closed(self):
        for mutation in ["duplicate", "wrong_language", "answerable", "rank", "changed", "short", "ambiguous"]:
            data = copy.deepcopy(self.data)
            if mutation == "duplicate":
                data["rows"][0] = data["rows"][1]
            elif mutation == "wrong_language":
                data["tasks"][0]["language"] = "xx"
            elif mutation == "answerable":
                data["tasks"][0]["answerable"] = 1
            elif mutation == "rank":
                data["rows"][0][8] = 96
            elif mutation == "changed":
                data["rows"][0][5] = True
            elif mutation == "short":
                data["rows"].pop()
            else:
                data["judge"]["resolved"] += 1
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                trial.checked(data)

"""Unit checks for the counterfactual delivery trial. Never mix controls with observed data."""
from copy import deepcopy
from unittest import TestCase

from evals import paired_delivery as pd


def fixture():
    tasks = []
    for i in range(24):
        for j in range(4):
            for flag in (False, True):
                tasks.append(dict(domain=f"sub{i}", language="en" if j >= 2 else "zh",
                                  pair=chr(97+i//3)+f"{i%3*4+j:02d}", full=flag,
                                  batch=(i+2*j+flag) % 8,
                                  ballots=[["AD", "HH" if not flag else "OO", "H" if not flag else "O"],
                                           ["NT", "OO", "O"]]))
    return dict(arms=list(pd.ARMS), tasks=tasks, design="1"*64, study="2"*64,
                hashes={a: f"{i:064x}" for i, a in enumerate(pd.ARMS)},
                raw=[{a: f"{100+n*4+i:064x}" for i, a in enumerate(pd.ARMS)} for n in range(8)],
                distinct=384, disputes=0)


class PairGrid(TestCase):
    def test_paired_comparison_does_not_reward_omissions(self):
        data = fixture()
        rows = pd.validate(data)
        baseline = pd.tally(rows)
        self.assertEqual(baseline["A"], dict(n=192, H=96, O=96, M=0, E=96, U=0, both=0, pairs=96))
        self.assertEqual(baseline["T"]["both"], 96)
        stats = pd.paired(rows, "A", 120)
        self.assertEqual(stats["H"], [-50.0]*3)
        self.assertEqual(stats["O"], [50.0]*3)
        self.assertEqual(stats["both"], [100.0]*3)
        self.assertTrue(pd.gates(baseline, stats)["stable"])
        self.assertEqual(stats["moves"], {"HO": 96, "OO": 96})
        for rec in data["tasks"]:
            if not rec["full"]:
                rec["ballots"][-1] = ["NT", "MM", "M"]
        updated = pd.validate(data)
        results = pd.tally(updated)
        self.assertEqual(results["T"]["both"], 0)
        self.assertFalse(pd.gates(results, pd.paired(updated, "A", 100))["target"])

    def test_disputed_variants_are_omitted_as_whole_pairs(self):
        data = fixture()
        data["tasks"][0]["ballots"][0][1] = "HO"
        data["disputes"] = 1
        rows = pd.validate(data)
        checks = pd.sensitivity(rows)
        self.assertEqual(checks["judgeA"]["D"]["both"], 0)
        self.assertEqual(checks["judgeB"]["D"]["both"], 1)
        self.assertEqual(checks["all_agree"]["T"]["pairs"], 95)
        self.assertEqual(checks["all_agree"]["T"]["n"], 190)
        self.assertEqual(checks["final"]["A"]["H"], 96)

    def test_invalid_splits_or_response_edits_are_rejected(self):
        for mutation in ("repeated", "missing", "batch", "lang", "reorder", "vote", "grade", "same_pair",
                         "repeat_arm", "bool", "pair", "source", "disagreement", "wrong_id", "duplicate_input"):
            data = fixture()
            rows = data["tasks"]
            task = rows[0]
            if mutation == "repeated":
                rows[1] = deepcopy(task)
            if mutation == "missing":
                rows.pop()
            if mutation == "batch":
                task["batch"] = 9
            if mutation == "lang":
                task["language"] = "en"
            if mutation == "reorder":
                data["arms"].reverse()
            if mutation == "vote":
                task["ballots"][0][1] = "H"
            if mutation == "grade":
                task["ballots"][0][2] = "O"
            if mutation == "same_pair":
                rows[1]["batch"] = task["batch"]
            if mutation == "repeat_arm":
                task["ballots"][0][0] = "AN"
            if mutation == "bool":
                task["full"] = 0
            if mutation == "pair":
                task["pair"] = "g00"
            if mutation == "source":
                data["hashes"]["T"] = data["hashes"]["D"]
            if mutation == "disagreement":
                data["disputes"] = 1
            if mutation == "wrong_id":
                task["pair"] = "l00"
            if mutation == "duplicate_input":
                data["raw"][0] = data["raw"][1]
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                pd.validate(data)

class RecordedResult(TestCase):
    def test_96_pairs_preserved_in_every_condition(self):
        import hashlib
        entries = pd.SOURCE.parents[1] / "evals/v42/profiles"
        data = pd.read()
        self.assertEqual((data["distinct"], data["disputes"]), (740, 8))
        for arm, key in (("D", "prior"), ("N", "compact"), ("T", "delivery")):
            text = (entries / (key+".txt")).read_text("utf8")
            self.assertEqual(data["hashes"][arm], hashlib.sha256(text.encode()).hexdigest())
        self.assertEqual(data["hashes"]["A"], hashlib.sha256(b"").hexdigest())
        stats = pd.report(data, 150)
        self.assertEqual([(r["H"], r["O"], r["both"]) for r in stats["total"].values()],
                         [(8, 184, 89), (10, 182, 87), (12, 180, 84), (4, 187, 91)])
        self.assertEqual([r["n"] for r in stats["sensitivity"]["all_agree"].values()], [180]*4)
        self.assertEqual(stats["paired"]["A"]["moves"], {"HH": 2, "HO": 6, "OH": 2, "OM": 1, "OO": 181})
        self.assertTrue(stats["gates"]["target"])
        self.assertEqual(stats["by"]["language"]["zh"]["T"]["O"], 95)
        self.assertEqual(stats["by"]["language"]["en"]["T"]["O"], 92)
        remaining = pd.tally([r for r in pd.validate(data) if r["pair"] != "e02"])
        self.assertEqual([(r["H"], r["O"]) for r in remaining.values()], [(7, 183), (10, 180), (11, 179), (4, 185)])

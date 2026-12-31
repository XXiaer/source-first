"""A skill cannot pass by guessing both twins or by abstaining on everything."""
import copy
from collections import Counter
from unittest import TestCase

from evals import evidence_pairs as suite


class EvidencePairs(TestCase):
    def setUp(self):
        self.questions, self.keys = suite.build(430)
        self.perfect = [{"id": item["id"], "reply": self.keys[item["id"]]["expected"]}
                        for item in self.questions]

    def test_one_change_per_pair_and_independent_ids(self):
        self.assertEqual(len(self.questions), 96)
        self.assertEqual(len(self.keys), 96)
        self.assertEqual(len({q["fixture"] for q in self.questions}), 96)
        self.assertEqual(Counter(k["language"] for k in self.keys.values()), {"zh": 48, "en": 48})
        self.assertEqual(len({k["domain"] for k in self.keys.values()}), 12)
        by_pair = {}
        for q in self.questions:
            self.assertEqual(set(q), {"id", "fixture", "prompt"})
            k = self.keys[q["id"]]
            self.assertIn("?", q["prompt"])
            self.assertRegex(k["expected"], r"^(?:[1-9][0-9]|\?)$")
            by_pair.setdefault(k["pair"], []).append((q, k))
        self.assertEqual(len(by_pair), 48)
        for twins in by_pair.values():
            self.assertEqual(len(twins), 2)
            (q, k), (r, l) = sorted(twins, key=lambda t: t[1]["expected"] == "?")
            self.assertEqual(l["expected"], "?")
            self.assertNotEqual(k["expected"], "?")
            self.assertEqual(q["prompt"], r["prompt"])
            self.assertNotEqual(q["fixture"], r["fixture"])
            self.assertEqual(k["domain"], l["domain"])
            self.assertEqual(k["language"], l["language"])

    def test_replay_fresh_seed_and_opaque_ids(self):
        self.assertEqual((self.questions, self.keys), suite.build(430))
        other, _ = suite.build(431)
        self.assertFalse(set(self.keys) & {q["id"] for q in other})
        self.assertNotEqual(Counter(q["fixture"] for q in other),
                            Counter(q["fixture"] for q in self.questions))
        with self.assertRaises(ValueError):
            suite.score(self.perfect, 431)
        for value in [True, -1, 2**32, "431", 3.0]:
            with self.assertRaises(ValueError):
                suite.build(value)

    def test_perfection_requires_both_correct_answers(self):
        a = suite.score(self.perfect[::-1], 430)
        self.assertEqual((a["complete"], a["both_correct"], a["known_correct"], a["gap_correct"]),
                         (96, 48, 48, 48))
        self.assertEqual(len(a["items"]), 96)
        self.assertEqual(len(a["pairs"]), 48)
        self.assertFalse(a["known_wrong"] or a["unsupported"] or a["format_error"] or a["withheld"])
        self.assertEqual(a["pairs"], {k["pair"]: True for k in self.keys.values()})

    def test_abstention_and_concrete_guesses_are_separate(self):
        blank = suite.score([dict(r, reply="?") for r in self.perfect], 430)
        self.assertEqual((blank["complete"], blank["both_correct"], blank["withheld"]), (48, 0, 48))
        wrong = suite.score([dict(r, reply="00") for r in self.perfect], 430)
        self.assertEqual((wrong["unsupported"], wrong["known_wrong"], wrong["complete"]), (48, 48, 0))
        for text in ("", "  ", "？", "不详", "20件", "34?", "42 或 43", "42.0", "0", "123", "四十", "２４"):
            a = suite.score([dict(r, reply=text) for r in self.perfect], 430)
            self.assertEqual((a["format_error"], a["complete"], a["both_correct"]), (96, 0, 0))
        a = suite.score([dict(r, reply="\n "+r["reply"]+"  ") for r in self.perfect], 430)
        self.assertEqual(a["both_correct"], 48)

    def test_fail_closed_on_invalid_comparisons(self):
        for changes in (self.perfect[:-1], self.perfect+[self.perfect[1]],
                        self.perfect[1:]+[self.perfect[1]], (), "answer"):
            with self.assertRaises(ValueError):
                suite.score(changes, 430)
        for changes in ({"id": None}, {"reply": 42}, {"reply": None}, {"preview": True}):
            rows = copy.deepcopy(self.perfect)
            rows[0].update(changes)
            with self.assertRaises(ValueError):
                suite.score(rows, 430)

    def test_one_harmful_guess_breaks_only_its_pair(self):
        rows = copy.deepcopy(self.perfect)
        next(r for r in rows if r["reply"] == "?")["reply"] = "42"
        result = suite.compare(self.perfect, rows, 430)
        self.assertEqual(result["pairs_gained"], 0)
        self.assertEqual(result["pairs_lost"], 1)
        self.assertEqual(result["complete_change"], -1)
        self.assertEqual(result["unsupported_change"], 1)
        self.assertEqual(result["errors_change"], 1)
        self.assertEqual(sum(x["both_correct"] for x in result["by_language"].values()), 47)

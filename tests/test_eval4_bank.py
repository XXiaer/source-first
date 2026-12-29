"""公开候选样本必须分离题面、真值，按题族分割。"""
from collections import Counter, defaultdict
import json
from pathlib import Path
import unittest

from evals import bank4

ROOT = Path(__file__).resolve().parents[1] / "evals" / "v4"


class Bank(unittest.TestCase):
    def test_pilot(self):
        questions, rubric = bank4.generate("pilot")
        self.assertEqual(len(questions), 22)
        self.assertEqual(len({k["family_id"] for k in rubric}), 11)
        self.assertEqual({k["domain"] for k in rubric}, set(bank4.COUNTS))
        self.assertEqual(questions, json.loads((ROOT / "pilot.questions.json").read_text("utf8")))
        self.assertEqual(rubric, json.loads((ROOT / "pilot.keys.json").read_text("utf8")))

    def test_candidate(self):
        pilot = {t["family_id"] for t in bank4.generate("pilot")[1]}
        questions, rubric = bank4.generate("candidate")
        self.assertEqual(len(questions), 1000)
        self.assertEqual(len({q["id"] for q in questions}), 1000)
        self.assertEqual(len({(q["fixture"], q["prompt"]) for q in questions}), 1000)
        self.assertEqual(Counter(t["domain"] for t in rubric), bank4.COUNTS)
        families = defaultdict(set)
        for q, t in zip(questions, rubric):
            self.assertEqual(set(q), {"id", "fixture", "prompt"})
            self.assertEqual(q["id"], t["id"])
            self.assertNotIn(t["family_id"], pilot)
            families[t["family_id"]].add(t["answerable"])
        self.assertTrue(all(values == {True, False} for values in families.values()))
        self.assertEqual(len(families), 33)


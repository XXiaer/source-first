"""A portable, deterministic test for the user's own single-generation host."""
import copy
import json
import subprocess
import sys
from unittest import TestCase

from evals import direct_cases as cases


class DirectCases(TestCase):
    def setUp(self):
        self.exercises = cases.exercises()
        self.expected = cases.key()
        self.good = [{"id": k, "reply": json.dumps(v, ensure_ascii=False)} for k, v in self.expected.items()]

    def test_complete_and_private_prompt_set(self):
        self.assertEqual(len(self.exercises), 24)
        self.assertEqual(len(self.expected), len(self.exercises))
        self.assertEqual({q["id"] for q in self.exercises}, set(self.expected))
        for q in self.exercises:
            self.assertEqual(set(q), {"id", "input"})
            self.assertNotIn("reference", q["input"])
        report = cases.score(self.good)
        self.assertEqual(report["complete"], 24)
        self.assertEqual(report["wrong_value"], 0)
        self.assertEqual(report["missing"], 0)
        self.assertEqual(report["bad_format"], 0)

    def test_unsupported_extra_information_and_false_abstention(self):
        checked = copy.deepcopy(self.good)
        changed = 0
        for row in checked:
            fields = json.loads(row["reply"])
            if None not in fields.values():
                continue
            fields[next(k for k,v in fields.items() if v is None)] = "made-up"
            changed += 1
            row["reply"] = json.dumps(fields)
        result = cases.score(checked)
        self.assertEqual(result["wrong_value"], changed)
        self.assertEqual(result["filled_unknown"], changed)
        self.assertGreater(changed, 0)
        self.assertEqual(result["complete"] + changed, 24)
        for row in checked:
            row["reply"] = json.dumps(dict.fromkeys(self.expected[row["id"]]))
        blank = cases.score(checked)
        self.assertEqual(blank["complete"], 0)
        self.assertEqual(blank["missing"], 24)

    def test_format_and_false_answers_are_distinct(self):
        rows = copy.deepcopy(self.good)
        rows[0]["reply"] = "I don't know"
        rows[1]["reply"] = '{}'
        rows[2]["reply"] = '{"fabricated":4}'
        rows[3]["reply"] = '{"x":1,"x":1}'
        rows[4]["reply"] = '{"x":NaN}'
        rows[5]["reply"] = ""
        stats = cases.score(rows)
        self.assertEqual(stats["complete"], 18)
        self.assertEqual(stats["missing"], 1)
        self.assertEqual(stats["bad_format"], 5)
        self.assertEqual(stats["wrong_value"], 0)

    def test_reject_missing_extra_duplicate_and_wrong_types(self):
        for bad in [self.good[1:], self.good + self.good[:1],
                    self.good[1:] + [self.good[1]], self.good[1:] + [{"id":"other","reply":"{}"}],
                    self.good[1:] + [dict(self.good[0], reply={})]]:
            with self.assertRaises(ValueError):
                cases.score(bad)
        data = copy.deepcopy(self.good)
        for r in data:
            val = json.loads(r["reply"])
            if any(type(v) is bool for v in val.values()):
                name = next(k for k,v in val.items() if type(v) is bool)
                val[name] = int(val[name])
                r["reply"] = json.dumps(val)
                break
        self.assertEqual(cases.score(data)["wrong_value"], 1)

    def test_can_pipe_without_an_api_or_network(self):
        def cli(cmd, content=b""):
            return subprocess.run([sys.executable, "-IB", "evals/direct_cases.py", *cmd],
                                  cwd=cases.ROOT, input=content, capture_output=True, timeout=30)
        result = cli(["questions"])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), self.exercises)
        result = cli(["score", "-"], json.dumps(self.good).encode())
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["complete"], 24)
        bad = cli(["score", "-"], b'[{"id":"q1","id":"q1","reply":"hidden-text"}]')
        self.assertEqual(bad.returncode, 2)
        self.assertNotIn(b"hidden-text", bad.stderr)

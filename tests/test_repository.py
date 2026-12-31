"""Offline checks for the public entry points, demos and pilot totals."""
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads((ROOT / path).read_text("utf-8-sig"))


class Repository(unittest.TestCase):
    def test_public_links(self):
        docs = list(ROOT.glob("*.md"))
        for folder in ("docs", "references", "integrations", "evals", "schemas"):
            docs.extend((ROOT / folder).rglob("*.md"))
        for doc in docs:
            body = re.sub(r"```.*?```|`[^`\n]*`", "", doc.read_text("utf-8-sig"), flags=re.S)
            for md, html in re.findall(r'\]\(([^)]+)\)|(?:src|href)="([^"]+)"', body):
                url = (md or html).split("#")[0]
                if not url or url.startswith(("https://", "http://", "mailto:")):
                    continue
                with self.subTest(doc=doc.name, url=url):
                    path = (doc.parent / url).resolve()
                    self.assertIn(ROOT, path.parents)
                    self.assertTrue(path.exists())

    def test_preview_downloads(self):
        meta = read_json("skill-dependencies.json")
        version = meta.get("published_version", meta["version"])
        self.assertRegex(version, r"^\d+\.\d+\.\d+(-rc\.\d+)?$")
        for name in ("README.md", "README.en.md"):
            text = (ROOT / name).read_text("utf8")
            self.assertIn(meta["version"], text)
            if version != meta["version"]:
                self.assertNotIn("/releases/download/v" + meta["version"] + "/", text)
            for extra in ("", "-integrations"):
                self.assertIn("https://github.com/XXiaer/source-first/releases/download/"
                              f"v{version}/source-first-{version}{extra}.zip", text)

    def test_pilot_totals(self):
        data = read_json("docs/pilot-summary.json")
        rows = {(row["model"], row["arm"]): row for row in data["counts"]}
        self.assertEqual(len(rows), len(data["counts"]))
        for arm in data["arm_labels"]:
            combined = rows["both", arm]
            for key in ("n", "H", "M", "complete", "withheld", "truncated", "fixed_H", "new_H"):
                self.assertEqual(combined[key], rows["0.5", arm][key] + rows["1.5", arm][key])
            for model in ("0.5", "1.5", "both"):
                row = rows[model, arm]
                self.assertEqual(row["n"], row["H"] + row["M"] + row["complete"] + row["withheld"])
                self.assertEqual(row["H"], rows[model, "A"]["H"] - row["fixed_H"] + row["new_H"])

    def test_readme_examples(self):
        action = ["scripts/task_check.py", "schemas/action.json"]
        audit = ["scripts/audit_output.py", "--draft", "schemas/demo.md", "--level", "L3",
                 "--task", "schemas/task.json", "--claims", "schemas/claims.json",
                 "--review", "schemas/review.json", "--json"]
        for doc in ("README.md", "README.en.md", "docs/quickstart.md"):
            text = (ROOT / doc).read_text("utf8")
            for args in (action, audit):
                self.assertIn("python " + " ".join(args), text)
        for level, expected in (("L3", 0), ("L4", 1)):
            args = [level if item == "L3" else item for item in audit]
            proc = subprocess.run([sys.executable, "-B", *args], cwd=ROOT, capture_output=True,
                                  timeout=30)
            self.assertEqual(proc.returncode, expected, proc.stderr)
            delivery = json.loads(proc.stdout)["delivery"]
            self.assertEqual(delivery["ready"], level == "L3")


    def test_review_counts_and_replacement_budget(self):
        from evals.review41 import counts, intervals
        payload = read_json("docs/review-counts.json")
        self.assertEqual(payload["static_reserve"]["same"], payload["static_reserve"]["materials"])
        for name, expected in (
            ("stage2", {"A": (85, 12, 2), "D": (72, 18, 3), "S": (87, 18, 4),
                        "a": (40, 38, 34), "d": (37, 41, 31), "s": (41, 42, 34)}),
            ("prior", {"A": (60, 13, 3), "D": (58, 10, 1), "a": (39, 23, 17), "d": (34, 21, 16)}),
        ):
            data = payload[name]
            rows = counts(data)
            for arm, numbers in expected.items():
                row = rows[arm]
                self.assertEqual((row["H"], row["E"], row["U"]), numbers)
                self.assertEqual(row["n"], sum(row[k] for k in "HEUM"))
                self.assertLessEqual(row["changed"], row["routed"])
                self.assertEqual(row["n"], len(data["items"]) * 2)
                by_model = [counts(data, m)[arm] for m in [0, 1]]
                self.assertEqual(row, {k: sum(t[k] for t in by_model) for k in row})
            lo, mid, hi = intervals(data, "d", "a", draws=100)
            self.assertLessEqual(lo, mid)
            self.assertGreaterEqual(hi, mid)
        self.assertEqual(payload["screen_drift"]["D"], 0)

    def test_material_commands_and_workflow(self):
        flow = (ROOT / "references/workflow.md").read_text("utf8")
        for part in ("L0", "L4", "task_check.py", "--materials", "受理", "纠错", "--screen"):
            self.assertIn(part, flow)
        for filename in ("references/task.md", "references/principles.md", "references/review.md"):
            self.assertIn("(workflow.md)", (ROOT / filename).read_text("utf8"))
        for filename in ("README.md", "README.en.md", "references/coverage.md", "references/review.md"):
            commands = re.findall(r"^python (scripts/(?:audit_output|prepare_review)\.py [^\n]+)",
                                  (ROOT / filename).read_text("utf8"), flags=re.M)
            self.assertTrue(commands, filename)
            for args in commands:
                with self.subTest(args=args):
                    proc = subprocess.run([sys.executable, "-IB", *args.split()], cwd=ROOT,
                                          capture_output=True, timeout=40)
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    data = json.loads(proc.stdout)
                    if "--screen" in args:
                        self.assertIsNone(data["ready"])
                    if "--coverage" in args:
                        self.assertFalse(data["coverage"]["unresolved"])

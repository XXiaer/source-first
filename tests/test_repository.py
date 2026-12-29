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
        version = read_json("skill-dependencies.json")["version"]
        for name in ("README.md", "README.en.md"):
            text = (ROOT / name).read_text("utf8")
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

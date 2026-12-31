"""Export a text-first skill from the repository without touching active installations."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from extras import export_skill as tool


ROOT = Path(__file__).resolve().parents[1]


class Packaging(unittest.TestCase):
    def test_delivery_export_uses_the_locked_entry_and_portable_payload(self):
        with tempfile.TemporaryDirectory() as parent:
            home = Path(parent)
            cmd = [sys.executable, "-BI", str(ROOT/"extras/export_skill.py"), str(home)]
            proc = subprocess.run(cmd, cwd=parent, capture_output=True, encoding="utf8", timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            output = home/"source-first"
            meta = json.loads((output/"skill-dependencies.json").read_text("utf8"))
            entry = (output/"SKILL.md").read_bytes()
            study = json.loads((ROOT/"docs/replication-counts.json").read_text("utf8"))
            self.assertEqual(meta["entry_profile"], "delivery")
            self.assertEqual(meta["entry_sha256"], study["hashes"]["T"])
            self.assertEqual(hashlib.sha256(entry).hexdigest(), meta["entry_sha256"])
            self.assertTrue((output/"references/workflow.md").is_file())
            self.assertTrue((output/"schemas/dispatch.csv").is_file())
            self.assertTrue(all((output/s["path"]).is_file() for s in meta["scripts"]))
            self.assertFalse(any((output/k).exists() for k in ("tests", "evals", "docs", "extras", ".git", "integrations")))
            self.assertEqual(list(output.rglob("SKILL.md")), [output/"SKILL.md"])
            self.assertFalse(list(output.rglob("*.pyc")))
            # The documented task CLI imports sibling modules, so retain its script directory.
            test = subprocess.run([sys.executable, "-B", str(output/"scripts/task_check.py"),
                                   str(output/"schemas/action.json")], cwd=parent, capture_output=True, timeout=30)
            self.assertEqual(test.returncode, 0, test.stderr)

    def test_existing_installation_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as parent:
            home = Path(parent)
            target = home/"source-first"
            target.mkdir()
            sentinel = target/"SKILL.md"
            sentinel.write_bytes(b"my-unchanged-file")
            with self.assertRaises(FileExistsError):
                tool.export(home)
            self.assertEqual(sentinel.read_bytes(), b"my-unchanged-file")
            self.assertEqual(list(target.iterdir()), [sentinel])

    def test_build_inside_the_source_tree_cannot_recurse(self):
        with self.assertRaises(ValueError):
            tool.export(ROOT/"references")

    def test_candidate_checksum_is_verified_before_writing(self):
        entry = (ROOT/"evals/v42/profiles/delivery.txt").read_text("utf8")
        expected = json.loads((ROOT/"docs/replication-counts.json").read_text("utf8"))["hashes"]["T"]
        self.assertEqual(tool.check_entry(entry.replace("\n", "\r\n"), expected), entry.encode())
        with self.assertRaises(ValueError):
            tool.check_entry(entry+" edited", expected)

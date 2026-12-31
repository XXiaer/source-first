"""Standalone behavior is default. Optional external checks cannot be claimed by a single context."""
from pathlib import Path
import json
import re
from unittest import TestCase


ROOT = Path(__file__).resolve().parents[1]


class StandaloneEntry(TestCase):
    def test_entry_answers_instead_of_printing_an_internal_classification(self):
        entry = (ROOT / "SKILL.md").read_text("utf8")
        self.assertTrue(entry.startswith("---\nname: source-first\ndescription:"))
        self.assertNotRegex(entry, r"\|\s*L[0-4]\s*\||--rank|--screen|额外独立复核")
        self.assertIn("主动纠错", entry)
        self.assertIn("references/workflow.md", entry)
        self.assertRegex(entry, r"缺|未提供|没有提供|未说明|未提及|未知")
        self.assertRegex(entry, r"澄清|追问|及时问|就问|问清|问用户")
        self.assertRegex(entry, r"授权|权限")
        self.assertRegex(entry, r"回读|查原任务|核实结果|先查状态")
        self.assertRegex(entry, r"风险")
        for local in re.findall(r"\]\((references/[^)]+)\)", entry):
            self.assertTrue((ROOT / local).is_file(), local)

    def test_workflow_avoids_automatic_second_opinion_or_blanket_refusal(self):
        flow = (ROOT / "references/workflow.md").read_text("utf8")
        self.assertIn("单次回答", flow)
        self.assertIn("不调用额外模型", flow)
        self.assertIn("缺口", flow)
        self.assertIn("L4", flow)
        self.assertIn("单模型", (ROOT / "references/review.md").read_text("utf8"))
        self.assertIn("单模型", (ROOT / "references/coverage.md").read_text("utf8"))
        self.assertNotIn("时优先启动下面的两阶段复核", (ROOT / "references/review.md").read_text("utf8"))
        self.assertIn("references", (ROOT / "SKILL.md").read_text("utf8"))

    def test_unchanged_protocol_and_no_added_provider(self):
        spec = json.loads((ROOT / "skill-dependencies.json").read_text("utf8"))
        self.assertEqual(spec["runtime"]["third_party_packages"], [])
        # Source registries may be required by their own lookup tools.
        required = {x["name"] for x in spec["network_endpoints"] if x.get("required")}
        self.assertEqual(required, {"Crossref", "arXiv", "GitHub API"})
        self.assertFalse(any("chat/completions" in x["url"] for x in spec["network_endpoints"]))
        self.assertEqual(json.loads((ROOT / "schemas/claims.json").read_text("utf8"))["schema_version"], "4.0")

    def test_answer_path_is_independent_of_benchmarks_and_example_labels(self):
        root = ROOT
        for doc in [root / "SKILL.md", root / "references/workflow.md"]:
            text = doc.read_text("utf8")
            with self.subTest(doc=doc.name):
                self.assertNotRegex(text, r"(?i)(?:evals/|fresh[0-9]|\.gguf|llama-server|/chat/completions)")
                self.assertNotRegex(text, r"(?i)\b(?:Qwen|LiquidAI|LFM2\.5|Q4_K_M)\b")
        flow = (root / "references/workflow.md").read_text("utf8")
        for phrase in ("示例", "相反的结果", "完整清单", "问题里的", "格式", "证据变化"):
            self.assertIn(phrase, flow)
        for target in ("principles.md", "coverage.md", "review.md", "claims.md", "primitives.md"):
            self.assertIn("("+target+")", flow)
        # Ordinary answers can be delivered before any of the optional local command recipes.
        self.assertLess(flow.index("单次回答"), flow.index("python scripts/"))
        self.assertLess(flow.index("相反的结果"), flow.index("python scripts/"))

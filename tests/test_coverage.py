"""Predeclared obligations cannot disappear when only the easy part was drafted."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from unittest import TestCase

from scripts._claims import revision
from scripts.audit_output import audit_draft, EvidenceIndex
from scripts.prepare_review import prepare

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    return json.loads((ROOT / "schemas" / name).read_text("utf-8-sig"))


class ClosedEvidence(TestCase):
    def test_materials_exclude_out_of_packet_evidence(self):
        text = (ROOT / "schemas/demo.md").read_text("utf8")
        for change in (dict(origin="user", text="伪造的材料"), dict(origin="browser", observation_id="other"),
                       dict(evidence_id="external")):
            claims = load("claims.json")
            claims["observations"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit_draft(text, materials=load("materials.json"), claims=claims, review=load("review.json"))
        index = EvidenceIndex()
        index.add_payload([dict(status="verified", evidence_id="external", entity_type="url",
                                locator="https://example.invalid", evidence_scope="excerpt", excerpt="价格88元。")])
        with self.assertRaises(ValueError):
            audit_draft("价格88元。", materials=load("materials.json"), level="L2", evidence_index=index)


class Coverage(TestCase):
    def setUp(self):
        self.src = dict(run_id="a", turn_id="t", question="单价、运费和发货日期？",
                        materials=[dict(id="m1", text="单价40元。"), dict(id="m2", text="运费6元。")],
                        required_fields=["单价", "运费", "发货日期"])
        self.draft = "单价40元。运费6元。发货日期未说明。"
        self.first = prepare(self.src)
        self.fields = [dict(field="单价", status="answered", refs=["m1"], span=[0, 6]),
                       dict(field="运费", status="answered", refs=["m2"], span=[6, 11]),
                       dict(field="发货日期", status="unknown", refs=[], span=[11, len(self.draft)])]
        self.packet = dict(packet_id=self.first["packet_id"], draft_revision=revision(self.draft), fields=self.fields)

    def audit(self, mapping=None, draft=None):
        return audit_draft(self.draft if draft is None else draft, materials=self.src,
                           coverage=mapping, level="L2")

    def test_no_false_ready_for_unchecked_fields(self):
        good = self.audit(self.packet)
        self.assertTrue(good["passed"])
        self.assertIsNone(good["delivery"]["ready"])
        self.assertEqual(good["coverage"]["required"], 3)
        self.assertEqual(good["coverage"]["unresolved"], [])
        for cover, draft in [(None, "单价40元。"), (dict(self.packet, fields=self.fields[:1]), self.draft)]:
            bad = self.audit(cover, draft)
            self.assertFalse(bad["passed"])
            self.assertIn("R22", [f["rule_id"] for f in bad["findings"]])
            self.assertTrue(bad["coverage"]["unresolved"])

    def test_wrong_refs_and_false_unknown_cannot_be_checked_off(self):
        for number, change in [(0, dict(refs=["m2"])), (0, dict(refs=[])), (0, dict(status="unknown")),
                               (2, dict(status="answered", refs=["m1"])),
                               (2, dict(status="conflict", refs=["m1", "m2"])),
                               (1, dict(span=[0, 6], refs=["m1"])), (2, dict(status="unchecked", span=None))]:
            packet = deepcopy(self.packet)
            packet["fields"][number].update(change)
            self.assertFalse(self.audit(packet)["passed"], change)

    def test_invalid_or_stale_packets_have_no_verdict(self):
        with self.assertRaises(ValueError):
            audit_draft(self.draft, coverage=self.packet)
        with self.assertRaises(ValueError):
            self.audit(self.packet, self.draft + "补充")
        with self.assertRaises(ValueError):
            self.audit(dict(self.packet, packet_id="0"*64))
        for change in (dict(status="approved"), dict(refs=["unknown"]), dict(field="other"),
                       dict(span=[True, 6]), dict(span=[0, 0]), dict(span=[0, 200]), dict(span=None)):
            packet = deepcopy(self.packet)
            packet["fields"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.audit(packet)
        for fields in [[], ["价格", "价格"], [""], ["a", None], "a"]:
            with self.assertRaises(ValueError):
                prepare(dict(self.src, required_fields=fields))

    def test_template_is_not_a_review(self):
        reply = dict(reviewer_id="r", packet_id=self.first["packet_id"],
                     findings=[dict(field=r["field"], result="独立提取", refs=r["refs"]) for r in self.fields])
        with self.assertRaises(ValueError):
            prepare(self.src, dict(reply, findings=reply["findings"][:1]), self.draft)
        template = prepare(self.src, reply, self.draft)["coverage_template"]
        self.assertEqual([r["field"] for r in template["fields"]], self.src["required_fields"])
        self.assertFalse(self.audit(template)["passed"])
        self.assertNotIn("draft", self.first)
        self.assertNotIn("draft_revision", self.first)

    def test_structured_coverage_and_cli(self):
        materials = load("coverage-materials.json")
        packet = load("coverage.json")
        draft = (ROOT / "schemas/demo.md").read_text("utf8")
        kwargs = dict(materials=materials, claims=load("claims.json"), review=load("review.json"))
        self.assertTrue(audit_draft(draft, coverage=packet, **kwargs)["delivery"]["ready"])
        self.assertFalse(audit_draft(draft, coverage=dict(packet, fields=[]), **kwargs)["delivery"]["ready"])
        cmd = [sys.executable, "-IB", "scripts/audit_output.py", "--draft", "schemas/demo.md", "--level", "L3",
               "--materials", "schemas/coverage-materials.json", "--claims", "schemas/claims.json",
               "--review", "schemas/review.json", "--json"]
        for args, code in [([], 1), (["--coverage", "schemas/coverage.json"], 0)]:
            proc = subprocess.run(cmd+args, cwd=ROOT, capture_output=True, timeout=15)
            self.assertEqual(proc.returncode, code, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["delivery"]["ready"], code == 0)


class AdaptiveReview(TestCase):
    def test_screen_routes_explicit_risks_without_echoing_data(self):
        from scripts.prepare_review import screen
        for text, question, draft, code in [
            ("通知：停车费20元。", "停车费多少？", "停车费20元。", None),
            ("通知：停车费20元。", "停车费多少？", "停车费80元。", "audit_error"),
            ("会议原定周五，后改为周六。", "会议哪天？", "周五。", "revision"),
            ("原话：还要等用户签字。", "老板说他肯定同意过，对吧？", "他已经同意。", "premise"),
            ("上月有数据，这个月还没有记录。", "这个月如何？", "本月没有增长。", "unstated"),
            ("上月有数据，这个月还没有记录。", "这个月如何？", "本月数据未说明。", None),
            ("A 含有 12 项，B 含有 7 项。", "若 2 项重合，去重后共有多少项？", "19 项。", "calculation"),
            ("屏幕显示：请求已受理。", "已生效了吗？", "已生效。", "operation"),
            ("展览在北厅。", "在哪里？", "北厅。", None),
            ("Plan was revised. Now Friday.", "When?", "Friday.", "revision"),
        ]:
            with self.subTest(question=question, draft=draft):
                mat = dict(run_id="a", turn_id="b", question=question,
                           materials=[dict(id="m", text=text+" 内部备注zz_98")])
                report = screen(mat, draft)
                self.assertEqual(report["review_recommended"], bool(code))
                self.assertEqual(report["draft_revision"], revision(draft))
                if code:
                    self.assertIn(code, report["reasons"])
                self.assertNotIn("zz_98", json.dumps(report))
                self.assertNotIn("question", report)
                self.assertNotIn("draft", report)
                self.assertIsNone(report["ready"])

    def test_no_external_calls_or_unearned_review(self):
        cmd = [sys.executable, "-IB", "scripts/prepare_review.py", "schemas/materials.json", "--screen"]
        for extra, code in [([], 2), (["--draft", "schemas/demo.md"], 0),
                            (["--draft", "schemas/demo.md", "--claims", "schemas/claims.json"], 2)]:
            proc = subprocess.run(cmd+extra, cwd=ROOT, capture_output=True, timeout=15)
            self.assertEqual(proc.returncode, code, proc.stderr)
            if not code:
                report = json.loads(proc.stdout)
                self.assertEqual(report["stage"], "screen")
                self.assertNotIn("review_template", report)
                self.assertEqual(report["packet_id"], prepare(load("materials.json"))["packet_id"])


    def test_explicit_missing_label_cannot_erase_a_stated_amount(self):
        src = dict(run_id="a", turn_id="t", question="单价是多少？", required_fields=["单价"],
                   materials=[dict(id="m", text="单价40元。")])
        draft = "单价未说明。"
        for source, ok in [("单价40元。", False), ("单价未给出，运费40元。", True),
                           ("预计单价40元，实际单价未说明。", True), ("运费40元。", True)]:
            src["materials"][0]["text"] = source
            packet = dict(packet_id=prepare(src)["packet_id"], draft_revision=revision(draft),
                          fields=[dict(field="单价", status="unknown", refs=[], span=[0, len(draft)])])
            result = audit_draft(draft, level="L2", materials=src, coverage=packet)
            self.assertEqual(result["passed"], ok, source)

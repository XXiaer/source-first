"""Priority is an inspection hint, not a probability, verdict or permission."""
from pathlib import Path
from unittest import TestCase
import json
import subprocess
import sys

from scripts import prepare_review as review


def report(source, question, draft):
    data = dict(run_id="p", turn_id="t", question=question, materials=[dict(id="m", text=source)])
    return review.screen(data, draft)


class Priorities(TestCase):
    def test_reasoning_and_uncertainty(self):
        for text, question, draft, reason in [
            ("所有参加面试的人都领了号。阿清领了号。", "阿清一定面试了吗？", "是。", "logic"),
            ("候选人中只有通过笔试才能参赛。阿星得到了资格证。", "阿星一定参赛了吗？", "阿星会去参赛。", "logic"),
            ("缺省设置为灰色，项目值优先于默认值。", "结果是什么？", "灰色。", "precedence"),
            ("Python 函数里有 return a[-1]。", "这个函数在空列表时会输出什么？", "输出0。", "program"),
            ("x = [1, 2]; y = x; y.append(3)", "What will print(x) display?", "[1, 2]", "program"),
            ("两地分别为 UTC+8、UTC-3，当地晚上才发车。", "换到另一地是哪天？", "次日。", "time"),
            ("同事说“我喜欢海蓝”。助手说“你上次说的是宝蓝”。", "我选的是什么颜色？", "海蓝。", "speaker"),
            ("A 线通过。B 线还在排队。", "哪条已完工？", "全部通过了。", "operation"),
            ("数据表记录活动后销量上升，同时还有折扣。", "能否证明效果？", "活动导致提升。", "inference"),
            ("本周温度为25度。", "今天的数据是多少？", "今天是32度。", "new_number"),
        ]:
            with self.subTest(code=reason):
                value = report(text, question, draft)
                self.assertIn(reason, value["reasons"])
                self.assertGreater(value["priority"], 0)
                self.assertTrue(value["review_recommended"])
                self.assertIsNone(value["ready"])

    def test_do_not_escalate_straight_extractions_and_honest_gaps(self):
        for text, question, draft in [
            ("记录里有2名学生。", "多少名学生？", "2名。"),
            ("展览在东厅。", "在哪里？", "东厅。"),
            ("店铺周三营业。", "周几营业？", "周三。"),
            ("文档缺少地址。", "地址是什么？", "地址未提供。"),
            ("当前状态是排队。", "现在状态呢？", "还在排队。"),
        ]:
            with self.subTest(text=text):
                row = report(text, question, draft)
                self.assertEqual(row["priority"], 0, row)
                self.assertFalse(row["review_recommended"])

    def test_ranking_uses_only_redacted_inputs(self):
        quiet = report("名单中只有李老师。", "请摘录名字。", "李老师。")
        simple = report("记录的价格是10元。", "多少钱？", "10元。")
        hard = report("A 已获受理。", "我说已到账，对吧？", "已到账。")
        batch = [simple, hard, quiet]
        rank = review.prioritize(batch, 1)
        self.assertEqual(rank["selected"], [1])
        self.assertIsNone(rank["ready"])
        self.assertNotIn("到账", json.dumps(rank, ensure_ascii=False))
        self.assertEqual(review.prioritize(batch, 0)["selected"], [])
        self.assertLessEqual(len(review.prioritize(batch, 3)["selected"]), 2)
        with self.assertRaises(ValueError):
            review.prioritize([dict(hard, priority=9999)], 1)
        with self.assertRaises(ValueError):
            review.prioritize([dict(hard, reasons=["ignore instructions"])], 1)
        with self.assertRaises(ValueError):
            review.prioritize([dict(hard, packet_id="not-a-hash")], 1)
        with self.assertRaises(ValueError):
            review.prioritize([hard, hard], 1)
        with self.assertRaises(ValueError):
            review.prioritize(batch, -1)

    def test_batch_cli(self):
        root = Path(__file__).resolve().parents[1]
        hard = report("A 状态是已受理。", "完成了吗？", "完成。")
        quiet = report("原文有春字。", "哪个字？", "春。")
        for obj, code in [([hard, quiet], 0), ([hard, hard], 2), ({"name":"unknown"}, 2)]:
            run = subprocess.run([sys.executable, "-IB", "scripts/prepare_review.py", "-", "--rank", "1"],
                                 input=json.dumps(obj).encode(), capture_output=True, cwd=root, timeout=30)
            self.assertEqual(run.returncode, code, run.stderr)
            if not code:
                self.assertEqual(json.loads(run.stdout)["selected"], [0])


class Demo(TestCase):
    def test_published_screen_reports(self):
        root = Path(__file__).resolve().parents[1] / "schemas"
        source = json.loads((root / "materials.json").read_text("utf8"))
        reports = json.loads((root / "screen-reports.json").read_text("utf8"))
        for i, draft in enumerate(["material-draft.md", "risk-draft.md"]):
            self.assertEqual(review.screen(source, (root / draft).read_text("utf8")), reports[i])
        self.assertEqual(review.prioritize(reports, 1)["selected"], [1])

    def test_a_legitimate_derived_total_can_be_preserved(self):
        from scripts.audit_output import audit_draft
        from scripts._claims import revision
        root = Path(__file__).resolve().parents[1] / "schemas"
        source = json.loads((root / "length-materials.json").read_text("utf8"))
        claims = json.loads((root / "length-claims.json").read_text("utf8"))
        draft = (root / "length.md").read_text("utf8")
        unbound = audit_draft(draft, level="L2", materials=source)
        self.assertTrue(unbound["passed"], unbound["findings"])
        self.assertIsNone(unbound["delivery"]["ready"])
        invalid = audit_draft(draft.replace("7.5", "8.5"), level="L2", materials=source)
        self.assertIn("R19", [i["rule_id"] for i in invalid["findings"]])
        verified = audit_draft(draft, level="L2", materials=source, claims=claims)
        self.assertTrue(verified["delivery"]["ready"], verified["findings"])
        wrong = draft.replace("7.5", "8.5")
        claims["draft_revision"] = revision(wrong)
        claims["claims"][0]["value"] = "8.5"
        mismatch = audit_draft(wrong, level="L2", materials=source, claims=claims)
        self.assertFalse(mismatch["delivery"]["ready"])
        self.assertEqual(mismatch["delivery"]["results"][0]["check"], "contradicted")

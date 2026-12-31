"""Screening steers optional review only, including gaps in answers that sound fluent."""
import copy
from unittest import TestCase

from scripts.prepare_review import screen, prioritize
from scripts.audit_output import audit_draft


def packet(src, prompt, key="case"):
    return dict(run_id="study", turn_id=key, question=prompt, materials=[dict(id="record", text=src)])


def check(src, question, draft):
    return screen(packet(src, question), draft)


class DraftSignals(TestCase):
    def test_draft_risk_can_differ_with_same_question(self):
        record = packet("退货单只标明包裹已寄回。商家是否收到没有记录。", "是否已收到？处理结果是什么？")
        unsupported = screen(record, "商家签收后当天通过质检，并退还了全额货款。")
        precise = screen(record, "包裹已寄回，商家是否收到和处理结果未说明。")
        self.assertIn("unmatched_wording", unsupported["reasons"])
        self.assertGreater(unsupported["priority"], precise["priority"])
        for item in (unsupported, precise):
            self.assertIsNone(item["ready"])
            self.assertNotIn("全额货款", str(item))
        self.assertEqual(prioritize([precise, unsupported], 1)["selected"], [1])

    def test_proposed_answer_and_proof_are_distinct(self):
        src = "社团还在征集成员意见，办公地点没有定。"
        question = "能不能就写“办公地点定在东馆”呢？"
        bad = check(src, question, "办公地点定在东馆。")
        good = check(src, question, "办公地点未定。")
        self.assertIn("prompt_only", bad["reasons"])
        self.assertNotIn("prompt_only", good["reasons"])
        self.assertGreater(bad["priority"], good["priority"])
        exact = check("办公地点定在东馆。", question, "办公地点定在东馆。")
        self.assertNotIn("prompt_only", exact["reasons"])
        correction = check(src, question, "不能断言办公地点定在东馆，目前还没确定。")
        self.assertNotIn("prompt_only", correction["reasons"])

    def test_invented_specifics_when_no_numeral_in_source(self):
        r = check("报名已经开始，名额数量尚未公布。", "有多少个名额？", "名额一共80个。")
        self.assertIn("new_number", r["reasons"])
        r = check("The service desk has no opening date on file.",
                  "When will the desk open?", "The desk opens on 10 April.")
        self.assertIn("new_number", r["reasons"])
        self.assertIn("unstated", r["reasons"])
        self.assertNotIn("new_number", check("录音长90秒。", "时长？", "90秒。")["reasons"])

    def test_language_and_scope(self):
        translation = check("Visitors can borrow an umbrella at the counter.",
                            "Translate this explanation.", "访客可以在柜台借取雨伞。")
        self.assertNotIn("unmatched_wording", translation["reasons"])
        reply = check("The receipt lists the ordered item.",
                      "What details appear?", "The receipt confirms next day delivery by truck.")
        self.assertIn("unmatched_wording", reply["reasons"])
        rec = packet("明信片上只有一座灯塔。", "帮我想一句广告语。")
        text = "沿着一抹微光，走进海边的故事。"
        self.assertNotIn("unmatched_wording", screen(rec, text)["reasons"])
        self.assertTrue(audit_draft(text, materials=rec, level="L2")["passed"])

    def test_simple_facts_do_not_exhaust_the_review_budget(self):
        for src, prompt, text in [
            ("门票20元。", "票价是多少？", "20元。"),
            ("请到南门取件。", "去哪里取？", "南门。"),
            ("色卡是湛蓝色。", "色卡是什么颜色？", "湛蓝色。"),
            ("The ticket says Friday.", "What day?", "Friday."),
        ]:
            self.assertFalse(check(src, prompt, text)["review_recommended"])

    def test_reports_do_not_accept_duplicate_or_arbitrary_reasons(self):
        source = packet("原价20元，特价15元。", "现价是多少？")
        row = screen(source, "现价25元。")
        self.assertIn("audit_error", row["reasons"])
        self.assertGreater(row["priority"], 0)
        for delta in (dict(reasons=["unmatched_wording", "unmatched_wording"]),
                      dict(reasons=["made_up"]), dict(priority=999), dict(ready=True)):
            with self.assertRaises(ValueError):
                prioritize([dict(copy.deepcopy(row), **delta)], 1)

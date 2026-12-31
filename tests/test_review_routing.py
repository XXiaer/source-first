"""The optional review queue can prioritize risky answers without attesting to them."""
from unittest import TestCase
from scripts import prepare_review as review


def report(text, question, draft):
    return review.screen(dict(run_id="study", turn_id="case", question=question,
                              materials=[dict(id="m", text=text)]), draft)


class ReviewRouting(TestCase):
    def test_condition_preserved_vs_guaranteed(self):
        for src, prompt, good, bad in [
            ("We hope to reopen the shop in May if repairs finish.", "When is the reopening?",
             "The team hopes to reopen in May if repairs finish.", "The shop will reopen in May."),
            ("只有凭证有效才可入场。", "谁能入场？", "凭证有效才可入场。", "所有人都可以入场。"),
            ("If the payment clears, the desk will issue a ticket.", "What happens next?",
             "付款成功后才能出票。", "已经出票。"),
            ("Refunds are allowed only if the seal is intact.", "Can we return this?",
             "需要封条完整，是否符合条件还不确定。", "Yes, we can return it."),
        ]:
            with self.subTest(src=src):
                safer, reviewable = (report(src, prompt, d) for d in (good, bad))
                self.assertIn("lost_condition", reviewable["reasons"])
                self.assertNotIn("lost_condition", safer["reasons"])
                self.assertGreater(reviewable["priority"], safer["priority"])

    def test_multi_question_and_unstated_result(self):
        for src, prompt, good, bad in [
            ("The shipment left on Monday. No arrival time was recorded.",
             "When did it leave and when did it arrive?", "周一发出，到达时间未说明。", "周一发出，周二送达。"),
            ("工单目前仍在等待审核。", "工单状态如何？最终决定是什么？",
             "待审核，结果尚未公布。", "工单等待审核，最终决定同意。"),
            ("One signed form is on file. The second is missing.",
             "Which form is on file? What about the other one?", "第一份已签字，第二份缺失。", "The second is signed."),
        ]:
            with self.subTest(prompt=prompt):
                a, b = (report(src, prompt, d) for d in (good, bad))
                self.assertIn("multiple_requests", b["reasons"])
                self.assertIn("unresolved_detail", b["reasons"])
                self.assertNotIn("unresolved_detail", a["reasons"])
                self.assertGreater(b["priority"], a["priority"])
                self.assertIsNone(b["ready"])
                self.assertNotIn(src, str(b))

    def test_spreadsheet_and_language_boundaries(self):
        a = report("B2 是单价，C2 是数量，D2 是折扣。", "应付总额的公式？", "=SUM(B2:D2)")
        self.assertIn("program", a["reasons"])
        a = report("10 members entered, 7 stayed.", "How many stayed?", "7 members stayed.")
        self.assertNotIn("lost_condition", a["reasons"])
        for src, q, reply in [
            ("The West office is near the park.", "Translate this sentence.", "西区办公室在公园附近。"),
            ("The price is 20 euros.", "What is the price?", "20 euros."),
            ("The venue is closed.", "What is its status?", "Closed."),
            ("There are no flags.", "Any flags?", "No flags."),
            ("Aisha wrote a program.", "Who wrote it?", "Aisha."),
        ]:
            with self.subTest(src=src):
                self.assertFalse(report(src, q, reply)["review_recommended"])

    def test_impossible_discounts_are_rejected(self):
        row = report("任务已入队。", "已成功吗？", "已成功。")
        for flags in (["close_extract"], ["audit_error", "close_extract"]):
            with self.assertRaises(ValueError):
                review.prioritize([dict(row, reasons=flags, priority=review._priority(flags))], 1)

    def test_ties_are_content_bound_not_order_dependent(self):
        data = [report("只有申请通过才可进场。", "可以吗？", d) for d in ("可以进场。", "已经进场。")]
        self.assertEqual(data[0]["priority"], data[1]["priority"])
        chosen = []
        for trial in (data, data[::-1]):
            index = review.prioritize(trial, 1)["selected"][0]
            chosen.append(trial[index]["draft_revision"])
        self.assertEqual(chosen[0], chosen[1])

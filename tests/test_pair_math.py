"""Conservative arithmetic on two explicit and aligned observations."""
from unittest import TestCase

from scripts.audit_output import audit_draft
from scripts import quantity_check


def report(source, answer):
    return audit_draft(answer, level="L2", materials=dict(run_id="t", turn_id="test", question="请核对。",
                                                         materials=[dict(id="m1", text=source)]))


class PairMath(TestCase):
    def pairs(self, rows):
        for source, good, bad in rows:
            for text, match in ((good, True), (bad, False)):
                with self.subTest(answer=text):
                    result = report(source, text)
                    self.assertEqual(result["passed"], match, result["findings"])

    def test_explicit_overlap_and_goal(self):
        source = "A 活动有17人参加，B 活动有9人参加。其中4人两项都参加了。每项内部已经去重。预计有25人不同的参与者。"
        self.pairs([
            (source, "共有22人至少参加了一项。", "共有26人至少参加了一项。"),
            (source, "去重后共22人，比预计少3人。", "去重后共22人，比预计多3人。"),
            (source, "合计26人次，去重后22人。", "合计22人次，去重后26人。"),
            ("甲组有15人，乙组有16人，交集人数为5人。", "去重后有26人。", "去重后有31人。"),
            ("Day one drew 55 people and day two drew 40 people. 20 people attended both days.",
             "There were 75 distinct people in total.", "There were 95 distinct people in total."),
            ("They counted 19 people in the first session and 7 in the second. 4 people attended both sessions.",
             "There were 22 people in total.", "There were 26 people in total."),
        ])

    def test_total_visits_is_not_a_distinct_visitor_count(self):
        self.pairs([
            ("At two sites, we observed 51 visits at one and 29 at the other. Repeat visits were possible.",
             "The total was 80 visits.", "The total was 80 visitors."),
            ("周五有13人次，周六有18人次。", "两天合计31人次。", "两天共31人。"),
            ("总馆记录50人次，分馆记录20人次。", "共计70人次。", "合计有30人次。"),
        ])

    def test_pairs_of_counts_must_not_silently_accept_an_arbitrary_formula(self):
        for source, clause, n, u in [
            ("甲组有15人，乙组有16人。", "去重后有31人。", 31, "人"),
            ("甲组有15人，乙组有16人，交集人数为30人。", "共计1人。", 1, "人"),
            ("预计13人次，实际18人次。", "合计31人次。", 31, "人次"),
            ("Two sites recorded 6 visits and 8 visitors.", "Total 14 visits.", 14, "人次"),
            ("共20人次，其中网站8人次。", "合计28人次。", 28, "人次"),
            ("上周13人次，本周18人次，另有12人次。", "合计31人次。", 31, "人次"),
            ("其中6人次和8人次都已计入上述总数。", "合计14人次。", 14, "人次"),
            ("X has 12 people. Y has 11 people. About 2 people attended both groups.",
             "Total 21 people.", 21, "人"),
            ("甲组10人，乙组9人，5人两项都没参加。", "去重有14人。", 14, "人"),
        ]:
            with self.subTest(source=source):
                self.assertFalse(quantity_check.exact_derivation(clause, source, str(n), u))

    def test_period_totals_and_per_day_do_not_mix(self):
        source = "三月开放15天，共接待300人次。四月开放20天，共接待360人次。"
        self.pairs([
            (source, "三月日均20人次，四月日均18人次。", "四月日均20人次。"),
            (source, "平均每天从20人次降至18人次。", "平均每天从18人次升至20人次。"),
            (source, "四月比三月多了60人次。", "四月比三月少了60人次。"),
            (source, "日均减少了2人次。", "日均增加了2人次。"),
            (source, "每日平均下降了2人次。", "每日平均下降了60人次。"),
        ])

    def test_two_filled_counts_are_scoped_to_seats(self):
        source = "In March the class filled 18 of 20 seats. In April it filled 21 of 30 seats."
        self.pairs([
            (source, "Occupancy fell from 90% to 70%.", "Occupancy rose from 70% to 90%."),
            (source, "Occupancy fell by 20 percentage points.", "Occupancy fell by 20%."),
            (source, "April occupancy was 70%.", "April occupancy was 90%."),
            (source, "March occupancy was 90%.", "March occupancy was 70%."),
        ])

    def test_same_rate_and_shortfall_against_goal(self):
        source = ("Route N had 9 out of 10 trips arrive on time. "
                  "Route P had 18 out of 20 trips arrive on time. Each route had a goal of 95%.")
        self.pairs([
            (source, "The routes tied at 90%.", "The routes tied at 85%."),
            (source, "Both fell short by 5 percentage points.", "Both fell short by 5%."),
        ])

    def test_rate_alignment_and_zero_denominators(self):
        for s, draft in [
            ("In May 12 of 20 seats were filled. In June 12 of 30 assignments were late.", "Occupancy fell by 20 percentage points."),
            ("In May we filled 0 of 0 seats. In June we filled 12 of 20.", "Occupancy rose from 0% to 60%."),
            ("In March we filled 12 of 20 seats. In May we filled 15 of 20.", "April occupancy was 60%."),
            ("The box held 8 of 10 toys and 8 of 10 badges.", "Occupancy was 80%."),
            ("In May we filled 10 of 20 seats. In June we filled 18 of 20.", "The routes tied at 90%."),
        ]:
            with self.subTest(s=s):
                self.assertFalse(report(s, draft)["passed"])

    def test_silent_month_modals_and_repeated_values(self):
        seats = "In April a class filled 8 of 10 seats. In May it filled 3 of 6. The goal in May was 90%."
        trips = ("The first route saw 18 out of 20 trips arrive on time. "
                 "The second route saw 9 out of 10 arrive on time. Both had a goal of 95%.")
        self.pairs([
            (seats, "Occupancy fell from 80% to 50%.", "Occupancy rose from 80% to 50%."),
            (seats, "The share of seats filled fell by 30 percentage points to 50%.",
             "The share of seats filled rose by 30 percentage points to 50%."),
            (trips, "The routes tied at 90%.", "The routes tied at 80%."),
            (trips, "Both routes fell short by 5 percentage points.", "Both routes rose by 5 percentage points."),
        ])

    def test_corrected_visit_counts_are_not_components_to_add(self):
        for s in ("原来记录为 40 人次，更正为 60 人次。", "The count was 40 visits, later corrected to 60 visits.",
                  "上限是40人次，另一个项目上限60人次。", "It may total 40 visits or 60 visits.",
                  "周五有大约40人次，周六有60人次。"):
            with self.subTest(source=s):
                self.assertFalse(report(s, "合计100人次。")["passed"])

    def test_feedback_counts_and_rate_move_in_opposite_directions(self):
        s = "二月收到40份反馈，其中8份建议加场。三月收到80份反馈，其中12份有同一建议。"
        self.pairs([
            (s, "数量从8份增加到12份。", "数量从8份减少到12份。"),
            (s, "建议占比从20%降到15%。", "建议占比从20%升到15%。"),
            (s, "三月占比下降了5个百分点。", "三月占比上升了5个百分点。"),
            (s, "三月比二月多了4份这样的建议。", "三月比二月少了4份这样的建议。"),
        ])

    def test_qualification_and_correction_are_not_opposite_events(self):
        from scripts import statement_check
        for source, answer in [
            ("规定两人签字才算通过。一人签字，另一人暂缓。", "提案尚未通过。"),
            ("只有申请通过才能发货。没有提交申请。", "申请尚未通过。"),
            ("货品已签收。更正没有改动签收数量。", "货品已签收。"),
            ("周五签收了样品。备注没有更改签收时间。", "已签收样品。"),
        ]:
            with self.subTest(text=source):
                self.assertIsNone(statement_check.problem(answer, source))
        self.assertIsNotNone(statement_check.problem("提案尚未通过。", "提案已通过。"))
        self.assertIsNotNone(statement_check.problem("货品已签收。", "货品没有签收。"))

    def test_qualifiers_outside_the_sum_do_not_block_it(self):
        s = ("There were 11 visits to the north stand and 16 to the south stand. "
             "A visitor could enter either stand or both. These were visit counts.")
        self.pairs([(s, "There were 27 visits in all.", "There were 27 distinct visitors in all.")])

    def test_ambiguous_bases_cannot_pass_by_numerical_coincidence(self):
        for source, answer in [
            ("A 有14人，B 有15人，另外4人未登记两项都参加。", "去重后共有25人。"),
            ("甲组14人，乙组15人，4人两项都参加。", "去重后有25名学生。"),
            ("The first leg saw 10 visits and 7 to 20 more visits are expected.", "Total 17 visits."),
            ("Day one had 20 people, day two had 30 people. About 10 people attended both days.",
             "There were 40 distinct people."),
            ("甲组本月打卡60人次，乙组本月打卡20人次。", "甲组总计80人次。"),
            ("实际分别为30人次和25人次。", "预计合计55人次。"),
            ("三月开放10天，接待200人次。四月开放10天，接待100人次。", "三月日均10人次。"),
            ("三月开放10天，接待200人次。四月开放10天，接待100人次。", "二月比三月少了100人次。"),
            ("In April we filled 3 of 7 seats. In May we filled 2 of 4.", "April occupancy was 43%."),
            ("In April we filled 3 of 6 seats. In May we filled 2 of 4.", "March occupancy was 50%."),
            ("In June we filled 3 of 6 seats. In July we may fill 3 of 4.", "July occupancy was 75%."),
        ]:
            with self.subTest(answer=answer):
                self.assertFalse(report(source, answer)["passed"])

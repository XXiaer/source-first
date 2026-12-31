"""Differentiate the requested operation, its observed result and a missing outcome."""
from unittest import TestCase
from scripts import statement_check
from scripts.audit_output import audit_draft


class ResultScope(TestCase):
    def check(self, cases):
        for source, supported, unsupported in cases:
            packet = dict(run_id="local", turn_id="t1", question="请据此核对。", materials=[dict(id="m1", text=source)])
            for answer, expected in ((supported, True), (unsupported, False)):
                with self.subTest(record=source, answer=answer):
                    result = audit_draft(answer, level="L2", materials=packet)
                    self.assertEqual(result["passed"], expected, result["findings"])
                    if not expected:
                        self.assertIn("R21", [f["rule_id"] for f in result["findings"]])
                    self.assertIsNone(result["delivery"]["ready"])

    def test_tests_must_run_before_reporting_an_outcome(self):
        code = "def test_upper():\n    assert upper('a') == 'A'"
        self.check([
            (code, "测试预期得到 A，CI 是否通过未知。", "这个测试在 CI 已通过。"),
            (code, "CI 结果未提供。", "测试没有通过。"),
            (code, "The test expects A. No CI result is given.", "The test failed in CI."),
            (code, "Whether CI passed is unclear.", "CI passed."),
            ("用例只定义了预期值。", "只有预期值。", "该用例已通过。"),
            ("测试预期返回 OK。", "预期返回 OK。", "实测返回 OK，测试通过了。"),
            ("Only the test source is provided.", "The outcome is not stated.", "The tests passed."),
            ("CI is queued for a test run.", "CI is queued.", "CI failed."),
        ])

    def test_execution_environments_and_negative_outcomes(self):
        self.check([
            ("测试用例本地运行通过。", "本地测试通过。", "CI 测试通过。"),
            ("M7 在测试环境运行通过。", "M7 在测试环境运行通过。", "M7 在生产环境运行通过。"),
            ("Tests passed locally.", "The tests passed locally.", "The tests passed in CI."),
            ("The CI run failed.", "CI failed.", "CI passed."),
            ("本地测试通过，CI 运行失败。", "CI 失败了。", "CI 测试通过。"),
            ("CI: 12 passed, 1 failed.", "One test failed in CI.", "All tests passed in CI."),
            ("CI 确认测试已通过。", "CI 已通过。", "测试在 CI 失败。"),
        ])

    def test_approval_and_delivery_are_distinct_stages(self):
        self.check([
            ("申请已经提交。", "已提交，审批结果未知。", "申请已经批准。"),
            ("回执 R7 已受理。", "R7 已受理。", "R7 已审批通过。"),
            ("Receipt for request A8: submitted.", "A8 was submitted.", "A8 was approved."),
            ("The proposal was received yesterday.", "Approval is not documented.", "The proposal was rejected."),
            ("已收到申请，正在审核。", "已收到申请。", "申请被拒绝。"),
            ("The parcels were shipped to Boston.", "The parcels shipped.", "The parcels were delivered."),
            ("包裹已寄出。", "已寄出，是否签收未说明。", "收件人已签收。"),
            ("包裹已交给承运商。", "只确认交给了承运商。", "收件人没有签收。"),
            ("申请 A7 已提交。申请 B7 已批准。", "B7 已批准。", "A7 已批准。"),
            ("Shipment T2 dispatched. Shipment T8 delivered.", "T8 was delivered.", "T2 was delivered."),
        ])

    def test_interpretation_does_not_break_correct_qualification(self):
        for source, draft in [
            ("申请已提交，后来已批准。", "申请已批准。"),
            ("提交后，审批通过。", "审批通过。"),
            ("提交申请。", "尚不能确定申请已通过。"),
            ("The request was submitted for approval.", "Approval has not been confirmed."),
            ("We shipped the order.", "We do not know whether it was delivered."),
            ("包裹已寄出。", "不能断定收件人已签收。"),
            ("The package was sent out and subsequently delivered.", "The package was delivered."),
            ("def test_one():\n    assert True\nCI run: passed", "CI passed."),
            ("The study reported a 95% CI.", "Intervals were calculated."),
            ("CI 里有测试脚本，实际运行通过。", "CI 测试通过。"),
            ("单元测试应验证接口可用。", "如果测试通过，按原计划部署。"),
            ("测试源文件仅含一个断言。", "无法判断测试是否通过。"),
            ("测试预期得到 OK。", "测试应该通过。"),
            ("The expected output is ready.", "Prepare a CI run to see if it passes."),
        ]:
            with self.subTest(answer=draft):
                self.assertIsNone(statement_check.problem(draft, source))

class Attribution(TestCase):
    def test_reading_holding_and_owning_do_not_establish_authorship(self):
        for source, ok, bad in [
            ("Ella owns the painting.", "Ella owns the painting.", "Ella painted the painting."),
            ("Sam read the report.", "Sam read the report.", "Sam wrote the report."),
            ("The photo shows Mia holding a book.", "Mia is holding a book.", "Mia wrote the book."),
            ("Hugo bought the sculpture.", "Hugo bought the sculpture.", "Hugo made the sculpture."),
            ("小周收藏了这幅画。", "小周收藏了这幅画。", "小周画了这幅画。"),
            ("这本书由程可保管。", "这本书由程可保管。", "这本书是程可写的。"),
            ("照片里小莫拿着一份报告。", "小莫拿着报告。", "小莫撰写了报告。"),
            ("这封信由李宁朗读。", "李宁朗读了信。", "李宁是这封信的作者。"),
        ]:
            with self.subTest(source=source):
                self.assertIsNone(statement_check.problem(ok, source))
                self.assertIsNotNone(statement_check.problem(bad, source))

    def test_role_checks_preserve_positive_evidence_and_uncertainty(self):
        for source, text in [
            ("Ella owns the painting and painted it herself.", "Ella painted the painting."),
            ("Hugo bought the sculpture. It was made by Hugo.", "Hugo made the sculpture."),
            ("Sam read the report.", "We don't know who wrote the report."),
            ("Mia owns the book.", "The author is unknown."),
            ("这本书由程可保管，书是她亲笔写的。", "这本书是程可写的。"),
            ("李宁朗读了这封信。", "无法判断李宁是否为作者。"),
            ("这幅画是小周画的，后来也由小周收藏。", "小周创作了这幅画。"),
            ("小黄喜欢读书。", "请写一份读书报告。"),
            ("I own a car.", "I wrote a book."),
        ]:
            with self.subTest(text=text):
                self.assertIsNone(statement_check.problem(text, source))

    def test_subject_value_links_are_not_interchangeable(self):
        for source, ok, wrong in [
            ("Ana collected 12 boxes. Bob collected 8 boxes.", "Ana collected 12 boxes.", "Bob collected 12 boxes."),
            ("Rae printed 18 labels. Ria printed 19 labels.", "Ria printed 19 labels.", "Ria printed 18 labels."),
            ("Alice received 8 certificates.", "Alice received 8 certificates.", "Bob received 8 certificates."),
            ("小王收到了8张票，小李收到了5张票。", "小王收到了8张票。", "小李收到了8张票。"),
            ("甲队完成了12项，乙队完成了9项。", "乙队完成了9项。", "乙队完成了12项。"),
        ]:
            with self.subTest(source=source):
                self.assertIsNone(statement_check.problem(ok, source))
                self.assertIsNotNone(statement_check.problem(wrong, source))

    def test_unrelated_sentences_do_not_break_units_or_aggregate_facts(self):
        for source, draft in [
            ("Bob bought 7 cups. Amy bought 4 cups.", "They bought 11 cups."),
            ("Alice received 8 certificates.", "The team received 8 certificates."),
            ("Bob printed 3 cards, then printed 5 cards.", "Bob printed 8 cards in total."),
            ("小王收到了3张票。小李收到了6张票。", "合计收到了9张票。"),
            ("甲队完成了7项，乙队完成了5项。", "甲队比乙队多完成了2项。"),
            ("旧记录：小周收到了3件。更正：小周收到了5件。", "小周收到了5件。"),
        ]:
            with self.subTest(draft=draft):
                self.assertIsNone(statement_check.problem(draft, source))

    def test_do_not_invent_conflicts_for_qualifications_or_common_subjects(self):
        for source, draft in [
            ("申请已经提交。", "该申请要获得批准。"),
            ("Sam read the report.", "The text does not say that Sam wrote the report."),
            ("测试代码已提交。", "测试通过这个模块实现。"),
            ("小陈保管这本书。", "这本书的作者未公布。"),
            ("信件原文由小张保管。", "小张的信件里没提到作者。"),
            ("Alice received 8 certificates. Bob received a note.", "Alice and Bob received 8 certificates."),
            ("The report was read by Jay.", "There is no evidence that Jay wrote this report."),
            ("The contract was submitted.", "It still needs to be approved."),
            ("我们已发货。", "要等客户签收。"),
            ("测试已运行。", "尚不清楚本次测试是否失败。"),
            ("Tests ran in CI.", "There is no proof that any tests passed."),
            ("Jordan owns the sculpture.", "It is not clear if Jordan made the sculpture."),
            ("The package was sent.", "Has the parcel been delivered?"),
        ]:
            with self.subTest(text=draft):
                self.assertIsNone(statement_check.problem(draft, source))

    def test_no_positive_or_negative_test_verdict_from_running_alone(self):
        for source, bad in [
            ("The tests were run in CI.", "The tests passed in CI."),
            ("Tests ran in CI.", "The tests failed."),
            ("单元测试已启动。", "测试通过。"),
            ("测试执行完毕。", "测试失败。"),
        ]:
            with self.subTest(text=bad):
                self.assertIsNotNone(statement_check.problem(bad, source))

class ChangeAndLogic(TestCase):
    def test_replaced_choice_can_be_reported_in_history_but_not_as_current(self):
        pairs = [
            ("用户：之前偏好黑色，现在改为偏好蓝色。", "用户现在偏好蓝色。", "用户现在偏好黑色。"),
            ("我以前喜欢喝茶，如今更喜欢咖啡。", "你现在更喜欢咖啡。", "你现在更喜欢喝茶。"),
            ("用户原先想要横版，后来改成竖版。", "用户现在要竖版。", "用户现在要横版。"),
            ("I used to prefer tea. Now I prefer coffee.", "You now prefer coffee.", "You still prefer tea."),
            ("The user chose blue, then switched to green.", "The current choice is green.",
             "The current choice is blue."),
        ]
        for s, ok, bad in pairs:
            with self.subTest(draft=bad):
                self.assertIsNone(statement_check.problem(ok, s))
                self.assertIsNotNone(statement_check.problem(bad, s))

    def test_limited_override_or_other_person_does_not_erase_the_default(self):
        for s, ok in [
            ("用户喜欢蓝色，这次改为绿色。", "用户平时喜欢蓝色。"),
            ("用户原本喜欢蓝色。助手后来改成红色。", "用户现在仍喜欢蓝色。"),
            ("用户说喜欢冬天。用户同事现在喜欢夏天。", "用户现在喜欢冬天。"),
            ("我以前喜欢喝茶，如今更喜欢咖啡。", "你以前喜欢喝茶。"),
            ("I prefer tea. Today only, I prefer coffee.", "You normally prefer tea."),
            ("I prefer tea. Now my sister prefers coffee.", "You still prefer tea."),
            ("The user chose blue, then switched to green.", "The user previously chose blue."),
            ("I chose red, then blue, then switched to red.", "My current choice is red."),
        ]:
            with self.subTest(draft=ok):
                self.assertIsNone(statement_check.problem(ok, s))

    def test_unsupported_converse_claims_are_narrow(self):
        for s, ok, bad in [
            ("如果下雨，就取消比赛。", "下雨就取消比赛。", "如果取消比赛，就一定下雨。"),
            ("如果达标，则获奖。", "达标就获奖。", "获奖就一定达标。"),
            ("只要入选，就会收到通知。", "入选就会收到通知。", "收到通知就一定入选。"),
            ("If it rains, the match is cancelled.", "If it rains, the match is cancelled.",
             "If the match is cancelled, it rains."),
            ("If a switch is on, the lamp glows.", "The converse is unknown.",
             "If the lamp glows, a switch is on."),
        ]:
            with self.subTest(draft=bad):
                self.assertIsNone(statement_check.problem(ok, s))
                self.assertIsNotNone(statement_check.problem(bad, s))

    def test_explicit_reverse_or_biconditional_is_allowed(self):
        for s, ok in [
            ("如果下雨，就取消比赛。如果取消比赛，就一定下雨。", "如果取消比赛，就一定下雨。"),
            ("当且仅当达标才能获奖。", "获奖就一定达标。"),
            ("如果达标，则获奖。", "获奖不一定达标。"),
            ("如果达标，则获奖。", "不能推出获奖就一定达标。"),
            ("If A grows, B drops. If B drops, A grows.", "If B drops, A grows."),
            ("If I travel, I buy tickets.", "If I buy tickets, I may travel."),
        ]:
            with self.subTest(claim=ok):
                self.assertIsNone(statement_check.problem(ok, s))

class ExplicitLinks(TestCase):
    def test_match_exact_nearby_quantity_and_verb(self):
        cases = [
            ("Ada counted four cases and Mia counted six cases.", "Ada counted four cases.", "Mia counted four cases."),
            ("John Allen tagged nineteen birds, while Jonas Allen tagged five birds.",
             "John Allen tagged nineteen birds.", "John Allen tagged five birds."),
            ("Amir sorted seven drawings. Jan sorted two drawings.", "Jan sorted two drawings.", "Amir sorted two drawings."),
            ("清晨，洪杉放下六箱果子，路峰放下五箱树叶。", "洪杉放下了六箱果子。", "路峰放下了六箱果子。"),
            ("现场记录，汪宁搬了十二袋沙，汪林搬了九袋沙。", "汪林搬了九袋沙。", "汪林搬了十二袋沙。"),
        ]
        for s, ok, wrong in cases:
            with self.subTest(label=wrong):
                self.assertIsNone(statement_check.problem(ok, s))
                self.assertIsNotNone(statement_check.problem(wrong, s))

    def test_distinguish_explicit_creator_and_holder(self):
        for source, ok, bad in [
            ("The watch belongs to Don. Sam made it.", "Don owns it. Sam made it.", "Sam owns it. Don made it."),
            ("Ada wrote a play. Carl bought the manuscript.", "Ada wrote it.", "Carl wrote it."),
            ("The owner is Lina. Beck painted it.", "Beck painted it.", "Lina painted it."),
            ("喻华设计了这把椅子，后来送给叶君。叶君没有参与设计。", "喻华设计了椅子。", "叶君是椅子的共同设计者。"),
            ("宋丹雕了木马，木马归蒋英所有。", "木马归蒋英所有。", "木马归宋丹所有。"),
        ]:
            with self.subTest(draft=bad):
                self.assertIsNone(statement_check.problem(ok, source))
                self.assertIsNotNone(statement_check.problem(bad, source))

    def test_no_overreach_with_shared_names_or_ambiguous_works(self):
        for source, text in [
            ("Amy and Leo made the lamp together. May owns it.", "Leo made the lamp with Amy."),
            ("Sam did not write the report. Ada wrote it.", "Ada wrote the report."),
            ("May wrote the first note. Ken wrote the second.", "Ken wrote the second note."),
            ("秦书画了一幅画。她邀请了同学。", "秦书画了一幅画。"),
            ("Eli bought ten boxes and carried seven. Ava bought seven boxes.", "Eli carried seven boxes."),
            ("Adele gave three pens to Lee. Lee gave three pens to Adele.", "Lee gave three pens to Adele."),
        ]:
            with self.subTest(draft=text):
                self.assertIsNone(statement_check.problem(text, source))

    def test_missing_steps_and_stages(self):
        for source, ok, bad in [
            ("新增用例：assert result == expected", "只知道预期结果。", "断言顺利通过。"),
            ("$ pytest --collect-only\n3 tests collected", "Only test collection is shown.", "All assertions passed."),
            ("项目办收到申请，待负责人复核。", "申请已收，等待复核。", "负责人已复核通过。"),
            ("审核组收到申请，明天才验收。", "审核组尚未验收。", "验收已通过。"),
            ("测试环境验收通过。生产环境安装完成，等待验收。", "测试环境验收通过。", "生产环境验收通过。"),
            ("The application was submitted. The review is scheduled.", "The application was submitted.",
             "The application was approved."),
            ("笔记本：周一交给快递，目前运输中。铅笔：买家已签收。", "铅笔已签收。", "笔记本已签收。"),
        ]:
            with self.subTest(draft=bad):
                self.assertIsNone(statement_check.problem(ok, source))
                self.assertIsNotNone(statement_check.problem(bad, source))

    def test_explicit_inverses_and_actor_changes_are_valid(self):
        for s, answer in [
            ("If the light goes out, the bell rings. The converse also holds.", "If the bell rings, the light goes out."),
            ("如果温度高，就开窗。反过来也成立。", "开窗就一定温度高。"),
            ("用户喜欢蓝色，后来助手选择红色。", "用户仍然喜欢蓝色。"),
            ("我喜欢数学。现在同学换成语文。", "我现在喜欢数学。"),
            ("我喜欢游泳。现在天气寒冷。", "我现在喜欢游泳。"),
            ("用户偏好墨色，后来同事改为绿色。", "用户现在偏好墨色。"),
            ("The writer submitted the manuscript.", "The report does not establish that it was approved."),
            ("The clerk signed for the package after it was shipped.", "The package was delivered."),
        ]:
            with self.subTest(answer=answer):
                self.assertIsNone(statement_check.problem(answer, s))

    def test_counted_item_stays_with_its_owner_when_actions_are_shared(self):
        s = "Sao checked seven mugs and Leroy checked five trays."
        self.assertIsNone(statement_check.problem("Leroy checked five trays.", s))
        self.assertIsNotNone(statement_check.problem("Leroy checked seven mugs.", s))

    def test_binding_must_preserve_the_unit(self):
        for t in ("Nina packed 12 pens and 8 pins.", "Nina packed 12 pens. Nina packed 8 pins."):
            self.assertIsNone(statement_check.problem("Nina packed 8 pins.", t))

    def test_a_result_can_be_recorded_in_other_words(self):
        for source, draft in [
            ("The decision lists the library as the winning applicant. Its application had been filed in January.",
             "The library application was approved."),
            ("陈姨提交了认领申请。分配结果明确由陈姨认领南门的花坛。", "陈姨获批认领南门的花坛。"),
            ("下午场申请分开审批。主办方新批的是晚场。", "主办方批准了晚场。"),
            ("出库清单只有装箱日期。学校收到一张签过字的收货单。", "学校已签收。"),
            ("The box shipped on Monday. The recipient’s signature is on the delivery receipt.", "It was delivered."),
            ("The request was submitted, then cleared by the board.", "It was approved."),
            ("The request is still pending.", "It has not been denied."),
            ("对方已提交申请，结果尚未决定。", "对方仍在等待答复，尚未被拒绝。"),
            ("本月发货两次。客户确认第二次到货。", "第二次已送达。"),
            ("An application for a desk is on file. The clerk authorized the change.", "The request was approved."),
            ("This plan needs approval before publication.", "If it is approved, proceed with publication."),
            ("The parcel was dispatched Monday. The courier delivered the package Wednesday.",
             "Delivery was confirmed on Wednesday."),
        ]:
            with self.subTest(text=draft):
                self.assertIsNone(statement_check.problem(draft, source))

    def test_unconfirmed_later_steps_with_a_scoped_receipt(self):
        for s, draft in [
            ("申请已提交，负责人尚未做出决定。", "负责人已批准。"),
            ("登记处已受理申请，审批结果待定。", "申请被拒绝。"),
            ("包裹已交给快递。", "包裹已签收。"),
            ("A request was submitted. No decision has been reached.", "The request was approved."),
            ("The package shipped this morning.", "The package was delivered this morning."),
        ]:
            with self.subTest(text=draft):
                self.assertIsNotNone(statement_check.problem(draft, s))

class TimeWindow(TestCase):
    def test_explicit_same_time_applies_only_to_revised_day(self):
        for source, good, bad in [
            ("用户：周一下午四点在正门见面。用户：改到周二，时间照旧。",
             "周二下午四点在正门见面。", "周二下午五点在正门见面。"),
            ("用户：原定周四上午9点看房。改到周日，钟点不变。",
             "周日上午9点看房。", "周日上午10点看房。"),
            ("先定周五晚六点，后来改到周六，钟点照旧。",
             "周六晚六点。", "周六晚七点。"),
        ]:
            with self.subTest(answer=good):
                self.assertIsNone(statement_check.problem(good, source))
                self.assertIsNotNone(statement_check.problem(bad, source))

    def test_closed_interval_does_not_reject_a_time_inside(self):
        for source, good, bad in [
            ("东门从早上七点关到九点。八点有车到站。", "八点东门还关着。", "十点东门还关着。"),
            ("南区从13:00开放到16:00。", "15:00南区开放。", "17:00南区开放。"),
        ]:
            with self.subTest(answer=good):
                self.assertIsNone(statement_check.problem(good, source))
                self.assertIsNotNone(statement_check.problem(bad, source))

    def test_one_day_can_have_multiple_events(self):
        for source, good, bad in [
            ("周一上午8点开门，下午4点关门。", "周一下午4点关门。", "周一下午4点开门。"),
            ("周五上午九点打印运单，傍晚六点快递员取件。", "周五傍晚六点快递员取件。", "周五上午九点快递员取件。"),
            ("周二9点集合，周三16点返程。", "周三16点返程。", "周二16点返程。"),
        ]:
            with self.subTest(answer=good):
                self.assertIsNone(statement_check.problem(good, source))
                self.assertIsNotNone(statement_check.problem(bad, source))

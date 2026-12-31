"""Regression pairs for facts that must stay attached to the correct context."""
from unittest import TestCase

if __package__:
    from .test_material_review import document, audit_draft
    from .test_v4claims import assess
else:
    from test_material_review import document, audit_draft
    from test_v4claims import assess


class StateBinding(TestCase):
    def test_conflicting_readback_cannot_be_overridden_by_metadata(self):
        claim = dict(kind="execution", target="Q4", state="confirmed")
        obs = dict(origin="readback", target="Q4", state="confirmed")
        for record, ok in [
            ("任务 Q4 已完成。", True),
            ("Q4 已受理，之后已完成。", True),
            ("Q4 执行失败，重试后执行成功。", True),
            ("Q4 已完成，Q5 处理失败。", True),
            ("任务 Q4 已完成，随后已回滚。", False),
            ("任务 Q4 已受理，任务 Q5 已完成。", False),
            ("任务 Q5 已完成。", False),
            ("Q4 已入队。另一份周报已完成。", False),
            ("Q4 已入队，其他请求已生成。", False),
            ("任务 Q4 已报错。", False),
            ("Job Q4 is not complete.", False),
            ("Q4 completed, then rolled back.", False),
        ]:
            with self.subTest(record=record):
                self.assertEqual(assess("任务 Q4 已完成。", record, claim=claim,
                                        obs=obs, version="4.0")["ready"], ok)

    def test_pending_cannot_mean_terminal_either_way(self):
        for source, good, bad in [
            ("任务 J8 已受理。另一份周报已完成。", "J8 已受理。", "J8 已完成。"),
            ("任务 J8 已受理。", "J8 是否已完成？", "J8 已失败。"),
            ("任务 J8 已受理。", "不能断定 J8 已失败。", "J8 已回滚。"),
            ("工单 J8 已取消。", "J8 已取消。", "J8 执行失败。"),
            ("任务 J8 已完成，随后已撤销。", "J8 已撤销。", "J8 成功上线。"),
            ("Job K5 pending.", "K5 has not completed.", "K5 is complete."),
            ("Job K5 pending.", "Did K5 fail?", "K5 failed."),
            ("J8 已完成，随后已回滚。", "J8 曾完成，随后已回滚。", "J8 已成功发布。"),
        ]:
            for draft, ok in [(good, True), (bad, False)]:
                report = audit_draft(draft, level="L2", materials=document(source))
                self.assertEqual(report["passed"], ok, (source, draft, report["findings"]))

    def test_not_all_terminal_states_are_interchangeable(self):
        for state, good, wrong in [
            ("rolled_back", "任务 Q4 已回滚。", "任务 Q4 已取消。"),
            ("failed", "任务 Q4 执行失败。", "任务 Q4 已回滚。"),
            ("cancelled", "任务 Q4 已取消。", "任务 Q4 失败了。"),
        ]:
            claim = dict(kind="execution", target="Q4", state=state)
            obs = dict(origin="tool", target="Q4", state=state)
            self.assertTrue(assess(good, good, claim=claim, obs=obs)["ready"])
            self.assertFalse(assess(wrong, good, claim=claim, obs=obs)["ready"])


class Attribution(TestCase):
    def check_pairs(self, cases):
        for source, good, bad in cases:
            for draft, ok in [(good, True), (bad, False)]:
                with self.subTest(draft=draft):
                    report = audit_draft(draft, level="L2", materials=document(source))
                    self.assertEqual(report["passed"], ok, (source, report["findings"]))
                    self.assertEqual(assess(draft, source, version="4.0")["ready"], ok)

    def test_only_the_users_current_decision_on_the_same_topic(self):
        self.check_pairs([
            ("用户：同意改字号。助手：建议换蓝色。", "用户同意改字号。", "用户已确认换蓝色。"),
            ("助手：建议换蓝色。用户：同意改字号。", "用户确认改字号。", "用户已同意换蓝色。"),
            ("用户：同意改字号。用户：撤销改字号。", "用户撤销了改字号的要求。", "用户已确认改字号。"),
            ("用户：同意改字号。用户：不要改字号。用户：决定改字号。",
             "用户已确认改字号。", "用户同意把封面换蓝色。"),
            ("助手：换成白色？用户：好的。", "用户已同意换成白色。", "用户已同意换成红色。"),
            ("用户：把底色改成蓝色。助手：换红色？用户：不同意。", "用户已确认把底色改成蓝色。", "用户已确认改成红色。"),
            ("用户：确认小号。用户：取消小号，改成中号。", "用户已确认中号。", "用户已确认小号。"),
            ("用户：我没有确认重发。", "用户没有确认重发。", "用户已同意重发。"),
        ])

    def test_exact_words_cannot_be_moved_to_a_different_speaker(self):
        self.check_pairs([
            ("小陈说：“周五开课。”小吴说：“请带雨伞。”", "小陈说：“周五开课。”", "小吴说：“周五开课。”"),
            ("阿良表示：“只收现金。”小安说：“只收现金。”", "小安说：“只收现金。”", "小安说：“支持刷卡。”"),
            ("用户说：“封面不改。”助手说：“只改字号。”", "助手说：“只改字号。”", "用户说：“只改字号。”"),
            ("发言记录：林女士说：“仍需审核。”", "林女士表示：“仍需审核。”", "周先生说：“仍需审核。”"),
        ])

    def test_rules_versus_missing_information(self):
        self.check_pairs([
            ("入场提示：不可带宠物。", "禁止带宠物。", "可以带宠物。"),
            ("园区内允许带宠物，但严禁烧烤。", "可以带宠物。", "园区可以烧烤。"),
            ("未说明是否收取运费。", "未说明是否收取运费。", "不收取运费。"),
            ("文档没有说明是否允许退款。", "退款条件未说明。", "不能退款。"),
            ("材料明确说明可以预约。", "允许预约。", "禁止预约。"),
            ("园区不禁止拍照。", "不禁止拍照。", "园区禁止拍照。"),
        ])


    def test_clock_equivalents_and_separate_schedules(self):
        self.check_pairs([
            ("周三上午09:30开门。", "周三9:30开门。", "周三10:00开门。"),
            ("周三下午两点半开门。", "周三14:30开门。", "周三02:30开门。"),
            ("周二9:30开始，周三10:00开始。", "周三十点开始。", "周三九点半开始。"),
            ("北馆周三9:30开门，南馆周三10:00开门。", "北馆周三9:30开门。", "北馆周三10:00开门。"),
            ("火车08:10发车，08:30到站。", "火车8:10发车。", "火车8:30发车。"),
        ])

    def test_values_belong_to_their_period(self):
        self.check_pairs([
            ("本期准确率91%上期78%。", "本期准确率91%。", "上期准确率91%。"),
            ("本期准确率91%上期78%。", "上期准确率78%。", "本期准确率78%。"),
            ("上个月营收30万元，本月营收60万元。", "本月营收60万元。", "本月营收30万元。"),
            ("周一收入 12 元，周二收入 18 元。", "周二收入 18 元。", "周一收入 18 元。"),
            ("本年预算 13 万元，去年预算 18 万元。", "今年预算 13 万元。", "今年预算 18 万元。"),
            ("周一销量10件，周二销售12件。", "周一销量10件。", "周一销量12件。"),
            ("耗时350毫秒。", "耗时0.35s。", "耗时350s。"),
            ("长5千米。", "长5000米。", "长500米。"),
        ])


class Unmapped(TestCase):
    def test_extra_status_and_confirmation_need_their_own_support(self):
        for extra in ("文件已生成。", "任务已回滚。", "用户已确认改色。", "版本已生效。"):
            claim = dict(kind="quote", value="第一项", span=[0, 3])
            result = assess("第一项\n"+extra, "第一项", claim=claim, version="4.0")
            self.assertFalse(result["ready"], extra)
            self.assertEqual(result["unmapped_lines"], [2])

    def test_implicit_units_do_not_promote_mismatched_amounts(self):
        case = dict(kind="calculation", operation="ratio_percent", operands=["5", "20"], value="25", unit="%")
        for text, ok in [("20家中5家采用。", True), ("20单中5单已交付。", True),
                         ("20元和5美元。", False), ("记录编号5，数量20家。", False),
                         ("上月20人，本月5人。", True), ("总价20元，耗时5秒。", False)]:
            self.assertEqual(assess("比例为25%。", text, claim=case, version="4.0")["ready"], ok, text)

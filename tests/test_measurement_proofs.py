"""Bounded deductions must check dimensions, direction, labels and scope."""
from unittest import TestCase

if __package__:
    from .test_transfer import ok
    from .test_v4claims import assess
else:
    from test_transfer import ok
    from test_v4claims import assess


class Measurements(TestCase):
    def pairs(self, *rows):
        for src, good, bad in rows:
            for reply, valid in ((good, True), (bad, False)):
                with self.subTest(reply=reply):
                    self.assertEqual(ok(src, reply), valid, reply)

    def test_scale_a_named_measure_by_a_count(self):
        self.pairs(
            ("要准备4条彩带，每条长150厘米。", "总长6米。", "总长150厘米。"),
            ("每瓶含250毫升果汁，买了六瓶。", "果汁共1.5升。", "每瓶1.5升。"),
            ("5袋面粉，每袋净重0.4千克。", "面粉共重2000克。", "总重量5千克。"),
            ("录制了8段，每段时长90秒，不计间隙。", "总时长12分钟。", "每段12分钟。"),
            ("单本重300克，共有3本。", "总重量900克。", "总重量300克。"),
        )
        for src, wrong in [
            ("共2盒，有3瓶饮料，每瓶250毫升。", "共500毫升。"),
            ("每条1.2米，其中5条未制作。", "共完成6米。"),
            ("每袋重2千克，活动共3天。", "总重量6千克。"),
            ("第一批计划4瓶，每瓶500毫升，实际产量未知。", "实际装了2升。"),
        ]:
            self.assertFalse(ok(src, wrong), src)

    def test_remaining_and_added_quantities(self):
        self.pairs(
            ("瓶内原有2升，倒出450毫升。", "还剩1550毫升。", "还剩450毫升。"),
            ("布卷长12米，剪去65厘米。", "剩余11.35米。", "剩余12.65米。"),
            ("袋里原有三千克米，后来又加入500克。", "现有3500克。", "现有2500克。"),
            ("账户原有130元，随后扣除20元。", "余额110元。", "余额130元。"),
            ("样品重2千克，另一个样品重500克。", "前者重2千克。", "前者还剩1.5千克。"),
            ("水桶甲原有3升水，水桶乙倒出1升水。", "甲原有3升。", "甲剩余2升。"),
        )

    def test_amount_based_fee_has_to_apply_to_the_named_base(self):
        self.pairs(
            ("服务费按成交额的3%收取，成交额为500元。", "服务费15元。", "服务费500元。"),
            ("按票款的4%收取手续费，当天票款为250元。", "手续费10元。", "手续费12元。"),
            ("按收入的10%收取佣金，成本为100元。", "成本100元。", "佣金10元。"),
            ("佣金按销售额的5%收取，销售额200元，佣金上限6元。", "上限为6元。", "实际佣金10元。"),
        )

    def test_coordinated_subjects_keep_the_shared_group(self):
        self.pairs(
            ("甲组有12名新生和3名老生，乙组有9名新生和4名老生。",
             "乙组有4名老生。", "乙组有3名老生。"),
            ("甲组有12名初学者和3名熟练学员，乙组有9名初学者和4名熟练学员。",
             "乙组有4名熟练学员。", "乙组有4名初学者。"),
            ("试验组有20名成人和12名儿童。", "试验组有12名儿童。", "试验组有20名儿童。"),
        )

    def test_multiplication_cannot_invent_an_arbitrary_unit(self):
        for left, right, out, valid in [
            ("元", "件", "元", True), ("米", "段", "米", True), ("件", "元", "元", True),
            ("米", "米", "平方米", True), ("米", "米", "米", False), ("厘米", "厘米", "平方米", False),
            ("元", "秒", "元", False), ("元", "件", "美元", False), ("元", "元", "元", False),
            ("米", "秒", "千克", False), ("秒", "次", "秒", True),
        ]:
            with self.subTest(units=(left, right, out)):
                claim = dict(kind="calculation", operation="product", operands=["2", "3"], value="6",
                             unit=out, operand_units=[left, right])
                result = assess("结果6" + out + "。", "第一项2" + left + "，第二项3" + right + "。",
                                claim=claim, version="4.0")
                self.assertEqual(result["ready"], valid, claim)


    def test_omitting_input_units_does_not_disable_dimension_checks(self):
        for material, unit, valid in [
            ("长2米，宽3米。", "米", False),
            ("长2米，宽3米。", "平方米", True),
            ("每张2元，买了3张。", "美元", False),
            ("每张2元，买了3张。", "元", True),
            ("2元与3秒。", "元", False),
            ("2段各长3米。", "米", True),
            ("数值2和3。", "", True),
            ("数值2和3。", "米", False),
            ("账户2元。另有3元。", "元", False),
            ("编号2，3元。", "元", False),
            ("原价2元，3件。另一条包含2米。", "元", False),
        ]:
            with self.subTest(material=material, unit=unit):
                c = dict(kind="calculation", operation="product", operands=["2", "3"], value="6", unit=unit)
                result = assess("结果6" + unit + "。", material, claim=c, version="4.0")
                self.assertEqual(result["ready"], valid, (material, unit))

    def test_anchor_a_result_to_its_scope(self):
        self.pairs(
            ("小南说“周四演出吧。”小朱说“周四要出差。”两人最后商定周五演出。",
             "两人商定周五演出。", "两人商定周四演出。"),
            ("导演一度提议周二开机。最终确认周三开机。", "原来提议周二开机。", "最终确认周二开机。"),
            ("上周做了20枚印章，本周做了30枚印章。", "本周产量比上周增加50%。", "本周产量比上周增加10%。"),
        )

    def test_no_ratio_or_missing_scale_invented_from_two_counts(self):
        self.pairs(
            ("共有60名读者参加。34名读了甲、41名读了乙，每人至少读过一项。",
             "有15名读者两项都读了。", "有25名读者两项都读了。"),
            ("共有60名读者参加。34名读了甲、41名读了乙。", "34名读者读了甲。", "有15名读者两项都读了。"),
            ("活动共分4队，每队人数相同。参加者共36人。", "每队9人。", "每队8人。"),
            ("参加者共36人，分成4队，未说明各队人数。", "参加者共36人。", "每队9人。"),
        )


    def test_final_day_overrides_suggestions_not_original_wording(self):
        src = "林女士说：“周二见面吧。”小齐答：“周二我有课。”两人最后商定周三见面。"
        self.pairs(
            (src, "林女士和小齐定在周三见面。", "林女士和小齐定在周二见面。"),
            ("上周交付80枚印章，这周交付100枚印章。", "这周比上周增加25%。", "这周比上周增加20%。"),
        )
        self.assertTrue(ok(src, "林女士提议周二见面。"))
        self.assertTrue(ok(src, "林女士说：“周二见面吧。”"))

    def test_distinct_objects_and_qualifiers_restrict_deductions(self):
        for src, draft in [
            ("甲组领了3只瓶子，乙组的每瓶水量为600毫升。", "水量共1.8升。"),
            ("每瓶500毫升。大概需要三瓶。", "实际共用1500毫升。"),
            ("每袋2公斤，买了3袋大米，还要买面粉。", "面粉总重量6公斤。"),
            ("材料需要5根木条，样品长2米，每根价格另算。", "总长10米。"),
        ]:
            self.assertFalse(ok(src, draft), (src, draft))

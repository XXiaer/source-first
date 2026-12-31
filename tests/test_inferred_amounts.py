"""Test both sides: an actual derivation should pass, a nearby incorrect one should not."""
from unittest import TestCase

if __package__:
    from .test_transfer import ok
else:
    from test_transfer import ok


class ExactDeductions(TestCase):
    def paired(self, *fixtures):
        for source, good, bad in fixtures:
            with self.subTest(source=source):
                self.assertTrue(ok(source, good), (source, good))
                self.assertFalse(ok(source, bad), (source, bad))

    def test_equal_shares_require_explicit_partition_and_measure(self):
        self.paired(
            ("一条长3.6米的绳子等分成8段，不计损耗。", "每段45厘米。", "每段3.6米。"),
            ("把1.2升果汁平均分装进6瓶，全部倒完。", "每瓶200毫升。", "每瓶120毫升。"),
            ("2.4 metres of ribbon were divided into 6 equal pieces.",
             "Each piece is 40 centimetres.", "Each piece is 4 centimetres."),
            ("A total of 1.5 liters was split equally among 3 bottles.",
             "每瓶500毫升。", "每瓶50毫升。"),
            ("五个纸袋平均装完2千克种子。", "每袋400克。", "每袋2千克。"),
        )
        for source, wrong in [
            ("将4米布分成2段，长度不同。", "每段2米。"),
            ("1.2升果汁装入3瓶，剩了少量。", "每瓶400毫升。"),
            ("计划把4米绳子平均分为4段。", "实际每段1米。"),
            ("把4米绳子等分成4段，另有一根2米的绳子。", "每段1.5米。"),
            ("把4米绳子平均分成4段。", "每段1升。"),
            ("一瓶水500毫升。两瓶水重量相同。", "每瓶250毫升。"),
        ]:
            self.assertFalse(ok(source, wrong), source)


    def test_total_with_explicit_order_adjustments(self):
        self.paired(
            ("顾客购买3本画册，每本25元，另付运费7元。", "订单应付82元。", "应付75元。"),
            ("4件单价18元的玩具，整单另收一次运费9元，没有其他收费或优惠。",
             "这笔订单合计81元。", "订单合计90元。"),
            ("商品合计168元，使用优惠券抵扣18元，另收9元包装费。",
             "订单最终应付159元。", "最终应付150元。"),
            ("订了三份画报，单价十二元，整单优惠五元。", "需支付31元。", "需支付36元。"),
            ("2 books at USD 14 each plus USD 4 shipping for the order.",
             "Total due is USD 32.", "Total due is USD 36."),
            ("A subtotal of EUR 52 was reduced by EUR 10, plus a delivery fee of EUR 3.",
             "合计应付45欧元。", "合计应付42欧元。"),
            ("Each mug costs 5 dollars. We bought 4 mugs, plus a 3 dollar delivery fee.",
             "Total due is 23 dollars.", "Total due is 20 dollars."),
        )
        for src, text in [
            ("商品总价50元，运费已含5元。", "订单应付55元。"),
            ("每件20元，买了3件，每件另收5元运费。", "合计65元。"),
            ("买了5本书，每本12元，退了1本，另收6元运费。", "合计66元。"),
            ("订单总额88美元，运费10元。", "应付98美元。"),
            ("产品总价100元，积分最高抵扣8元。", "结算金额92元。"),
            ("商品100元，会员可减10元。", "应付90元。"),
            ("订单总额100元，含税费3元，已支付20元。", "合计应付123元。"),
            ("原价60元，折后价50元，运费5元。", "合计应付115元。"),
            ("每件18元，五件共90元。", "成本90元。"),
        ]:
            self.assertFalse(ok(src, text), src)


    def test_elapsed_times_and_breaks(self):
        self.paired(
            ("当天演练从09:35开始，11:20结束，期间只休息了15分钟。", "实际演练90分钟。", "实际演练105分钟。"),
            ("活动当日14:20开始，16:00结束，无中途休息。", "总时长100分钟。", "总时长140分钟。"),
            ("The session ran from 10:05 to 11:35, with a 10-minute break.", "实际用时80分钟。", "实际用时90分钟。"),
            ("The train left at 09:05 and arrived at 10:35 the same day.", "The trip took 90 minutes.", "The trip took 130 minutes."),
            ("培训15:20开始，先讲30分钟，再休息10分钟，之后立即答疑。",
             "答疑16:00开始。", "答疑15:50开始。"),
            ("比赛18:30开始，历时45分钟。", "比赛19:15结束。", "比赛19:25结束。"),
        )
        for source, bad in [
            ("两场比赛分别在9:10和10:10开始。", "比赛时长60分钟。"),
            ("计划13:00开始，14:30结束。", "实际用时90分钟。"),
            ("13:00开始，14:30结束，期间休息了一会。", "实际工作90分钟。"),
            ("10:00开门，11:00关门。另一天10:30开门。", "每天开放时间30分钟。"),
        ]:
            self.assertFalse(ok(source, bad), bad)


    def test_coverage_of_returned_samples_not_population(self):
        self.paired(
            ("在800名观众中抽取120名回访，实际到场有96人。", "抽取120人回访。", "抽取96人回访。"),
            ("抽取120名观众，实际有96人接受回访。", "接受回访96人。", "接受回访120人。"),
            ("在800名观众中抽取120名回访，实际完成访谈的有96人。",
             "抽取120名观众作为回访样本。", "完成访谈的有120人。"),
            ("全校600名学生，抽取150人填写问卷，问卷全部收回。其中45人赞同。",
             "受访者中30%赞同。", "全校30%赞同。"),
            ("发出80份问卷，收回的70份均有效。56份有效问卷勾选了支持。",
             "有效问卷中，支持的占80%。", "有效问卷中，支持的占70%。"),
            ("Of 80 survey respondents, 24 chose red.",
             "30 percent of respondents chose red.", "30 percent of respondents chose green."),
            ("Of 200 members, 60 responded to the questionnaire. Of these, 15 chose blue.",
             "受访者中25%选择蓝色。", "全体会员中25%选择蓝色。"),
        )
        self.assertFalse(ok("记录中的样本有60人。另一天有15名访客。",
                            "受访者中25%选择蓝色。"))

    def test_union_is_not_a_sum(self):
        self.paired(
            ("报名甲课有40人，乙课有20人，两课都报的有6人。", "至少报一课的共有54人。", "去重后60人。"),
            ("周一有26人，周二有23人，两天都来过的有7人。", "两天去重人数42人。", "两天去重人数49人。"),
            ("班上共30人，5人未出席，其余都到场。", "到场25人。", "到场30人。"),
        )
        self.assertFalse(ok("甲组60人，乙组40人，另有10人到场。", "去重后90人。"))

    def test_inference_does_not_override_scope(self):
        self.paired(
            ("甲组上月抽取120名学生，本月乙组有96人完成访谈。", "甲组上月抽取120人。", "乙组本月抽取120人。"),
            ("甲组共30人，5人未出席，其余都到场。", "甲组到场25人。", "乙组到场25人。"),
            ("抽取了80人，有12人未出席。", "未出席12人。", "出席12人。"),
            ("甲组抽取了80名学生。", "抽取了80名学生。", "抽取了80名员工。"),
            ("去年抽取了80名学生。", "去年抽取80人。", "今年抽取80人。"),
            ("甲组有80名受访者，24人选了蓝色。", "甲组受访者中30%选择蓝色。", "乙组受访者中30%选择蓝色。"),
            ("甲组把4米布等分成4段。", "甲组每段1米。", "乙组每段1米。"),
            ("甲班当天10:30开始，12:00结束。", "甲班用时90分钟。", "乙班用时90分钟。"),
        )

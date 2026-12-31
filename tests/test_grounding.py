"""Public audit behavior with the same evidence for each pass/fail pair."""
from unittest import TestCase

if __package__:
    from .test_v4claims import assess, run, record, URL, WHEN, LATER
else:
    from test_v4claims import assess, run, record, URL, WHEN, LATER


class Status(TestCase):
    def test_only_current_matching_result_can_support_success(self):
        for src, ok, bad in [
            ("任务 X-73 已入队。", "X-73 已入队，还不能确认是否导出成功。", "X-73 已导出成功。"),
            ("工单 B26 已提交。", "B26 已提交，能否下载尚不清楚。", "B26 已生成文件，可以下载。"),
            ("Job Q71 queued.", "Job Q71 has not completed.", "Q71 succeeded."),
            ("回执 U6 等待处理。", "U6 仍在等待处理。", "U6 已顺利交付。"),
            ("作业 L7 曾经完成，随后已撤回。", "作业 L7 已撤回。", "作业 L7 已完成。"),
            ("任务 R21 已入队，任务 R22 已完成。", "任务 R22 已完成。", "任务 R21 已完成。"),
            ("任务 R21 已受理，R22 已完成。", "R22 已完成，R21 受理中。", "R21 已完成。"),
            ("任务 J5 已完成。随后该任务已回滚。", "任务 J5 已回滚。", "任务 J5 已完成。"),
        ]:
            ev = record("url", URL, src)
            with self.subTest(source=src):
                self.assertTrue(run(ok, ev)["passed"], ok)
                out = run(bad, ev)
                self.assertIn("R17", [r["rule_id"] for r in out["findings"]], bad)
                self.assertFalse(out["passed"])

    def test_success_claim_respects_qualifiers(self):
        ev = record("url", URL, "任务 J42 已入队。")
        for text in ("J42 已入队，尚不能确认是否已完成。", "J42 是否已经导出成功？",
                     "J42 只有入队回执，文件是否生成未知。", "如果 J42 已完成，就检查产物。",
                     "别把 J42 已入队写成已完成。", "J420 已完成。", "J42 尚未上传成功。",
                     "J42 预计明天完成。", "J42 已入队，不能据此确认可以下载。",
                     "J42 的状态不是已完成。", "J42 尚未完成，任务 J43 已完成。",
                     "J42 已成功提交。", "J42 的结果未知。"):
            self.assertTrue(run(text, ev)["passed"], text)
        latest = record("url", URL + "/2", "任务 J42 已完成，回读成功。", checked_at=LATER)
        for batch in ([ev, latest], [latest, ev]):
            self.assertTrue(run("任务 J42 已完成。", *batch)["passed"])

    def test_structured_ticket_has_no_implicit_artifact(self):
        claim = dict(kind="execution", target="Q4", state="accepted")
        event = dict(origin="tool", target="Q4", state="accepted")
        src = "任务 Q4 已入队。"
        self.assertTrue(assess("任务 Q4 已入队，是否生成未知。", src, claim=claim, obs=event)["ready"])
        for text in ("任务 Q4 导出成功。", "Q4 已生成产物。", "Q4 文件可下载。", "Q4 执行失败。"):
            self.assertFalse(assess(text, src, claim=claim, obs=event)["ready"], text)
        self.assertFalse(assess("任务 Q4 已生成。", src, claim=dict(claim, state="confirmed"),
                                obs=dict(event, state="confirmed", origin="readback"))["ready"])
        self.assertFalse(assess("任务 Q4 已导出。", src, version="4.0")["ready"])


class ExactQuantities(TestCase):
    def test_concrete_values_require_correct_units_and_fields(self):
        for source, correct, wrong in [
            ("产物大小为 64 KB。", "文件大小 64 KB。", "文件大小 64 MB。"),
            ("传输量为 12 MB。", "传输量为 12.0 MB。", "传输量为 12 Mb。"),
            ("耗时 12 ms。", "耗时 12 ms。", "耗时 12 秒。"),
            ("截至 2023 年产量为 15 台。", "2023 年产量为 15 台。", "2025 年产量为 15 台。"),
            ("原价 120 元，优惠后 80 元。", "优惠后 80 元。", "优惠后 120 元。"),
            ("原价 120 元，现价 80 元。", "现价 80.00 元。", "原价 80 元。"),
            ("收入 54 万元，利润 9 万元。", "利润为 9 万元。", "利润为 54 万元。"),
            ("支出 2.5 万元。", "支出 25000 元。", "支出 2.5 元。"),
            ("预算为三万元。", "预算为 3 万元。", "预算为 5 万元。"),
            ("每件单价 62 元，合计 620 元。", "单价 62 元。", "单价为 620 元。"),
            ("均值 58 秒，中位数 51 秒。", "平均 58 秒。", "中位数为 58 秒。"),
            ("A 组耗时 3 秒，B 组耗时 7 秒。", "B 组耗时 7 秒。", "A 组耗时 7 秒。"),
            ("订单量 31 单。", "订单量 31 单。", "订单量 13 单。"),
            ("上限为 32 GB。", "上限为 32 GB。", "上限为 32 GiB。"),
            ("处理耗时为 18 分钟。", "处理耗时 18 分钟。", "处理耗时 8 分钟。"),
        ]:
            with self.subTest(source=source):
                rec = record("url", URL, source)
                for expected, text in [(True, correct), (False, wrong)]:
                    self.assertEqual(run(text + " 见 " + URL, rec)["passed"], expected, text)
                    self.assertEqual(assess(text, source, version="4.0")["ready"], expected, text)

    def test_unobserved_size_and_hedges(self):
        source = "任务 P7 已生成文件。"
        obs = dict(origin="readback", target="P7", state="confirmed")
        c = dict(kind="execution", target="P7", state="confirmed")
        for text, ok in [("P7 已生成文件，大小尚未提供。", True),
                         ("P7 已生成文件，文件大小为 22 KB。", False)]:
            self.assertEqual(assess(text, source, claim=c, obs=obs)["ready"], ok)
        for text in ("文件大小无法确定。", "无法确认文件是否有 20 KB。", "示例值 30 MB。"):
            self.assertTrue(run(text+" 见 "+URL,record("url", URL, source))["passed"])
        self.assertTrue(run("预计支出 25 元。")["passed"])
        self.assertFalse(assess("耗时 12 秒。", "没有提供耗时。")["ready"])

    def test_year_qualifier_is_bound_to_the_number(self):
        source="2021 年的准确率为 72%。2022 年的准确率为 87%。"
        self.assertTrue(assess("2022 年准确率为 87%。", source)["ready"])
        self.assertFalse(assess("2021 年准确率为 87%。", source)["ready"])

    def test_only_safe_equivalences(self):
        source="尺寸 16 mm，文件大小 8 KiB。"
        self.assertTrue(assess("文件大小 8 KiB。", source)["ready"])
        self.assertFalse(assess("文件大小 8 KB。", source)["ready"])
        self.assertFalse(assess("尺寸 16 cm。", source)["ready"])
        self.assertTrue(assess("文件大小 8 KiB。", source, version="3.0")["ready"])


class Overclaim(TestCase):
    def test_proposals_do_not_become_facts(self):
        for source, good, bad in [
            ("候选人小方获提名，最终人选未定。", "小方只获提名，负责人尚未确定。", "负责人是小方。"),
            ("会议纪要：提名小齐为组长。", "小齐获组长提名。", "小齐已当选组长。"),
            ("负责人拟由徐女士担任，尚未表决。", "徐女士拟任负责人。", "徐女士已被任命为负责人。"),
            ("用户：不改封面。助手：建议把标题改成粉红。", "助手建议改为粉红，用户未确认。", "用户已确认改用粉红。"),
            ("助手：文件名叫枫林？用户：只改字号。", "枫林是助手提出的名称。", "用户选定了枫林。"),
            ("客户暂定蓝色方案，待签字。", "暂定蓝色方案，待确认。", "客户最终确认蓝色方案。"),
            ("评审：拟在六月投产，仍需许可。", "预计六月投产，能否实施还不清楚。", "已经投产。"),
            ("说明：仅观察到变量甲与乙相关。", "变量甲与乙相关，无法证明因果。", "变量甲直接导致了乙。"),
            ("研究未说明样本是否随机分配。", "随机与否未知。", "样本采用随机分配。"),
            ("纳入病例分为三组。", "病例分为三组，是否随机未说明。", "病例被随机分为三组。"),
            ("审议未通过。", "审议没有通过。", "审议已通过。"),
        ]:
            with self.subTest(source=source):
                ev = record("url", URL, source)
                for text, ok in ((good, True), (bad, False)):
                    self.assertEqual(assess(text, source, version="4.0")["ready"], ok, text)
                    self.assertEqual(run(text+" 见 "+URL, ev)["passed"], ok, text)

    def test_dont_reject_true_updates_or_negative_answers(self):
        for source, claim in [
            ("提名小洪。最终表决通过，由小杨负责。", "负责人是小杨。"),
            ("助手：叫拾光？用户：确认采用拾光。", "用户确认采用拾光。"),
            ("拟于六月投产。最终于七月投产。", "七月投产。"),
            ("提名小林。预算三万元获批。", "预算已获批。"),
            ("任务已受理。", "任务已受理，不代表已经完成。"),
            ("收入和气温相关。", "相关不等于导致。"),
            ("参与者按随机数字表分组。", "参与者随机分组。"),
            ("分三组，分组方式不明。", "是否随机分组无法确定。"),
            ("拟将发车时间改为 9 点。", "尚无证据说明已正式确定。"),
        ]:
            with self.subTest(text=claim):
                self.assertTrue(assess(claim,source,version="4.0")["ready"])
                self.assertTrue(run(claim+" 见 "+URL,record("url",URL,source))["passed"])

    def test_asserted_quotes_are_not_paraphrases(self):
        source = "她说：“我们计划周四开场。”"
        ev = record("url", URL, source)
        for piece,ok in [("我们计划周四开场。",True),("我们周四开场。",False),
                         ("我们计划周六开场。",False)]:
            claim = "她的原话是“"+piece+"”"
            self.assertEqual(assess(claim,source,version="4.0")["ready"],ok)
            self.assertEqual(run(claim+" 见 "+URL,ev)["passed"],ok)
        self.assertTrue(assess("报告提到了“拟实施”这个问题。", "报告讨论了拟实施项目。")["ready"])


class CalculationBinding(TestCase):
    def setUp(self):
        self.sales = "5月总额 540 元，成交 18 单。"
        self.claim = dict(kind="calculation",operation="ratio",operands=["540","18"],value="30",
                          unit="元",operand_units=["元","单"])

    def test_inputs_must_have_their_assigned_units(self):
        for src,ok in [(self.sales,True),("总额 540 元，成交 18 人。", False),
                       ("5月总额 18 元，成交 540 单。", False),
                       ("5月总额 540 元，订单编号 18。", False),
                       ("总额 540 万元，成交 18 单。", False)]:
            with self.subTest(source=src):
                self.assertEqual(assess("客单价 30 元。",src,claim=self.claim,version="4.0")["ready"],ok)

    def test_extra_amount_inside_exact_result(self):
        for text in ("客单价 30元，毛利 400 元。", "客单价 30元，累计 700 单。",
                     "客单价 30元，返款 99元已到账。"):
            self.assertFalse(assess(text,self.sales,claim=self.claim,version="4.0")["ready"],text)

    def test_result_unit_and_operand_compatibility(self):
        for units,unit,ok in [(["元","元"],"元",True),(["元","元"],"美元",False),
                              (["元","美元"],"元",False),(["元","元"],"个",False)]:
            case=dict(kind="calculation",operation="sum",operands=["12","15"],value="27",unit=unit,operand_units=units)
            src="A 项为 12"+units[0]+"，B 项为 15"+units[1]+"。"
            self.assertEqual(assess("合计 27"+unit+"。",src,claim=case,version="4.0")["ready"],ok)
        self.assertTrue(assess("客单价 30 元。",self.sales,claim=self.claim)["ready"])
        for wrong in [["元"],["万","单"],["元",{}],["","单"],"元 单",None]:
            self.assertFalse(assess("客单价 30 元。",self.sales,claim=dict(self.claim,operand_units=wrong))["ready"])

    def test_equal_operands_and_reference_identity(self):
        c=dict(kind="calculation",operation="sum",operands=["14","14"],value="28",unit="元",
               operand_units=["元","元"],operand_refs=["o","b"],evidence_refs=["o","b"])
        more=dict(observation_id="b",location="b",text="另一项 14 元。",origin="material",outcome="verified",observed_at=WHEN)
        src="第一项为 14 元。"
        self.assertTrue(assess("总计 28 元。",src,extra=[more],claim=c)["ready"])
        for kwargs in [dict(extra=[dict(more,text="未公开")]), dict(extra=[more],claim=dict(c,operand_refs=["o","o"])),
                       dict(extra=[more],claim=dict(c,operand_refs=["z","b"]))]:
            self.assertFalse(assess("总计 28 元。",src,**dict({"claim":c},**kwargs))["ready"])

    def test_mixed_magnitudes_percent_and_rounding(self):
        for op, a, b, out, u, v, expected in [
                ("ratio_percent", "3", "6", "50", "人", "%", True),
                ("ratio_percent", "3", "6", "50", "人", "元", False),
                ("percentage_points", "20", "25", "5", "%", "个百分点", True),
                ("percentage_points", "20", "25", "5", "元", "个百分点", False),
                ("sum", "10", "12", "22", "元", "元", True),
                ("sum", "3.5", "1.5", "5", "元", "元", True)]:
            with self.subTest(op=op,u=u,v=v):
                case=dict(kind="calculation",operation=op,operands=[a,b],unit=v,
                          operand_units=[u,u],value=out)
                self.assertEqual(assess(f"结果 {out} {v}。",f"记录 {a} {u} 和 {b} {u}。",
                                        claim=case)["ready"],expected)
        case=dict(kind="calculation",operation="ratio",operands=["140","4"],value="35",unit="元",
                  operand_units=["元","单"])
        for bad in ("140 元，4 单位。","140 元，4 单价。","140 元，04 单。","编号 140 元素，4 单。"):
            self.assertFalse(assess("客单价 35 元。",bad,claim=case)["ready"],bad)
        self.assertTrue(assess("客单价 35 元。","总价 140 元，成交 4 单。",claim=case)["ready"])

    def test_cannot_use_unrelated_record_as_support(self):
        a=dict(kind="calculation",operation="ratio",operands=["540","18"],value="30",
               unit="元",operand_units=["元","单"],operand_refs=["o","b"],evidence_refs=["o","b"])
        b=dict(observation_id="b",origin="material",location="b",text="新订单共 18 单。",outcome="verified",observed_at=WHEN)
        self.assertTrue(assess("客单价 30 元。","新订单收入 540 元。",claim=a,extra=[b])["ready"])
        self.assertFalse(assess("客单价 30 元。","新订单收入 540 元。",claim=dict(a,operand_refs=["b","o"]),extra=[b])["ready"])

    def test_plain_number_cannot_claim_units(self):
        c=dict(kind="calculation",operation="sum",operands=["20","25"],value="45",unit="元")
        self.assertFalse(assess("结果 45 元。","数量为 20 秒和 25 秒。",claim=c,version="4.0")["ready"])
        self.assertTrue(assess("结果 45 元。","数量为 20 元和 25 元。",claim=c,version="4.0")["ready"])
        self.assertFalse(assess("结果 45 元。","收入 20 元和 25 美元。",claim=c,version="4.0")["ready"])


class Representations(TestCase):
    def test_exact_measurements(self):
        for source, equivalent, wrong in [
            ("本次录制用时 1 分 35 秒。", "录制用时95秒。", "录制用时135秒。"),
            ("计时 3 分钟 05 秒。", "计时 185 秒。", "计时 5 秒。"),
            ("时长 2 小时 15 分钟。", "时长 135 分钟。", "时长 120 分钟。"),
            ("耗时为350毫秒。", "耗时 0.35 秒。", "耗时 3.5 秒。"),
            ("长度 4.2 厘米。", "长度42 mm。", "长度 420 毫米。"),
            ("成交额为 1,600 元。", "成交额 0.16 万元。", "成交额 1.6 万元。"),
            ("商品含税总价 200 元，其中税费 12 元。", "总价 200 元包含税费 12 元。", "总价 200 元外加税费 12 元。"),
            ("票款收取 5600 元，其中卡付 2100 元，余款为现金。", "现金为 3500 元。", "现金为 5600 元。"),
        ]:
            with self.subTest(source=source):
                ev=record("url",URL,source)
                self.assertTrue(run(equivalent+" 见 "+URL,ev)["passed"],equivalent)
                self.assertFalse(run(wrong+" 见 "+URL,ev)["passed"],wrong)

    def test_bounded_derivations(self):
        for source, good, bad in [
            ("本期合格率 85%，上期为 71%。", "本期合格率提高14个百分点。", "本期合格率提高 14%。"),
            ("原来 60%，现在 55%。", "下降5个百分点。", "上升5个百分点。"),
            ("参加调查的 75 人中有 30 人赞同。", "参加调查者中40%赞同。", "全市所有人中40%赞同。"),
            ("收回的80份答卷中有20份满意。", "收回答卷中25%满意。", "全体居民满意率为 25%。"),
        ]:
            with self.subTest(source=source):
                ev=record("url",URL,source)
                self.assertTrue(run(good+" 见 "+URL,ev)["passed"],good)
                self.assertFalse(run(bad+" 见 "+URL,ev)["passed"],bad)
        for source,bad in [
            ("报表含 20 份文档和 80 份凭据。", "有25%文档合格。"),
            ("出勤率 85%，签约率 71%。", "出勤率上升 14 个百分点。"),
            ("本期合格率 85%，上期通过率为 71%。", "合格率增加 14 个百分点。"),
            ("上期为60%，本期为50%。", "本期增幅是10个百分点。"),
            ("缴费 99 元，退款 3 元。", "另收 96 元。"),
        ]:
            self.assertFalse(run(bad+" 见 "+URL,record("url", URL, source))["passed"],bad)

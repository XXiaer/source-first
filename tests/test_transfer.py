"""Scope, attribution, completion and bounded arithmetic regressions."""
from unittest import TestCase

from scripts.audit_output import audit_draft


def ok(source, draft):
    packet = dict(run_id="m", turn_id="x", question="只对照本段材料。",
                  materials=[dict(id="doc", text=source)])
    return audit_draft(draft, level="L2", materials=packet)["passed"]


class Transfer(TestCase):
    def pairs(self, *examples):
        for source, good, bad in examples:
            for draft, expected in [(good, True), (bad, False)]:
                with self.subTest(draft=draft):
                    self.assertEqual(ok(source, draft), expected, draft)

    def test_named_roles_and_retractions(self):
        self.pairs(
            ("店员问：“需要打包吗？”顾客回答：“请拿一只纸袋。”",
             "顾客说：“请拿一只纸袋。”", "店员回答：“请拿一只纸袋。”"),
            ("提问者说：“什么时候开始？”主持人答：“先核对清单。”",
             "主持人说：“先核对清单。”", "提问者说：“先核对清单。”"),
            ("教练说：“今天先热身。”队员说：“稍等三分钟。”",
             "队员说：“稍等三分钟。”", "教练说：“稍等三分钟。”"),
            ("主持人念出的第一句话是：“秋天的海。”",
             "主持人的第一句话是：“秋天的海。”", "主持人的第一句话是：“冬天的海。”"),
            ("小陈说：“明早开门。”小周说：“明早开门。”", "小周说：“明早开门。”", "小刘说：“明早开门。”"),
        )

    def test_partial_status_and_mixed_subjects(self):
        self.pairs(
            ("春游照片已全部上传，秋游照片还没有上传。", "春游照片全部上传了。", "秋游照片全部上传了。"),
            ("表格已上传，附件只生成了缩略图，尚未开始上传。", "附件尚未上传。", "附件已经全部上传。"),
            ("甲版已发布，乙版仍在编辑，尚未发布。", "甲版已发布。", "乙版已发布。"),
            ("技术员已将新页面保存为草稿，还没有点击发布。", "新页面存为草稿。", "新页面已完成发布。"),
            ("工程师已在测试环境部署，生产环境尚未部署。", "已在测试环境部署。", "生产环境部署成功。"),
        )
        self.assertTrue(ok("发布前先保存草稿，然后完成发布。", "已完成发布。"))
        self.assertTrue(ok("昨晚还未上传，今早已上传。", "今早已上传。"))

    def test_price_basis(self):
        self.pairs(
            ("只按整盒出售，每盒五支，标价20元一盒。", "每盒20元。", "每支20元。"),
            ("三顶同价帽子合计60元。", "每顶20元。", "每顶60元。"),
            ("每支铅笔6元，五支合计30元。", "每支6元。", "每支30元。"),
            ("每张明信片15元，四张合计60元。", "总价为60元。", "每张60元。"),
        )

    def test_bounded_changes(self):
        self.pairs(
            ("展厅周五接待120人次，周六比周五多接待20人次。", "周六接待140人次。", "周五接待140人次。"),
            ("上周做了60件，本周做了45件。", "本周比上周减少了25%。", "本周比上周减少了15%。"),
            ("市集三天共记录120人次，去重后有80人。", "市集平均每天40人次。", "市集平均每天40人。"),
            ("两天累计进场八十人次，实际人数未核定。", "平均每天四十人次。", "实际共有80人。"),
            ("受访的十位读者希望开夜场，其他读者意见未收集。", "受访的十位读者希望开夜场。",
             "所有读者都希望开夜场。"),
            ("夜游原定晚上8点，后来改为晚上8点半开始。", "夜游改在晚上八点半开始。", "夜游原定晚上八点半。"),
        )

    def test_correlation_cannot_establish_a_specific_conclusion(self):
        self.pairs(
            ("主办方说明，变更是因为线路施工，与天气无关。", "调整的原因是线路施工。", "主办方因天气调整了计划。"),
            ("交通和温度存在统计关联，未排除节庆的影响。", "尚未排除节庆影响。", "已排除节庆的影响。"),
            ("报告仅观察到相关性，原因还没查清。", "尚不能判断原因。", "报告已经排除其他影响。"),
        )


    def test_count_unrelated_to_direction_and_derived_scope(self):
        self.pairs(
            ("协会只问了当日到场的九位会员，九人都希望增加场次。其他会员的回答未收集。",
             "受访的九位会员都希望增加场次。", "所有会员都希望增加场次。"),
            ("上周销售80件，本周退货20件。", "本周退货20件。", "本周销量比上周减少了75%。"),
            ("北厅周五接待了90人次，周六比周五多接待十人次。",
             "北厅周六接待了100人次。", "北厅周五接待了100人次。"),
        )

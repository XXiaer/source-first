"""Public L2 and structured evidence checks, including bilingual answers."""
from unittest import TestCase

if __package__:
    from .test_transfer import ok
    from .test_v4claims import assess
else:
    from test_transfer import ok
    from test_v4claims import assess


class Bilingual(TestCase):
    def pairs(self, *rows, structured=False):
        for material, good, bad in rows:
            for draft, permitted in ((good, True), (bad, False)):
                with self.subTest(statement=draft):
                    self.assertEqual(ok(material, draft), permitted, (material, draft))
                    if structured:
                        self.assertEqual(assess(draft, material, version="4.0")["ready"], permitted, draft)

    def test_feature_scope_at_a_version(self):
        self.pairs(
            ("纸舟编辑器从 1.6 版起才支持导出纯文本，1.5 版没有这项功能。",
             "1.5 版不支持导出纯文本。", "1.5 版支持导出纯文本。"),
            ("2.1 版支持蓝牙，2.0 版不支持。", "2.1 版支持蓝牙。", "2.1 版不支持蓝牙。"),
            ("2.2 版计划支持 PDF，2.1 版尚不支持。", "2.2 版计划支持 PDF。", "2.2 版已支持 PDF。"),
            ("Version 4.2 supports export. Version 4.1 does not support export.",
             "4.1 版不支持导出。", "4.1 版支持导出。"),
            ("Version 1.8 supports sync. Version 1.7 lacks this feature.",
             "Version 1.8 supports sync.", "Version 1.7 supports sync."),
            ("v3.2.1 supports CSV export. v3.2.0 does not.", "v3.2.0 不支持 CSV 导出。", "v3.2.0 支持 CSV 导出。"),
            ("The latest release is v4.2. Version 4.3 is planned.", "当前版本是 4.2。", "当前版本是 4.3。"),
            structured=True)
        for material, draft in [
            ("涨幅为1.6%，成本下调1.5%。", "涨幅1.6%。"),
            ("发布说明没有涉及移动版。", "无法确认移动版是否支持。"),
            ("2.1版支持导出，但不支持打印。", "2.1版不支持打印。"),
            ("2.1版支持导出，但不支持打印。", "2.1版支持导出。"),
        ]:
            self.assertTrue(ok(material, draft), draft)


    def test_explicit_negation_and_missing_actions_in_two_languages(self):
        self.pairs(
            ("The client approved the layout. The invoice has not been paid.",
             "客户批准了布局，发票未付款。", "客户批准了布局，发票已付款。"),
            ("The upload is pending. The reviewer has not approved it.",
             "The upload is pending.", "The upload has been approved."),
            ("The application was received. No decision has been made yet.",
             "申请已收到，尚无决定。", "申请已经获批。"),
            ("Entry is free. Registration is required.",
             "免费入场，需要登记。", "免费入场，无需登记。"),
            ("Refunds are not allowed. Exchanges are allowed.",
             "可以换货，不允许退款。", "退款和换货均可。"),
            ("大厅内禁止拍照，可使用笔记本。", "No photography in the hall.", "Photography is allowed in the hall."),
            ("No one opposed the change. Two people abstained.",
             "无人反对，两人弃权。", "大家一致赞成这项变更。"),
            ("与会者没有人反对。", "会上无人反对。", "有人反对这项提案。"),
            ("有人反对这个提案，仍需讨论。", "有人持反对意见。", "会上没有人反对这个提案。"),
            ("换货申请只存成草稿，还没发出去。", "申请尚未发出。", "申请已经发出。"),
            ("The chart shows a correlation, not a causal relationship.",
             "Only association was observed.", "The chart proves causality."),
            ("We only tracked association. The cause remains unknown.",
             "This does not establish causality.", "数据证明了因果关系。"),
        )
        for source, draft in [
            ("First it was queued. It was approved later.", "It was approved later."),
            ("This form is not required.", "Registration is required."),
            ("The invoice was unpaid on Friday. It was paid on Monday.", "The invoice has been paid."),
            ("The order was awaiting approval.", "无法确认订单是否已获批。"),
            ("The feature was not approved.", "Has the feature been approved?"),
        ]:
            self.assertTrue(ok(source, draft), draft)

    def test_same_verb_different_feature(self):
        self.pairs(
            ("2.7 版支持打印，但不支持导出。", "2.7 版支持打印。", "2.7 版支持导出。"),
            ("Version 7.0 supports JSON export, but does not support CSV export.",
             "Version 7.0 supports JSON export.", "Version 7.0 supports CSV export."),
            ("v1.8 only supports import. v1.9 also supports export.",
             "v1.9 supports export.", "v1.8 supports export."),
        )


    def test_adapt_numeric_forms_without_inventing_currency_or_units(self):
        self.pairs(
            ("Two people abstained.", "两人弃权。", "三人弃权。"),
            ("There were 14 visitors to the gallery.", "有14名访客。", "有15名访客。"),
            ("Thirty-five students attended.", "35名学生到场。", "30名学生到场。"),
            ("The trial enrolled 28 participants.", "有28人参加试验。", "There were 82 participants."),
            ("The fee was USD 17.50.", "费用为17.50美元。", "费用为17.50元。"),
            ("付款20美元。", "Paid 20 USD.", "Paid 20 EUR."),
            ("A single trip took 90 minutes.", "用时1.5小时。", "It took 90 seconds."),
            ("The cable measures 0.8 metres.", "电缆长80厘米。", "电缆长8厘米。"),
            ("One bottle holds 750 milliliters.", "容量为0.75升。", "容量为7.5升。"),
            ("It was 23 percent last month.", "上月为23%。", "上月为23个百分点。"),
            ("Revenue rose 8 percent.", "收入增长8%。", "收入下降8%。"),
            ("Downloads fell by 12 percentage points.", "下载量下降12个百分点。", "下载量上升12个百分点。"),
        )
        self.assertTrue(ok("Use version 7.1. Test it first.", "版本为 7.1。"))
        self.assertTrue(ok("The price is 18 euros.", "The price is 18 euros."))
        self.assertFalse(ok("The price is 18 euros.", "The price is 18 dollars."))

    def test_record_scope_and_uncertainty(self):
        self.pairs(
            ("布景清单已签收，照明清单还在路上。", "照明清单已寄出，尚未签收。", "照明清单已经签收。"),
            ("Order B12 was delivered. Order B13 is still in transit.",
             "B12 was delivered.", "B13 was delivered."),
            ("The note says the refund policy is not specified.", "退款规则未说明。", "Refunds are allowed."),
            ("Opening hours are not listed. The address is East Road.",
             "开放时间未知。", "The shop opens at 9 AM."),
        )


    def test_status_cannot_spread_to_siblings(self):
        self.pairs(
            ("甲寄出了图册和邀请函，收到签收回执。回执对应的是邀请函，图册仍在运输途中。",
             "签收的是邀请函。", "图册已经签收。"),
            ("Job Q7: submitted. Job Q9: completed.", "Q9 completed.", "Q7 completed."),
            ("Order M8 was delivered. Order M9 is in transit.", "M8 已送达。", "M9 已送达。"),
            ("The letter was drafted but has not been sent.", "邮件尚未发出。", "邮件已经发出。"),
            ("编辑准备了首页的草稿，还没有提交审核。", "首页草稿待提交。", "首页已提交审核。"),
            ("The draft is pending approval. No publication has taken place.", "尚未发布。", "已发布。"),
            ("The transfer was approved but payment is still pending.", "审批通过，尚未付款。", "已经付款。"),
        )
        for source, claim in [
            ("The parcel is in transit.", "It is still in transit."),
            ("Package X3 arrived, X4 is in transit.", "X3 was delivered."),
            ("甲申请待审，乙申请已通过。", "乙申请已通过。"),
            ("Package Z4 was not delivered. It was delivered later.", "Z4 was delivered later."),
            ("邮件尚未发出。", "如果已发出，先核对收件人。"),
        ]:
            self.assertTrue(ok(source, claim), claim)

    def test_verbatim_quotes_keep_their_speaker_and_modal(self):
        self.pairs(
            ('Mina said, "I might join." Theo said, "I will join."',
             'Mina said, "I might join."', 'Mina said, "I will join."'),
            ('Maya wrote: "The order is not final."',
             'Maya wrote: "The order is not final."', 'Maya wrote: "The order is final."'),
            ('Eli replied: "I need another week."',
             'Eli 回答：“I need another week.”', 'Eli 回答：“I need a week.”'),
            ('讲解员说：“这里展示的是复制件。”一名游客说：“我第一次看到它。”',
             '游客说：“我第一次看到它。”', '讲解员说：“我第一次看到它。”'),
            ('阿青说：“字再小一些。”小红接着说：“字再淡一些。”',
             '阿青说：“字再小一些。”', '阿青说：“字再淡一些。”'),
        )
        self.assertTrue(ok('Mina said, "The day is lovely."', 'Mina did not say, "The day is good."'))
        self.assertTrue(ok('The title of the article is "June".', 'The article mentions "June".'))

    def test_forecasts_do_not_certify_execution(self):
        self.pairs(
            ("客户计划明天付款。", "客户计划明天付款。", "客户已付款。"),
            ("The client plans to pay on Thursday.", "客户计划周四付款。", "The client paid on Thursday."),
            ("They will email you once the team has reviewed the file.", "文件待审核。", "The team has reviewed the file."),
            ("We hope to ship the order next week.", "计划下周发出。", "The order has shipped."),
            ("Version 7.0 supports JSON export only.", "Version 7.0 supports JSON export.", "Version 7.0 supports CSV export."),
            ("B17 was signed for. B18 is still in transit.", "B17 已签收。", "已签收 B18."),
        )
        for material, good in [
            ("订单原计划周二付款，周一已经付款。", "订单已经付款。"),
            ("He has paid and will send the receipt later.", "He has paid."),
            ("We expect a reply after the review. We have reviewed the file.", "We have reviewed the file."),
            ("The parcel may arrive Friday.", "The parcel has not arrived yet."),
            ("No decision was made on A21. B24 was approved.", "B24 已获批。"),
            ("The team has already reviewed it. They will email you later.", "审核已经完成。"),
        ]:
            self.assertTrue(ok(material, good), (material, good))

    def test_ordinals_are_not_counts(self):
        self.assertTrue(ok("One signed form is on file. The second is missing.", "第一份已签字，第二份缺失。"))
        self.assertTrue(ok("名单上第二名是小丽。", "小丽排第2名。"))
        self.assertFalse(ok("材料中只标注了第三份是副本。", "副本有3份。"))
        self.assertFalse(ok("记录中有二名员工。", "共有2名学生。"))

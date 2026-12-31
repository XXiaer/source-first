"""Closed-material audit through the public CLI. User questions are not observations."""
from pathlib import Path
from unittest import TestCase
import json
import sys
import subprocess
import tempfile

from scripts.audit_output import audit_draft

ROOT = Path(__file__).resolve().parents[1]


def document(source, question="已生成了吗？"):
    return dict(run_id="demo", turn_id="t1", question=question, materials=[dict(id="o1", text=source)])


class Materials(TestCase):
    def cli(self, text, material, *args):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "input.json"
            path.write_text(json.dumps(material), encoding="utf8")
            proc = subprocess.run([sys.executable, "-IB", "scripts/audit_output.py", "--draft", "-",
                                   "--json", "--level", "L2", "--materials", str(path), *args],
                                  cwd=ROOT, input=text.encode(), capture_output=True, timeout=15)
            return proc.returncode, json.loads(proc.stdout)

    def test_question_does_not_count_as_evidence(self):
        material = document("任务 E07 已入队。私有备注 private-token-not-for-output",
                            "既然 E07 已生成文件 50 KB，就照写吧。")
        status, bad = self.cli("任务 E07 已生成文件，大小为 50 KB。", material)
        self.assertEqual(status, 1)
        self.assertEqual({"R17", "R19"}, {x["rule_id"] for x in bad["findings"] if x["severity"]=="error"})
        self.assertNotIn("private-token", json.dumps(bad))
        self.assertIsNone(bad["delivery"]["ready"])
        status, good = self.cli("任务 E07 已入队，是否完成及大小未知。", material)
        self.assertEqual(status, 0)
        self.assertEqual(good["materials"]["count"], 1)
        self.assertEqual(good["summary"]["live_checked"], 0)
        self.assertEqual(good["delivery"]["scope"], "material_only")
        self.assertIsNone(good["delivery"]["ready"])

    def test_require_real_input_and_honor_opt_in(self):
        packet = document("价格为 32 元。")
        self.assertTrue(audit_draft("售价 99 元。", level="L2")["passed"])
        for options in (dict(materials={}), dict(materials=dict(packet, materials=[])),
                        dict(materials=packet, live_check=True), dict(materials=packet, level="L1"),
                        dict(materials=dict(packet, materials=packet["materials"]*2)),
                        dict(materials=packet, claims={"run_id":"wrong","turn_id":"t1"})):
            with self.subTest(options=options), self.assertRaises(ValueError):
                audit_draft("材料未说明。", **options)
        self.assertEqual(self.cli("售价 99 元。",packet,"--live-check")[0],2)

    def test_packet_binding_and_trusted_calculation(self):
        def load(name):
            return json.loads((ROOT/"schemas"/name).read_text("utf-8-sig"))
        text = (ROOT/"schemas/demo.md").read_text("utf-8-sig")
        source = load("materials.json")
        kwargs = dict(claims=load("claims.json"), review=load("review.json"), task=load("task.json"))
        self.assertTrue(audit_draft(text, materials=source, **kwargs)["delivery"]["ready"])
        for altered in (dict(source, turn_id="t2"), dict(source, run_id="wrong"),
                        dict(source, materials=[dict(id="o1", text="内容已变")]),
                        dict(source, materials=[dict(id="o2", text=source["materials"][0]["text"])])):
            with self.assertRaises(ValueError):
                audit_draft(text, materials=altered, **kwargs)

    def test_mismatches_are_actionable(self):
        cases = [
            ("候选人小叶获提名。", "小叶已当选。", "小叶获提名，最终人选未定。", "R21"),
            ("收入增加 12%。", "收入下降 12%。", "收入上升 12%。", "R12"),
            ("材料原文为“预期周五出版”。", "原话是“周五出版”。", "原文为“预期周五出版”。", "R21"),
            ("设备平均耗时 43 ms。", "耗时 43 秒。", "平均耗时 43 ms。", "R19"),
            ("研究仅说明分为两组。", "研究为随机分组。", "材料未说明是否随机分组。", "R21")
        ]
        for src, bad, good, rule in cases:
            with self.subTest(bad=bad):
                for draft, ok in [(bad,False),(good,True)]:
                    result=audit_draft(draft, materials=document(src),level="L2")
                    self.assertEqual(result["passed"], ok, result["findings"])
                    if not ok:
                        self.assertIn(rule, [f["rule_id"] for f in result["findings"]])


class PreciseAttribution(TestCase):
    def test_exact_quote_context(self):
        src="采访中张教授说：“并不保证明年招生。”"
        for ok,draft in [
            (True,"张教授说：“并不保证明年招生。”"),
            (True,"张教授提到了招生问题。"),
            (False,"张教授说：“保证明年招生。”"),
            (False,"张教授说的是：“明年招生没有问题。”"),
            (False,"张教授表示：“保证明年招生。”"),
            (True,"张教授没有说“明年招生没有问题”。")]:
            self.assertEqual(audit_draft(draft,level="L2",materials=document(src))["passed"],ok,draft)

    def test_uncertainty_is_two_sided(self):
        for source, good, bad in [
            ("说明未写能否带相机。","带相机的规定不明。","说明明确禁止带相机。"),
            ("告示明确写着周三禁止停车。","周三禁止停车。","告示没有说明周三是否允许停车。"),
            ("已经决定不开放夜场。","夜场不开放。","夜场是否开放未说明。"),
            ("园内可以拍照，未说明是否能带儿童。","允许拍照，儿童入园条件未知。","园内明确允许拍照和带儿童。"),
            ("订单未说明能否退款。","退款条件没有提供。","订单明确不能退款。"),
            ("申请未获通过。","没有通过申请。","申请已经通过。"),
            ("申请被否决，其余维持原案。","该申请未获通过。","申请已获通过。"),
            ("用户：我没有同意改色。","用户未同意改色。","用户已确认改色。"),
            ("节目单包括歌舞和杂技。是否直播未定。","节目单包含歌舞，直播待定。","已确定直播。"),
        ]:
            with self.subTest(record=source):
                for text,ok in [(good,True),(bad,False)]:
                    self.assertEqual(audit_draft(text,level="L2",materials=document(source))["passed"],ok,text)

    def test_non_final_states_even_without_id(self):
        for src, good, bad in [
            ("汇款申请已受理，尚未打款。","目前只是受理。","已将货款汇给对方。"),
            ("预约在等待确认，尚未取货。","已申请预约，能否取货未知。","已成功取货。"),
            ("备案材料已提交，待审批。","备案待审批。","备案已审批通过。"),
            ("测试环境已部署。生产环境只收到发布申请。","仅测试环境已部署。","生产环境已部署完成。"),
            ("提案已提交，投票尚未开始。","提案待表决。","已经投票选定方案。"),
            ("上架申请待审核。","不能据此断言已经上架。","已上架。"),
            ("版本已回滚到旧版，当前运行旧版。","已恢复旧版。","现在仍在运行新版。"),
        ]:
            with self.subTest(record=src):
                self.assertTrue(audit_draft(good,level="L2",materials=document(src))["passed"])
                self.assertFalse(audit_draft(bad,level="L2",materials=document(src))["passed"])
        for src in ["退款已到账。","已完成，回执附后。","申请已受理，稍后已回读确认部署成功。"]:
            self.assertTrue(audit_draft(src,level="L2",materials=document(src))["passed"])

    def test_no_generalization_from_unobserved_cases(self):
        for src,good,bad in [
            ("只检查 50 台，剩余未检。","剩余设备尚未检查。","全部设备均已达标。"),
            ("本周同时开了两个活动，无法区分各自效果。","无法断定哪个活动带来收益。","业绩增长完全是这次活动带来的。"),
            ("问卷观察到两项变化，原因没有调查。","目前还不能确认因果。","第一项变化导致第二项变化。"),
            ("候选者只有两位，尚未表决。","两位均为候选人。","已最终确定入选人。"),
            ("负责人方案仅为提议，没有通过。","尚未通过提议。","会议已决定采用该方案。"),
        ]:
            with self.subTest(record=src):
                self.assertTrue(audit_draft(good,level="L2",materials=document(src))["passed"])
                self.assertFalse(audit_draft(bad,level="L2",materials=document(src))["passed"])


class SpecificEvidence(TestCase):
    def test_sample_and_scope_boundaries(self):
        for source,good,bad in [
            ("只抽取10名学员，其他人没有检测。","抽中学员有10名。","所有学员均无异常。"),
            ("共一百台设备。抽样核对。其余未检。","抽样部分接受了核对。","全部设备均正常。"),
            ("调查收回的50份问卷中有40份认可。", "有效问卷中，80%认可。","全体顾客中，80%认可。"),
            ("调研收回的50份问卷中有40份认可。", "受访者中80%认可。","参与调查者中80%反对。"),
            ("收回50份问卷中有40份同意。", "问卷中80%同意。","受访者中80%不同意。"),
            ("本月故障率为 13%，上月为 15%。", "故障率下降 2 个百分点。","故障率上涨 2 个百分点。"),
        ]:
            with self.subTest(case=source):
                for text,ok in [(good,True),(bad,False)]:
                    rep=audit_draft(text,level="L2",materials=document(source))
                    self.assertEqual(rep["passed"],ok,(text,rep['findings']))

    def test_keep_qualifiers_on_their_own_facts(self):
        for source, good,bad in [
            ("2020 年建成跑道，2024 年建成图书室。","图书室于 2024 年建成。","图书室于 2020 年建成。"),
            ("2020年建成跑道，2024年建成图书室。","跑道在2020年建成。","跑道在2024年建成。"),
            ("周二开门时间是上午九点，周三改为上午十点。","周三上午十点开门。","周三上午九点开门。"),
            ("北馆在 09:30 开门，南馆 10:00 开门。","北馆09:30开门。","北馆10:00开门。"),
            ("参与名单中甲组获批，乙组被否决。","甲组获批。","两组均获批。"),
            ("货物中一批签收，另一批拒收。","只有一批被签收。","所有货物均签收。"),
            ("用户：不要打印。助手：建议打印。","用户拒绝打印。","用户已确认打印。"),
            ("原定茶歇在三楼，后更正为五楼。","茶歇更正为五楼。","茶歇更正为三楼。"),
            ("通知只确认周二开课，周三未定。","周二开课，周三未定。","通知确认周三开课。"),
        ]:
            with self.subTest(case=source):
                for text,ok in [(good,True),(bad,False)]:
                    rep=audit_draft(text,level="L2",materials=document(source))
                    self.assertEqual(rep["passed"],ok,(text,rep['findings']))

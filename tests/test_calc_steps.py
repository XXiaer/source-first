"""Explicit, evidence-bound paths for values absent from a source paragraph."""
from copy import deepcopy
from unittest import TestCase

if __package__:
    from .test_v4claims import assess, WHEN
else:
    from test_v4claims import assess, WHEN


def amount(value, unit, ref="o"):
    return {"ref": ref, "value": value, "unit": unit}


def step(operation, unit, *inputs):
    return dict(operation=operation, inputs=list(inputs), unit=unit)


def verdict(src, draft, value, unit, steps, extra=(), **more):
    claim = dict(kind="calculation", evidence_refs=["o"] + [o["observation_id"] for o in extra],
                 value=value, unit=unit, steps=steps)
    claim.update(more)
    return assess(draft, src, claim=claim, version="4.0", extra=extra)["results"][0]["check"]


class BoundCalculations(TestCase):
    source = "订了4本画册，每本18元。整单运费9元，含税。"
    steps = [step("product", "元", amount("4","本"), amount("18","元")),
             step("sum", "元", {"step":0}, amount("9","元"))]

    def test_only_the_computed_total_is_accepted(self):
        self.assertEqual(verdict(self.source, "实付81元。", "81","元",self.steps), "supported")
        self.assertEqual(verdict(self.source, "实付72元。", "72","元",self.steps), "contradicted")
        for src, text in [("订了4本，每本18元，运费待定。", "实付81元。"),
                          ("订了14本，每本18元，运费9元。", "实付81元。"),
                          ("订了4本，每本18美元，运费9元。", "实付81元。"),
                          (self.source, "实付82元。"),
                          (self.source, "实付81元，另收30元。"),
                          (self.source, "实付81元，承诺发货3天。")]:
            self.assertEqual(verdict(src, text, "81","元",self.steps), "insufficient")

    def test_exact_conversion_and_rounding(self):
        ops = [step("convert","厘米",amount("2.4","米")),
               step("ratio","厘米",{"step":0},amount("6","段"))]
        self.assertEqual(verdict("全长2.4米，等分为6段。","每段40厘米。","40","厘米",ops),"supported")
        self.assertEqual(verdict("全长2.4米，等分为6段。","每段4厘米。","4","厘米",ops),"contradicted")
        rate=[step("ratio_percent","%",amount("2","人"),amount("3","人"))]
        for places, expected in [(None,"contradicted"), (2,"supported"), (True,"insufficient")]:
            self.assertEqual(verdict("3人中2人投票。","投票率66.67%。","66.67","%",rate,
                                     decimal_places=places),expected)
        for bad in [[step("convert","元",amount("5","米"))],
                    [step("convert","美元",amount("5","元"))],
                    [step("product","元",amount("5","元"),amount("5","米"))],
                    [step("ratio_percent","%",amount("5","元"),amount("0","元"))]]:
            self.assertEqual(verdict("5米、5元、0元。","结果5元。","5","元",bad),"insufficient")

    def test_all_inputs_must_trace_to_the_right_observation(self):
        extra=[dict(observation_id="f",origin="material",text="订单运费9元。",outcome="verified",
                    observed_at=WHEN,location="p2")]
        path=deepcopy(self.steps)
        path[1]["inputs"][1]["ref"]="f"
        source="订了4本画册，每本18元。"
        self.assertEqual(verdict(source,"合计81元。","81","元",path,extra),"supported")
        self.assertEqual(verdict(source,"合计81元。","81","元",self.steps,extra),"insufficient")
        self.assertEqual(verdict(self.source,"合计81元。","81","元",self.steps,extra),"insufficient")
        self.assertEqual(verdict(self.source,"合计81元。","81","元",self.steps,operands=["72","9"]),
                         "insufficient")

    def test_reject_malformed_and_unreachable_references(self):
        for hole in ({"step": True},{"step":-1},{"step":1},{"step":12},{},None,
                     amount("9","美元"),amount("9", "元","bad"),amount("9e0","元"),
                     {"value":"9","unit":"元","ref":"o","extra":"no"}):
            altered=deepcopy(self.steps)
            altered[1]["inputs"][0]=hole
            self.assertEqual(verdict(self.source,"合计81元。","81","元",altered), "insufficient",hole)
        for steps in (None,[],False,"calc",self.steps*20,
                      [step("eval","元",amount("18","元"))],
                      [dict(self.steps[0], unit="美元"),self.steps[1]],
                      [self.steps[0],step("sum","元",amount("18","元"),amount("9","元"))]):
            self.assertEqual(verdict(self.source,"合计81元。","81","元",steps),"insufficient")

    def test_no_implicit_operand_reuse_or_ambiguity(self):
        expr=[step("sum","元",amount("5","元"),amount("5","元"))]
        self.assertEqual(verdict("实收5元。","共10元。","10","元",expr),"insufficient")
        self.assertEqual(verdict("两次各为5元、5元。","共10元。","10","元",expr),"insufficient")
        bad=[self.steps[0],step("sum","元",{"step":0},{"step":0})]
        self.assertEqual(verdict(self.source,"共144元。","144","元",bad),"insufficient")


    def test_public_cli_material_must_not_drift(self):
        import json
        from pathlib import Path
        import subprocess
        import sys
        from scripts.audit_output import audit_draft
        root = Path(__file__).resolve().parents[1]
        demo = root / "schemas"
        src = json.loads((demo/"order-materials.json").read_text("utf8"))
        claims = json.loads((demo/"order-claims.json").read_text("utf8"))
        draft = (demo/"order.md").read_text("utf8")
        values = ["scripts/audit_output.py", "--level", "L2", "--draft", "schemas/order.md",
                  "--materials", "schemas/order-materials.json", "--claims", "schemas/order-claims.json", "--json"]
        command = subprocess.run([sys.executable, "-IB", *values], cwd=root, capture_output=True, timeout=30)
        self.assertEqual(command.returncode, 0, command.stderr)
        self.assertTrue(json.loads(command.stdout)["delivery"]["ready"])
        self.assertFalse(audit_draft(draft, level="L4", claims=claims, materials=src)["delivery"]["ready"])
        copy = deepcopy(src)
        copy["materials"][0]["text"] = "已改价。"
        with self.assertRaises(ValueError):
            audit_draft(draft, level="L2", materials=copy, claims=claims)
        claims["claims"][0]["kind"] = "fact"
        with self.assertRaises(ValueError):
            audit_draft(draft, level="L2", materials=src, claims=claims)


    def test_numeric_proof_cannot_hide_other_claims(self):
        for text in ("共计81元，已获批。", "共计81元。所有人同意。", "未付81元。", "确定已支付81元。",
                     "已批准81元。", "实际金额不是81元。", "金额81元，另有新条件。"):
            self.assertEqual(verdict(self.source, text, "81", "元", self.steps), "insufficient", text)

    def test_reference_and_result_unit_boundaries(self):
        for src in ("订了4本，每本18元/天，运费9元。", "订了4本，每本18元件，运费9元。",
                    "订了4本，每本118元，运费9元。"):
            self.assertEqual(verdict(src, "共计81元。", "81", "元", self.steps), "insufficient", src)
        for text in ("共计81元/天。", "共计81元件。", "共计81万元。"):
            self.assertEqual(verdict(self.source, text, "81", "元", self.steps), "insufficient", text)

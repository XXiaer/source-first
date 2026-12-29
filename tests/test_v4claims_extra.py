"""Additional scope, state, review and task binding regressions."""
import unittest

from scripts.number_normalize import normalize
from scripts._claims import revision
if __package__:
    from .test_v4claims import assess, record, run, WHEN, LATER, URL
else:
    from test_v4claims import assess, record, run, WHEN, LATER, URL


class Comparisons(unittest.TestCase):
    def test_numbers(self):
        for original, expected in [
                ("千分之五", "0.5%"), ("5‰", "0.5%"), ("三成", "30%"),
                ("百分之三十", "30%"), ("一万二千", "12000"),
                ("一万零二十人", "10020人"), ("三成五", "35%"),
                ("一百二倍", "一百二倍"), ("一万二人", "一万二人"),
                ("负千分之零点零五", "-0.005%"), ("三成功能", "三成功能")]:
            with self.subTest(original=original):
                self.assertEqual(normalize(original), expected)

    def test_paraphrased_numbers(self):
        for source, good, bad in [
                ("试验组平均用时减少30%", "实验组平均耗时下降三成", "实验组平均用时下降四成"),
                ("准确率提升0.5%", "准确率提高千分之五", "准确率提高百分之五"),
                ("吞吐量增长100%", "吞吐量翻一番", "吞吐量提高两倍"),
                ("吞吐量翻了一番", "吞吐量增加一倍", "吞吐量增长百分之五十"),
                ("参与者共12000人", "参与者共一万二千人", "参与者共一万三千人"),
                ("对照组平均耗时降低30%", "控制组平均耗时减少百分之三十", "试验组平均耗时减少三成"),
                ("部分客户耗时下降30%", "部分客户耗时少了三成", "绝大多数客户耗时少了三成"),
                ("部分客户耗时下降30%", "部分客户耗时下降三成", "客户耗时均下降三成"),
                ("试点用户均通过。", "试点用户全部通过。", "所有用户通过。")]:
            with self.subTest(source=source):
                self.assertTrue(assess(good, source)["ready"])
                self.assertFalse(assess(bad, source)["ready"])
                if "通过" not in source:
                    ev = record("url", URL, source)
                    self.assertTrue(run(good+"，见 "+URL, ev)["passed"])
                    self.assertFalse(run(bad+"，见 "+URL, ev)["passed"])

    def test_labels(self):
        item = dict(population="试验组", statistic="平均", quantifier="所有")
        text = "实验组每位用户的平均耗时降低三成"
        source = "试验组所有用户耗时均值降低30%"
        self.assertTrue(assess(text, source, claim=item)["ready"])
        self.assertFalse(assess(text, source, claim=dict(item, population="对照组"))["ready"])

    def test_failure_and_denial(self):
        ev = record("package", "ab-lib", status="source_failed", evidence_scope="none")
        obs = dict(outcome="source_failed", origin="lookup", evidence_id=ev["evidence_id"])
        for text in ("查询 ab-lib 失败，无法确认该包不存在。", "ab-lib 查询超时，暂不判断。"):
            self.assertTrue(assess(text, "lookup", claim=dict(kind="lookup_failure"),
                                   records=[ev], obs=obs)["ready"], text)
        for text in ("ab-lib 查询失败，该包已发布。", "ab-lib 查询失败，不能确认，因此从未发布。"):
            self.assertFalse(assess(text, "lookup", records=[ev], obs=obs)["ready"], text)
        self.assertTrue(run("查询 ab-lib 失败，原问题是“该包不存在吗？”", ev)["passed"])

    def test_job_identity_and_language(self):
        rec = record("url", URL+"/J42", "J42 accepted only, completion unknown.", title="J42")
        for text in ("J42 已受理，还未完成。", "J42 已受理，无法确认是否已完成。",
                     "任务 J42 已受理，任务 J43 已完成。", "Job J42 has not completed."):
            self.assertTrue(run(text, rec)["passed"], text)
        for text in ("任务 J42 已全部完成。", "Job J42 completed.", "J42 已经执行成功。"):
            self.assertFalse(run(text, rec)["passed"], text)
        obs = dict(origin="readback", target="J42", state="confirmed")
        c = dict(kind="execution", target="J42", state="confirmed")
        self.assertFalse(assess("J43 已完成。", "J42 已完成。", claim=c, obs=obs)["ready"])
        self.assertFalse(assess("J42 已完成。", "J42 accepted only, completion unknown.",
                                claim=c, obs=obs)["ready"])
        conflict = dict(obs, observation_id="b", location="job", state="failed",
                        observed_at=WHEN, outcome="verified")
        self.assertEqual(assess("J42 已完成。", "J42 已完成。", claim=c, obs=obs,
                                extra=[conflict])["results"][0]["verdict"], "conflict")

    def test_failed_countercheck(self):
        c = dict(risk="L4", as_of=LATER)
        v = dict(review_mode="independent", reviewer_id="b", counter_refs=["x"],
                 countercheck="已核对适用时间")
        o = dict(observation_id="x", location="p2", text="试点未达标。", origin="material",
                 observed_at=WHEN, outcome="verified")
        for extra in (o, dict(o, observed_at=LATER, outcome="blocked")):
            out = assess("试点达标。", "试点达标。", claim=c, reviews=[v], version="4.0",
                         obs=dict(observed_at=LATER), extra=[extra])
            self.assertEqual(out["results"][0]["verdict"], "insufficient")

    def test_task_binding(self):
        text = "完成核查。"
        task = dict(schema_version="4.0", phase="deliver", run_id="r", turn_id="t",
                    project="test", draft_revision=revision(text), required=["need"],
                    nodes=[dict(id="need", kind="requirement", state="pending")])
        result = run(text, task=task)
        self.assertFalse(result["passed"])
        self.assertIn("R20", [f["rule_id"] for f in result["findings"]])
        for change in (dict(phase="act"), dict(draft_revision="0"*64)):
            with self.assertRaises(ValueError):
                run(text, task=dict(task, **change))
        with self.assertRaisesRegex(ValueError, "run_id/turn_id"):
            run(text, task=task, claims=dict(run_id="other", turn_id="t"))


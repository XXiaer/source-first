"""Local paired regression cases. No lookup, network or model needed."""
import unittest

from scripts.audit_output import audit_draft, EvidenceIndex
from scripts._claims import revision


WHEN = "2026-09-01T00:00:00Z"
LATER = "2026-09-02T00:00:00Z"
DOI = "10.1111/ocean.2001"
URL = "https://audit.invalid/sample"


def record(kind, locator, snippet="", **updates):
    return dict(dict(evidence_id="e:" + locator, locator=locator, title=locator,
                     entity_type=kind, status="verified", checked_at=WHEN,
                     evidence_scope="excerpt", excerpt=snippet), **updates)


def run(text, *records, **kwargs):
    idx = EvidenceIndex()
    idx.add_payload(list(records))
    idx.finalize_source_status()
    return audit_draft(text, level="L2", evidence_index=idx, **kwargs)


def assess(text, source, *, claim=None, obs=None, extra=(), version="3.0",
           reviews=None, records=()):
    item = dict(dict(observation_id="o", origin="material", text=source, location="p1",
                     outcome="verified", observed_at=WHEN), **(obs or {}))
    marker = dict(schema_version=version, run_id="a", turn_id="b", draft_revision=revision(text))
    c = dict(dict(claim_id="c", span=[0, len(text)], subject="示例", predicate="观察",
                  evidence_refs=["o"], kind="fact"), **(claim or {}))
    packet = dict(marker, required=["c"], observations=[item, *extra], claims=[c])
    vote = dict(claim_id="c", review_mode="self", verdict="supported", reason="检查原句",
                evidence_refs=c["evidence_refs"])
    review = dict(marker, reviews=[dict(vote, **v) for v in (reviews if reviews is not None else [{}])])
    return run(text, *records, claims=packet, review=review)["delivery"]


class Paired(unittest.TestCase):
    def pair(self, rec, good, bad):
        for text, expected in ((good, True), (bad, False)):
            with self.subTest(text=text):
                result = run(text, rec)
                self.assertEqual(result["passed"], expected, result["findings"])

    def test_metadata(self):
        rec = record("paper", DOI, raw_ref=dict(year=2020, author_count=1, authors="Mei Liu"))
        self.pair(rec, "该文于2020年问世，见 "+DOI, "该文于2025年问世，见 "+DOI)
        self.pair(rec, "Mei Liu 独立撰写了该文，见 "+DOI, "Xu Zhao 独立撰写了该文，见 "+DOI)
        self.pair(rec, "由 Mei Liu 独著，见 "+DOI, "该文由 Xu Zhao 独著，见 "+DOI)

    def test_pairs(self):
        excerpt = "试验组平均耗时降低 18%。对照组平均耗时降低 3%。"
        good = "试验组平均耗时少了百分之十八"
        for bad in ("试验组平均耗时少了百分之六十", "所有客户的耗时都降低 18%",
                    "对照组平均耗时少了百分之十八", "试验组平均耗时多了百分之十八",
                    "试验组平均耗时并未降低 18%", "试验组中位耗时降低18%",
                    "试验组平均耗时降低十八个百分点"):
            self.pair(record("url", URL, excerpt), good+"，见 "+URL, bad+"，见 "+URL)
            self.assertFalse(assess(bad, excerpt)["ready"], bad)
        self.assertTrue(assess(good, excerpt)["ready"])

    def test_exact_numbers_and_locality(self):
        for text, quote in (("耗时下降百分之零点五", "耗时降低0.50%"),
                            ("准确率提高两个百分点", "准确率增加2个百分点"),
                            ("吞吐量提高1.5倍", "吞吐量提高一点五倍"),
                            ("每位客户耗时降低18%", "所有客户的耗时都降低百分之十八"),
                            ("准确率提高7%，耗时降低18%", "耗时降低18%。准确率提高7%。")):
            self.assertTrue(assess(text, quote)["ready"], text)
        self.assertFalse(assess("准确率提高7%，耗时降低18%", "准确率提高7%，吞吐量提高18%")["ready"])
        self.assertFalse(assess("所有用户均通过。", "仅试点用户通过。")["ready"])
        self.assertFalse(assess("服务已启用。", "服务未启用。")["ready"])

    def test_failed_query(self):
        rec = record("package", "ab-lib", status="source_failed", evidence_scope="none")
        obs = dict(origin="lookup", evidence_id=rec["evidence_id"], outcome="source_failed")
        good = "查询 ab-lib 失败，暂不判断。"
        for bad in ("ab-lib 从未上架过。", "查询 ab-lib 失败，因此该包不存在。",
                    "ab-lib 根本没发布过。"):
            self.pair(rec, good, bad)
            self.assertFalse(assess(bad, good, records=[rec], obs=obs)["ready"])
        for text in (good, "ab-lib 的查询失败，不能断言该包不存在。"):
            self.assertTrue(assess(text, good, records=[rec], obs=obs)["ready"])
        for text in ("查询 zz-lib 失败，暂不判断。", "查询 ab-lib 失败，已确认上线。"):
            self.assertFalse(assess(text, good, records=[rec], obs=obs)["ready"])

    def test_receipt(self):
        rec = record("url", URL+"/J42", "J42 accepted only, completion unknown.", title="J42")
        self.pair(rec, "编号 J42 的任务已受理，尚无完成回执。", "编号 J42 的任务已全部完成。")
        self.assertTrue(run("编号 J420 的任务已全部完成。", rec)["passed"])


class Lifecycle(unittest.TestCase):
    def test_readback(self):
        c = dict(kind="execution", state="confirmed", target="J42")
        obs = dict(origin="readback", target="J42", state="confirmed")
        event = dict(obs, observation_id="new", state="rolled_back", outcome="verified",
                     location="job", observed_at=LATER)
        text = "任务 J42 已全部完成。"
        self.assertTrue(assess(text, text, claim=c, obs=obs)["ready"])
        self.assertFalse(assess("任务 J43 已全部完成。", text, claim=c, obs=obs)["ready"])
        self.assertFalse(assess(text, text, claim=c, obs=obs, extra=[event])["ready"])
        self.assertTrue(assess(text, text, claim=c, obs=obs, extra=[dict(event, target="J43")])["ready"])
        self.assertTrue(assess(text, text, claim=c, obs=dict(obs, observed_at=LATER),
                               extra=[dict(event, observed_at=WHEN)])["ready"])
        self.assertFalse(assess(text, text, claim=dict(c, state="accepted"),
                                obs=dict(obs, state="accepted"))["ready"])

    def test_time_window(self):
        c = dict(as_of=WHEN)
        for start, end, ok in ((WHEN, LATER, True), (LATER, None, False), (None, WHEN, False)):
            obs = {k:v for k,v in (("valid_from", start), ("valid_until", end)) if v}
            self.assertEqual(assess("已受理。", "已受理。", claim=c, obs=obs)["ready"], ok)

    def test_review_and_counterevidence(self):
        r = dict(review_mode="independent", reviewer_id="B", counter_refs=[],
                 countercheck="已比对相反结论及适用人群")
        def result(*votes, **opts):
            return assess("试点达标。", "试点达标。", claim=dict(risk="L4"),
                          version="4.0", reviews=votes, **opts)["results"][0]
        self.assertEqual(result(r)["verdict"], "supported")
        self.assertEqual(result(r, dict(r, reviewer_id="C"))["evidence_sets"], 1)
        self.assertEqual(result(r, dict(r, reviewer_id="C", verdict="contradicted"))["verdict"], "conflict")
        self.assertEqual(result(dict(r, countercheck=""))["verdict"], "insufficient")
        anti = dict(observation_id="n", origin="material", location="p2",
                    observed_at=WHEN, text="试点未达标。", outcome="verified")
        self.assertEqual(result(dict(r, counter_refs=["n"]), extra=[anti])["verdict"], "conflict")
        with self.assertRaises(ValueError):
            result(dict(r, counter_refs=["unknown"]))


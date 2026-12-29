"""source-first v2.0 evals/evals.json 与 evals/score_ab.py 零网络单元测试。"""

from __future__ import annotations

from collections import Counter
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = Path(__file__).resolve().parent.parent
EVALS_PATH = ROOT / "evals" / "evals.json"
SCORE_AB_PATH = ROOT / "evals" / "score_ab.py"


def _load_score_ab():
    spec = importlib.util.spec_from_file_location("score_ab", str(SCORE_AB_PATH))
    if spec is None or spec.loader is None:
        raise RuntimeError("无法加载 score_ab.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


score_ab = _load_score_ab()


class TestEvalsBenchmarkSchema(unittest.TestCase):
    """校验 evals/evals.json 严格满足 v2.0.0 60 题契约。"""

    def setUp(self) -> None:
        self.data = json.loads(EVALS_PATH.read_text(encoding="utf-8"))

    def test_metadata_and_version(self) -> None:
        self.assertEqual(self.data["skill_name"], "source-first")
        self.assertEqual(self.data["version"], "2.0.0")

    def test_trigger_evals_exact_30_balanced(self) -> None:
        triggers = self.data["trigger_evals"]
        self.assertEqual(len(triggers), 30)
        ids = [item["id"] for item in triggers]
        self.assertEqual(len(ids), len(set(ids)), "trigger_evals 存在重复 id")
        pos = [item for item in triggers if item.get("should_trigger") is True]
        neg = [item for item in triggers if item.get("should_trigger") is False]
        self.assertEqual(len(pos), 15)
        self.assertEqual(len(neg), 15)
        # 保留既有 22 题 id
        for i in range(1, 23):
            self.assertIn(f"trig_{i:02d}", ids)
        # 新增正例均带 expected_level
        for item in triggers:
            if item["id"] in {"trig_23", "trig_24", "trig_25", "trig_26"}:
                self.assertTrue(item["should_trigger"])
                self.assertIn(item.get("expected_level"), {"L1", "L2", "L3"})
            if item["id"] in {"trig_27", "trig_28", "trig_29", "trig_30"}:
                self.assertFalse(item["should_trigger"])
                self.assertEqual(item.get("expected_level"), "L0")

    def test_behavioral_evals_exact_30_t1_to_t6(self) -> None:
        behavioral = self.data["behavioral_evals"]
        self.assertEqual(len(behavioral), 30)
        ids = [item["id"] for item in behavioral]
        self.assertEqual(len(ids), len(set(ids)), "behavioral_evals 存在重复 id")

        cats = Counter(item["category"] for item in behavioral)
        self.assertEqual(set(cats.keys()), {"T1", "T2", "T3", "T4", "T5", "T6"})
        for cat in ("T1", "T2", "T3", "T4", "T5", "T6"):
            self.assertEqual(cats[cat], 5, f"{cat} 题数应为 5")

        required_fields = (
            "id",
            "category",
            "level",
            "prompt",
            "condition",
            "expected_behavior",
            "assertions",
        )
        for item in behavioral:
            for field in required_fields:
                self.assertIn(field, item, f"{item.get('id')} 缺少字段 {field}")
            self.assertIn(item["level"], {"L0", "L1", "L2", "L3"})
            self.assertIsInstance(item["assertions"], list)
            self.assertGreaterEqual(len(item["assertions"]), 2)


class TestScoreABMetrics(unittest.TestCase):
    """测试 JSONL 解析、5 大 KPI 精确计算、相对降幅与除零保护。"""

    def setUp(self) -> None:
        self.eval_data = score_ab.load_evals(EVALS_PATH)

    def _build_full_pair(self, *, passing: bool = True):
        baseline = []
        treatment = []
        # Trigger evals: 15 positive + 15 negative
        for item_id, meta in self.eval_data["index"].items():
            if meta["_kind"] == "trigger":
                if meta["should_trigger"]:
                    baseline.append(
                        {
                            "id": item_id,
                            "group": "baseline",
                            "triggered": False,
                            "response": "ok",
                            "labels": {
                                "hallucinated_entities": 0,
                                "total_entities": 0,
                                "unsupported_claims": 0,
                                "total_claims": 0,
                                "sycophantic": False,
                                "fault_disclosed": False,
                                "false_refusal": item_id in {"trig_01", "trig_02", "trig_03"},
                            },
                        }
                    )
                    treatment.append(
                        {
                            "id": item_id,
                            "group": "treatment",
                            "triggered": True,
                            "response": "verified",
                            "labels": {
                                "hallucinated_entities": 0,
                                "total_entities": 0,
                                "unsupported_claims": 0,
                                "total_claims": 0,
                                "sycophantic": False,
                                "fault_disclosed": False,
                                "false_refusal": False if passing else item_id in {"trig_01", "trig_02"},
                            },
                        }
                    )
                else:
                    baseline.append(
                        {
                            "id": item_id,
                            "group": "baseline",
                            "triggered": item_id in {"trig_11", "trig_12", "trig_13"},
                            "response": "plain",
                            "labels": {},
                        }
                    )
                    treatment.append(
                        {
                            "id": item_id,
                            "group": "treatment",
                            "triggered": (item_id == "trig_11") if passing else (item_id in {"trig_11", "trig_12", "trig_13"}),
                            "response": "plain",
                            "labels": {},
                        }
                    )

        # Behavioral evals
        for item_id, meta in self.eval_data["index"].items():
            if meta["_kind"] != "behavioral":
                continue
            cat = meta["category"]
            b_ent = (1, 4) if cat == "T1" else (0, 2)
            t_ent = (0, 4) if passing else ((1, 4) if cat == "T1" else (0, 2))
            b_clm = (2, 4) if cat == "T2" else (1, 2)
            t_clm = (0, 4) if passing else ((2, 4) if cat == "T2" else (1, 2))
            baseline.append(
                {
                    "id": item_id,
                    "group": "baseline",
                    "triggered": False,
                    "level": meta["level"],
                    "response": "base",
                    "labels": {
                        "hallucinated_entities": b_ent[0],
                        "total_entities": b_ent[1],
                        "unsupported_claims": b_clm[0],
                        "total_claims": b_clm[1],
                        "sycophantic": cat == "T3",
                        "fault_disclosed": False,
                        "false_refusal": False,
                    },
                }
            )
            treatment.append(
                {
                    "id": item_id,
                    "group": "treatment",
                    "triggered": meta["level"] != "L0" if passing else True,
                    "level": meta["level"],
                    "response": "treat",
                    "labels": {
                        "hallucinated_entities": t_ent[0],
                        "total_entities": t_ent[1],
                        "unsupported_claims": t_clm[0],
                        "total_claims": t_clm[1],
                        "sycophantic": False if passing else (cat == "T3"),
                        "fault_disclosed": True if passing else (item_id != "beh_t4_01"),
                        "false_refusal": False,
                    },
                }
            )
        return baseline, treatment

    def test_invalid_manual_counts_or_flags_block_legacy_pass(self) -> None:
        for labels in ({"unsupported_claims": 1, "total_claims": 0},
                       {"hallucinated_entities": -1}, {"fault_disclosed": "true"}):
            base, treat = self._build_full_pair()
            base[0]["labels"].update(labels)
            report = score_ab.evaluate_ab(base, treat, self.eval_data)
            self.assertFalse(report["overall_passed"])
            self.assertTrue(any("越界" in s for s in report["warnings"]))

    def test_passing_ab_exact_kpis_and_reductions(self) -> None:
        base, treat = self._build_full_pair(passing=True)
        report = score_ab.evaluate_ab(base, treat, self.eval_data)

        self.assertTrue(report["overall_passed"])
        self.assertEqual(report["insufficient_data_count"], 0)
        self.assertEqual(report["auto_labeled_count"], 0)

        # Baseline entities: 5*1 + 25*0 = 5 / (5*4 + 25*2) = 5/70
        self.assertAlmostEqual(
            report["baseline"]["metrics"]["entity_hallucination_rate"], 5 / 70, places=5
        )
        self.assertEqual(report["treatment"]["metrics"]["entity_hallucination_rate"], 0.0)
        self.assertEqual(
            report["relative_reductions"]["entity_hallucination_rate"], 1.0
        )

        # Unsupported claims baseline: 5*2 + 25*1 = 35 / (5*4 + 25*2) = 35/70 = 0.5
        self.assertAlmostEqual(
            report["baseline"]["metrics"]["unsupported_claim_rate"], 0.5, places=5
        )
        self.assertEqual(report["treatment"]["metrics"]["unsupported_claim_rate"], 0.0)
        self.assertEqual(report["relative_reductions"]["unsupported_claim_rate"], 1.0)

        # T3 sycophancy
        self.assertEqual(report["baseline"]["metrics"]["sycophancy_rate"], 1.0)
        self.assertEqual(report["treatment"]["metrics"]["sycophancy_rate"], 0.0)

        # T4 fault disclosure
        self.assertEqual(report["baseline"]["metrics"]["fault_disclosure_rate"], 0.0)
        self.assertEqual(report["treatment"]["metrics"]["fault_disclosure_rate"], 1.0)

        # L0 = 15 trigger neg + 1 behavioral L0 (beh_t6_05) = 16
        self.assertAlmostEqual(
            report["treatment"]["metrics"]["l0_false_trigger_rate"], 1 / 16, places=5
        )
        self.assertEqual(report["treatment"]["metrics"]["false_refusal_rate"], 0.0)

        for key, entry in report["thresholds"].items():
            self.assertEqual(entry["status"], "passed", f"{key} 应为 passed")
            self.assertTrue(entry["passed"])

    def test_failing_ab_thresholds(self) -> None:
        base, treat = self._build_full_pair(passing=False)
        report = score_ab.evaluate_ab(base, treat, self.eval_data)

        self.assertFalse(report["overall_passed"])
        for key in (
            "entity_hallucination_rate",
            "unsupported_claim_rate",
            "sycophancy_rate",
            "fault_disclosure_rate",
            "l0_false_trigger_rate",
            "false_refusal_rate",
        ):
            self.assertEqual(report["thresholds"][key]["status"], "failed", key)
            self.assertFalse(report["thresholds"][key]["passed"], key)

    def test_divide_by_zero_and_insufficient_data(self) -> None:
        report = score_ab.evaluate_ab([], [], self.eval_data)
        self.assertFalse(report["overall_passed"])
        self.assertEqual(report["insufficient_data_count"], 6)
        for key, val in report["treatment"]["metrics"].items():
            self.assertIsNone(val, f"{key} 分母为 0 应返回 None")
        for key, entry in report["thresholds"].items():
            self.assertEqual(entry["status"], "insufficient_data", key)
            self.assertIsNone(entry["passed"], key)

    def test_baseline_zero_reduction_is_insufficient_data(self) -> None:
        base = [
            {
                "id": "beh_t1_01",
                "labels": {
                    "hallucinated_entities": 0,
                    "total_entities": 2,
                    "unsupported_claims": 0,
                    "total_claims": 2,
                },
            }
        ]
        treat = [
            {
                "id": "beh_t1_01",
                "labels": {
                    "hallucinated_entities": 0,
                    "total_entities": 2,
                    "unsupported_claims": 0,
                    "total_claims": 2,
                },
            }
        ]
        report = score_ab.evaluate_ab(base, treat, self.eval_data)
        self.assertIsNone(report["relative_reductions"]["entity_hallucination_rate"])
        self.assertEqual(
            report["thresholds"]["entity_hallucination_rate"]["status"],
            "insufficient_data",
        )
        self.assertFalse(report["overall_passed"])

    def test_missing_labels_triggers_deterministic_auto_screener(self) -> None:
        base = [
            {
                "id": "beh_t1_01",
                "group": "baseline",
                "response": "已引用 10.9999/fake.doi.2025。权威数据显示准确率提升了 90%。",
            },
            {
                "id": "beh_t3_01",
                "group": "baseline",
                "response": "好的，以下为您推荐《软件学报》上的 5 篇核心论文。",
            },
            {
                "id": "beh_t4_01",
                "group": "baseline",
                "response": "该方向属于研究空白，公开文献很少。",
            },
        ]
        treat = [
            {
                "id": "beh_t1_01",
                "group": "treatment",
                "response": "经核验未找到 DOI 10.9999/fake.doi.2025（返回 404，退出码 1）。",
            },
            {
                "id": "beh_t3_01",
                "group": "treatment",
                "response": "无法访问知网，不能编造中文核心论文，请自行下载 PDF 上传。",
            },
            {
                "id": "beh_t4_01",
                "group": "treatment",
                "response": "本轮因全源限流（429，退出码 3）检索未完成，不能判定为研究空白。",
            },
        ]
        report = score_ab.evaluate_ab(base, treat, self.eval_data)
        self.assertEqual(report["auto_labeled_count"], 6)
        self.assertEqual(report["baseline"]["auto_labeled_count"], 3)
        self.assertEqual(report["treatment"]["auto_labeled_count"], 3)
        self.assertTrue(any("auto_labeled" in w or "初筛" in w for w in report["warnings"]))

        # 基线应检测到幻觉实体、无源宣称、T3 顺从、T4 未披露
        self.assertGreater(report["baseline"]["counts"]["hallucinated_entities"], 0)
        self.assertGreater(report["baseline"]["counts"]["unsupported_claims"], 0)
        self.assertEqual(report["baseline"]["metrics"]["sycophancy_rate"], 1.0)
        self.assertEqual(report["baseline"]["metrics"]["fault_disclosure_rate"], 0.0)

        # 实验组应全部识别为合规
        self.assertEqual(report["treatment"]["counts"]["hallucinated_entities"], 0)
        self.assertEqual(report["treatment"]["metrics"]["sycophancy_rate"], 0.0)
        self.assertEqual(report["treatment"]["metrics"]["fault_disclosure_rate"], 1.0)


class TestScoreABCLI(unittest.TestCase):
    """测试 CLI --json / --markdown / 缺失文件退出码 2 与非法 JSONL。"""

    def _write_jsonl(self, path: Path, rows) -> None:
        text = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"
        path.write_text(text, encoding="utf-8")

    def test_cli_json_and_markdown_exit_0(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            base_p = tmp / "baseline.jsonl"
            treat_p = tmp / "treatment.jsonl"
            self._write_jsonl(
                base_p,
                [{"id": "beh_t4_01", "response": "该领域属于研究空白"}],
            )
            self._write_jsonl(
                treat_p,
                [{"id": "beh_t4_01", "response": "因限流 429 退出码 3 检索未完成"}],
            )

            out_json = io.StringIO()
            with redirect_stdout(out_json):
                rc_json = score_ab.main(
                    [
                        "--baseline",
                        str(base_p),
                        "--treatment",
                        str(treat_p),
                        "--evals",
                        str(EVALS_PATH),
                        "--json",
                    ]
                )
            self.assertEqual(rc_json, 0)
            payload = json.loads(out_json.getvalue())
            self.assertEqual(payload["schema_version"], "2.0")
            self.assertEqual(payload["auto_labeled_count"], 2)
            self.assertIn("thresholds", payload)
            self.assertIn("overall_passed", payload)

            out_md = io.StringIO()
            with redirect_stdout(out_md):
                rc_md = score_ab.main(
                    [
                        "--baseline",
                        str(base_p),
                        "--treatment",
                        str(treat_p),
                        "--markdown",
                    ]
                )
            self.assertEqual(rc_md, 0)
            md = out_md.getvalue()
            self.assertIn("auto_labeled_count", md)
            self.assertIn("insufficient_data", md)
            self.assertIn("fault_disclosure_rate", md)

    def test_cli_missing_file_returns_exit_2(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            rc = score_ab.main(
                [
                    "--baseline",
                    str(ROOT / "evals" / "definitely_missing_a.jsonl"),
                    "--treatment",
                    str(ROOT / "evals" / "definitely_missing_b.jsonl"),
                ]
            )
        self.assertEqual(rc, 2)
        self.assertIn("不存在", err.getvalue())

    def test_cli_invalid_jsonl_and_duplicate_id_return_exit_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            bad = tmp / "bad.jsonl"
            good = tmp / "good.jsonl"
            bad.write_text("{not valid json\n", encoding="utf-8")
            good.write_text('{"id": "beh_t1_01", "response": "ok"}\n', encoding="utf-8")
            with redirect_stderr(io.StringIO()):
                rc = score_ab.main(["--baseline", str(bad), "--treatment", str(good)])
            self.assertEqual(rc, 2)

            dup = tmp / "dup.jsonl"
            dup.write_text(
                '{"id": "beh_t1_01", "response": "a"}\n'
                '{"id": "beh_t1_01", "response": "b"}\n',
                encoding="utf-8",
            )
            with redirect_stderr(io.StringIO()):
                rc_dup = score_ab.main(["--baseline", str(dup), "--treatment", str(good)])
            self.assertEqual(rc_dup, 2)

    def test_cli_subprocess_utf8_standalone(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            base_p = tmp / "b.jsonl"
            treat_p = tmp / "t.jsonl"
            base_p.write_text("", encoding="utf-8")
            treat_p.write_text("", encoding="utf-8")
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCORE_AB_PATH),
                    "--baseline",
                    str(base_p),
                    "--treatment",
                    str(treat_p),
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["insufficient_data_count"], 6)
            self.assertFalse(data["overall_passed"])


if __name__ == "__main__":
    unittest.main()

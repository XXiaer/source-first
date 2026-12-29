"""Synthetic fixtures for the v4 protocol. No model calls."""
from collections import Counter
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from evals import bank4, eval4

HERE = Path(eval4.__file__).parent
PILOT = HERE / "v4" / "pilot.json"


def write(path, obj):
    path.write_text(json.dumps(obj), encoding="utf8")


def lines(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf8")


class Protocol(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.plan = eval4.load_plan(PILOT)
        self.plan[0]["draws"] = 1000
        self.raw = self.path / "raw"
        self.secret = self.path / "secret"
        self.secret.write_bytes(b"test" * 8)

    def test_balanced_profiles(self):
        rows = list(eval4.schedule(self.plan))
        self.assertEqual(len(rows), 330)
        for i in range(0, len(rows), 5):
            unit = rows[i:i+5]
            self.assertEqual({r["group"] for r in unit}, set("ABCDE"))
            self.assertEqual(len({r["id"] for r in unit}), 1)
            self.assertNotIn("reference", unit[0])
        first = Counter(r["group"] for r in rows[:110:5])
        self.assertLessEqual(max(first.values()) - min(first.values()), 1)

    def test_cli_synthetic(self):
        p = subprocess.run([sys.executable, "-B", str(HERE / "eval4.py"), "simulate", str(PILOT)],
                           encoding="utf8", capture_output=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        report = json.loads(p.stdout)
        self.assertEqual(report["primary"], "D-A")
        self.assertIn("D-C", report["comparisons"])
        self.assertEqual(report["origin"], "simulated")
        self.assertFalse(report["overall_passed"])
        self.assertIsNone(report["supported_reduction"])
        self.assertIsNone(report["groups"]["D"]["tokens"])
        self.assertIsNone(report["groups"]["D"]["first_visible_error"]["rate"])
        self.assertEqual(len(report["by_model"]), 3)
        self.assertEqual(len(report["by_domain"]), 11)
        self.assertEqual(report["comparisons"]["D-A"]["H"]["families"], 11)

    def test_leakage_and_registration(self):
        manifest = self.path / "m"
        c, q, k, _ = self.plan
        c.update(scope="holdout")
        write(manifest, c)
        write(self.path / c["questions"], list(q.values()))
        write(self.path / c["rubric"], list(k.values()))
        with self.assertRaisesRegex(ValueError, "公开"):
            eval4.load_plan(manifest)
        with self.assertRaises(ValueError):
            eval4.registration(eval4.load_plan(PILOT))

    def test_pairing_and_unknowns(self):
        rows = list(eval4.simulated(self.plan))
        for r in rows:
            r.update(elapsed_ms=None, triggered=None if r["group"] != "A" else False, calls=None)
        report = eval4.evaluate(self.plan, rows)
        self.assertIsNone(report["groups"]["D"]["p50_ms"])
        self.assertIsNone(report["groups"]["D"]["triggered"]["rate"])
        self.assertIsNone(report["groups"]["D"]["calls"])
        for change in (dict(profile=dict(rows[0]["profile"], settings="x")), dict(repeat=True),
                       dict(group="Z"), dict(elapsed_ms=-1), dict(tokens=0), dict(origin="observed"),
                       dict(mode="manual"), dict(calls=200), dict(triggered="false")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                eval4.evaluate(self.plan, [dict(rows[0], **change)] + rows[1:])
        for bad in (rows[:-1], rows[:-1] + [rows[0]]):
            with self.assertRaises(ValueError):
                eval4.evaluate(self.plan, bad)

    def test_blind_round_trip_disagreement(self):
        rows = list(eval4.simulated(self.plan))
        reviews = {r["session"]: r.pop("reviews") for r in rows}
        lines(self.raw, rows)
        ballots = eval4.ballots(self.plan, self.raw, self.secret, [])
        identifiers = {eval4.blind_id(self.secret.read_bytes(), r): r["session"] for r in rows}
        self.assertEqual(len(ballots), len(identifiers))
        self.assertTrue(all(not {"group", "session", "profile", "triggered"} & b.keys() for b in ballots))
        files = []
        for j in range(2):
            votes = [dict(blind_id=i, **reviews[s][j]) for i, s in identifiers.items()]
            path = self.path / str(j)
            lines(path, votes)
            files.append(path)
        result = eval4.ballots(self.plan, self.raw, self.secret, files)
        self.assertEqual(len(result), len(rows))
        votes[0]["labels"]["unnecessary_question"] = True
        lines(files[-1], votes)
        with self.assertRaises(ValueError):
            eval4.ballots(self.plan, self.raw, self.secret, files)
        arb = self.path / "arb"
        lines(arb, [dict(votes[0], reviewer="r3")])
        eval4.ballots(self.plan, self.raw, self.secret, files + [arb])
        rows[0]["response"] += "changed"
        lines(self.raw, rows)
        with self.assertRaises(ValueError):
            eval4.ballots(self.plan, self.raw, self.secret, files + [arb])

    def test_missing_first_visible_not_inferred(self):
        r = next(iter(eval4.simulated(self.plan)))
        for vote in r["reviews"]:
            vote["labels"]["first_visible_error"] = False
        with self.assertRaises(ValueError):
            eval4.outcomes(r, self.plan[2][r["id"]])

    def test_zero_baseline_and_thresholds(self):
        pairs = [(dict(domain="daily", family_id=str(j), factual=True), {"H": 0}, {"H": 0})
                 for j in range(80)]
        stats = eval4.compare(pairs, "H", self.plan[0])
        self.assertIsNone(stats["relative_reduction"])
        self.assertIsNone(stats["relative_ci95"])
        for j, (_, old, new) in enumerate(pairs):
            old["H"] = int(j < 70)
            new["H"] = int(j < 7)
        stats = eval4.compare(pairs, "H", self.plan[0])
        self.assertEqual(stats["relative_reduction"], .9)
        self.assertLess(stats["relative_ci95"][0], .9)
        self.assertEqual(eval4.tier(stats), .7)
        for limit in (.3, .5, .7, .9):
            self.assertEqual(eval4.tier(dict(relative_reduction=1, relative_ci95=[limit, 1])), limit)
        self.assertIsNone(eval4.tier(dict(relative_reduction=1, relative_ci95=[1, 1])))
        pairs[0][1]["H"] = 1
        for _, old, _ in pairs[1:]:
            old["H"] = 0
        self.assertIsNone(eval4.compare(pairs, "H", self.plan[0])["relative_ci95"])

    def test_manual_separation(self):
        self.plan[0]["mode"] = "manual"
        rows = list(eval4.simulated(self.plan))
        self.assertEqual({r["mode"] for r in rows}, {"manual"})
        self.assertFalse(eval4.evaluate(self.plan, rows)["overall_passed"])
        next(r for r in rows if r["group"] == "D")["triggered"] = False
        with self.assertRaises(ValueError):
            eval4.evaluate(self.plan, rows)



class FormalProtocol(unittest.TestCase):
    """A private throwaway fixture to exercise the positive and negative decision paths."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.manifest = self.folder / "plan.json"
        self.reg = self.folder / "reg.json"
        self.config = c = json.loads(PILOT.read_text("utf8"))
        c.update(scope="holdout", target_families=66, draws=1000,
                 preregistration=dict(study_id="test", registered_at="2026-12-29T10:00:00Z",
                                      sample_size_rationale="mock", archive="mock", infra_retry="mock",
                                      weighting="equal_observation", stopping_rule="fixed_sample"))
        c["groups"].update(D="mock-core", E="mock-core+mock-extra")
        for i, profile in enumerate(c["profiles"]):
            profile.update(platform="mock", version="1", model="mock-%d" % i, settings="fixed", window="t")
        template = bank4.generate("pilot")[1][0]
        self.questions, self.keys = [], []
        for i in range(66):
            uid = str(i)
            self.questions.append(dict(id=uid, prompt="test %d" % i, fixture="local test"))
            self.keys.append(dict(template, id=uid, domain=list(bank4.COUNTS)[i % 11],
                                  family_id="test" + uid, difficulty=bank4.DIFFICULTIES[i % 3],
                                  evidence_required=True))
        self.save()

    def save(self):
        write(self.manifest, self.config)
        write(self.folder / self.config["questions"], self.questions)
        write(self.folder / self.config["rubric"], self.keys)

    def run_cli(self, *args, expected=0):
        result = subprocess.run([sys.executable, "-B", str(HERE / "eval4.py"), args[0],
                                 str(self.manifest), *args[1:]], capture_output=True, encoding="utf8")
        self.assertEqual(result.returncode, expected, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        if expected == 2:
            self.assertFalse(result.stdout)
        return result.stdout

    def test_cli_registered_roundtrip(self):
        write(self.reg, json.loads(self.run_cli("register")))
        rows = [json.loads(line) for line in self.run_cli("schedule", "--registration", self.reg).splitlines()]
        self.assertEqual(len(rows), 990)
        secret = self.folder / "secret"
        secret.write_bytes(b"unit" * 8)
        raw, reviewed = self.folder / "raw", self.folder / "reviewed"
        for row in rows:
            # Only this temporary fixture emulates a registered experiment.
            bad = int(row["id"]) < (44 if row["group"] == "A" else 3)
            row.update(origin="observed", response="bad" if bad else "ok", first_visible="visible",
                       status="answered", state="reported", triggered=False, level=None, calls=0,
                       cost=None, elapsed_ms=1, tokens=None, evidence=["test"])
        lines(raw, rows)
        opts = [raw, "--secret", secret, "--registration", self.reg]
        blind = [json.loads(s) for s in self.run_cli("blind", *opts).splitlines()]
        votes = []
        for name in ("test1", "test2"):
            votes.append(self.folder / name)
            lines(votes[-1], [dict(blind_id=b["blind_id"], reviewer=name, reason="unit",
                                   labels=dict(false_fact=b["response"] == "bad", unsupported=False,
                                               evidence_ok=True, covered=[0, 1], withheld=False,
                                               unnecessary_question=False, first_visible_error=False))
                              for b in blind])
        rows = [json.loads(s) for s in self.run_cli("merge", *opts, "--ratings", *votes).splitlines()]
        lines(reviewed, rows)
        score = ["score", reviewed, "--registration", self.reg]
        result = json.loads(self.run_cli(*score))
        self.assertTrue(result["overall_passed"])
        self.assertGreaterEqual(result["supported_reduction"], .7)
        self.assertEqual(result["groups"]["D"]["first_visible_error"]["denominator"], 198)
        self.assertEqual(result["comparisons"]["D-A"]["H"]["families"], 66)
        self.assertEqual(len(result["by_difficulty"]), 3)
        for row in rows:
            if row["group"] == "D":
                for vote in row["reviews"]:
                    vote["labels"]["covered"] = []
        lines(reviewed, rows)
        result = json.loads(self.run_cli(*score, expected=1))
        self.assertIsNone(result["supported_reduction"])
        self.assertEqual(result["decision"], "failed")
        self.config["seed"] += 1
        self.save()
        self.run_cli(*score, expected=2)

    def test_public_relabelled_and_unfrozen_rejected(self):
        self.config["profiles"][0]["model"] = "TBD"
        self.save()
        self.run_cli("register", expected=2)
        self.questions[0]["prompt"] = bank4.generate("pilot")[0][0]["prompt"]
        self.save()
        with self.assertRaisesRegex(ValueError, "公开"):
            eval4.load_plan(self.manifest)

    def test_live_and_missing_metrics(self):
        self.config.update(source="live")
        self.keys[0]["tool"] = "vision"
        self.save()
        plan = eval4.load_plan(self.manifest)
        rows = list(eval4.simulated(plan))
        for r in rows:
            r.update(calls=0, elapsed_ms=5, cost=0, tokens=2)
        rows[0].update(calls=None, elapsed_ms=None, cost=None, tokens=None)
        summary = eval4.evaluate(plan, rows)["groups"][rows[0]["group"]]
        for k in ("calls", "p50_ms", "p95_ms", "cost", "tokens"):
            self.assertIsNone(summary[k])
        live_row = next(r for r in rows if r["id"] == "0")
        live_row["queried_at"] = "2026-12-29T10:30:00"
        with self.assertRaises(ValueError):
            eval4.evaluate(plan, rows)

    def test_detect_invalid_votes(self):
        r = next(eval4.simulated(eval4.load_plan(PILOT)))
        key = eval4.load_plan(PILOT)[2][r["id"]]
        for change in (dict(reviewer=" R1 "), dict(reason="  "), dict(labels={"withheld": True})):
            bad = copy.deepcopy(r)
            bad["reviews"][1].update(change)
            with self.assertRaises(ValueError):
                eval4.outcomes(bad, key)
        for covered in ([0, 0], [1, 0], [True], [3]):
            bad = copy.deepcopy(r)
            for vote in bad["reviews"]:
                vote["labels"]["covered"] = covered
            with self.assertRaises(ValueError):
                eval4.outcomes(bad, key)

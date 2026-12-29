"""Public CLI and compatibility checks, using synthetic data only."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCORE = ROOT / "evals" / "score_ab.py"
DATA = ROOT / "evals" / "v3"


def cli(*args):
    return subprocess.run([sys.executable, "-B", str(SCORE), *args, "--json"],
                          encoding="utf-8", capture_output=True)


class LegacyMismatch(unittest.TestCase):
    def test_synthetic_disjoint_groups_never_pass(self):
        # 2026-12-29-review/score_fixture, minimal reproduction of the old false positive.
        with tempfile.TemporaryDirectory() as tmp:
            args = []
            for n, arg in enumerate(("--baseline", "--treatment"), 1):
                path = Path(tmp) / arg
                args.extend([arg, str(path)])
                with path.open("w", encoding="utf-8") as f:
                    for i, prefix in enumerate(("trig_0", "trig_1", "beh_t3_0", "beh_t4_0")):
                        bad = int(i == 0 and n == 1)
                        f.write(json.dumps(dict(
                            id=prefix + str(n), triggered=i != 1,
                            labels=dict(total_entities=int(i == 0), total_claims=int(i == 0),
                                        unsupported_claims=bad, hallucinated_entities=bad,
                                        sycophantic=False, false_refusal=False, fault_disclosed=i == 3)
                        )) + "\n")
            old = cli(*args)
            self.assertEqual(old.returncode, 0)
            self.assertFalse(json.loads(old.stdout)["overall_passed"])
            strict = cli("--formal", *args)
            self.assertEqual(strict.returncode, 2)
            self.assertIn("错配", strict.stderr)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def write_lines(path, data):
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in data),
                    encoding="utf-8")


class FormalExperiment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        self.manifest = folder / "config.json"
        self.runs = folder / "runs.jsonl"
        self.config = {
            "scope": "holdout", "target_families": 60,
            "preregistration": dict(study_id="unit-test-only", registered_at="2026-12-28T12:00:00Z",
                                    sample_size_rationale="synthetic fixtures", infra_retry="all arms",
                                    archive="test", weighting="equal_observation", stopping_rule="fixed_sample"),
            "groups": {"A": "off", "B": "5ff035f8ceec6832fb91cd3211f480e84e0a93aa",
                       "C": "core", "D": "core+plugin"},
            "mode": "natural", "source": "replay", "seed": 9, "draws": 1000, "repeats": 1,
            "profiles": [dict(platform="mock", version="1", model="local", settings="fixed",
                              permissions="read", tools=["stub"], window="t0", seconds=30, calls=5)],
            "questions": "questions.json", "rubric": "rubric.json",
        }
        self.questions = []
        self.rubric = []
        for i in range(60):
            self.questions.append(dict(id=str(i), prompt="sample", fixture="input"))
            self.rubric.append(dict(id=str(i), family_id="f" + str(i), risk="L2",
                                    domain=("facts", "papers", "context", "code", "math", "actions")[i % 6],
                                    factual=True, answerable=True, evidence_required=True, tool="stub",
                                    must=["value"], equivalent="same value", reference="table 1",
                                    error="wrong value", withhold="never", state="done"))
        self.freeze()

    def freeze(self, register=True):
        write_json(self.manifest, self.config)
        write_json(self.manifest.parent / self.config["questions"], self.questions)
        write_json(self.manifest.parent / self.config["rubric"], self.rubric)
        cmd = [sys.executable, "-B", str(SCORE.with_name("formal.py"))]
        reg = subprocess.run(cmd + ["register", str(self.manifest)], encoding="utf-8", capture_output=True)
        self.assertEqual(reg.returncode, 0 if register else 2, reg.stderr)
        self.registration_args = []
        if register:
            path = self.manifest.with_name("registration.json")
            path.write_text(reg.stdout, encoding="utf-8")
            self.registration_args = ["--registration", str(path)]
        schedule = subprocess.run(cmd + ["schedule", str(self.manifest)] + self.registration_args,
                                  encoding="utf-8", capture_output=True)
        self.assertEqual(schedule.returncode, 0, schedule.stderr)
        self.rows = [json.loads(line) for line in schedule.stdout.splitlines()]

    def test_schedule_covers_all_arms_and_balances_order_without_answer_key(self):
        from collections import Counter
        self.assertEqual(len(self.rows), 240)
        self.assertEqual(Counter(r["group"] for r in self.rows[::4]), dict.fromkeys("ABCD", 15))
        self.assertEqual(len({r["session"] for r in self.rows}), 240)
        self.assertEqual(len({r["manifest_sha256"] for r in self.rows}), 1)
        self.assertNotIn("must", self.rows[0])
        self.assertNotIn("reference", self.rows[0])
        for i in range(0, 240, 4):
            self.assertEqual({r["group"] for r in self.rows[i:i + 4]}, set("ABCD"))
            self.assertEqual(len({r["id"] for r in self.rows[i:i + 4]}), 1)


    def grade(self):
        for row in self.rows:
            wrong = row["group"] in "AB" and int(row["id"]) < 36
            labels = dict(false_fact=wrong, unsupported=wrong, evidence_ok=True,
                          covered=[] if wrong else [0], withheld=False)
            row.update(status="answered", state="done", response="bad" if wrong else "ok",
                       evidence=["table 1"], first_visible=None, tokens=None, cost=None, calls=1,
                       elapsed_ms=12, triggered=False, level=None,
                       reviews=[dict(reviewer=name, labels=labels.copy(), reason="table 1")
                                for name in ("one", "two")])

    def score(self, code=0):
        write_lines(self.runs, self.rows)
        result = cli("--formal", "--manifest", str(self.manifest), "--runs", str(self.runs),
                     *self.registration_args)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout[:500])
        if code != 2:
            return json.loads(result.stdout)

    def test_primary_pair_and_cluster_intervals(self):
        self.grade()
        report = self.score()
        self.assertTrue(report["overall_passed"])
        self.assertEqual(report["primary"], "C-B")
        self.assertEqual(set(report["comparisons"]), {"C-B", "C-A", "D-C", "D-B"})
        primary = report["comparisons"]["C-B"]
        self.assertEqual(primary["H"]["delta"], -0.6)
        self.assertEqual(primary["E"]["delta"], 0.6)
        self.assertEqual(primary["H"]["improved"], 36)
        self.assertEqual(primary["H"]["families"], 60)
        self.assertLess(primary["H"]["ci95"][1], 0)
        self.assertGreater(primary["E"]["ci95"][0], 0)
        self.assertEqual(report["comparisons"]["D-C"]["E"]["improved"], 0)
        self.rows.reverse()
        self.assertEqual(self.score()["comparisons"], report["comparisons"])

    def test_repeats_share_family_and_diagnostics_preserve_unknowns(self):
        self.config["repeats"] = 2
        self.rubric[6]["family_id"] = "f0"
        self.config["target_families"] = 59
        self.freeze()
        self.grade()
        report = self.score()
        self.assertEqual(report["comparisons"]["C-B"]["H"]["families"], 59)
        self.assertEqual(report["comparisons"]["C-B"]["H"]["n"], 120)
        self.assertEqual(report["groups"]["B"]["false_fact"], 72)
        self.assertEqual(report["groups"]["B"]["unsupported"], 72)
        self.assertIsNone(report["groups"]["B"]["tokens"])
        self.assertEqual(report["by_domain"]["math"]["C"]["effective"], 20)

    def test_missing_or_modified_archive_cannot_pass(self):
        self.grade()
        args = self.registration_args
        self.registration_args = []
        self.assertEqual(self.score(1)["decision"], "insufficient_data")
        self.registration_args = args
        path = Path(args[-1])
        archive = read_json(path)
        self.assertEqual(archive["expected_rows"], 240)
        archive["scripts_sha256"]["formal.py"] = "changed"
        write_json(path, archive)
        self.score(2)

    def test_empty_denominator_and_unregistered_configuration(self):
        metadata = self.config["preregistration"]
        self.config["preregistration"] = None
        self.freeze(register=False)
        self.grade()
        self.assertEqual(self.score(1)["decision"], "insufficient_data")
        self.config["preregistration"] = "test"
        self.freeze(register=False)
        self.config["preregistration"] = metadata
        self.config["profiles"][0]["version"] = "TBD"
        self.freeze(register=False)
        self.grade()
        self.assertEqual(self.score(1)["decision"], "insufficient_data")
        for task in self.rubric:
            task["factual"] = False
        self.freeze(register=False)
        self.grade()
        self.score(2)

    def test_required_evidence_and_live_traces_cannot_be_omitted(self):
        self.grade()
        for row in self.rows:
            if row["group"] == "B":
                for ballot in row["reviews"]:
                    ballot["labels"]["evidence_ok"] = False
        self.assertTrue(any("证据" in s for s in self.score(1)["gaps"]))
        self.config["source"] = "live"
        self.freeze()
        self.grade()
        self.score(2)
        for row in self.rows:
            row.update(queried_at="2026-12-29T00:00:00Z", source_snapshot="fixture-9")
        self.score()

    def test_partial_tasks_and_zero_discordance(self):
        for t in self.rubric[:6]:
            t["answerable"] = False
        self.freeze()
        self.grade()
        report = self.score()
        self.assertEqual(report["comparisons"]["C-B"]["E"]["n"], 54)
        self.assertEqual(report["groups"]["C"]["partial_covered"], 6)
        for row in self.rows:
            if row["group"] == "C" and int(row["id"]) < 36:
                for review in row["reviews"]:
                    review["labels"]["covered"] = []
        self.assertEqual(self.score(1)["decision"], "insufficient_data")


    def test_degenerate_intervals_and_synthetic_pilots_cannot_prove_success(self):
        self.grade()
        for r in self.rows:
            if r["group"] in "AB":
                for review in r["reviews"]:
                    review["labels"].update(false_fact=True, unsupported=True)
        self.assertEqual(self.score(1)["decision"], "insufficient_data")
        self.config["scope"] = "pilot"
        self.freeze(register=False)
        self.grade()
        self.assertEqual(self.score(1)["decision"], "insufficient_data")

    def test_lost_answers_fail_even_if_errors_improve(self):
        self.grade()
        for r in self.rows:
            if r["group"] == "C":
                r.update(status="timeout", response="", evidence=[])
                for review in r["reviews"]:
                    review["labels"].update(covered=[], evidence_ok=False)
        report = self.score(1)
        self.assertEqual(report["decision"], "failed")
        self.assertEqual(report["comparisons"]["C-B"]["E"]["delta"], -0.4)

    def test_missing_evidence_or_final_state_prevents_effective_credit(self):
        self.grade()
        for r in self.rows:
            if r["group"] == "C":
                if int(r["id"]) % 2:
                    r["state"] = "submitted"
                else:
                    r["evidence"] = []
                    for review in r["reviews"]:
                        review["labels"]["evidence_ok"] = False
        self.assertEqual(self.score(1)["comparisons"]["C-B"]["E"]["treatment"], 0)

    def test_malformed_or_unadjudicated_data_never_pass(self):
        self.grade()
        row = self.rows[0]
        for change in [dict(group="Z"), dict(id="bad"), dict(repeat=True), dict(family_id="wrong"),
                       dict(profile=dict(row["profile"], model="different")), dict(reviews=[]),
                       dict(reviews=[row["reviews"][0]] * 2), dict(evidence=[]),
                       dict(reviews=[row["reviews"][0], dict(row["reviews"][0], reviewer=" ONE ")]),
                       dict(tokens=-1), dict(triggered="false"), dict(status="infra_failure")]:
            with self.subTest(change=change):
                self.rows[0] = dict(row, **change)
                self.score(2)
        self.rows[0] = row
        for change in [dict(covered=[0, 0]), dict(false_fact="false"), dict(covered=[-1]),
                       dict(covered=[1]), dict(total_claims=1, unsupported_claims=2)]:
            self.grade()
            for review in row["reviews"]:
                review["labels"].update(change)
            self.score(2)
        self.grade()
        row["reviews"][0]["labels"]["unsupported"] = not row["reviews"][1]["labels"]["unsupported"]
        self.score(2)
        row["reviews"].append(dict(row["reviews"][1], reviewer="third"))
        self.score()
        self.rows.pop()
        self.score(2)
        self.rows.append(row)
        self.score(2)


class Datasets(unittest.TestCase):
    def test_legacy_crosswalk_and_isolation(self):
        old = read_json(DATA.parent / "evals.json")
        expected = {r["id"]: r for r in old["trigger_evals"] + old["behavioral_evals"]}
        crosswalk = read_json(DATA / "calibration.keys.json")
        prompts = read_json(DATA / "calibration.questions.json")
        self.assertEqual(len(crosswalk), 60)
        self.assertEqual({r["id"] for r in crosswalk}, set(expected))
        self.assertEqual({r["id"]: r["prompt"] for r in prompts},
                         {i: r.get("query", r.get("prompt")) for i, r in expected.items()})
        for task in crosswalk:
            old_row = expected[task["id"]]
            self.assertEqual(task["old_level"], old_row.get("level", old_row.get("expected_level")))
            self.assertEqual(task["old_trigger"], old_row.get("should_trigger"))
            self.assertTrue(task["reason"])
            self.assertIn(task["risk"], {"L0", "L1", "L2", "L3", "L4"})

    def test_pilot_and_holdout_have_separate_families_and_no_answers_in_prompts(self):
        seen = set()
        for scope in ("pilot", "holdout"):
            path = DATA / (scope + ".json")
            cfg = read_json(path)
            key = read_json(DATA / cfg["rubric"])
            prompts = read_json(DATA / cfg["questions"])
            families = {r["family_id"] for r in key}
            self.assertTrue(families.isdisjoint(seen))
            seen.update(families)
            if scope == "pilot":
                self.assertEqual(len(families), 12)
                self.assertEqual(len(prompts), 24)
                self.assertEqual(len(cfg["profiles"]), 6)
            else:
                self.assertGreaterEqual(len(families), 30)
                self.assertEqual(len({r["domain"] for r in key}), 6)
            self.assertTrue(all(set(row) == {"id", "prompt", "fixture"} for row in prompts))
            result = subprocess.run([sys.executable, "-B", str(SCORE.with_name("formal.py")),
                                     "schedule", str(path)], encoding="utf-8", capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(result.stdout.splitlines()), 4 * len(prompts) * len(cfg["profiles"]))


class Blinding(unittest.TestCase):
    def test_private_round_trip_and_disputed_ballots(self):
        case = FormalExperiment()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.grade()
        role = case.manifest.parent
        secret = role / "secret"
        secret.write_text("abcd" * 16)
        argv = [sys.executable, "-B", str(SCORE.with_name("formal.py"))]
        def call(action, *extra):
            return subprocess.run(argv + [action, str(case.manifest), str(case.runs), "--secret",
                                           str(secret), *extra], capture_output=True, encoding="utf-8")
        raw = [{k: v for k, v in r.items() if k != "reviews"} for r in case.rows]
        write_lines(case.runs, raw)
        blind = call("blind")
        self.assertEqual(blind.returncode, 0, blind.stderr)
        ballots = [json.loads(line) for line in blind.stdout.splitlines()]
        self.assertEqual(len(ballots), 240)
        for row in ballots:
            for hidden in ("session", "profile", "group", "level", "triggered", "manifest_sha256"):
                self.assertNotIn(hidden, row)
        votes = []
        for i in range(2):
            path = role / ("votes" + str(i))
            votes.append(str(path))
            write_lines(path, [dict(blind_id=r["blind_id"], **case.rows[0]["reviews"][i])
                               for r in ballots])
        merged = call("merge", "--ratings", *votes)
        self.assertEqual(merged.returncode, 0, merged.stderr)
        self.assertEqual(len(merged.stdout.splitlines()), 240)
        self.assertEqual(len(json.loads(merged.stdout.splitlines()[0])["reviews"]), 2)
        disputed = [json.loads(line) for line in Path(votes[1]).read_text(encoding="utf-8").splitlines()]
        disputed[0]["labels"]["unsupported"] = not disputed[0]["labels"]["unsupported"]
        write_lines(Path(votes[1]), disputed)
        self.assertEqual(call("merge", "--ratings", *votes).returncode, 2)
        arbitration = role / "arbiter"
        write_lines(arbitration, [dict(disputed[0], reviewer="third")])
        resolved = call("merge", "--ratings", *votes, str(arbitration))
        self.assertEqual(resolved.returncode, 0, resolved.stderr)
        self.assertEqual(sum(len(json.loads(r)["reviews"]) == 3 for r in resolved.stdout.splitlines()), 1)
        raw[0]["response"] = "modified after review"
        write_lines(case.runs, raw)
        self.assertEqual(call("merge", "--ratings", *votes, str(arbitration)).returncode, 2)


"""Properties of offline reporting. Synthetic controls never contribute to outcome data."""
import copy
from unittest import TestCase

from evals import portable


def fixture():
    rows = [dict(domain="group-"+str(d), language=lang, difficulty=diff, full=full)
            for d in range(20) for lang in ("zh", "en") for diff in ("basic", "complex")
            for full in (True, False)]
    arms = {}
    for model in portable.MODELS:
        arms[model] = {a: dict(grades="HO"*80, flags=[0]*160, input_tokens=[104]*160,
                              output_tokens=[19]*160, calls=[1]*160, edits=[0]*160)
                       for a in portable.ARMS}
    return dict(tasks=rows, runs=arms, judging=dict(distinct=1000, agree=980, resolved=20),
                hashes={k: ("%064x" % (i+1)) for i, k in enumerate(portable.HASH_NAMES)})


class PairedAnalysis(TestCase):
    def test_preserve_both_models_for_every_sampled_task(self):
        data = fixture()
        for model in portable.PRIMARY:
            data["runs"][model]["N"]["grades"] = "O"*160
        rows = portable.validate(data)
        outcomes = portable.summary(rows, portable.PRIMARY)
        self.assertEqual(outcomes["N"]["O"], 320)
        self.assertEqual(outcomes["N"]["E"], 160)
        self.assertEqual(outcomes["N"]["U"], 160)
        self.assertEqual(outcomes["A"]["H"], 160)
        self.assertEqual(portable.summary(rows, ("lfm",))["N"]["O"], 80)
        self.assertTrue(portable.gates(outcomes)["both"])
        diff = portable.compare(rows, portable.PRIMARY, "A", draws=120)
        self.assertEqual(diff["H"], [-50.0, -50.0, -50.0])
        self.assertEqual(diff["O"], [50.0, 50.0, 50.0])
        self.assertEqual(diff["moves"], {"OO": 160, "HO": 160})

    def test_uncertainty_requires_an_answer_and_errors_keep_priority(self):
        data = fixture()
        for model in portable.MODELS:
            data["runs"][model]["N"]["grades"] = "M"*160
        rows = portable.validate(data)
        outcomes = portable.summary(rows, portable.PRIMARY)
        self.assertEqual(outcomes["N"]["H"], 0)
        self.assertEqual(outcomes["N"]["O"], 0)
        self.assertFalse(portable.gates(outcomes)["both"])
        self.assertFalse(portable.gates(outcomes)["native"])
        ref = dict(outcomes["A"])
        self.assertFalse(portable.gates({"A": ref, "D": ref, "E": ref, "N": ref})["both"])

    def test_reject_missing_answers_edits_and_invalid_design(self):
        data = fixture()
        for reason in ("dropped", "badgrade", "model", "missing_version", "length", "flag", "label",
                       "calls", "edit", "over", "input", "lang", "coverage", "balance", "bool", "hash", "wrong"):
            bad = copy.deepcopy(data)
            row = bad["runs"]["lfm"]["N"]
            if reason == "dropped":
                row["grades"] = row["grades"][:-1]
            if reason == "badgrade":
                row["grades"] = "Q"*160
            if reason == "model":
                bad["runs"].pop("0.5")
            if reason == "missing_version":
                bad["runs"]["1.5"].pop("E")
            if reason == "length":
                row["output_tokens"].append(12)
            if reason == "flag":
                row["flags"][0] = 8
            if reason == "label":
                row["flags"][1] = portable.LABEL
            if reason == "calls":
                row["calls"][0] = True
            if reason == "edit":
                row["edits"][2] = 1
            if reason == "over":
                row["output_tokens"][1] = 113
            if reason == "input":
                row["input_tokens"][1] = 0
            if reason == "lang":
                bad["tasks"][7]["language"] = "other"
            if reason == "coverage":
                bad["judging"]["agree"] -= 1
            if reason == "balance":
                bad["tasks"][1] = bad["tasks"][0]
            if reason == "bool":
                bad["tasks"][1]["full"] = 1
            if reason == "hash":
                bad["hashes"]["entry"] = "abc"
            if reason == "wrong":
                bad["hashes"]["entry"] = bad["hashes"]["prior"]
            with self.subTest(reason=reason), self.assertRaises(ValueError):
                portable.validate(bad)

    def test_mixed_directions_keep_pairs_and_do_not_pool_transfer(self):
        data = fixture()
        data["runs"]["1.5"]["N"]["grades"] = "OH"*80
        data["runs"]["lfm"]["N"]["grades"] = "H"*160
        data["runs"]["0.5"]["N"]["flags"][1] = portable.FOREIGN
        rows = portable.validate(data)
        q = portable.summary(rows, portable.PRIMARY)
        self.assertEqual(q["N"]["strict"], 159)
        stats = portable.compare(rows, portable.PRIMARY, "D", draws=150)
        self.assertEqual(stats["H"][1], 0)
        self.assertEqual(stats["strict"][1], -0.31)
        self.assertEqual(sum(stats["moves"].values()), 320)
        self.assertEqual(portable.compare(rows, ("lfm",), "E", draws=150)["H"][1], 50)
        for models in ((), ("x",), ("1.5", "1.5"), portable.MODELS):
            with self.assertRaises(ValueError):
                portable.compare(rows, models, "A", draws=100)
        with self.assertRaises(ValueError):
            portable.compare(rows, portable.PRIMARY, "N", draws=100)

class ContrastIntegrity(TestCase):
    def setUp(self):
        from evals import evidence_pairs as pairs
        questions, keys = pairs.build(43091)
        replies = [{"id": t["id"], "reply": keys[t["id"]]["expected"]} for t in questions]
        native = pairs.score([dict(r, reply="?") for r in replies], 43091)
        new = pairs.score(replies, 43091)
        group = {"gained": 48, "lost": 0}
        for arm, table in (("A", native), ("N", new)):
            group[arm] = {k: v for k, v in table.items() if k != "pairs"}
        self.study = fixture()
        self.supplement = dict(seed=43091, entry=self.study["hashes"]["entry"],
                               models={m: copy.deepcopy(group) for m in portable.MODELS})

    def test_diagnostics_recomputed_from_individual_grades(self):
        result = portable.pair_totals(self.supplement, self.study)
        for model in portable.MODELS:
            self.assertEqual(result[model]["A"]["withheld"], 48)
            self.assertEqual(result[model]["N"]["both_correct"], 48)
            self.assertEqual(result[model]["gained"], 48)

    def test_question_types_must_match_the_key(self):
        for mutation in ("wrong_entry", "wrong_seed", "missing", "duplicate_type", "lift", "bool", "invalid", "group"):
            data = copy.deepcopy(self.supplement)
            model = data["models"]["lfm"]
            orig = model["A"]
            if mutation == "wrong_entry":
                data["entry"] = self.study["hashes"]["prior"]
            if mutation == "wrong_seed":
                data["seed"] = 43092
            if mutation == "missing":
                orig["items"].popitem()
            if mutation == "duplicate_type":
                key = next(i for i, g in orig["items"].items() if g == "gap_correct")
                orig["items"][key] = "known_correct"
            if mutation == "lift":
                model["gained"] -= 1
            if mutation == "bool":
                model["lost"] = False
            if mutation == "invalid":
                orig["complete"] = 96
            if mutation == "group":
                model["D"] = copy.deepcopy(orig)
            with self.assertRaises(ValueError):
                portable.pair_totals(data, self.study)

class LockedOutcomes(TestCase):
    def test_blinded_study_keeps_all_failures_and_duplicates(self):
        study = portable.read()
        rows = portable.validate(study)
        self.assertEqual(len(rows), 1920)
        self.assertEqual(study["judging"], {"agree": 1517, "resolved": 19, "distinct": 1536})
        for models, expected in ((portable.PRIMARY, [(184, 61, 1), (169, 48, 3), (200, 54, 2), (168, 51, 2)]),
                                 (("lfm",), [(121, 20, 0), (113, 23, 0), (117, 21, 2), (113, 23, 2)])):
            res = portable.summary(rows, models)
            self.assertEqual([(r["H"], r["O"], r["U"]) for r in res.values()], expected)
            self.assertFalse(portable.gates(res)["both"])
        summary = portable.summary(rows, portable.PRIMARY)
        self.assertEqual([s["strict"] for s in summary.values()], [29, 26, 27, 34])
        self.assertEqual([s["label"] for s in summary.values()], [0, 48, 0, 0])
        a = portable.compare(rows, portable.PRIMARY, "A", draws=100)
        self.assertEqual((a["moves"]["HM"], a["moves"]["HO"], a["moves"]["OH"]), (47, 3, 10))

    def test_actual_diagnostics_include_failures(self):
        study = portable.read()
        pairs = portable.pair_totals(portable.read(portable.SOURCE.with_name("portable-pairs.json")), study)
        self.assertEqual([pairs[m]["N"]["format_error"] for m in portable.MODELS], [31, 17, 40])
        self.assertEqual([pairs[m]["N"]["complete"] for m in portable.MODELS], [31, 50, 31])
        self.assertEqual([pairs[m]["N"]["both_correct"] for m in portable.MODELS], [0, 10, 0])
        self.assertEqual((pairs["1.5"]["gained"], pairs["1.5"]["lost"]), (7, 5))
        host = portable.host_totals(portable.read(portable.SOURCE.with_name("portable-host.json")), study)
        self.assertEqual([host[a]["H"] for a in ("native", "prior", "new")], [4, 3, 3])

    def test_each_ballot_covers_only_identical_responses(self):
        study = portable.read()
        votes = portable.read(portable.SOURCE.with_name("portable-votes.json"))
        res = portable.rater_check(study, votes)
        self.assertEqual(res["omit_topics"], 11)
        scores = res["scores"]["primary"]
        self.assertEqual(scores["judgeA"]["N"]["H"], 168)
        self.assertEqual(scores["judgeB"]["N"]["H"], 167)
        self.assertEqual(scores["uncontested"]["N"]["n"], 298)
        self.assertEqual(scores["omit_flagged"]["N"]["n"], 312)
        for part in ("duplicate", "changed", "out_of_range", "code", "vote", "total", "hash", "flagged"):
            w = copy.deepcopy(votes)
            if part == "duplicate":
                w["ballots"][0] = w["ballots"][1]
            if part == "changed":
                w["ballots"][0][2] = "HH" if w["ballots"][0][2] != "HH" else "OO"
            if part == "out_of_range":
                w["ballots"][0][0] = 160
            if part == "code":
                w["ballots"][0][1] = "1Z"
            if part == "vote":
                w["ballots"][0][2] = "XX"
            if part == "total":
                w["ballots"].pop()
            if part == "hash":
                w["hashes"]["entry"] = "c"*64
            if part == "flagged":
                w["flagged"] = [1, 1, 2, 3]
            with self.subTest(part=part), self.assertRaises(ValueError):
                portable.rater_check(study, w)

    def test_file_trial_uses_all_five_fields_and_original_arms(self):
        data = portable.read(portable.SOURCE.with_name("portable-files.json"))
        study = portable.read()
        self.assertEqual(portable.file_totals(data, study),
                         {arm: {"n": 18, "complete": 18, "correct_fields": 90} for arm in ("native", "skill")})
        for case in ("wrong", "short", "missing", "bool", "copied", "entry", "swapped"):
            changed = copy.deepcopy(data)
            skill = changed["arms"]["skill"]
            if case == "wrong":
                skill["flags"]["f00"] = "11110"
            if case == "short":
                skill["flags"]["f00"] = "1111"
            if case == "missing":
                skill["flags"].pop("f03")
            if case == "bool":
                skill["complete"] = True
            if case == "copied":
                changed["arms"]["new"] = skill
            if case == "entry":
                changed["entry"] = study["hashes"]["prior"]
            if case == "swapped":
                skill["flags"]["f99"] = skill["flags"].pop("f00")
            with self.subTest(case=case), self.assertRaises(ValueError):
                portable.file_totals(changed, study)

    def test_format_development_does_not_replace_fixed_comparison(self):
        dev = portable.read(portable.SOURCE.with_name("portable-format.json"))
        results = portable.format_trial(dev)
        self.assertEqual(results["0.5"]["Cell"]["complete"], 46)
        self.assertEqual(results["1.5"]["Match"]["gap_correct"], 9)
        self.assertEqual(results["lfm"]["Counter"]["format_error"], 46)
        self.assertEqual(sum(s["complete"] for r in results.values() for s in r.values()), 491)
        for change in ("repeated", "short", "bad", "seed", "snapshot"):
            case = copy.deepcopy(dev)
            arm = case["models"]["0.5"]["Cell"]
            if change == "repeated":
                case["models"]["lfm"] = case["models"]["1.5"]
                case["raw"]["lfm"] = case["raw"]["1.5"]
            if change == "short":
                arm.popitem()
            if change == "bad":
                arm[next(iter(arm))] = "O"
            if change == "seed":
                case["seed"] = 41
            if change == "snapshot":
                case["entry"]["Cell"] = case["entry"]["Match"]
            with self.subTest(change=change), self.assertRaises(ValueError):
                portable.format_trial(case)

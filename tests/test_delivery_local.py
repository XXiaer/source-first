"""A new arm may share verbatim responses, never the previous experiment's denominator."""
import copy
import hashlib
from unittest import TestCase

from evals import delivery_local as dl


def fixture(org):
    return dict(judging=dict(agree=40, distinct=40, resolved=0), raw={m: str(i+3)*64
                for i, m in enumerate(dl.portable.MODELS)}, entry=hashlib.sha256(
                dl.PROFILE.read_text("utf8").encode()).hexdigest(), registration="8"*64,
                prior=org["hashes"]["study"], anchors={"HH": 38, "MO": 2}, runs={
                    m: dict(copy.deepcopy(arms["A"]), reused=[True]*160) for m, arms in org["runs"].items()})


class AdditionalTrial(TestCase):
    def test_reports_zero_change_when_all_original_answers_match(self):
        original = dl.portable.read()
        obj = fixture(original)
        stats = dl.report(obj, original, 100)
        self.assertEqual(stats["reused"], 480)
        self.assertEqual(stats["anchor_match"], 38)
        for group in ("primary", "lfm"):
            self.assertEqual(stats[group]["total"]["T"], stats[group]["total"]["A"])
            self.assertEqual(stats[group]["paired"]["A"]["H"], [0.0]*3)
            self.assertEqual(stats[group]["paired"]["A"]["O"], [0.0]*3)
            self.assertEqual(set(stats[group]["paired"]), set("ADN"))

    def test_rejects_invalid_inference_or_grading_record(self):
        original = dl.portable.read()
        for case in ("drop", "votes", "anchor", "repeat", "old", "input", "reuse", "model", "digest"):
            obj = fixture(original)
            arm = obj["runs"]["0.5"]
            if case == "drop":
                arm["flags"].pop()
            if case == "votes":
                obj["judging"]["distinct"] = 100
                obj["judging"]["agree"] = 100
            if case == "anchor":
                obj["anchors"] = {"HH": 39}
            if case == "repeat":
                arm["calls"][0] = 2
            if case == "old":
                obj["prior"] = "c"*64
            if case == "input":
                arm["input_tokens"][0] = -1
            if case == "reuse":
                arm["reused"][1] = 1
            if case == "model":
                del obj["runs"]["lfm"]
            if case == "digest":
                obj["entry"] = "d"*64
            with self.subTest(case=case), self.assertRaises(ValueError):
                dl.validate(obj, original)

class ActualDeliveryTrial(TestCase):
    def test_repeated_and_new_grades_are_separate(self):
        trial = dl.portable.read(dl.SOURCE)
        self.assertEqual(trial["judging"], dict(distinct=294, agree=292, resolved=2))
        stats = dl.report(trial, dl.portable.read(), 100)
        self.assertEqual((stats["anchor_match"], stats["reused"]), (40, 226))
        for cohort, expected in (("primary", (194, 57, 2)), ("lfm", (111, 28, 5)),
                                 ("0.5", (83, 21, 0)), ("1.5", (111, 36, 2))):
            tab = stats[cohort]["total"]["T"]
            self.assertEqual((tab["H"], tab["O"], tab["U"]), expected)
        self.assertEqual(stats["primary"]["paired"]["A"]["H"][1], 3.12)
        self.assertEqual(stats["lfm"]["paired"]["A"]["H"][1], -6.25)

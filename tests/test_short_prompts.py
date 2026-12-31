"""Compact instruction screening is always reported as exploratory."""
import copy
from unittest import TestCase

from evals import short_prompts as sp


def synthetic(study):
    idx = {}
    for i, item in enumerate(study["tasks"]):
        k = item["language"], item["difficulty"], item["full"]
        idx.setdefault(k, []).append(i)
    return dict(prior=study["hashes"]["study"], items=[n for values in idx.values() for n in values[:8]],
                entries=sp.entries(), lock="3"*64, raw={"0.5": "0"*64, "1.5": "1"*64},
                scores={m: {a: {"grades": "O"*64, "shared": "0"*64}
                        for a in sp.LABELS} for m in sp.portable.PRIMARY})


class ShortPrompts(TestCase):
    def test_original_is_selected_from_the_same_rows(self):
        study = sp.portable.read()
        data = synthetic(study)
        r = sp.report(data, study)
        expected = sum(study["runs"][m]["A"]["grades"][n] == "H"
                       for m in sp.portable.PRIMARY for n in data["items"])
        self.assertEqual(r["scores"]["both"]["A"]["H"], expected)
        self.assertEqual(set(r["eligible"]), set(sp.LABELS))
        self.assertEqual(r["scores"]["both"]["Dual"]["O"], 128)
        data["scores"]["0.5"]["Dual"]["grades"] = "H"*64
        self.assertNotIn("Dual", sp.report(data, study)["eligible"])

    def test_omitting_answers_never_passes_the_gate(self):
        study = sp.portable.read()
        data = synthetic(study)
        for group in data["scores"].values():
            for v in group.values():
                v["grades"] = "M"*64
        self.assertFalse(sp.report(data, study)["eligible"])

    def test_invalid_evaluation_fails(self):
        study = sp.portable.read()
        data = synthetic(study)
        for case in ("origin", "label", "length", "type", "duplicate", "reg", "raw", "unknown", "shared", "grade"):
            bad = copy.deepcopy(data)
            arm = bad["scores"]["1.5"]["Map"]
            if case == "origin":
                bad["prior"] = "0"*64
            if case == "label":
                bad["scores"]["0.5"].pop("Dual")
            if case == "length":
                arm["grades"] += "O"
            if case == "type":
                bad["items"][0] = False
            if case == "duplicate":
                bad["items"][0] = bad["items"][1]
            if case == "reg":
                bad["entries"]["Plain"] = bad["entries"]["Reader"]
            if case == "raw":
                bad["raw"]["0.5"] = bad["raw"]["1.5"]
            if case == "unknown":
                bad["scores"]["lfm"] = {}
            if case == "shared":
                arm["shared"] = "1"
            if case == "grade":
                arm["grades"] = "X"*64
            with self.subTest(case=case), self.assertRaises(ValueError):
                sp.report(bad, study)

class MeasuredShortPrompts(TestCase):
    def test_no_entry_met_the_joint_screen(self):
        data = sp.portable.read(sp.SOURCE)
        actual = sp.report(data, sp.portable.read())
        self.assertEqual(actual["shared"], 293)
        self.assertEqual(actual["eligible"], [])
        self.assertEqual([(s["H"], s["O"]) for s in actual["scores"]["both"].values()],
                         [(76, 26), (75, 22), (84, 26), (80, 25), (86, 21)])

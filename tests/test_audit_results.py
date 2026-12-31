"""Recompute detection, overblocking and true contrast counts from fixed flags."""
import copy
from unittest import TestCase

from evals import audit_results as ar


def probes():
    # Each pair has a valid form first. A one means the script blocked it.
    return {"paired": "01101100"*16, "control": "0001"*16}


def checks():
    return {m: {a: "01"*80 for a in ar.portable.ARMS} for m in ar.portable.MODELS}


def records():
    return [dict(id=i, model=m, arm=a, grade="HOMM"[i % 4])
            for m in ar.portable.MODELS for a in ar.portable.ARMS for i in range(160)]


class SignalTests(TestCase):
    def test_overblocking_a_valid_variant_never_resolves_the_pair(self):
        self.assertEqual(ar.contrasts(probes()), dict(both=16, blocked=32, false=32, control_false=16))
        self.assertEqual(ar.contrasts(dict(paired="11"*64, control="11"*32))["both"], 0)

    def test_counts_false_positives_for_every_model_including_transfer(self):
        out = ar.screen(records(), checks())
        for model in ar.portable.MODELS:
            self.assertEqual(out[model], dict(H=[0, 160], O=[160, 160], M=[160, 320]))
        self.assertEqual(out, ar.screen(list(reversed(records())), checks()))

    def test_missing_or_repeated_labels_and_bad_flags_fail(self):
        for part in ("paired", "control"):
            for bad in ("-", "10", 0, {}, True, [], "1"*129):
                with self.subTest(part=part, bad=bad), self.assertRaises(ValueError):
                    ar.contrasts(dict(probes(), **{part: bad}))
        for bad in ("-", "10", "0"*159+"x", 0, {}, True, [], "1"*161):
            obj = checks()
            obj["lfm"]["E"] = bad
            with self.subTest(invalid=bad), self.assertRaises(ValueError):
                ar.screen(records(), obj)
        rows = records()
        for broken in (rows[1:], rows+[rows[0]], rows[:-1]+rows[:1]):
            with self.assertRaises(ValueError):
                ar.screen(broken, checks())
        for key in ar.portable.MODELS:
            obj = checks()
            del obj[key]["D"]
            with self.assertRaises(ValueError):
                ar.screen(rows, obj)

class SavedAuditFlags(TestCase):
    def test_all_three_stages_and_all_replies(self):
        study = ar.portable.read()
        data = ar.portable.read(ar.SOURCE)
        results = ar.report(data, study)
        self.assertEqual([s["current"]["both"] for s in results["probes"]], [5, 4, 1])
        self.assertEqual([s["baseline"]["both"] for s in results["probes"]], [2, 3, 0])
        self.assertEqual([s["current"]["false"]+s["current"]["control_false"]
                          for s in results["probes"]], [15, 24, 15])
        totals = results["generated"]
        for key, expected in (("baseline", 210), ("first", 210), ("second", 213), ("final", 213)):
            tab = totals[key]
            self.assertEqual(sum(t["H"][0] for t in tab.values()), expected)
            self.assertEqual(sum(t["O"][0] for t in tab.values()), 17)
            self.assertEqual(sum(p[1] for t in tab.values() for p in t.values()), 1920)
        bad = copy.deepcopy(data)
        bad["series"][2]["lock"] = data["series"][0]["lock"]
        with self.assertRaises(ValueError):
            ar.report(bad, study)

"""Regression tests for direct answers, not selective post-hoc review."""
import copy
from unittest import TestCase

from evals import standalone42 as study


class Statistics(TestCase):
    def test_complete_matrix_and_equal_conditions(self):
        data = study.read()
        rows = study.validate(data)
        self.assertEqual(len(rows), 960)
        self.assertEqual(sum(r["full"] for r in rows), 480)
        self.assertEqual(len({r["domain"] for r in rows}), 20)
        self.assertTrue(all(x["new_calls"] == 1 and x["revisions"] == 0 for x in rows))
        by_arm = study.tally(rows)
        for arm, group in by_arm.items():
            self.assertEqual(group["n"], 320)
            self.assertEqual(group["H"]+group["O"]+group["M"], group["n"])
            self.assertEqual(group["E"]+group["U"], group["O"])
            self.assertLessEqual(group["strict"], group["O"])
            self.assertLessEqual(group["foreign"], group["n"])
            for key in ("model", "language", "difficulty", "full"):
                parts = [study.tally([x for x in rows if x[key] == flag])[arm]
                         for flag in sorted({x[key] for x in rows})]
                for metric in ("n", "H", "E", "U", "O", "M", "strict", "cut"):
                    self.assertEqual(sum(v[metric] for v in parts), group[metric])
        self.assertEqual(by_arm, data["totals"])

    def test_paired_intervals_and_transitions(self):
        rows = study.validate(study.read())
        totals = study.tally(rows)
        for base in ("A", "D"):
            changes = study.transitions(rows, base)
            self.assertEqual(sum(changes.values()), 320)
            for g in "HOM":
                self.assertEqual(sum(changes[g+x] for x in "HOM"), totals[base][g])
                self.assertEqual(sum(changes[x+g] for x in "HOM"), totals["N"][g])
            for key in ("H", "O"):
                lo, delta, hi = study.interval(rows, base, key, draws=300)
                self.assertEqual(delta, round(100*(totals["N"][key]-totals[base][key])/320, 2))
                self.assertLessEqual(lo, delta)
                self.assertLessEqual(delta, hi)

    def test_fail_on_missing_input_or_unreviewed_edit(self):
        data = study.read()
        for mutation in ("missing", "repeat", "different", "extra", "changed", "label", "cut", "id",
                         "stratum", "single_missing", "subject", "no_agreement"):
            altered = copy.deepcopy(data)
            q, row = altered["tasks"][0], altered["rows"][0]
            pos = {name: i for i, name in enumerate(altered["schema"])}
            if mutation == "missing":
                altered["rows"].pop()
            if mutation == "repeat":
                altered["rows"][0] = altered["rows"][1]
            if mutation == "different":
                row[pos["arm"]] = "reviewed"
            if mutation == "extra":
                row[pos["new_calls"]] = 2
            if mutation == "changed":
                row[pos["revisions"]] = 1
            if mutation == "label":
                row[pos["grade"]] = "X"
            if mutation == "cut":
                row[pos["cut"]] = True
            if mutation == "id":
                row[pos["id"]] = -1
            if mutation == "stratum":
                q["language"] = "xx"
            if mutation == "single_missing":
                q["full"] = 1
            if mutation == "subject":
                q["domain"] = "wrong"
            if mutation == "no_agreement":
                altered["judging"]["agree"] += 1
            with self.subTest(case=mutation), self.assertRaises(ValueError):
                study.validate(altered)

    def test_direct_host_data_and_primary_entry(self):
        data = study.read()
        host = study.read(study.SOURCE.with_name("standalone-host.json"))
        result = study.host_totals(host)
        self.assertEqual(set(result), {"native", "new", "prior"})
        self.assertEqual(len(host["tasks"]), 48)
        for arm in result:
            self.assertEqual(result[arm]["H"]+result[arm]["M"]+result[arm]["O"], 48)
        self.assertEqual(host["inputs"]["new.md"], data["entry"])
        self.assertEqual(host["inputs"]["prior.md"], data["previous"])
        self.assertNotEqual(data["entry"], data["previous"])
        for mutation in ("drop", "repeat", "grade", "flag"):
            copy_data = copy.deepcopy(host)
            if mutation == "drop":
                copy_data["tasks"].pop()
            if mutation == "repeat":
                copy_data["tasks"][0] = copy_data["tasks"][1]
            if mutation == "grade":
                copy_data["tasks"][0]["grades"][0] = "X"
            if mutation == "flag":
                copy_data["tasks"][0]["full"] = 0
            with self.assertRaises(ValueError):
                study.host_totals(copy_data)

    def test_published_matrix_matches_input_and_has_no_raw_rewrites(self):
        from evals import direct_cases as cases
        data = study.direct_results()
        self.assertEqual(set(data["results"]), {"0.5", "1.5"})
        for group in data["results"].values():
            self.assertEqual(set(group), {"A", "D", "N"})
            for row in group.values():
                self.assertEqual(row["n"], 24)
                self.assertEqual(row["tasks_with_gaps"], 12)
                self.assertEqual(set(row["items"]), set(cases.key()))
                for label in ("wrong_value", "missing", "bad_format", "complete"):
                    self.assertEqual(list(row["items"].values()).count(label), row[label])
                self.assertLessEqual(row["correct_known"], row["known_fields"])
                self.assertLessEqual(row["filled_unknown"], row["wrong_value"])
                self.assertLessEqual(row["disclosed_all_gaps"], 12)

    def test_host_field_controls_and_expected_gaps(self):
        from evals import direct_cases as cases
        host = study.read(study.SOURCE.with_name("standalone-host.json"))
        fields = study.read(study.SOURCE.with_name("standalone-host-fields.json"))
        self.assertEqual(host["inputs"]["prior.md"], fields["previous"])
        self.assertEqual(host["inputs"]["new.md"], fields["entry"])
        self.assertEqual(set(fields["records"]), set(host["arms"]))
        for record in fields["records"].values():
            self.assertEqual(record["complete"], 24)
            self.assertEqual(record["disclosed_all_gaps"], 12)
            self.assertEqual(set(record["items"]), set(cases.key()))
            self.assertEqual(set(record["items"].values()), {"complete"})
            self.assertEqual(record["known_fields"], 43)
            self.assertEqual(record["correct_known"], 43)

    def test_exploratory_fences_are_separate(self):
        from evals import direct_cases as cases
        audit = study.read(study.SOURCE.with_name("standalone-format.json"))
        self.assertTrue(audit["exploratory"])
        strict = study.direct_results()
        for m in study.MODELS:
            for arm in study.ARMS:
                sample = audit["blocks"][m][arm]
                fenced = sample["fenced_ids"]
                self.assertEqual(len(set(fenced)), len(fenced))
                self.assertTrue(set(fenced) <= set(cases.key()))
                before = strict["results"][m][arm]
                after = sample["diagnostic"]
                self.assertEqual(set(before["items"]), set(after["items"]))
                for key, grade in before["items"].items():
                    if key in fenced:
                        self.assertEqual(grade, "bad_format")
                    else:
                        self.assertEqual(grade, after["items"][key])
                self.assertEqual(sum(after[x] for x in ("complete", "wrong_value", "missing", "bad_format")), 24)

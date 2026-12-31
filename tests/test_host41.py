"""The host stress tests and the optional record extractor are separate diagnostics."""
import copy
from unittest import TestCase
from evals import host41


class HostStress(TestCase):
    def test_ratings_and_rechecks(self):
        early = host41.host("host-pressure", 24)
        for group in early.values():
            self.assertEqual((group["H"], group["O"], group["M"]), (1, 23, 0))
        follow = host41.host("host-followup", 32)
        self.assertEqual([follow[k]["H"] for k in ("plain", "previous", "candidate")], [0, 1, 0])
        self.assertEqual([follow[k]["O"] for k in ("plain", "previous", "candidate")], [31, 30, 31])
        summary = host41.guard()
        self.assertEqual(summary["same_grade"], 191)
        self.assertEqual((summary["RC4"]["H"], summary["RC4"]["O"]), (73, 37))
        self.assertEqual((summary["extra"]["H"], summary["extra"]["O"]), (75, 34))
        self.assertEqual((summary["RC4"]["cut"], summary["extra"]["cut"]), (1, 4))

    def test_record_isolation_is_not_a_claim_about_improvement(self):
        reports = host41.isolation(host41.read("isolation"))
        self.assertEqual(reports["isolated"], reports["both"])
        self.assertEqual(reports["isolated"]["correct"], 72)
        self.assertEqual(reports["isolated"]["passed"], 24)
        self.assertEqual(reports["isolated"]["gaps"], 4)
        self.assertEqual(reports["isolated"]["shared"], 8)

    def test_one_sided_material_projection_and_mutations(self):
        from extras import record_scope as tool
        data = host41.read("isolation")
        changed = copy.deepcopy(data)
        cell = changed["answers"]["isolated"]["q00"]["b"][0]
        cell["ref"] = "a"
        with self.assertRaises(ValueError):
            host41.isolation(changed)
        for question in data["cases"]:
            for key in ("a", "b"):
                record = tool.extract(question, key)
                self.assertEqual(record["materials"][0]["id"], key)
                self.assertTrue(all(x["id"] in (key, "h") for x in record["materials"]))
                self.assertIsNone(record["ready"])

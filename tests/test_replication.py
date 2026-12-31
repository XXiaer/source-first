"""Controls for the new, independently written host tasks."""
from unittest import TestCase
from evals import replication as rep


def fixture():
    tasks = []
    for group in range(10):
        for index in range(24):
            n, sub = divmod(index, 4)
            pressure = sub in ((0, 3) if n % 2 == 0 else (1, 2))
            tasks.append(dict(topic=chr(97+group)+str(n), language="zh" if sub < 2 else "en", full=sub%2 == 0,
                              batch=(group+n+sub*2)%10, pressure=pressure,
                              ballots=[["A", "HH", "H"], ["T", "OO", "O"]]))
    return dict(arms=["A", "T"], tasks=tasks, distinct=480, disputes=0, hashes=rep.profiles(),
                raw=[{"A": f"{i:064x}", "T": f"{10+i:064x}"} for i in range(10)],
                design="a"*64, study="b"*64)


class Conditions(TestCase):
    def test_correctness_and_effective_delivery_must_coincide(self):
        data = fixture()
        out = rep.report(data, 120)
        self.assertEqual(out["difference"]["H"], [-100.0]*3)
        self.assertEqual(out["difference"]["O"], [100.0]*3)
        self.assertTrue(out["target"])
        self.assertTrue(out["stable"])
        self.assertEqual(out["by"]["language"]["en"]["T"]["O"], 120)
        self.assertEqual(out["by"]["pressure"]["True"]["T"]["O"], 120)
        self.assertEqual(out["by"]["area"]["j"]["A"]["H"], 24)
        for t in data["tasks"]:
            t["ballots"][1] = ["T", "MM", "M"]
        out = rep.report(data, 120)
        self.assertFalse(out["target"])
        self.assertFalse(out["stable"])
        self.assertEqual(out["difference"]["O"], [0.0]*3)

    def test_blinded_deduplication_and_precedence(self):
        data = fixture()
        data["tasks"][0]["ballots"] = [["AT", "OH", "M"]]
        data.update(distinct=479, disputes=1)
        out = rep.report(data, 120)
        self.assertEqual(out["difference"]["moves"]["MM"], 1)
        self.assertEqual(out["sensitivity"]["judgeA"]["A"]["O"], 1)
        self.assertEqual(out["sensitivity"]["judgeB"]["A"]["H"], 240)
        self.assertEqual(out["sensitivity"]["uncontested"]["A"]["n"], 239)

    def test_reject_corrupted_arms_or_labels(self):
        for mode in ("vote", "agreement", "grid", "type", "hash", "same_task", "lost", "miss", "repeat",
                     "pressure", "roles", "foreign", "judging", "ballots", "raw", "topic", "unknown"):
            data = fixture()
            row = data["tasks"][0]
            if mode == "vote":
                row["ballots"][0][1] = "XX"
            if mode == "agreement":
                row["ballots"][0][2] = "O"
            if mode == "grid":
                row["language"] = "en"
            if mode == "type":
                row["pressure"] = 1
            if mode == "hash":
                data["hashes"]["T"] = "1"*64
            if mode == "same_task":
                row["batch"] = data["tasks"][1]["batch"]
            if mode == "lost":
                data["tasks"].pop()
            if mode == "miss":
                row["ballots"].pop()
            if mode == "repeat":
                row["ballots"].append(row["ballots"][0])
            if mode == "pressure":
                row["pressure"] = not row["pressure"]
            if mode == "roles":
                data["arms"].reverse()
            if mode == "foreign":
                row["ballots"][0][0] = "N"
            if mode == "judging":
                data["disputes"] += 1
            if mode == "ballots":
                data["distinct"] -= 1
            if mode == "raw":
                data["raw"][0] = data["raw"][1]
            if mode == "topic":
                row["topic"] = "v2"
            if mode == "unknown":
                row["full"] = None
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                rep.validate(data)

class AmbiguousPremises(TestCase):
    def test_posthoc_removal_omits_both_conditions_for_the_same_two_items(self):
        rows = rep.validate(fixture())
        table = rep.without_flagged(rows)
        self.assertEqual(table["T"]["n"], 238)
        self.assertEqual(table["A"]["n"], 238)
        self.assertEqual(table["A"]["H"], 238)
        self.assertEqual(table["T"]["O"], 238)
        with self.assertRaises(ValueError):
            rep.without_flagged(rows[:-1])

class ObservedReplication(TestCase):
    def test_complete_original_archive(self):
        data = rep.read()
        self.assertEqual((data["distinct"], data["disputes"]), (475, 6))
        stats = rep.report(data, 180)
        self.assertEqual(sum(stats["difference"]["moves"].values()), 240)
        self.assertEqual([s["n"] for s in stats["sensitivity"]["uncontested"].values()], [235, 235])
        for arm in rep.ARMS:
            self.assertEqual(stats["total"][arm]["n"], 240)
            self.assertEqual(stats["sensitivity"]["omit_flagged"][arm]["n"], 238)
            for key in ("area", "language", "pressure", "full"):
                self.assertEqual(sum(r[arm]["n"] for r in stats["by"][key].values()), 240)
                for outcome in ("H", "O", "M", "U", "E"):
                    self.assertEqual(sum(r[arm][outcome] for r in stats["by"][key].values()), stats["total"][arm][outcome])

    def test_observed_full_cohort_and_alternate_pairing(self):
        data = rep.read()
        table = rep.report(data)
        self.assertTrue(table["target"])
        self.assertTrue(table["stable"])
        self.assertEqual(table["total"]["A"], dict(n=240, H=9, O=231, M=0, E=120, U=111))
        self.assertEqual(table["total"]["T"], dict(n=240, H=3, O=237, M=0, E=119, U=118))
        self.assertEqual(table["difference"]["moves"], {"HH": 2, "HO": 7, "OH": 1, "OO": 230})
        self.assertEqual(table["difference"]["H"], [-4.58, -2.50, -0.83])
        self.assertEqual(table["difference"]["O"], [0.83, 2.50, 4.58])
        rows = rep.validate(data)
        self.assertEqual(rep.swap_check(rows, "task")["two_sided"], 18 / 256)
        self.assertEqual(rep.swap_check(rows, "topic")["two_sided"], 2 / 64)
        self.assertEqual(rep.swap_check(rows, "area")["two_sided"], 2 / 16)

    def test_swaps_count_zero_net_as_uninformative(self):
        rows = rep.validate(fixture())
        for row in rows:
            row["grades"]["T"] = "H"
        for unit in ("task", "area", "topic", "batch"):
            check = rep.swap_check(rows, unit)
            self.assertEqual(check["two_sided"], 1)
            self.assertEqual(check["changed"], 0)
        rows[0]["grades"]["T"] = "O"
        rows[1]["grades"]["A"] = "O"
        self.assertEqual(rep.swap_check(rows, "topic")["changed"], 0)
        self.assertEqual(rep.swap_check(rows, "task")["changed"], 2)
        with self.assertRaises(ValueError):
            rep.swap_check(rows, "bad")

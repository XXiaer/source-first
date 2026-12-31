"""Controls for a one-shot portable prompt on an independent medium-sized host sample."""
import copy
from collections import Counter
from unittest import TestCase
from evals import host_extension as hx


def fixture():
    rows = [dict(domain=f"d{i}", language=lang, full=full, batch=i % 5,
                 grades="HOMO", judgeA="HOMO", judgeB="HOMO")
            for i in range(30) for lang in ("zh", "en") for full in (True, False)]
    data = dict(arms=list(hx.ARMS), entries={k: f"{i:064x}" for i, k in enumerate(hx.ARMS)},
                tasks=rows, judging=dict(distinct=480, agree=480, resolved=0),
                plan="3"*64, study="4"*64,
                raw=[{k: f"{i*10+j:064x}" for j, k in enumerate(hx.ARMS)} for i in range(5)])
    return data


class ExtendedSample(TestCase):
    def test_complete_sample_and_direction(self):
        rows = hx.validate(fixture())
        stats = hx.tally(rows)
        self.assertEqual(stats["P"], dict(n=120, H=0, O=120, M=0, E=60, U=60))
        delta = hx.paired(rows, "A", draws=100)
        self.assertEqual(delta["H"], [-100.0, -100.0, -100.0])
        self.assertEqual(delta["O"], [100.0, 100.0, 100.0])
        self.assertEqual(delta["moves"], {"HO": 120})
        self.assertEqual(hx.paired(rows, "D", draws=100)["O"], [0, 0, 0])

    def test_disagreement_analysis_omits_whole_items(self):
        d = fixture()
        d["tasks"][5].update(judgeA="MOOO", grades="HOHO")
        d["judging"].update(agree=478, resolved=2)
        stats = hx.sensitivity(hx.validate(d))
        self.assertEqual(stats["judgeA"]["A"]["H"], 119)
        self.assertEqual(stats["judgeB"]["A"]["H"], 120)
        self.assertEqual(stats["uncontested"]["P"]["n"], 119)
        self.assertEqual(stats["uncontested"]["N"]["M"], 119)
        self.assertEqual(stats["grades"]["N"]["H"], 1)

    def test_all_questions_stay_in_their_original_domain(self):
        d = fixture()
        for i, r in enumerate(d["tasks"]):
            if i % 2:
                r["grades"] = r["judgeA"] = r["judgeB"] = "OOMH"
        stats = hx.paired(hx.validate(d), "A", draws=100)
        for metric in ("H", "O"):
            self.assertEqual(stats[metric], [0, 0, 0])
        self.assertEqual(Counter(stats["moves"]), Counter(OH=60, HO=60))

    def test_require_locked_inputs_before_reporting(self):
        for mode in ("letter", "partial", "subject", "bool", "panel", "arbitration", "change",
                     "grade", "wrong_arm", "ids", "batch", "raw", "protocol"):
            payload = copy.deepcopy(fixture())
            row = payload["tasks"][0]
            if mode == "letter":
                row["grades"] = "XXXX"
            if mode == "partial":
                payload["tasks"].pop()
            if mode == "subject":
                row["domain"] = ""
            if mode == "bool":
                row["full"] = 1
            if mode == "panel":
                row["judgeA"] = "OM"
            if mode == "arbitration":
                payload["judging"]["resolved"] += 1
            if mode == "change":
                row["grades"] = "OOOO"
            if mode == "grade":
                row["judgeA"] = "O"*4
            if mode == "wrong_arm":
                payload["arms"].reverse()
            if mode == "ids":
                payload["entries"]["P"] = payload["entries"]["N"]
            if mode == "batch":
                row["batch"] = 1
            if mode == "raw":
                payload["raw"][0].pop("N")
            if mode == "protocol":
                payload["plan"] = "arbitrary"
            with self.subTest(reason=mode), self.assertRaises(ValueError):
                hx.validate(payload)

class ObservedHosts(TestCase):
    def test_120_host_tasks(self):
        import hashlib
        data = hx.read()
        self.assertEqual(data["judging"], dict(agree=458, distinct=467, resolved=9))
        profiles = hx.SOURCE.parents[1] / "evals/v42/profiles"
        for arm, name in (("D", "prior"), ("N", "compact"), ("P", "extended")):
            text = (profiles / (name+".txt")).read_text("utf8")
            self.assertEqual(hashlib.sha256(text.encode()).hexdigest(), data["entries"][arm])
        values = hx.validate(data)
        full = hx.tally(values)
        self.assertEqual([(x["H"], x["O"]) for x in full.values()], [(3, 112), (4, 112), (7, 110), (4, 112)])
        sensitivity = hx.sensitivity(values)
        self.assertEqual([x["H"] for x in sensitivity["judgeA"].values()], [2, 3, 6, 3])
        self.assertEqual([x["H"] for x in sensitivity["judgeB"].values()], [3, 5, 6, 3])
        self.assertEqual(hx.paired(values, "A", draws=120)["moves"]["OO"], 111)
        other = hx.without_language_conflicts(values)
        self.assertEqual([x["n"] for x in other.values()], [115]*4)
        self.assertEqual([(x["H"], x["O"]) for x in other.values()], [(3, 112), (4, 111), (5, 110), (3, 112)])

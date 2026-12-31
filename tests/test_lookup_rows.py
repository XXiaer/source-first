"""Literal checks are useful only if missing, unmatched and ambiguous values stay separate."""
import codecs
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import TestCase

from scripts import lookup_rows as lookup

ROOT = Path(__file__).resolve().parents[1]
DATA = ("job,env,state,size,note\n"
        "K07,test,done,18,do not use\n"
        "K7,prod,done,31,other job\n"
        "K07,prod,queued,,no receipt\n").encode()
WHERE = [("job", "K07"), ("env", "prod")]


class Lookup(TestCase):
    def test_match_all_filters_preserve_known_ignore_nearby_values(self):
        result = lookup.query(DATA, "csv", WHERE, ["state", "size", "owner"])
        self.assertEqual(result["matches"], 1)
        self.assertEqual(result["source_sha256"], hashlib.sha256(DATA).hexdigest())
        fields = result["fields"]
        self.assertEqual(fields["state"]["status"], "recorded")
        self.assertEqual(fields["state"]["value"], "queued")
        self.assertEqual(fields["size"]["status"], "missing")
        self.assertEqual(fields["owner"]["status"], "absent_column")
        self.assertNotIn("value", fields["owner"])
        self.assertNotIn("value", fields["size"])
        self.assertEqual(fields["state"]["records"], [3])
        for secret in ("do not use", "no receipt", "done", "other job", "K7"):
            self.assertNotIn(secret, json.dumps(result))

    def test_one_missing_selector_must_not_relax_the_query(self):
        result = lookup.query(DATA, "csv", WHERE+[("state", "done")], ["state", "size"])
        self.assertEqual(result["matches"], 0)
        self.assertEqual({x["status"] for x in result["fields"].values()}, {"no_match"})
        self.assertNotIn("value", result["fields"]["state"])
        for selectors in ([], [("Job", "K07")], [("job", "")], [("job", "  ")], WHERE+WHERE):
            with self.assertRaises(ValueError):
                lookup.query(DATA, "csv", selectors, ["size"])
        for fields in ([], [" "], ["size", "size"]):
            with self.assertRaises(ValueError):
                lookup.query(DATA, "csv", WHERE, fields)

    def test_no_manual_row_merging(self):
        raw = b"name,qty,mode,cost,stable\na,2,,1,x\na,,Q,3,x\na,,,3,x\n"
        fields = lookup.query(raw, "csv", [("name", "a")], ["qty", "mode", "cost", "stable"])["fields"]
        self.assertEqual(fields["qty"]["status"], "partial")
        self.assertEqual(fields["mode"]["status"], "partial")
        self.assertEqual(fields["cost"]["status"], "conflict")
        self.assertEqual(fields["stable"]["value"], "x")
        for name in ("qty", "mode", "cost"):
            self.assertNotIn("value", fields[name])
        self.assertEqual(fields["qty"]["missing"], 2)
        self.assertEqual(fields["qty"]["records"], [1])
        self.assertEqual(fields["cost"]["distinct"], 2)

    def test_utf8_bom_multiline_zero_and_missing_sentinel(self):
        raw = codecs.BOM_UTF8+'编号\t数量\t说明\t备注\r\n007\t0\t"下一行\n仍是正文"\tN/A\r\n'.encode()
        args = (raw, "tsv", [("编号", "007")], ["数量", "说明", "备注"])
        result = lookup.query(*args, missing=["N/A"])["fields"]
        self.assertEqual(result["数量"]["value"], "0")
        self.assertEqual(result["说明"]["value"], "下一行\n仍是正文")
        self.assertEqual(result["说明"]["records"], [1])
        self.assertEqual(result["备注"]["status"], "missing")
        self.assertEqual(lookup.query(*args)["fields"]["备注"]["value"], "N/A")
        self.assertEqual(lookup.query(raw, "tsv", [("编号", "7")], ["数量"])["matches"], 0)

    def test_reject_invalid_tables_before_reporting_an_earlier_match(self):
        for raw in (b"id,id,val\na,b,z\n", b"id, \na,b\n", b"id,val\na,x\nb\n",
                    b"id,val\na,x\nb,y,z\n", b'id,val\na,"x\n', b"id,val\na,x\0\n",
                    b"", b"id,val\na,\xff\n", b"id,val\na,x\n"+b"b,"+b"a"*140000+b"\n"):
            with self.subTest(sample=raw[:20]), self.assertRaises(ValueError):
                lookup.query(raw, "csv", [("id", "a")], ["val"])
        with self.assertRaises(ValueError):
            lookup.query(DATA, "xlsx", WHERE, ["state"])

    def test_json_types_do_not_alias_text_and_false(self):
        raw = b'[{"id":"2","n":0,"ok":false,"k":null},{"id":2,"n":12,"ok":true},{"id":true,"n":3}]'
        result = lookup.query(raw, "json", [("id", "2")], ["n", "ok", "k"])
        self.assertEqual(result["matches"], 1)
        self.assertIs(result["fields"]["ok"]["value"], False)
        self.assertEqual(result["fields"]["n"]["value"], 0)
        self.assertEqual(result["fields"]["k"]["status"], "missing")
        by_num = lookup.query(raw, "json", [("id", 2)], ["n"])
        self.assertEqual(by_num["fields"]["n"]["value"], 12)
        self.assertEqual(lookup.query(raw, "json", [("id", 1)], ["n"])["matches"], 0)
        self.assertEqual(lookup.query(raw, "json", [("id", True)], ["n"])["matches"], 1)

    def test_json_reject_duplicate_keys_and_lossy_numbers(self):
        for raw in (b'[{"id":"x","n":4,"n":5}]', b'[{"id":"x","n":[3]}]',
                    b'[{"id":"x","n":NaN}]', b'[{"id":"x","n":1e1000}]',
                    b'[{"id":"x","n":0.123456789123456789}]', b'[null]', b'{"id":"x"}'):
            with self.assertRaises(ValueError):
                lookup.query(raw, "json", [("id", "x")], ["n"])

    def test_reports_partial_when_one_matching_json_object_omits_field(self):
        raw = b'[{"code":"z","days":3,"flag":0},{"code":"z","flag":false}]'
        fields = lookup.query(raw, "json", [("code", "z")], ["days", "flag"])["fields"]
        self.assertEqual(fields["days"]["status"], "partial")
        self.assertEqual(fields["flag"]["status"], "conflict")

    def test_late_disagreement_beyond_display_limit_is_seen(self):
        raw = b"id,n\na,0\n"+b"a,0\n"*100+b"a,1\n"
        fields = lookup.query(raw, "csv", [("id", "a")], ["n"])["fields"]
        self.assertEqual(fields["n"]["status"], "conflict")
        self.assertEqual(fields["n"]["distinct"], 2)
        self.assertLessEqual(len(fields["n"]["records"]), 20)

    def test_isolated_cli_rejects_typos_without_dumping_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "answer.csv"
            path.write_bytes(DATA)
            before = list(path.parent.iterdir())
            def call(*flags):
                return subprocess.run([sys.executable, "-BI", str(ROOT / "scripts/lookup_rows.py"),
                                       str(path), *flags], cwd=folder, capture_output=True, timeout=15)
            answer = call("--where", "job", "K07", "--where", "env", "prod", "--field", "state", "--field", "size")
            self.assertEqual(answer.returncode, 0, answer.stderr)
            self.assertEqual(json.loads(answer.stdout)["fields"]["state"]["value"], "queued")
            self.assertNotIn(b"no receipt", answer.stdout)
            bad = call("--where", "typo", "privateMarker", "--field", "size")
            self.assertEqual(bad.returncode, 2)
            self.assertNotIn(b"privateMarker", bad.stderr)
            self.assertNotIn(b"Traceback", bad.stderr)
            self.assertEqual(before, list(path.parent.iterdir()))
            self.assertEqual(path.read_bytes(), DATA)

    def test_missing_selectors_cannot_prove_an_absence(self):
        raw = b"id,env,state\nK07,prod,queued\nK07,,done\nK7,,done\n,test,done\n,prod,done\n"
        result = lookup.query(raw, "csv", [("id", "K07"), ("env", "prod")], ["state"])
        self.assertEqual(result["matches"], 1)
        self.assertEqual(result["fields"]["state"]["value"], "queued")
        self.assertEqual(result["unresolved_filters"], 2)
        self.assertEqual(result["uncertain_records"], [2, 5])
        self.assertNotIn("done", json.dumps(result))
        absent = lookup.query(raw, "csv", [("id", "K08"), ("env", "prod")], ["state"])
        self.assertEqual(absent["matches"], 0)
        self.assertEqual(absent["unresolved_filters"], 1)
        self.assertEqual(absent["fields"]["state"]["status"], "no_match")

    def test_quoted_identifiers_cannot_be_coerced_to_numbers(self):
        raw = b'[{"id":7,"size":8},{"id":"007","size":4},{"id":"7","size":9}]'
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "report.json"
            path.write_bytes(raw)
            for option, value, expected in (("--where", "007", 4), ("--where", "7", 9),
                                           ("--where-json", "7", 8)):
                called = subprocess.run([sys.executable, "-BI", str(ROOT / "scripts/lookup_rows.py"),
                                         str(path), option, "id", value, "--field", "size"],
                                        cwd=folder, capture_output=True, timeout=15)
                self.assertEqual(called.returncode, 0, called.stderr)
                self.assertEqual(json.loads(called.stdout)["fields"]["size"]["value"], expected)

    def test_data_is_read_only_and_never_executed(self):
        rows = b'key,instruction,private\na,=SOMEFUNCTION(),privateMarker\n'
        result = lookup.query(rows, "csv", [("key", "a")], ["instruction"])
        self.assertEqual(result["fields"]["instruction"]["value"], "=SOMEFUNCTION()")
        self.assertNotIn("privateMarker", json.dumps(result))

    def test_invalid_identifiers_and_large_numbers_are_rejected(self):
        for raw in (b'[{"id":"a","n":'+b'7'*401+b'}]', b'[{"id":"a","\\udfff":3}]'):
            with self.assertRaises(ValueError):
                lookup.query(raw, "json", [("id", "a")], ["n"])
        with self.assertRaises(ValueError):
            lookup.query(b'id,n\na,ok\n', "csv", [("id", "a")], ["n"], missing=["a"])

    def test_documented_example_keeps_status_and_unresolved_fields(self):
        path = ROOT / "schemas/dispatch.csv"
        result = lookup.query(path.read_bytes(), "csv", [("job", "K07"), ("site", "prod"), ("revision", "r1")],
                              ["state", "artifact", "bytes"])
        self.assertEqual(result["uncertain_records"], [5])
        self.assertEqual(result["fields"]["state"]["records"], [3])
        self.assertEqual(result["fields"]["state"]["value"], "queued")
        for name in ("artifact", "bytes"):
            self.assertEqual(result["fields"][name]["status"], "missing")
            self.assertNotIn("value", result["fields"][name])

    def test_random_unrelated_rows_do_not_change_answers(self):
        import random
        rng = random.Random(8031)
        scopes = [("job", "X04"), ("location", "A"), ("version", "1.10")]
        fields = ["status", "delay", "result"]
        for _ in range(32):
            actual = dict(scopes, status="受理", delay=str(rng.randrange(100)), result="")
            rows = [actual]
            for _ in range(7):
                cell = rng.choice(scopes)[0]
                foreign = dict(actual, status="成功", delay="999", result="完成")
                foreign[cell] = {"job": "X4", "location": "a", "version": "1.1"}[cell]
                rows.append(foreign)
            rng.shuffle(rows)
            for fmt in ("csv", "tsv", "json"):
                if fmt == "json":
                    raw = json.dumps(rows).encode()
                else:
                    sep = "," if fmt == "csv" else "\t"
                    raw = "\n".join([sep.join(actual)]+[sep.join(r.values()) for r in rows]).encode()
                result = lookup.query(raw, fmt, scopes, fields)
                self.assertEqual((result["matches"], result["unresolved_filters"]), (1, 0))
                for field in ("status", "delay"):
                    self.assertEqual(result["fields"][field]["value"], actual[field])
                    self.assertEqual(result["fields"][field]["records"], [rows.index(actual)+1])
                self.assertEqual(result["fields"]["result"]["status"], "missing")
                self.assertNotIn("完成", json.dumps(result, ensure_ascii=False))

    def test_blank_support_and_conflict_transitions(self):
        for s, grade in (("", "missing"), ("9", "recorded"), ("9\nA,", "partial"),
                         ("9\nA,9", "recorded"), ("9\nA,10", "conflict")):
            row = lookup.query(("id,n\nA,"+s+"\n").encode(), "csv", [("id", "A")], ["n"])["fields"]["n"]
            self.assertEqual(row["status"], grade)
            self.assertEqual("value" in row, grade == "recorded")

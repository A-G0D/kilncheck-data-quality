import copy
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from kilncheck.engine import check
from kilncheck.records import infer, loads

ROOT = Path(__file__).resolve().parents[1]
EVENT = loads((ROOT / "examples/events.json").read_text())
SIMPLE = {"version": 1, "fields": {"x": {"type": "number"}}, "unique": ["x"]}


def scan(text, contract=SIMPLE, fmt="csv", **opts):
    return check(io.BytesIO(text.encode()), contract, fmt, **opts)


class Gate(unittest.TestCase):
    def test_sample_does_not_gate(self):
        stream = io.BytesIO(b"n,s,t\n1,,true\nbad,hi,false\n")
        contract = infer(stream, "csv", sample=1)
        fields = contract["fields"]
        self.assertEqual(fields["s"], {"type": "string", "nullable": True})
        self.assertEqual(fields["t"]["type"], "boolean")
        stream.seek(0)
        self.assertEqual(check(stream, contract, "csv")["counts"], {"type": 1})

    def test_exact_domain_and_numeric_keys(self):
        contract = copy.deepcopy(SIMPLE)
        contract["fields"]["x"]["max"] = "1.0000000000000000000001"
        result = scan("x\n-0\n0.0\n1\n10e-1\n1.0000000000000000000002\nNaN\n", contract)
        self.assertEqual(result["counts"], {"duplicate": 2, "max": 1, "type": 1})
        self.assertEqual(result["examples"][1]["prior_row"], 3)

    def test_json_structure_and_types(self):
        report = scan('{"x":0}\n{"x":"0"}\n{"x":false}\n{"z":1}\n{"x":null}\n',
                      fmt="jsonl")
        self.assertEqual(report["counts"], {"extra": 1, "missing": 1, "type": 2, "null": 1})
        self.assertEqual(report["rejected"], 4)
        self.assertRaises(ValueError, infer, io.BytesIO(b'{"x":1}\n{"x":"1"}'), "jsonl")

    def test_strict_grammar(self):
        for mutation in ({"version": True}, {"other": 0}, {"unique": []},
                         {"unique": ["x", "x"]}, {"order": {"field": "x"}},
                         {"fields": {"x": {"type": "integer", "min": 2, "max": 1}}},
                         {"fields": {"x": {"type": "string", "enum": ["a", "a"]}}},
                         {"fields": {"x": {"type": "number", "nullable": 1}}},
                         {"fields": {"x": {"type": "number", "maximum": 2}}}):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                scan("x\n1", SIMPLE | mutation)

    def test_framing(self):
        for fmt, text in (("csv", ""), ("csv", "x\n"), ("csv", "x,x\n1,2\n"),
                          ("csv", 'x\n"unfinished'), ("csv", "x\n1,2"),
                          ("jsonl", '{"x":true,"x":1}'), ("jsonl", '{"x":NaN}'),
                          ("jsonl", '{"x":[]}'), ("jsonl", "null"), ("jsonl", "\n"),
                          ("jsonl", '{"x":"' + "a" * 1048576 + '"}')):
            with self.assertRaises(ValueError):
                scan(text, fmt=fmt)
        with self.assertRaises(ValueError):
            check(io.BytesIO(b"x\n\xff"), SIMPLE, "csv")

    def test_quoted_multiline_and_digest(self):
        text = '\ufeffx\r\n"a,\r\nb"\r\n"a,\r\nb"\r\n'
        report = scan(text, SIMPLE | {"fields": {"x": {"type": "string"}}})
        self.assertEqual(report["input_sha256"], hashlib.sha256(text.encode()).hexdigest())
        self.assertEqual(report["examples"][0]["row"], 2)

    def test_group_high_water_and_utc(self):
        rows = """id,site,score,at
1,north,1,2024-01-01T01:00:00+01:00
2,north,0,2024-01-01T00:00:00Z
3,south,0,2023-01-01T00:00:00Z
4,north,0,2023-01-01T00:00:00Z
5,north,0,2023-02-01T00:00:00Z
6,north,0,2024-02-30T00:00:00Z
7,north,0,2024-01-01T00:00:00
8,north,0,2024-01-01T00:00:00+00:60"""
        events = []
        report = scan(rows, EVENT, limit=0, emit=events.append)
        self.assertEqual(report["omitted"], 5)
        self.assertEqual([e.get("prior_row") for e in events], [1, 1, None, None, None])

    def test_composite_no_delimiter_collision(self):
        contract = {"version": 1, "fields": {k: {"type": "string", "nullable": True}
                                              for k in ("a", "b")}, "unique": ["a", "b"]}
        report = scan("b,a\na|b,c\na,b|c\na|b,c\n,\n,\n", contract)
        self.assertEqual(report["counts"], {"duplicate": 1})

    def test_wine(self):
        with (ROOT / "examples/winequality-red.csv").open("rb") as data:
            report = check(data, loads((ROOT / "examples/wine.json").read_text()), "csv", ";")
        self.assertEqual(report["input_sha256"],
                         "4a402cf041b025d4566d954c3b9ba8635a3a8a01e039005d97d6a710278cf05e")
        self.assertEqual(report["rows"], 1599)
        self.assertEqual(report["counts"], {"duplicate": 240})


class CLI(unittest.TestCase):
    def cli(self, *args, expected=0):
        result = subprocess.run([sys.executable, "-m", "kilncheck", *args],
                                cwd=ROOT, capture_output=True)
        self.assertEqual(result.returncode, expected, result.stderr)
        if expected == 2:
            self.assertFalse(result.stdout)
            self.assertIn("error", json.loads(result.stderr))
        return result.stdout

    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "issues.jsonl"
            contract = Path(tmp) / "draft.json"
            path = Path(tmp) / "input.jsonl"
            path.write_text('{"a":1}\n{"a":2}\n')
            contract.write_bytes(self.cli("infer", path))
            self.assertEqual(json.loads(self.cli("check", path, contract))["status"], "pass")
            path.write_text('{"a":"1"}\nmalformed')
            self.cli("check", path, contract, "--issues", out, expected=2)
            self.assertFalse(out.exists())
            args = ("check", "examples/events.csv", "examples/events.json")
            first = self.cli(*args, "--issues", out, expected=1)
            self.assertEqual(first, self.cli(*args, expected=1))
            self.assertEqual(json.loads(first)["examples"], list(map(json.loads, out.read_text().splitlines())))
            self.cli(*args, "--issues", out, expected=2)
            self.assertEqual(len(out.read_text().splitlines()), 6)
            self.cli("check", "examples/reviewed.csv", "examples/events.json")
            contract.write_text('{"version":1,"version":1}')
            self.cli("check", path, contract, expected=2)

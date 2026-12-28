"""Fast reproducibility checks without rerunning the million-row benchmark."""

import csv
from http.client import HTTPConnection
from http.server import HTTPServer
import json
from pathlib import Path
import threading
import unittest

from bench.reference import wine_rows
from kilncheck.engine import check
from kilncheck.web import Editor

ROOT = Path(__file__).resolve().parents[1]


class Review(unittest.TestCase):
    def test_repairs(self):
        rules = json.loads((ROOT / "examples/events.json").read_text())
        batches = []
        for file, evidence in [("events", "before"), ("reviewed", "after")]:
            path = ROOT / f"examples/{file}.csv"
            expected = (ROOT / f"evidence/{evidence}.json").read_text()
            with path.open("rb") as data:
                report = check(data, rules, "csv")
            self.assertEqual(json.dumps(report, sort_keys=True, indent=2) + "\n", expected)
            with path.open() as data:
                batches.append(list(csv.DictReader(data)))
        changed = {(n, k) for n, (a, b) in enumerate(zip(*batches, strict=True), 1)
                   for k in a if a[k] != b[k]}
        self.assertEqual(changed, {(3, "id"), (3, "score"), (3, "at"), (4, "site"),
                                   (4, "score"), (5, "score")})

    def test_real_reference(self):
        path = ROOT / "examples/winequality-red.csv"
        matches = []
        with path.open("rb") as source:
            check(source, json.loads((ROOT / "examples/wine.json").read_text()), "csv", ";",
                  emit=lambda e: matches.append((e["row"], e["code"], e["field"], e["prior_row"])))
        self.assertEqual(matches, list(wine_rows(path)))


class LocalEditor(unittest.TestCase):
    def test_request_boundaries(self):
        with HTTPServer(("127.0.0.1", 0), Editor) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                origin = f"http://127.0.0.1:{server.server_port}"
                for host, site, body, expected in [
                    ("elsewhere.invalid", origin, "{}", 403),
                    (origin[7:], "http://elsewhere.invalid", "{}", 403),
                    (origin[7:], origin, "{", 400),
                    (origin[7:], origin, "{}", 400),
                ]:
                    conn = HTTPConnection(*server.server_address, timeout=5)
                    conn.request("POST", "/check", body, {"Host": host, "Origin": site,
                                                        "Content-Type": "application/json"})
                    with conn.getresponse() as response:
                        self.assertEqual(response.status, expected)
                        self.assertIn("error", json.loads(response.read()))
                    conn.close()
            finally:
                server.shutdown()
                thread.join()

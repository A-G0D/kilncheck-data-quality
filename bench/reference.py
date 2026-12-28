"""Batch oracle for the two fixed benchmark contracts and generator vocabulary.

Uses independent framing, typed comparisons and Python collections. No production
parser, rule compiler, key encoding or index is used.
"""

import csv
import json
from datetime import datetime
from decimal import Decimal


def wine_rows(path):
    with path.open(newline="", encoding="utf8") as f:
        table = list(csv.reader(f, delimiter=";"))
    names, rows = table[0], table[1:]
    seen = {}
    for n, cells in enumerate(rows, 1):
        key = tuple(map(Decimal, cells))
        assert len(key) == 12 and min(key) >= 0
        assert key[8] <= 14 and key[-1] <= 10 and cells[-1].isdigit()
        if key in seen:
            yield n, "duplicate", names, seen[key]
        else:
            seen[key] = n


def events(path):
    csv_mode = path.suffix == ".csv"
    with path.open(newline="", encoding="utf8") as source:
        if csv_mode:
            rows = list(csv.DictReader(source))
        else:
            rows = [json.loads(line, parse_float=Decimal) for line in source]
    seen, clocks = {}, {}
    for n, row in enumerate(rows, 1):
        if "debug" in row:
            yield n, "extra", "debug", None
        try:
            stamp = datetime.strptime(row["at"], "%Y-%m-%dT%H:%M:%S%z")
        except ValueError:
            stamp = None
            yield n, "type", "at", None
        event_id = int(row["id"])
        if event_id < 1:
            yield n, "min", "id", None
        if "score" not in row:
            yield n, "missing", "score", None
        elif row["score"] in (None, ""):
            yield n, "null", "score", None
        elif row["score"] == "invalid":
            yield n, "type", "score", None
        elif Decimal(row["score"]) > 1:
            yield n, "max", "score", None
        elif Decimal(row["score"]) < 0:
            yield n, "min", "score", None
        site = row["site"]
        if site not in ("north", "south"):
            yield n, "enum", "site", None
        if event_id > 0:
            first = seen.setdefault(event_id, n)
            if first != n:
                yield n, "duplicate", ["id"], first
        if site in ("north", "south") and stamp is not None:
            best, prior = clocks.setdefault(site, (stamp, n))
            if stamp < best:
                yield n, "order", "at", prior
            elif stamp > best:
                clocks[site] = stamp, n

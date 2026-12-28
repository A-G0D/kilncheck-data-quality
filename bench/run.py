"""Run from repository root with python -m bench.run."""

import argparse
from collections import Counter
import csv
from datetime import datetime, timedelta
from filecmp import cmp
import hashlib
import json
from pathlib import Path
import platform
import random
import resource
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from .reference import events, wine_rows
from kilncheck.engine import check


def generate(path, count, seed):
    randomizer = random.Random(seed)
    start = datetime(2025, 1, 1)
    with path.open("w", encoding="utf8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        csv_mode = path.suffix == ".csv"
        if csv_mode:
            writer.writerow(["id", "site", "score", "at"])
        for n in range(1, count + 1):
            event = dict(id=n, site=randomizer.choice(("north", "south")),
                         score=randomizer.randint(0, 1000) / 1000,
                         at=(start + timedelta(seconds=n)).isoformat() + "Z")
            # Independent draws allow multiple bad fields on the same row.
            if n > 1 and randomizer.randrange(53) == 0:
                event["id"] = randomizer.randint(1, n-1)
            if randomizer.randrange(223) == 0:
                event["id"] = 0
            if randomizer.randrange(79) == 0:
                event["site"] = "outpost"
            if randomizer.randrange(37) == 0:
                event["score"] = randomizer.choice((None, 1.5, -0.01, "invalid"))
            if randomizer.randrange(71) == 0:
                event["at"] = randomizer.choice(("2024-01-01T00:00:00Z", "2025-02-30T00:00:00Z"))
            if csv_mode:
                writer.writerow(event.values())
            else:
                if randomizer.randrange(61) == 0:
                    del event["score"]
                if randomizer.randrange(73) == 0:
                    event["debug"] = True
                print(json.dumps(event, separators=(",", ":")), file=f)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def worker(mode, source, dest):
    path = Path(source)
    wine = path.name == "winequality-red.csv"
    counts = Counter()
    started = perf_counter()
    with Path(dest).open("w") as out:
        def write(item):
            counts[item[1]] += 1
            print(json.dumps(item, separators=(",", ":")), file=out)

        if mode == "batch":
            for finding in (wine_rows if wine else events)(path):
                write(finding)
        else:
            rules = Path("examples/wine.json" if wine else "examples/events.json")
            with path.open("rb") as f:
                report = check(f, json.loads(rules.read_text()), path.suffix[1:],
                               ";" if wine else ",", emit=lambda e: write(
                                   [e["row"], e["code"], e["field"], e.get("prior_row")]))
            assert counts == report["counts"]
    result = dict(seconds=round(perf_counter()-started, 6),
                  peak_rss_KiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if mode == "stream":
        result["report"] = report
    print(json.dumps(result, sort_keys=True))


def evaluate(source, size, seed, directory):
    outcomes = []
    baseline = directory / "0.out"
    for i, mode in enumerate(("batch", "stream", "stream")):
        dest = directory / f"{i}.out"
        raw = subprocess.check_output([sys.executable, "-m", "bench.run", "--worker",
                                       mode, str(source), str(dest)])
        result = json.loads(raw)
        if i:
            if not cmp(baseline, dest, shallow=False):
                raise RuntimeError("ordered findings disagree")
            report = result.pop("report")
            if report["rows"] != size or report["input_sha256"] != sha(source):
                raise RuntimeError("input mismatch")
            if i == 1:
                first = report
            elif report != first:
                raise RuntimeError("non-repeatable report")
        outcomes.append(result)
    return dict(dataset=source.name, seed=seed, bytes=source.stat().st_size,
                findings_sha256=sha(baseline), exact_ordered_match=True,
                repeated_report_match=True, batch=outcomes[0], stream=outcomes[1:],
                report=first)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", nargs=3, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        worker(*args.worker)
        return
    if sys.platform != "linux" or not __debug__:
        parser.error("benchmark requires Linux and enabled assertions")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        results = [evaluate(Path("examples/winequality-red.csv"), 1599, None, folder)]
        for dataset, n, seed in [("development.csv", 10000, 17),
                                 ("scale.csv", 1000000, 91),
                                 ("held-out.jsonl", 50000, 271828)]:
            source = folder / dataset
            generate(source, n, seed)
            results.append(evaluate(source, n, seed, folder))
        print(json.dumps(dict(python=platform.python_version(), sqlite=sqlite3.sqlite_version,
                              platform=sys.platform, machine=platform.machine(), runs=results),
                         indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

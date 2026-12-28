"""Compare deterministic benchmark evidence, excluding machine measurements."""

import json
from pathlib import Path
import sys


def stable(path):
    runs = json.loads(path.read_text())["runs"]
    return [{k: v for k, v in run.items() if k not in ("batch", "stream")} for run in runs]


if __name__ == "__main__":
    if stable(Path("evidence/benchmark.json")) != stable(Path(sys.argv[1])):
        raise SystemExit("FAIL: results differ from the recorded benchmark")
    print("PASS: all reports, input and finding digests match the recorded benchmark")

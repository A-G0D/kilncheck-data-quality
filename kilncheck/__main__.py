"""Command line interface. Never publish a partial issues file."""

import argparse
import json
import os
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from .engine import check, encode
from .records import LIMIT, infer, loads, require


@contextmanager
def issue_file(path):
    if path is None:
        yield None
        return
    require(not path.exists(), "issues destination already exists")
    with NamedTemporaryFile(mode="w", encoding="ascii", dir=path.parent, delete=False) as f:
        try:
            yield lambda event: f.write(encode(event) + "\n")
            f.close()
            os.link(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(prog="kilncheck")
    commands = parser.add_subparsers(dest="command", required=True)
    for mode in ("infer", "check"):
        sub = commands.add_parser(mode)
        sub.add_argument("input", type=Path)
        sub.add_argument("--format", choices=("csv", "jsonl"))
        sub.add_argument("--delimiter", choices=(",", ";", "\t"), default=",")
        if mode == "infer":
            sub.add_argument("--sample", type=int, default=1000)
        else:
            sub.add_argument("contract", type=Path)
            sub.add_argument("--limit", type=int, default=25)
            sub.add_argument("--issues", type=Path, help="new JSONL path for every finding")
    server = commands.add_parser("serve")
    server.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    try:
        if args.command == "serve":
            from .web import serve
            require(1 <= args.port <= 65535, "invalid port")
            serve(args.port)
            return 0
        fmt = args.format or args.input.suffix[1:].lower()
        with args.input.open("rb") as source:
            if args.command == "infer":
                result = infer(source, fmt, args.delimiter, args.sample)
            else:
                with args.contract.open("rb") as stream:
                    raw = stream.read(LIMIT + 1)
                    require(len(raw) <= LIMIT, "contract exceeds 1 MiB")
                    contract = loads(raw.decode("utf-8-sig"))
                with issue_file(args.issues) as emit:
                    result = check(source, contract, fmt, args.delimiter, args.limit, emit)
        print(json.dumps(result, sort_keys=True, indent=2))
        return int(result.get("status") == "fail")
    except (ValueError, OSError, sqlite3.Error) as error:
        print(encode({"error": str(error)}), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())

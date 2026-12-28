"""Single-pass execution with disposable exact disk indexes."""

import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from . import __version__
from .records import Lines, Token, records, require
from .rules import canonical, compile_rules


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


@contextmanager
def index():
    with TemporaryDirectory(prefix="kiln-") as directory:
        with closing(sqlite3.connect(Path(directory) / "state.db")) as db:
            # This index is never reused, even after a failed scan.
            db.executescript("""
                PRAGMA journal_mode=OFF;
                PRAGMA synchronous=OFF;
                PRAGMA cache_size=-4096;
                CREATE TABLE seen (k TEXT PRIMARY KEY, n INTEGER) WITHOUT ROWID;
                CREATE TABLE clocks (k TEXT PRIMARY KEY, t TEXT, n INTEGER) WITHOUT ROWID;
            """)
            yield db


def key(columns, valid):
    if all(c in valid for c in columns):
        return encode([canonical(valid[c]) for c in columns])
    return None


def preview(value):
    if not isinstance(value, str):
        return value
    return value if len(value) <= 120 else value[:119] + "…"


def check(source, contract, fmt, delimiter=",", limit=25, emit=None):
    require(type(limit) is int and 0 <= limit <= 1000, "limit must be 0–1000")
    plan = compile_rules(contract, fmt)
    lines = Lines(source)
    counts = Counter()
    examples = []
    rejected = total = 0

    def issue(code, field, observed, remedy, **context):
        nonlocal total
        total += 1
        counts[code] += 1
        if len(examples) >= limit and emit is None:
            return
        event = dict(row=n, code=code, field=field, observed=preview(observed),
                     review=remedy, **context)
        if isinstance(observed, Token):
            event["json_number"] = True
        if len(examples) < limit:
            examples.append(event)
        if emit is not None:
            emit(event)

    with index() as db:
        for n, row in enumerate(records(lines, fmt, delimiter), 1):
            before = total
            valid = {}
            for extra in sorted(row.keys() - plan.keys):
                issue("extra", extra, row[extra], "Remove or declare this column")
            for field in plan.fields:
                name = field.name
                if name not in row:
                    issue("missing", name, None, "Restore the required column")
                    continue
                raw = row[name]
                if raw is None or raw == "":
                    if not field.nullable:
                        issue("null", name, raw, "Recover a value from the source")
                    continue
                value = field.convert(raw)
                if value is None:
                    issue("type", name, raw, f"Supply a valid {field.kind}")
                elif field.low is not None and value < field.low:
                    issue("min", name, raw, f"Verify units and minimum {field.low}")
                elif field.high is not None and value > field.high:
                    issue("max", name, raw, f"Verify units and maximum {field.high}")
                elif field.choices is not None and value not in field.choices:
                    issue("enum", name, raw, "Check spelling against the contract enum")
                else:
                    valid[name] = value
            if plan.unique and (k := key(plan.unique, valid)) is not None:
                cursor = db.execute("INSERT OR IGNORE INTO seen VALUES (?,?)", (k, n))
                if not cursor.rowcount:
                    prior, = db.execute("SELECT n FROM seen WHERE k=?", (k,)).fetchone()
                    issue("duplicate", list(plan.unique), k, "Compare with the first key",
                          prior_row=prior)
            if plan.clock in valid and (k := key(plan.groups, valid)) is not None:
                stamp = valid[plan.clock].isoformat()
                last = db.execute("SELECT t,n FROM clocks WHERE k=?", (k,)).fetchone()
                if last and stamp < last[0]:
                    issue("order", plan.clock, row[plan.clock], "Check UTC time or reorder input",
                          prior_row=last[1], prior_utc=last[0], group=preview(k))
                elif not last or stamp > last[0]:
                    db.execute("INSERT OR REPLACE INTO clocks VALUES (?,?,?)", (k, stamp, n))
            rejected += total != before

    return dict(engine=__version__, format=fmt, delimiter=delimiter if fmt == "csv" else None,
                input_sha256=lines.digest.hexdigest(),
                contract_sha256=hashlib.sha256(encode(contract).encode()).hexdigest(),
                status="fail" if total else "pass", rows=n, rejected=rejected,
                violations=total, counts=dict(counts), examples=examples,
                omitted=total-len(examples))

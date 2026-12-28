"""Strict input framing. Row numbers count data records, excluding the header."""

import csv
import hashlib
import json
from itertools import islice

LIMIT = 1 << 20


class Token(str):
    """Preserve the lexical value and native type of a JSON number."""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pairs(items):
    result = dict(items)
    require(len(result) == len(items), "duplicate JSON key")
    return result


def invalid(_):
    raise ValueError("non-finite JSON number")


def loads(text, *, data=False):
    options = dict(parse_float=Token, parse_int=Token) if data else {}
    try:
        return json.loads(text, object_pairs_hook=pairs, parse_constant=invalid, **options)
    except RecursionError as error:
        raise ValueError("JSON nesting too deep") from error


def names_ok(names):
    require(0 < len(names) <= 256, "expected 1–256 columns")
    require(len(names) == len(set(names)), "duplicate column")
    for name in names:
        require(type(name) is str and name.strip() and len(name) <= 128
                and name.isprintable(), "invalid column name")


class Lines:
    def __init__(self, source):
        self.source = source
        self.digest = hashlib.sha256()
        self.size = 0
        self.first = True

    def __iter__(self):
        return self

    def __next__(self):
        raw = self.source.readline(LIMIT - self.size + 1)
        if not raw:
            raise StopIteration
        self.size += len(raw)
        require(self.size <= LIMIT, "record exceeds 1 MiB")
        self.digest.update(raw)
        encoding = "utf-8-sig" if self.first else "utf-8"
        self.first = False
        return raw.decode(encoding)


def records(lines, fmt, delimiter=","):
    require(fmt in ("csv", "jsonl"), "unknown format")
    require(delimiter in (",", ";", "\t"), "invalid delimiter")
    index = 0
    try:
        if fmt == "csv":
            reader = csv.reader(lines, delimiter=delimiter, strict=True)
            names = next(reader, [])
            names_ok(names)
            lines.size = 0
            for index, values in enumerate(reader, 1):
                require(len(values) == len(names), f"row {index}: wrong column count")
                yield dict(zip(names, values))
                lines.size = 0
        else:
            for index, text in enumerate(lines, 1):
                try:
                    obj = loads(text, data=True)
                    require(isinstance(obj, dict), "expected object")
                    names_ok(obj)
                    for value in obj.values():
                        require(not isinstance(value, (list, dict)), "expected flat object")
                        if isinstance(value, str):
                            value.encode("utf-8")
                except ValueError as error:
                    raise ValueError(f"row {index}: {error}") from error
                yield obj
                lines.size = 0
    except csv.Error as error:
        raise ValueError(f"CSV near record {index + 1}: {error}") from error
    require(index, "no data records")


def infer(source, fmt, delimiter=",", sample=1000):
    from .rules import parse

    require(1 <= sample <= 10000, "sample must be 1–10000")
    candidates, nullable = {}, set()
    types = ("integer", "number", "boolean", "timestamp", "string")
    for row in islice(records(Lines(source), fmt, delimiter), sample):
        for name, raw in row.items():
            options = candidates.setdefault(name, list(types))
            require(len(candidates) <= 256, "too many distinct columns")
            if raw is None or raw == "":
                nullable.add(name)
                continue
            options[:] = [t for t in options if parse(t, raw, fmt) is not None]
            require(options, f"{name}: mixed JSON types, review input")
    fields = {}
    for name in sorted(candidates):
        choices = candidates[name]
        fields[name] = {"type": choices[0] if len(choices) < len(types) else "string",
                        "nullable": name in nullable}
    return {"version": 1, "fields": fields}

"""Compile a closed, declarative grammar into fixed field operations."""

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from functools import partial

from .records import Token, names_ok, require

INTEGER = re.compile(r"-?(?:0|[1-9][0-9]*)")
NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?")
TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                  r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])")
NUMERIC = ("integer", "number")


def parse(kind, raw, fmt):
    if kind == "boolean":
        if fmt == "jsonl":
            return raw if type(raw) is bool else None
        return {"true": True, "false": False}.get(raw)
    if kind in NUMERIC:
        if fmt == "jsonl" and type(raw) is not Token:
            return None
        pattern = INTEGER if kind == "integer" else NUMBER
        if len(raw) > 128 or not pattern.fullmatch(raw):
            return None
        try:
            result = Decimal(raw)
            if abs(result.as_tuple().exponent) <= 1000:
                return result
        except InvalidOperation:
            pass
        return None
    if type(raw) is not str:
        return None
    if kind == "string":
        return raw
    if TIME.fullmatch(raw):
        try:
            return datetime.fromisoformat(raw).astimezone(timezone.utc)
        except (ValueError, OverflowError):
            pass
    return None


def canonical(value):
    if isinstance(value, Decimal):
        if not value:
            return "0"
        text = format(value, "f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    if isinstance(value, datetime):
        return value.isoformat()
    return value


@dataclass(frozen=True)
class Field:
    name: str
    kind: str
    convert: object
    nullable: bool
    low: Decimal | None
    high: Decimal | None
    choices: frozenset | None


@dataclass(frozen=True)
class Plan:
    fields: tuple
    keys: frozenset
    unique: tuple
    clock: str | None
    groups: tuple


def bound(spec, key):
    if key not in spec:
        return None
    value = spec[key]
    require(spec["type"] in NUMERIC and type(value) in (int, str),
            f"{key} requires numeric field and integer or quoted decimal")
    number = parse(spec["type"], str(value), "csv")
    require(number is not None, f"invalid {key}")
    return number


def compile_rules(contract, fmt):
    require(type(contract) is dict and set(contract) <= {"version", "fields", "unique", "order"},
            "expected contract object with known keys")
    require(type(contract.get("version")) is int and contract["version"] == 1,
            "expected version 1")
    fields = contract.get("fields")
    require(type(fields) is dict, "fields must be an object")
    names_ok(fields)
    compiled = []
    for name, spec in sorted(fields.items()):
        require(type(spec) is dict and set(spec) <= {"type", "nullable", "min", "max", "enum"},
                f"{name}: unknown rule or malformed field")
        kind = spec.get("type")
        require(kind in (*NUMERIC, "timestamp", "string", "boolean"), f"{name}: invalid type")
        null = spec.get("nullable", False)
        require(type(null) is bool, f"{name}: nullable must be boolean")
        low, high = bound(spec, "min"), bound(spec, "max")
        require(low is None or high is None or low <= high, f"{name}: inverted bounds")
        choices = None
        if "enum" in spec:
            values = spec["enum"]
            require(kind == "string" and type(values) is list and values
                    and all(type(v) is str and v and v.encode("utf8") for v in values)
                    and len(set(values)) == len(values), f"{name}: invalid string enum")
            choices = frozenset(values)
        compiled.append(Field(name, kind, partial(parse, kind, fmt=fmt), null, low, high, choices))

    def columns(values):
        require(type(values) is list and all(type(v) is str and v in fields for v in values)
                and len(set(values)) == len(values), "invalid key columns")
        return tuple(values)

    unique = columns(contract.get("unique", []))
    require("unique" not in contract or unique, "unique cannot be empty")
    clock, groups = None, ()
    if "order" in contract:
        order = contract["order"]
        require(type(order) is dict and set(order) <= {"field", "by"}, "invalid order")
        clock = order.get("field")
        groups = columns(order.get("by", []))
        require(type(clock) is str and clock in fields and fields[clock]["type"] == "timestamp"
                and clock not in groups, "order needs an independent timestamp field")
    return Plan(tuple(compiled), frozenset(fields), unique, clock, groups)

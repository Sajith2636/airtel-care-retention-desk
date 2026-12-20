"""Read-only subscriber validation with one failure per field and record."""

from collections import Counter
from math import isfinite

MISSING = {"", "na", "null", "none"}
SCHEMA = {
    "subscriber_id": {"type": "str", "required": True},
    "plan_id": {"type": "str", "required": True, "allowed": ["P01", "P02", "P03", "P04", "P05", "P06", "P07", "P08"]},
    "contract": {"type": "str", "required": True, "allowed": ["month-to-month", "one-year", "two-year"]},
    "tenure_months": {"type": "int", "required": True, "min": 1, "max": 72},
    "monthly_charges_inr": {"type": "float", "required": True, "min": 1, "max": 3000},
    "support_calls_30d": {"type": "int", "required": True, "min": 0, "max": 20},
    "autopay": {"type": "str", "required": True, "allowed": ["Yes", "No"]},
}


def missing(value):
    return value is None or (isinstance(value, str) and value.strip().lower() in MISSING)


def safe_int(value):
    try:
        return int(str(value))
    except (TypeError, ValueError, OverflowError):
        return None


def safe_float(value):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if isfinite(result) else None


def validate_record(record, schema):
    failures = []
    for field, rules in schema.items():
        value = record.get(field)
        if missing(value):
            if rules.get("required"):
                failures.append((field, "required"))
            continue
        kind = rules["type"]
        if kind == "int":
            value = safe_int(value)
        elif kind == "float":
            value = safe_float(value)
        elif not isinstance(value, str):
            value = None
        if value is None:
            failures.append((field, "type"))
            continue
        if "min" in rules and not value >= rules["min"]:
            failures.append((field, "min"))
        elif "max" in rules and not value <= rules["max"]:
            failures.append((field, "max"))
        elif "allowed" in rules and value not in rules["allowed"]:
            failures.append((field, "allowed"))
    return failures


def summarize_validation(stage, rows):
    counts = Counter()
    affected = 0
    for row in rows:
        failures = validate_record(row, SCHEMA)
        affected += bool(failures)
        counts.update(failures)
    return [dict(stage=stage, field=field, rule=rule, violations=count)
            for (field, rule), count in sorted(counts.items())] + [
        dict(stage=stage, field="ALL", rule="rows_with_any_violation", violations=affected)
    ]

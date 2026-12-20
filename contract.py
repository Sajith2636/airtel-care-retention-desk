"""Shared prompt and validation contract for the local ticket extractor."""

import json
from math import isfinite
import re

CONTRACT = {
    "reasoning": {"type": "string", "format": "one sentence"},
    "customer_name": {"type": "string", "nullable": True},
    "product": {"type": "string", "nullable": True},
    "issue_type": {"type": "string", "allowed": ["billing", "technical", "cancellation", "other"]},
    "urgency": {"type": "string", "allowed": ["urgent", "normal", "low"]},
    "refund_requested": {"type": "boolean"},
    "amount_inr": {"type": "number", "nullable": True},
}


def unique_object(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate key {key}")
        out[key] = value
    return out


def reject_constant(value):
    raise ValueError(f"unsupported JSON constant {value}")


def clean_for_prompt(text):
    return " ".join(text.replace("!", "").split())


def build_prompt(text, feedback=""):
    lines = ["Write only valid JSON following this contract", json.dumps(CONTRACT, separators=(",", ":"))]
    if feedback:
        lines.append(f"Your previous response was invalid: {feedback}")
    lines.append(f"MESSAGE: {clean_for_prompt(text)}")
    return "\n".join(lines)


def parse(raw):
    if not isinstance(raw, (str, bytes, bytearray)):
        raise ValueError("Expected JSON text")
    result = json.loads(raw, object_pairs_hook=unique_object, parse_constant=reject_constant)
    if not isinstance(result, dict):
        raise ValueError("Expected a JSON object")
    return result


def check(result):
    problems = []
    for key, rule in CONTRACT.items():
        if key not in result:
            problems.append(f"missing key {key}")
            continue
        value = result[key]
        if value is None and rule.get("nullable"):
            continue
        kind = rule["type"]
        if kind == "string":
            valid_type = isinstance(value, str)
        elif kind == "boolean":
            valid_type = type(value) is bool
        else:
            valid_type = type(value) is int or (type(value) is float and isfinite(value))
        if not valid_type:
            problems.append(f"{key} must be {kind}")
        elif "allowed" in rule and value not in rule["allowed"]:
            problems.append(f"{key} must be one of {', '.join(rule['allowed'])}")
        elif rule.get("format") == "one sentence" and (not value.strip() or re.search(r"[.!?]\s+\S", value.strip())):
            problems.append(f"{key} must contain one sentence")
    problems.extend(f"unexpected key {key}" for key in sorted(result.keys() - CONTRACT.keys()))
    return problems

"""Audit the original export and reconcile all cleaned rows with their inputs."""

from collections import defaultdict
from hashlib import sha256
import random
import re
from statistics import mean, median

import pandas as pd

from common import CLEAN, DATA, OUTPUTS, output_json, read_rows, write_rows
from part_a_ingest import ingest
from schema_check import missing, safe_float, safe_int, summarize_validation

SUBSCRIBER_FIELDS = (
    "subscriber_id", "name", "phone", "city", "plan_id", "contract", "tenure_months",
    "monthly_charges_inr", "support_calls_30d", "autopay", "signup_date", "cancellation_reason",
    "retention_offer_declined", "churned",
)
CLEAN_SUBSCRIBER_FIELDS = (
    *SUBSCRIBER_FIELDS, "tenure_months_imputed", "monthly_charges_inr_imputed",
    "support_calls_30d_imputed", "billing_mismatch", "signup_date_invalid",
)


def tenure(value):
    value = safe_int(value)
    return value if value is not None and 1 <= value <= 72 else None


def charges(value):
    value = safe_float(value)
    return value if value is not None and value > 0 else None


def billing_mismatch(row):
    months = tenure(row["tenure_months"])
    monthly = charges(row["monthly_charges_inr"])
    return months is not None and monthly is not None and months * monthly != safe_float(row["total_billed_inr"])


def exact_unique(rows):
    unique = {}
    for row in rows:
        unique.setdefault(tuple(row.items()), row)
    return list(unique.values())


def audit(raw, plans):
    unique = exact_unique(raw)
    counts = {
        "rows": len(raw),
        "exact_duplicate_rows": len(raw) - len(unique),
        "key_duplicate_rows_after_exact": len(unique) - len({r["subscriber_id"] for r in unique}),
        **{f"missing_{col}": sum(missing(r[col]) for r in raw) for col in
           ("tenure_months", "monthly_charges_inr", "support_calls_30d", "plan_id")},
        "contract_distinct_raw": len({r["contract"] for r in raw}),
        "city_distinct_raw": len({r["city"] for r in raw}),
        "tenure_out_of_range": sum(not missing(r["tenure_months"]) and tenure(r["tenure_months"]) is None for r in raw),
        "monthly_charges_not_positive": sum(not missing(r["monthly_charges_inr"]) and charges(r["monthly_charges_inr"]) is None for r in raw),
        "billing_total_mismatch": sum(billing_mismatch(r) for r in raw),
        "unparseable_signup_date": int(pd.to_datetime([r["signup_date"] for r in raw], errors="coerce", format="mixed").isna().sum()),
        "unknown_plan_id": sum(not missing(r["plan_id"]) and r["plan_id"] not in plans for r in raw),
    }
    write_rows(OUTPUTS / "audit_report.csv", (dict(check=k, value=v) for k, v in counts.items()), ("check", "value"))
    return counts


def normalize(raw):
    row = {}
    for key, value in raw.items():
        text = " ".join(value.split())
        row[key] = None if key != "cancellation_reason" and missing(text) else text
    for field in ("name", "city"):
        if row[field] is not None:
            row[field] = row[field].title()
    if row["phone"] is not None:
        row["phone"] = re.sub(r"\D", "", row["phone"])[-10:]
    if row["contract"] is not None:
        row["contract"] = row["contract"].lower().replace(" ", "-").replace("mnth-", "month-")
    return row


def rejection(entity, record_id, reason):
    return dict(entity=entity, record_id=record_id, reason=reason)


def eligible_subscribers(raw, plans):
    normalized = [normalize(row) for row in raw]
    unique = exact_unique(normalized)
    latest = {}
    for row in unique:
        key = row["subscriber_id"]
        if key not in latest or (row["last_updated"] or "") >= (latest[key]["last_updated"] or ""):
            latest[key] = row
    kept, rejected = [], []
    for key, row in sorted(latest.items()):
        plan = row["plan_id"]
        if plan in plans:
            kept.append(row)
        else:
            rejected.append(rejection("subscriber", key, "missing_plan_id" if missing(plan) else "unknown_plan_id"))
    return kept, rejected, len(raw) - len(unique), len(unique) - len(latest)


def plan_medians(rows):
    groups = defaultdict(list)
    for row in rows:
        value = charges(row["monthly_charges_inr"])
        if value is not None:
            groups[row["plan_id"]].append(value)
    return {key: median(values) for key, values in groups.items()}


def compare_imputation(rows):
    valid = [row for row in rows if charges(row["monthly_charges_inr"]) is not None]
    masked = set(random.Random(7).sample(range(len(valid)), 200))
    observed = [row for i, row in enumerate(valid) if i not in masked]
    observed_charges = [charges(row["monthly_charges_inr"]) for row in observed]
    plan = plan_medians(observed)
    global_mean, global_median = mean(observed_charges), median(observed_charges)
    results = []
    for strategy in ("global_mean", "global_median", "plan_median"):
        errors = []
        for i in sorted(masked):
            row = valid[i]
            estimates = {"global_mean": global_mean, "global_median": global_median,
                         "plan_median": plan.get(row["plan_id"], global_median)}
            errors.append(abs(estimates[strategy] - charges(row["monthly_charges_inr"])))
        results.append(dict(strategy=strategy, mae_inr=round(mean(errors), 2)))
    write_rows(OUTPUTS / "imputation_experiment.csv", results, ("strategy", "mae_inr"))


def fill_subscribers(rows):
    charge_median = plan_medians(rows)
    overall_charge = median(value for row in rows if (value := charges(row["monthly_charges_inr"])) is not None)
    tenure_median = round(median(value for row in rows if (value := tenure(row["tenure_months"])) is not None))
    calls_median = round(median(value for row in rows if (value := safe_int(row["support_calls_30d"])) is not None))
    dates = pd.to_datetime([row["signup_date"] for row in rows], errors="coerce", format="mixed")
    counts = dict(imputed_tenure_months=0, imputed_monthly_charges_inr=0, imputed_support_calls_30d=0,
                  billing_mismatch_flagged=0, signup_date_invalid_flagged=0)
    clean = []
    for original, date in zip(rows, dates, strict=True):
        row = original.copy()
        invalid_date = pd.isna(date)
        mismatch = billing_mismatch(row)
        original_tenure = tenure(row["tenure_months"])
        original_charge = charges(row["monthly_charges_inr"])
        original_calls = safe_int(row["support_calls_30d"])
        counts["imputed_tenure_months"] += original_tenure is None
        counts["imputed_monthly_charges_inr"] += original_charge is None
        counts["imputed_support_calls_30d"] += original_calls is None
        counts["billing_mismatch_flagged"] += mismatch
        counts["signup_date_invalid_flagged"] += invalid_date
        row.update(tenure_months=original_tenure if original_tenure is not None else tenure_median,
                   monthly_charges_inr=original_charge if original_charge is not None else charge_median.get(row["plan_id"], overall_charge),
                   support_calls_30d=original_calls if original_calls is not None else calls_median,
                   signup_date="" if invalid_date else date.date().isoformat(),
                   tenure_months_imputed=original_tenure is None, monthly_charges_inr_imputed=original_charge is None,
                   support_calls_30d_imputed=original_calls is None,
                   billing_mismatch=mismatch, signup_date_invalid=invalid_date,
                   retention_offer_declined=int(row["retention_offer_declined"]), churned=int(row["churned"]))
        clean.append({field: row[field] for field in CLEAN_SUBSCRIBER_FIELDS})
    return clean, counts


def retain_children(rows, subscribers, entity, ids):
    kept, rejected = [], []
    for row in rows:
        key = "|".join(row[col] for col in ids)
        if row["subscriber_id"] in subscribers:
            kept.append(row)
        else:
            rejected.append(rejection(entity, key, "orphan_subscriber"))
    kept.sort(key=lambda row: tuple(row[col] for col in ids))
    return kept, rejected


def clean_once(raw, tickets, usage, plans):
    raw_validation = summarize_validation("raw", raw)
    eligible, rejected_subs, exact, stale = eligible_subscribers(raw, plans)
    compare_imputation(eligible)
    subscribers, counts = fill_subscribers(eligible)
    ids = {row["subscriber_id"] for row in subscribers}
    clean_tickets, rejected_tickets = retain_children(tickets, ids, "ticket", ("ticket_id",))
    times = pd.to_datetime([row["created_at"] for row in clean_tickets], errors="raise", format="ISO8601")
    clean_tickets = [dict(row, created_at=time.isoformat()) for row, time in zip(clean_tickets, times, strict=True)]
    clean_usage, rejected_usage = retain_children(usage, ids, "monthly_usage", ("subscriber_id", "month"))
    clean_strings = ({field: "" if value is None else str(value) for field, value in row.items()} for row in subscribers)
    reports = raw_validation + summarize_validation("clean", clean_strings)
    write_rows(OUTPUTS / "validation_report.csv", reports, ("stage", "field", "rule", "violations"))
    rejects = rejected_subs + rejected_tickets + rejected_usage
    write_rows(OUTPUTS / "rejected_rows.csv", rejects, ("entity", "record_id", "reason"))
    for table, rows, original in (("subscribers", subscribers, subscribers),
                                  ("tickets", clean_tickets, tickets), ("monthly_usage", clean_usage, usage)):
        write_rows(CLEAN / f"{table}.csv", rows, tuple(original[0]))
    if len(raw) != exact + stale + len(subscribers) + len(rejected_subs):
        raise ValueError("Subscriber counts do not reconcile")
    return dict(exact_duplicates_dropped=exact, stale_key_duplicates_dropped=stale,
                rejected_subscribers=len(rejected_subs), **counts,
                subscribers_out=len(subscribers), tickets_out=len(clean_tickets),
                usage_rows_out=len(clean_usage), rejected_tickets=len(rejected_tickets),
                rejected_usage_rows=len(rejected_usage))


def run():
    tickets = ingest()
    raw = pd.read_csv(DATA / "raw_subscribers.csv", dtype=str, keep_default_na=False).to_dict("records")
    plans = {row["plan_id"] for row in read_rows(DATA / "plans.csv")}
    usage = read_rows(DATA / "monthly_usage.csv")
    audit(raw, plans)
    path = CLEAN / "subscribers.csv"
    log = clean_once(raw, tickets, usage, plans)
    first = sha256(path.read_bytes()).hexdigest()
    rerun = clean_once(raw, tickets, usage, plans)
    second = sha256(path.read_bytes()).hexdigest()
    if log != rerun or first != second:
        raise RuntimeError("Cleaning did not produce the same results twice")
    output_json("clean_log", dict(log, sha256_run1=first, sha256_run2=second))


if __name__ == "__main__":
    run()

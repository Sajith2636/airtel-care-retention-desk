"""Compare the SQL outputs against independent pandas and DuckDB calculations."""

# SQLite rounds halves away from zero. pandas rounds ties to even.
# An exact cent can appear slightly larger in binary floating point.

from contextlib import closing
import re
from shutil import copyfile
from statistics import median
from time import perf_counter

import duckdb
import pandas as pd
from pandas.testing import assert_frame_equal

from build_db import connect
from common import CLEAN, DATA, OUTPUTS, ROOT, write_rows


def q02(subscribers):
    frame = subscribers.groupby("plan_id", as_index=False).agg(
        subscribers=("subscriber_id", "size"), avg_charges_inr=("monthly_charges_inr", "mean"),
        churn_rate_pct=("churned", "mean"))
    frame["churn_rate_pct"] *= 100
    return frame.round(2)


def q03(plans, subscribers):
    counts = subscribers.groupby("plan_id").subscriber_id.size().rename("subscribers")
    frame = plans[["plan_id", "plan_name"]].merge(counts, on="plan_id", how="left", validate="one_to_one")
    frame["subscribers"] = frame.subscribers.fillna(0).astype(int)
    return frame.sort_values("plan_id")


def q05(tickets):
    billing = set(tickets.loc[tickets.category.eq("billing"), "subscriber_id"])
    router = set(tickets.loc[tickets.category.eq("router"), "subscriber_id"])
    return pd.DataFrame([dict(n_union_all=len(billing) + len(router), n_union=len(billing | router),
                              n_intersect=len(billing & router), n_billing_only=len(billing - router))])


def q07(subscribers):
    frame = subscribers[["city", "subscriber_id", "monthly_charges_inr"]].sort_values(
        ["city", "monthly_charges_inr", "subscriber_id"], ascending=[True, False, True])
    city = frame.groupby("city")
    amounts = city.monthly_charges_inr
    return frame.assign(row_num=city.cumcount() + 1, rnk=amounts.rank(method="min", ascending=False),
                        dense_rnk=amounts.rank(method="dense", ascending=False),
                        city_avg_charges_inr=amounts.transform("mean").round(2)).query("row_num <= 3")


def q08(usage):
    frame = usage.sort_values(["subscriber_id", "month"]).copy()
    grouped = frame.groupby("subscriber_id").data_gb
    frame["usage_sep_gb"] = grouped.shift(1)
    frame["usage_3m_avg_gb"] = grouped.rolling(3, min_periods=1).mean().droplevel(0).round(2)
    divisor = frame.usage_sep_gb.where(frame.usage_sep_gb.ne(0))
    frame["usage_change_pct"] = (100 * (frame.data_gb - divisor) / divisor).round(2)
    return frame.loc[frame.month.eq("2026-10"), ["subscriber_id", "data_gb", "usage_sep_gb",
                     "usage_change_pct", "usage_3m_avg_gb"]].rename(columns={"data_gb": "usage_oct_gb"})


def named_sql():
    parts = re.split(r"^-- name: (\w+)\s*$", (ROOT / "queries.sql").read_text(encoding="utf-8"), flags=re.M)
    return {name: sql.strip().rstrip(";") for name, sql in zip(parts[1::2], parts[2::2])}


def timing(call):
    call()
    timings = []
    for _ in range(7):
        start = perf_counter()
        call()
        timings.append(perf_counter() - start)
    return median(timings)


def compare(name, engine, alternate):
    sql_result = pd.read_csv(OUTPUTS / f"sql_{name}.csv")
    assert_frame_equal(sql_result, alternate.reset_index(drop=True), check_dtype=False,
                       rtol=0, atol=0.01 + 1e-9)
    return dict(query=name, engine=engine, rows_sql=len(sql_result), rows_other=len(alternate), match="true")


def run():
    subscribers = pd.read_csv(CLEAN / "subscribers.csv")
    plans = pd.read_csv(DATA / "plans.csv")
    usage = pd.read_csv(CLEAN / "monthly_usage.csv")
    tickets = pd.read_csv(CLEAN / "tickets.csv")
    sql = named_sql()
    checks = []
    times = []
    with closing(connect()) as con, duckdb.connect() as duck:
        duck.register("subscribers", subscribers)
        duck.register("monthly_usage", usage)
        implementations = {"q02_plan_summary": lambda: q02(subscribers),
                           "q03_plan_leftjoin": lambda: q03(plans, subscribers),
                           "q05_set_operations": lambda: q05(tickets),
                           "q07_top_per_city": lambda: q07(subscribers),
                           "q08_usage_trend": lambda: q08(usage)}
        for name, implementation in implementations.items():
            checks.append(compare(name, "pandas", implementation()))
        checks.append(compare("q07_top_per_city", "duckdb", duck.execute(sql["q07_top_per_city"]).df()))
        for name in ("q07_top_per_city", "q08_usage_trend"):
            for engine, call in (("sqlite", lambda: pd.read_sql_query(sql[name], con)),
                                 ("pandas", implementations[name]), ("duckdb", lambda: duck.execute(sql[name]).df())):
                times.append(dict(engine=engine, query=name, seconds=f"{timing(call):.9f}"))
        unpaged = sql["q01_filter"].rsplit("LIMIT", 1)[0]
        count = con.execute(f"SELECT count(*) FROM ({unpaged})").fetchone()[0]
    (OUTPUTS / "q01_unpaged_rows.txt").write_text(f"{count}\n", encoding="utf-8")
    copyfile(OUTPUTS / "sql_q09_features.csv", OUTPUTS / "subscriber_features.csv")
    write_rows(OUTPUTS / "sql_pandas_reconciliation.csv", checks, ("query", "engine", "rows_sql", "rows_other", "match"))
    write_rows(OUTPUTS / "engine_comparison.csv", times, ("engine", "query", "seconds"))


if __name__ == "__main__":
    run()

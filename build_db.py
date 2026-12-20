"""Build SQLite atomically and document constraints with rolled-back writes."""

from contextlib import closing
import sqlite3

from common import CLEAN, DATA, OUTPUTS, ROOT, read_rows, write_rows
from part_a_clean import SUBSCRIBER_FIELDS

TABLES = {
    "plans": DATA / "plans.csv", "subscribers": CLEAN / "subscribers.csv",
    "agents": DATA / "agents.csv", "tickets": CLEAN / "tickets.csv",
    "monthly_usage": CLEAN / "monthly_usage.csv",
}
DB_PATH = DATA / "care.db"


def connect(path=DB_PATH):
    con = sqlite3.connect(path)
    con.execute("PRAGMA foreign_keys = ON")
    return con


def insert_rows(con, table, rows):
    columns = tuple(rows[0])
    values = ", ".join(f":{column}" for column in columns)
    con.executemany(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({values})", rows)


def check_constraints(con, source, ticket):
    sample = dict(source, subscriber_id="TEST", phone="0000000000")
    cases = (
        ("fk_unknown_plan", "subscribers", dict(sample, plan_id="P99"), "FOREIGN KEY constraint failed"),
        ("pk_duplicate", "subscribers", dict(sample, subscriber_id="S0001"), "UNIQUE constraint failed: subscribers.subscriber_id"),
        ("unique_phone", "subscribers", dict(sample, phone=source["phone"]), "UNIQUE constraint failed: subscribers.phone"),
        ("not_null_name", "subscribers", dict(sample, name=None), "NOT NULL constraint failed: subscribers.name"),
        ("fk_unknown_subscriber", "tickets", dict(ticket, ticket_id="TEST", subscriber_id="S9999"), "FOREIGN KEY constraint failed"),
    )
    results = []
    con.execute("SAVEPOINT constraints_probe")
    try:
        for label, table, row, expected in cases:
            try:
                insert_rows(con, table, [row])
            except sqlite3.IntegrityError as exc:
                if str(exc) != expected:
                    raise
                results.append(dict(test=label, raised="true", message=str(exc)))
            else:
                raise AssertionError(f"SQLite did not reject {label}")
        sample.pop("support_calls_30d")
        insert_rows(con, "subscribers", [sample])
        country, calls = con.execute("SELECT country, support_calls_30d FROM subscribers WHERE subscriber_id = 'TEST'").fetchone()
        assert (country, calls) == ("India", 0)
        results.append(dict(test="defaults", raised="false", message=f"country={country};support_calls_30d={calls}"))
    finally:
        con.execute("ROLLBACK TO constraints_probe")
        con.execute("RELEASE constraints_probe")
    return results


def run():
    draft = DB_PATH.with_suffix(".tmp")
    draft.unlink(missing_ok=True)
    try:
        with closing(connect(draft)) as con, con:
            con.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
            for table, path in TABLES.items():
                rows = [{key: value if value != "" else None for key, value in row.items()} for row in read_rows(path)]
                if table == "subscribers":
                    rows = [{field: row[field] for field in SUBSCRIBER_FIELDS} for row in rows]
                    for row in rows:
                        row["autopay"] = {"Yes": 1, "No": 0}[row["autopay"]]
                    sample = rows[0]
                elif table == "tickets":
                    sample_ticket = rows[0]
                insert_rows(con, table, rows)
            results = check_constraints(con, sample, sample_ticket)
            assert not con.execute("PRAGMA foreign_key_check").fetchall()
            assert not con.execute("SELECT 1 FROM subscribers WHERE subscriber_id = 'TEST'").fetchone()
            counts = [dict(table=table, rows=con.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
                      for table in TABLES]
        draft.replace(DB_PATH)
    finally:
        draft.unlink(missing_ok=True)
    write_rows(OUTPUTS / "db_counts.csv", counts, ("table", "rows"))
    write_rows(OUTPUTS / "constraint_tests.csv", results, ("test", "raised", "message"))


if __name__ == "__main__":
    run()

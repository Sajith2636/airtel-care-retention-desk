"""Fetch the supplied ticket API without advancing past a failed page."""

import os
from time import sleep as real_sleep

from requests.exceptions import Timeout

from common import output_json
from mock_api import MockTicketAPI


class TicketAPIError(RuntimeError):
    def __init__(self, status, page):
        self.status = status
        super().__init__(f"HTTP {status} on page {page}")


def check_status(response, page):
    if response.status_code not in (200, 429):
        raise TicketAPIError(response.status_code, page)


def fetch_all(api, per_page=50, sleep=real_sleep):
    token = os.environ.get("CARE_API_TOKEN", "demo-key")
    headers = {"Authorization": f"Bearer {token}"}
    report = dict(raw_rows_fetched=0, unique_tickets=0, duplicates_removed=0,
                  api_calls=0, pages_with_data=0, rate_limited_429=0,
                  timeouts=0, simulated_wait_seconds=0)
    tickets = {}
    page = 1
    while True:
        for failure in range(5):
            delay = 2 ** failure
            report["api_calls"] += 1
            try:
                response = api.get(page=page, per_page=per_page, headers=headers)
            except Timeout:
                report["timeouts"] += 1
                detail = "timeout"
            else:
                check_status(response, page)
                if response.status_code == 200:
                    rows = response.json()
                    break
                report["rate_limited_429"] += 1
                detail = "HTTP 429"
                try:
                    delay = max(0, int(response.headers.get("Retry-After", delay)))
                except (ValueError, TypeError):
                    delay = 2 ** failure
            if failure == 4:
                raise RuntimeError(f"Page {page} failed five times ({detail})")
            report["simulated_wait_seconds"] += delay
            sleep(delay)

        if not rows:
            break
        report["pages_with_data"] += 1
        report["raw_rows_fetched"] += len(rows)
        for row in rows:
            tickets.setdefault(row["ticket_id"], row)
        page += 1

    report["unique_tickets"] = len(tickets)
    report["duplicates_removed"] = report["raw_rows_fetched"] - len(tickets)
    return list(tickets.values()), report


def ingest():
    tickets, report = fetch_all(MockTicketAPI(), sleep=lambda _: None)
    probe = MockTicketAPI()
    try:
        check_status(probe.get(page=1, per_page=50), page=1)
    except TicketAPIError as exc:
        if exc.status != 401:
            raise
        report.update(auth_failure_status=exc.status, auth_failure_retried=probe.calls > 1)
    else:
        raise RuntimeError("The mock authentication probe did not return HTTP 401")
    output_json("ingest_report", report)
    return tickets


if __name__ == "__main__":
    ingest()

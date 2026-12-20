"""Offline input guard and per-session rolling request limiter."""

from collections import deque
import re

from common import DATA, OUTPUTS, read_rows, write_rows
from mock_llm import INJECTION


def guard(text):
    if not text.strip():
        return "empty"
    if len(text) > 300:
        return "too_long"
    if any(phrase in text.lower() for phrase in INJECTION):
        return "blocked_keyword"
    if re.search(r"(.)\1{7}", text, flags=re.DOTALL):
        return "repeated_chars"
    return "allow"


class RateLimiter:
    def __init__(self, max_calls=10, window_seconds=60):
        self.max_calls = max_calls
        self.window_seconds = window_seconds
        self.allowed_times = deque()

    def allow(self, timestamp):
        while self.allowed_times and self.allowed_times[0] <= timestamp - self.window_seconds:
            self.allowed_times.popleft()
        if len(self.allowed_times) >= self.max_calls:
            return False
        self.allowed_times.append(timestamp)
        return True


def run():
    results = []
    for row in read_rows(DATA / "guard_tests.csv"):
        result = guard(row["text"])
        results.append({"test_id": row["test_id"], "expected": row["expected"], "got": result,
                        "pass": str(row["expected"] == result).lower()})
    write_rows(OUTPUTS / "guard_results.csv", results, ("test_id", "expected", "got", "pass"))
    limiter = RateLimiter()
    times = [*range(12), 59, 60, 61, 70]
    decisions = [dict(index=i, timestamp=stamp, allowed=str(limiter.allow(stamp)).lower()) for i, stamp in enumerate(times)]
    write_rows(OUTPUTS / "rate_limit_results.csv", decisions, ("index", "timestamp", "allowed"))


if __name__ == "__main__":
    run()

"""Evaluate extraction reliability and the cost of retries on 300 tickets."""

from common import CLEAN, OUTPUTS, output_json, read_rows, write_rows
from contract import build_prompt, check, clean_for_prompt, parse
from mock_llm import mock_extract

ISSUE_MAP = {"router": "technical", "roaming": "technical", "sim": "technical"}


def extract(ticket_id, text, max_attempts):
    if not 1 <= max_attempts <= 3:
        raise ValueError("The mock supports one to three attempts")
    prompt_chars = 0
    feedback = ""
    for attempt in range(1, max_attempts + 1):
        prompt = build_prompt(text, feedback)
        prompt_chars += len(prompt)
        try:
            result = parse(mock_extract(prompt, ticket_id, attempt))
        except ValueError:
            error = "parse"
            feedback = "Return one JSON object without prose or fences."
            continue
        problems = check(result)
        if not problems:
            return result, attempt, "", prompt_chars
        error = "validation"
        feedback = ", ".join(problems)
    return None, max_attempts, error, prompt_chars


def run():
    tickets = sorted(read_rows(CLEAN / "tickets.csv"), key=lambda row: row["ticket_id"])[:300]
    before = sum(len(row["text"]) for row in tickets)
    after = sum(len(clean_for_prompt(row["text"])) for row in tickets)
    output_json("prompt_cleaning", dict(chars_before=before, chars_after=after,
                                        reduction_pct=round(100 * (before - after) / before, 2)))
    tradeoff = []
    for limit in (1, 2, 3):
        results, accepted, attempts, chars, correct = [], 0, 0, 0, 0
        for row in tickets:
            ticket_id = row["ticket_id"]
            result, calls, error, length = extract(ticket_id, row["text"], limit)
            attempts += calls
            chars += length
            accepted += result is not None
            if result is not None:
                correct += result["issue_type"] == ISSUE_MAP.get(row["category"], row["category"])
            results.append(dict(ticket_id=ticket_id, status="accepted" if result else "rejected",
                                attempts=calls, failure_reason=error, issue_type=result["issue_type"] if result else "",
                                urgency=result["urgency"] if result else ""))
        tradeoff.append(dict(max_attempts=limit, accepted=accepted, rejected=len(tickets) - accepted,
                             mean_attempts=f"{attempts / len(tickets):.4f}", prompt_chars=chars))
        if limit == 2:
            write_rows(OUTPUTS / "extraction_results.csv", results, tuple(results[0]))
            output_json("extraction_quality", dict(accepted=accepted, issue_type_agreement=correct / accepted))
    write_rows(OUTPUTS / "extraction_tradeoff.csv", tradeoff, tuple(tradeoff[0]))


if __name__ == "__main__":
    run()

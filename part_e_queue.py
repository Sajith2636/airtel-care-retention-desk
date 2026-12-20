"""Compare two equal-workload queues on distinct subscriber outcomes."""

import pandas as pd

from common import CLEAN, OUTPUTS, output_json

URGENCY = {"urgent": 0, "normal": 1, "low": 2}
RISK = {"High": 0, "Medium": 1, "Low": 2}
SIZE = 25


def run():
    extractions = pd.read_csv(OUTPUTS / "extraction_results.csv").query("status == 'accepted'")
    tickets = pd.read_csv(CLEAN / "tickets.csv", usecols=["ticket_id", "subscriber_id", "created_at"])
    scores = pd.read_csv(OUTPUTS / "churn_scores.csv")
    outcomes = pd.read_csv(OUTPUTS / "subscriber_features.csv", usecols=["subscriber_id", "churned"])
    candidates = extractions.merge(tickets, on="ticket_id", validate="one_to_one").merge(
        scores, on="subscriber_id", validate="many_to_one")
    candidates["urgency_order"] = candidates.urgency.map(URGENCY)
    candidates["risk_order"] = candidates.risk_band.map(RISK)
    urgency = candidates.sort_values(["urgency_order", "created_at", "ticket_id"]).head(SIZE)
    risk = candidates.sort_values(["urgency_order", "risk_order", "created_at", "ticket_id"]).head(SIZE)
    base = outcomes.churned.mean()

    def metrics(queue):
        unique = queue[["subscriber_id"]].drop_duplicates().merge(outcomes, on="subscriber_id", validate="one_to_one")
        return len(unique), unique.churned.mean()

    cols = ["ticket_id", "subscriber_id", "urgency", "issue_type", "risk_band", "churn_probability"]
    risk[cols].to_csv(OUTPUTS / "priority_queue.csv", index=False, float_format="%.4f")
    urgency_count, urgency_rate = metrics(urgency)
    risk_count, risk_rate = metrics(risk)
    output_json("queue_evaluation", dict(base_churn_rate=base, urgency_only_distinct_subscribers=urgency_count,
                                        urgency_only_churn_rate=urgency_rate, risk_aware_distinct_subscribers=risk_count,
                                        risk_aware_churn_rate=risk_rate, risk_aware_lift=risk_rate / base,
                                        urgency_only_low_band_tickets=int(urgency.risk_band.eq("Low").sum())))


if __name__ == "__main__":
    run()

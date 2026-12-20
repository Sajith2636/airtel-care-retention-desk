"""Quantify resolution-time variation, sampling error, and statistical evidence."""

import numpy as np
import pandas as pd
from scipy import stats

from common import CLEAN, DATA, METROS, OUTPUTS, output_json

ALPHA = 0.05


def closed_tickets():
    return pd.read_csv(CLEAN / "tickets.csv", parse_dates=["created_at"]).dropna(subset=["resolution_hours"])


def save(name, frame):
    frame.to_csv(OUTPUTS / f"{name}.csv", index=False)


def descriptive_results(values):
    q1, q3 = values.quantile([.25, .75])
    desc = dict(n=len(values), mean=values.mean(), median=values.median(),
                std_sample=values.std(), std_population=values.std(ddof=0), skew=values.skew(), q1=q1, q3=q3)
    save("descriptives", pd.DataFrame(desc.items(), columns=["metric", "value"]))
    outliers = []
    for multiplier in (1.0, 1.5, 3.0):
        delta = multiplier * (q3 - q1)
        outliers.append(("IQR", multiplier, values.gt(q3 + delta).sum()))
    outliers.append(("z-score", 3, (np.abs(stats.zscore(values, ddof=0)) > 3).sum()))
    save("outliers", pd.DataFrame(outliers, columns=["method", "parameter", "count"]))


def sampling_results(tickets):
    population = tickets.city.value_counts(normalize=True)
    pop_mean = tickets.resolution_hours.mean()
    stratified = tickets.groupby("city", group_keys=False).sample(frac=400 / len(tickets), random_state=7)
    samples = {"srs": tickets.sample(n=400, random_state=7), "stratified": stratified,
               "convenience": tickets.sort_values(["city", "ticket_id"]).head(400)}
    results = []
    for name, sample in samples.items():
        distribution = sample.city.value_counts(normalize=True).reindex(population.index, fill_value=0)
        results.append(dict(method=name, n=len(sample), mean_error=abs(sample.resolution_hours.mean() - pop_mean),
                            city_tvd=(distribution - population).abs().sum() / 2))
    save("sampling", pd.DataFrame(results))
    values = tickets.resolution_hours.to_numpy()
    means = np.random.default_rng(42).choice(values, size=(500, 50), replace=True).mean(axis=1)
    standard_error = values.std(ddof=0) / np.sqrt(50)
    empirical_sd = means.std(ddof=1)
    output_json("clt", dict(empirical_sd_of_means=empirical_sd, theoretical_se=standard_error,
                            ratio=empirical_sd / standard_error, skew_of_means=stats.skew(means),
                            skew_of_population=stats.skew(values)))


def one_sample_statistic(values, null_mean):
    size = values.shape[-1]
    return (values.mean(axis=-1) - null_mean) / (values.std(axis=-1, ddof=1) / np.sqrt(size))


def hypothesis_results(tickets, agents):
    values = tickets.resolution_hours.to_numpy()
    one = one_sample_statistic(values, 24)
    one_df = len(values) - 1
    weekdays = tickets.created_at.dt.dayofweek.lt(5)
    weekday, weekend = values[weekdays], values[~weekdays]
    standard_error = np.sqrt(weekday.var(ddof=1) / len(weekday) + weekend.var(ddof=1) / len(weekend))
    two_stat = (weekday.mean() - weekend.mean()) / standard_error
    two_df = len(values) - 2
    delta = (agents.hours_before - agents.hours_after).to_numpy()
    paired = one_sample_statistic(delta, 0)
    paired_df = len(delta) - 1
    groups = [tickets.loc[tickets.city.eq(city), "resolution_hours"] for city in METROS]
    anova = stats.f_oneway(*groups)
    observed = pd.crosstab(tickets.loc[tickets.city.isin(METROS), "city"], tickets.channel)
    chi = stats.chi2_contingency(observed)
    tests = (
        ("T1", "One-sample t test, mean versus 24 hours", one, one_df, 2 * stats.t.sf(abs(one), one_df)),
        ("T2", "Independent t test, weekdays versus weekends", two_stat, two_df, 2 * stats.t.sf(abs(two_stat), two_df)),
        ("T3", "Paired t test, agent hours before versus after", paired, paired_df, 2 * stats.t.sf(abs(paired), paired_df)),
        ("T4", "One-way ANOVA, mean resolution by metro", anova.statistic, len(groups) - 1, anova.pvalue),
        ("T5", "Pearson chi-square, metro versus channel", chi.statistic, chi.dof, chi.pvalue),
    )
    save("hypothesis_tests", pd.DataFrame([
        (name, description, statistic, df, p, "reject_H0" if p < ALPHA else "fail_to_reject_H0")
        for name, description, statistic, df, p in tests],
        columns=["test_id", "description", "statistic", "df", "p_value", "decision"]))


def intervals_and_power(tickets):
    intervals = []
    for city in METROS:
        values = tickets.loc[tickets.city.eq(city), "resolution_hours"]
        low, high = stats.t.interval(1 - ALPHA, df=len(values) - 1, loc=values.mean(), scale=stats.sem(values))
        intervals.append(dict(city=city, n=len(values), mean=values.mean(), ci_low=low, ci_high=high))
    save("confidence_intervals", pd.DataFrame(intervals))
    rates = []
    values = tickets.resolution_hours.to_numpy()
    for truth, size in ((24, 40), (28, 40), (24, 160), (28, 160)):
        shifted = values - values.mean() + truth
        studies = np.random.default_rng(11).choice(shifted, size=(2000, size), replace=True)
        critical = stats.t.ppf(1 - ALPHA / 2, size - 1)
        rejected = np.abs(one_sample_statistic(studies, 24)) > critical
        rates.append(dict(true_mean=truth, sample_size=size, rejection_rate=rejected.mean()))
    save("error_rates", pd.DataFrame(rates))


def run():
    tickets = closed_tickets()
    descriptive_results(tickets.resolution_hours)
    sampling_results(tickets)
    hypothesis_results(tickets, pd.read_csv(DATA / "agents.csv"))
    intervals_and_power(tickets)


if __name__ == "__main__":
    run()

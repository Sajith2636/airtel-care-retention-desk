"""Return matplotlib figures for use in reports and headless tests."""

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt

from common import METROS


def chart_city_bar(tickets):
    means = tickets.loc[tickets.city.isin(METROS)].groupby("city").resolution_hours.mean().sort_values()
    fig, ax = plt.subplots(figsize=(8, 4), layout="constrained")
    ax.bar(means.index, means, color="#ba2330")
    ax.set(title=f"Metro resolution: {means.idxmax()} leads at {means.max():.2f} hours" if len(means) else "Metro resolution (0 cities)",
           ylabel="Mean resolution (hours)", ylim=(0, None))
    ax.tick_params(axis="x", labelrotation=30)
    return fig


def chart_resolution_hist(tickets):
    values = tickets.resolution_hours.dropna()
    fig, ax = plt.subplots(figsize=(7, 4), layout="constrained")
    ax.hist(values, bins=25, color="#ba2330", edgecolor="white")
    ax.set(title=f"Closed-ticket resolution: median {values.median():.1f} hours (n={len(values):,})",
           xlabel="Resolution (hours)", ylabel="Tickets")
    return fig


def chart_corr_heatmap(features):
    corr = features.select_dtypes(include="number").corr()
    fig, ax = plt.subplots(figsize=(8, 6), layout="constrained")
    image = ax.imshow(corr, cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(corr)), corr.columns, rotation=55, ha="right")
    ax.set_yticks(range(len(corr)), corr.index)
    title = f"Pearson correlations across {len(corr)} numeric fields"
    if {"tickets_90d", "support_calls_30d"} <= set(corr.columns):
        title = f"Ticket counts and recent support calls: r = {corr.at['tickets_90d', 'support_calls_30d']:.2f}"
    ax.set_title(title)
    fig.colorbar(image, ax=ax)
    return fig

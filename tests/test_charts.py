import matplotlib
from matplotlib import pyplot as plt
from matplotlib.figure import Figure
import pandas as pd

from charts import chart_city_bar, chart_corr_heatmap, chart_resolution_hist
from common import CLEAN, METROS, OUTPUTS


def assert_figure(figure):
    assert isinstance(figure, Figure)
    assert any(char.isdigit() for char in figure.axes[0].get_title())
    assert matplotlib.get_backend().lower() == "agg"


def test_city_bar():
    tickets = pd.read_csv(CLEAN / "tickets.csv")
    fig = chart_city_bar(tickets)
    try:
        assert_figure(fig)
        assert fig.axes[0].get_ylim()[0] == 0
        assert fig.axes[0].get_legend() is None
        assert {label.get_text() for label in fig.axes[0].get_xticklabels()} == set(METROS)
    finally:
        plt.close(fig)


def test_resolution_histogram():
    fig = chart_resolution_hist(pd.read_csv(CLEAN / "tickets.csv"))
    try:
        assert_figure(fig)
        assert len(fig.axes[0].patches) > 5
    finally:
        plt.close(fig)


def test_correlation_heatmap():
    fig = chart_corr_heatmap(pd.read_csv(OUTPUTS / "subscriber_features.csv"))
    try:
        assert_figure(fig)
        assert len(fig.axes[0].images) == 1
    finally:
        plt.close(fig)

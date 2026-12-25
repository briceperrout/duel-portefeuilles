import numpy as np
import pandas as pd
import pytest

import dossier


def trend(current, past):
    return pd.DataFrame({"current": [current], "30daysAgo": [past], "90daysAgo": [past * 2]}, index=["+1y"])


COUNTS = pd.DataFrame({"upLast30days": [7], "downLast30days": [2]}, index=["+1y"])


def test_revisions():
    result = dossier.revisions(trend(11, 10), COUNTS)
    assert result["rev_benef_30j"] == pytest.approx(.1) and result["rev_benef_90j"] == pytest.approx(-.45)
    assert (result["analystes_hausse_30j"], result["analystes_baisse_30j"]) == (7, 2)
    assert dossier.revisions(trend(1, -2), COUNTS)["rev_benef_30j"] is None      # perte : pas de pourcentage


@pytest.fixture
def change():
    rng = np.random.default_rng(0)
    market = rng.normal(0, .01, 200)
    return pd.DataFrame({"SPY": market, "A": 2 * market, "B": 2 * market + rng.normal(0, .001, 200), "C": rng.normal(0, .02, 200)})


def test_links_find_twins_and_strangers(change):
    summary, matrix = dossier.links(change, ["A", "B", "C"])
    assert summary.at["A", "beta_6m"] == pytest.approx(2)
    assert summary.at["A", "plus_proches"].startswith("B ") and summary.at["A", "plus_eloignees"].startswith("C ")
    assert "A " not in summary.at["A", "plus_proches"] and matrix.at["A", "SPY"] == pytest.approx(1)


def test_twins_count_as_one_bet(change):
    assert dossier.portfolio_risk({"A": .5, "B": .5}, change)["paris_differents"] == 1.0
    mixed = dossier.portfolio_risk({"A": .5, "C": .5}, change)
    assert 1.7 < mixed["paris_differents"] <= 2.2 and sum(mixed["part_du_risque"].values()) == pytest.approx(1, abs=.01)
    assert dossier.portfolio_risk({}, change) == {}

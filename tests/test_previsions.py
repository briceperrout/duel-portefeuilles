import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

import duel
import previsions as pv

MONDAY = pd.Timestamp("2026-12-28")


def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


@pytest.fixture
def folder(tmp_path):
    place = tmp_path / "2026-12-28"
    place.mkdir()
    names = pv.panel(MONDAY)
    pd.DataFrame({"cours": 100.0, "perf_6m": [.2] * 10 + [-.2] * 10 + [0]}, index=pd.Index([*names, "SPY"], name="ticker")).to_csv(place / "chiffres.csv")
    (place / "previsions.json").write_text(json.dumps({"probabilites": {t: 60 for t in names}}))
    return place


def test_panel_is_random_but_fixed():
    assert pv.panel(MONDAY) == pv.panel(MONDAY) != pv.panel(MONDAY + pd.Timedelta(days=7))
    assert len(set(pv.panel(MONDAY))) == 20 and "GOOG" not in pv.panel(MONDAY)


def test_trend_rule_follows_the_past():
    table = pd.DataFrame({"perf_6m": {"A": .3, "B": .1, "SPY": .2}})
    assert pv.trend_rule(table, ["A", "B"]) == {"A": .55, "B": .45}


def test_seal_then_refuse_a_second_series(folder, tmp_path):
    path = tmp_path / "p.jsonl"
    entry = pv.seal(folder, utc("2026-12-26T10:00"), path)
    assert set(entry["probabilites"].values()) == {.6} and sorted(set(entry["tendance"].values())) == [.45, .55]
    with pytest.raises(ValueError, match="déjà scellées"):
        pv.seal(folder, utc("2026-12-27T10:00"), path)


def test_seal_refuses_a_late_or_early_folder(folder, tmp_path):
    with pytest.raises(ValueError, match="semaine à venir"):
        pv.seal(folder, utc("2027-01-02T10:00"), tmp_path / "p.jsonl")


@pytest.mark.parametrize("change", [{"AAPL2": 50}, {"FIRST": 100}, {"FIRST": 0}, {"FIRST": float("nan")}])
def test_seal_refuses_bad_forecasts(folder, tmp_path, change):
    chances = {t: 60 for t in pv.panel(MONDAY)}
    chances |= {(pv.panel(MONDAY)[0] if t == "FIRST" else t): p for t, p in change.items()}
    (folder / "previsions.json").write_text(json.dumps({"probabilites": chances}))
    with pytest.raises(ValueError):
        pv.seal(folder, utc("2026-12-26T10:00"), tmp_path / "p.jsonl")


def entry(week="2026-12-28", made="2026-12-26T10:00:00+00:00", **chances):
    return {"semaine": week, "fait_le": made, "probabilites": chances, "tendance": dict.fromkeys(chances, .55)}


def test_outcome_runs_from_next_open_to_twentieth_close():
    days = pd.DatetimeIndex(["2026-12-24", *pd.bdate_range("2026-12-28", periods=21)])
    opens = pd.DataFrame({"A": 100.0, "B": 100.0, "SPY": 100.0}, index=days)
    closes = pd.DataFrame({"A": 1.0, "B": 1000.0, "SPY": 1.0}, index=days)      # trompeur hors des bonnes dates
    closes.loc[days[20]] = [106.0, 104.0, 105.0]                                # vingtième séance
    rows = pv.outcomes([entry(A=.6, B=.6)], opens, closes).set_index("ticker")
    assert rows["reussi"].to_dict() == {"A": 1, "B": 0}
    assert rows.loc["A", "ecart"] == pytest.approx(.01)


def test_unfinished_forecasts_are_not_scored():
    days = pd.bdate_range("2026-12-28", periods=19)
    flat = pd.DataFrame({"A": 1.0, "SPY": 1.0}, index=days)
    assert pv.score(pv.outcomes([entry(A=.6)], flat, flat)) == {"terminees": 0, "en_cours": 1, "sans_cours": 0, "semaines": 0}
    assert pv.score(pv.outcomes([], flat, flat))["en_cours"] == 0


def rows(p, reussi, weeks=1):
    return pd.DataFrame({"semaine": np.repeat(range(weeks), len(p) // weeks), "ticker": "A", "p": p, "tendance": .55, "moyenne": np.nan, "desaccord": np.nan, "ecart": 0, "reussi": reussi, "fini": True})


def test_scores_by_hand():
    notes = pv.score(rows([.6, .6, .4, .5], [1, 0, 0, 1]))
    assert notes["erreur"] == pytest.approx((.16 + .36 + .16 + .25) / 4)
    assert notes["bon_sens"] == pytest.approx(2 / 3)      # 50 % n'est pas un avis
    assert notes["gain_90"] is None
    assert {c["tranche"]: (c["nombre"], c["reel"]) for c in notes["calibration"]} == {
        "moins de 45 %": (1, 0), "50 à 55 %": (1, 1), "60 % et plus": (2, .5)}


def test_coin_flip_and_real_skill_are_told_apart():
    rng = np.random.default_rng(3)
    truth = rng.choice([.35, .65], 440)
    result = (rng.random(440) < truth).astype(float)
    skilled, coin = pv.score(rows(truth, result, 22)), pv.score(rows(np.full(440, .5), result, 22))
    assert skilled["gain_90"][0] > 0
    assert coin["gain"] == 0 and coin["bon_sens"] is None


def test_everything_is_forecast_from_the_second_week():
    names = pv.panel(pv.ALL_SINCE)
    assert len(names) == 100 and "GOOG" not in names
    table = pd.DataFrame({"cours": 1.0}, index=names)
    table.loc["MMM"] = np.nan
    assert pv.questions(pv.ALL_SINCE, table) == [t for t in names if t != "MMM"]
    assert "KO" not in pv.questions(pv.ALL_SINCE, table.drop(index="KO"))


def test_a_vanished_stock_is_not_pending_forever():
    days = pd.bdate_range("2026-12-28", periods=20)
    prices = pd.DataFrame({"A": 1.0, "B": np.nan, "SPY": 1.0}, index=days)
    notes = pv.score(pv.outcomes([entry(A=.6, B=.6)], prices, prices))
    assert (notes["terminees"], notes["en_cours"], notes["sans_cours"]) == (1, 0, 1)


def test_interval_compares_blocks_not_weeks():
    assert pv._interval(pd.Series(np.arange(11.0))) is None
    low, high = pv._interval(pd.Series([1.0] * 4 + [2.0] * 4 + [3.0] * 4))
    assert (low + high) / 2 == pytest.approx(2) and high - 2 == pytest.approx(2.920 / 3 ** .5)
    assert pv._interval(pd.Series(np.arange(22.0))) and pv._interval(pd.Series(np.arange(24.0)))      # cinq et six blocs


def test_verdict_waits_for_the_end():
    assert "Trop tôt" in pv.verdict({"classement_90": None})
    notes = {"classement_90": (.01, .09)}
    assert pv.verdict(notes).startswith("Provisoire") and pv.verdict(notes | {"definitif": True}).startswith("Verdict final")
    assert "chance" in pv.verdict({"classement_90": (-.01, .09)}) and "moins bien" in pv.verdict({"classement_90": (-.09, -.01)})


def test_ranking_rewards_order_not_boldness():
    data = pd.DataFrame({"semaine": 1, "p": [.48, .49, .50, .51], "ecart": [-.2, -.1, .1, .3]})
    assert pv._ranking(data, "p") == pytest.approx(1)
    assert pv._ranking(data.assign(ecart=-data["ecart"]), "p") == pytest.approx(-1)
    assert pv._ranking(data.assign(p=.5), "p") is None


def write_opinions(folder, *levels):
    for number, level in enumerate(levels, 2):
        (folder / f"previsions-{number}.json").write_text(json.dumps({"probabilites": {t: level for t in pv.panel(MONDAY)}}))


def test_group_averages_five_opinions_and_keeps_them(folder, tmp_path):
    path = tmp_path / "p.jsonl"
    write_opinions(folder, 50, 40, 55, 45)
    with pytest.raises(ValueError, match="d'abord"):
        pv.seal_group(folder, utc("2026-12-26T10:00"), path)
    pv.seal(folder, utc("2026-12-26T10:00"), path)
    group = pv.seal_group(folder, utc("2026-12-27T10:00"), path)
    assert set(group["moyenne"].values()) == {.5} and len(group["avis"]) == 5
    with pytest.raises(ValueError, match="déjà"):
        pv.seal_group(folder, utc("2026-12-27T11:00"), path)
    table = pv.outcomes(duel.load_journal(path), *[pd.DataFrame({"SPY": [1.0]}, index=[MONDAY])] * 2)
    assert len(table) == 20 and table["desaccord"].iloc[0] == pytest.approx(np.std([.6, .5, .4, .55, .45]))


def test_group_cannot_be_sealed_after_the_open(folder, tmp_path):
    path = tmp_path / "p.jsonl"
    write_opinions(folder, 50, 40, 55, 45)
    pv.seal(folder, utc("2026-12-26T10:00"), path)
    with pytest.raises(ValueError, match="trop tard"):
        pv.seal_group(folder, utc("2026-12-28T15:00"), path)


def test_group_is_compared_on_the_same_forecasts():
    table = rows([.8, .8, .8, .2], [1, 0, 1, 1]).assign(moyenne=[.6, .6, np.nan, .5], desaccord=[.01, .02, np.nan, .09])
    group = pv.score(table)["groupe"]
    assert group["nombre"] == 3
    assert group["erreur"] == pytest.approx((.16 + .36 + .25) / 3)
    assert group["gain"] == pytest.approx((.04 + .64 + .64) / 3 - group["erreur"])
    assert group["bon_sens_accord"] == .5 and group["bon_sens_desaccord"] is None
    assert pv.score(rows([.6], [1]))["groupe"] is None


def test_specialties_are_scored_only_once_they_exist(tmp_path):
    first = pv.score(rows([.6], [1]))
    assert first["roles"] == []
    opinions = {f"avis_{r}": [.6, .4] for r in pv.ROLES} | {"avis_valorisation": [.9, .1]}
    scored = pv.score(rows([.6, .4], [1, 0]).assign(**opinions))["roles"]
    assert [r["role"] for r in scored] == pv.ROLES
    assert min(scored, key=lambda r: r["erreur"])["role"] == "valorisation"

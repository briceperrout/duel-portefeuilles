from datetime import datetime, timezone

import pandas as pd
import pytest

import engine

DAYS = pd.to_datetime(["2026-12-24", "2026-12-28", "2026-12-29", "2026-12-30"])


def frame(**columns):
    return pd.DataFrame(columns, index=DAYS, dtype=float)


def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


# --- date d'exécution : aucune décision ne doit profiter d'un prix déjà connu
@pytest.mark.parametrize("decided, expected", [
    ("2026-12-25T12:00", "2026-12-28"),   # jour férié
    ("2026-12-28T04:59", "2026-12-28"),   # 23 h 59 dimanche à New York
    ("2026-12-28T05:01", "2026-12-29"),   # lundi à New York, avant l'ouverture : déjà trop tard
    ("2026-12-28T21:30", "2026-12-29"),
])
def test_execution_is_the_next_session(decided, expected):
    assert engine.execution_date(utc(decided), DAYS) == pd.Timestamp(expected)


def test_no_execution_before_the_session_exists():
    assert engine.execution_date(utc("2026-12-31T12:00"), DAYS) is None


# --- simulation
def test_buys_at_the_open_not_the_close():
    nav, _, _ = engine.simulate([(DAYS[1], {"A": 1.0})], frame(A=[1, 100, 0, 0]), frame(A=[1, 110, 121, 121]), cost=0)
    assert list(nav.round(2)) == [110_000, 121_000, 121_000]


def test_cost_is_charged_on_traded_value_only():
    opens, closes = frame(A=[1] * 4, B=[1] * 4), frame(A=[1] * 4, B=[1] * 4)
    nav, trades, _ = engine.simulate([(DAYS[1], {"A": .5}), (DAYS[2], {"A": .5})], opens, closes, cost=.001)
    assert nav.iloc[0] == pytest.approx(100_000 - 50)
    assert nav.iloc[1] == pytest.approx(nav.iloc[0], abs=.1)      # rien à échanger, donc presque aucun frais
    assert len(trades) == 1


def test_rebalance_sells_what_left_and_keeps_cash():
    opens, closes = frame(A=[1, 1, 2, 2], B=[1, 1, 1, 1]), frame(A=[1, 2, 2, 2], B=[1, 1, 1, 3])
    nav, _, weights = engine.simulate([(DAYS[1], {"A": 1.0}), (DAYS[2], {"B": .5})], opens, closes, cost=0)
    assert nav.iloc[1] == pytest.approx(200_000)
    assert nav.iloc[2] == pytest.approx(100_000 + 300_000)
    assert weights == {"B": pytest.approx(.75)}


def test_missing_open_price_is_refused():
    with pytest.raises(ValueError, match="prix d'ouverture"):
        engine.simulate([(DAYS[1], {"A": 1.0})], frame(A=[1, float("nan"), 1, 1]), frame(A=[1] * 4))


# --- règles
@pytest.mark.parametrize("weights", [{"A": -.1}, {"A": 0}, {"A": .6, "B": .5}, {"A": float("nan")}])
def test_common_rules(weights):
    with pytest.raises(ValueError):
        engine.check_weights(weights)


def test_six_equal_lines_are_accepted():
    engine.check_weights({t: 1 / 6 for t in "ABCDEF"})


@pytest.mark.parametrize("weights", [{"A": .16}, {"E": .26}, {"Z": .05}])
def test_claude_limits(weights):
    with pytest.raises(ValueError):
        engine.check_claude_limits(weights, {"A"}, {"E"})
    engine.check_claude_limits({"A": .15, "E": .25}, {"A"}, {"E"})


def test_two_shares_of_one_company_have_one_cap():
    with pytest.raises(ValueError, match="GOOGL : 16"):
        engine.check_claude_limits({"GOOG": .08, "GOOGL": .08}, {"GOOG", "GOOGL"}, {})
    engine.check_claude_limits({"GOOG": .05, "GOOGL": .1}, {"GOOG", "GOOGL"}, {})


# --- hasard et mesures
def test_random_portfolios_are_reproducible_and_centred():
    names = [f"N{i}" for i in range(20)]
    opens = pd.DataFrame(1.0, index=DAYS, columns=names)
    closes = pd.DataFrame({n: [1, 1, 1, 1 + i / 100] for i, n in enumerate(names)}, index=DAYS)
    first = engine.random_navs(names, DAYS[1], opens, closes, draws=300, cost=0)
    assert first.equals(engine.random_navs(list(reversed(names)), DAYS[1], opens, closes, draws=300, cost=0))
    assert first.iloc[-1].mean() == pytest.approx(109_500, rel=.005)


def test_a_missing_stock_leaves_the_other_draws_alone():
    names = [f"N{i}" for i in range(20)]
    opens = pd.DataFrame(100.0, index=DAYS, columns=names)
    closes = pd.DataFrame({n: 100.0 + i for i, n in enumerate(names)}, index=DAYS)
    full = engine.random_navs(names, DAYS[1], opens, closes, draws=200)
    hole = engine.random_navs(names, DAYS[1], opens.assign(N3=float("nan")), closes.assign(N3=float("nan")), draws=200)
    same = (full.iloc[-1] - hole.iloc[-1]).abs() < 1e-6
    assert hole.notna().all().all() and .4 < same.mean() < .8      # 12 tirages sur 20 ne contiennent pas N3


def test_drawdown_counts_from_the_starting_capital():
    result = engine.metrics(pd.Series([90_000.0, 95_000.0]))
    assert result["perte_max"] == pytest.approx(-.10)
    assert result["rendement"] == pytest.approx(-.05)
    assert result["sharpe"] is None


# --- journal scellé
def test_tampering_is_detected():
    journal = []
    for number in range(3):
        journal.append(engine.seal({"n": number, "poids": {"A": .1}}, journal))
    engine.verify(journal)
    journal[1]["poids"]["A"] = .9
    with pytest.raises(ValueError, match="n° 2"):
        engine.verify(journal)


def test_removing_a_decision_is_detected():
    journal = []
    for number in range(3):
        journal.append(engine.seal({"n": number}, journal))
    with pytest.raises(ValueError):
        engine.verify([journal[0], journal[2]])

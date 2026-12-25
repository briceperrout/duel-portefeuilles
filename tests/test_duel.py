from datetime import datetime, timezone

import pandas as pd
import pytest

import duel
import engine


def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def test_parse_weights():
    assert duel.parse_weights("msft 12, XLV 20.5%") == {"MSFT": .12, "XLV": pytest.approx(.205)}
    assert duel.parse_weights("MSFT, MC.PA", equal=True) == {"MSFT": .5, "MC.PA": .5}


@pytest.mark.parametrize("text, equal", [("MSFT", False), ("MSFT 10", True), ("MSFT 5, MSFT 6", False), ("MSFT -5", False)])
def test_parse_refuses(text, equal):
    with pytest.raises(ValueError):
        duel.parse_weights(text, equal)


def test_euro_conversion_and_paris_holiday():
    days = pd.to_datetime(["2026-12-28", "2026-12-29", "2026-12-30"])
    nan = float("nan")
    opens = pd.DataFrame({"MC.PA": [100, nan, 120], "SPY": [1, 1, 1], duel.FX: [1.1, 1.2, 1.2]}, index=days)
    closes = pd.DataFrame({"MC.PA": [110, nan, 130], "SPY": [1, 1, 1], duel.FX: [1.0, 1.2, 1.1]}, index=days)
    o, c = duel.to_dollars(opens, closes, days)
    assert list(o["MC.PA"].round(6)) == [110, 132, 144]
    assert list(c["MC.PA"].round(6)) == [110, 132, 143]
    assert duel.FX not in c


def test_unknown_market_is_refused():
    day = pd.to_datetime(["2026-12-28"])
    data = pd.DataFrame({"VOD.L": [1.0], duel.FX: [1.0]}, index=day)
    with pytest.raises(ValueError, match="non gérée"):
        duel.to_dollars(data, data, day)


def test_decisions_before_start_run_on_start_and_last_one_wins(tmp_path):
    path = tmp_path / "j.jsonl"
    duel.decide("vous", {"MSFT": .5}, "", utc("2026-12-25T10:00"), path)
    duel.decide("vous", {"NVDA": .5}, "", utc("2026-12-26T10:00"), path)
    sessions = pd.to_datetime(["2026-12-24", "2026-12-28", "2026-12-29"])
    orders = duel.orders_of("vous", duel.load_journal(path), sessions)
    assert dict(orders) == {duel.START: {"NVDA": .5}}


def test_one_executed_decision_per_week(tmp_path):
    path = tmp_path / "j.jsonl"
    duel.decide("vous", {"MSFT": .5}, "", utc("2026-12-25T10:00"), path)
    with pytest.raises(ValueError, match="par semaine"):
        duel.decide("vous", {"NVDA": .5}, "", utc("2026-12-29T15:00"), path)
    duel.decide("vous", {"NVDA": .5}, "", utc("2027-01-02T15:00"), path)


def test_claude_books_are_limited_but_not_yours(tmp_path):
    path = tmp_path / "j.jsonl"
    six = {t: 1 / 6 for t in ("MSFT", "NVDA", "MC.PA", "UBER", "NFLX", "META")}
    duel.decide("vous", six, "", utc("2026-12-25T10:00"), path)
    with pytest.raises(ValueError):
        duel.decide("equipe", six, "", utc("2026-12-25T10:00"), path)


def test_edited_journal_is_refused(tmp_path):
    path = tmp_path / "j.jsonl"
    duel.decide("vous", {"MSFT": .5}, "", utc("2026-12-25T10:00"), path)
    path.write_text(path.read_text().replace("0.5", "0.9"))
    with pytest.raises(ValueError, match="modifié"):
        duel.load_journal(path)


def test_universe_is_consistent():
    stocks, etfs = duel.universe()
    assert len(stocks) >= 100 and not set(stocks) & set(etfs)
    assert engine.MAX_STOCK == .15


def rule_folder(tmp_path, week, best):
    folder = tmp_path / week
    folder.mkdir()
    names = sorted(duel.universe()[0])
    table = pd.DataFrame({"perf_6m": [.5 if t in best else 0. for t in names]}, index=pd.Index(names, name="ticker"))
    table.loc["XLE"] = .9
    table.to_csv(folder / "chiffres.csv")
    return folder


TEN = ["AMGN", "AVGO", "COP", "DIS", "GD", "GOOGL", "LLY", "MA", "TMO", "V"]


def test_rule_takes_the_ten_best_stocks(tmp_path):
    folder, path = rule_folder(tmp_path, "2026-12-28", [*TEN, "GOOG"]), tmp_path / "j.jsonl"
    entry = duel.apply_rule(folder, utc("2026-12-26T10:00"), path)
    assert entry["poids"] == dict.fromkeys(TEN, .1)      # ni ETF, ni GOOG en double
    assert "AMGN +50 %" in entry["pourquoi"]


def test_rule_moves_only_when_the_list_changes(tmp_path):
    path = tmp_path / "j.jsonl"
    duel.apply_rule(rule_folder(tmp_path, "2026-12-28", TEN), utc("2026-12-26T10:00"), path)
    assert duel.apply_rule(rule_folder(tmp_path, "2027-01-04", TEN), utc("2027-01-02T10:00"), path) is None
    entry = duel.apply_rule(rule_folder(tmp_path, "2027-01-11", [*TEN[1:], "WMT"]), utc("2027-01-09T10:00"), path)
    assert "WMT" in entry["poids"] and "AMGN" not in entry["poids"] and len(entry["poids"]) == 10


def test_rule_refuses_the_wrong_week(tmp_path):
    with pytest.raises(ValueError, match="semaine à venir"):
        duel.apply_rule(rule_folder(tmp_path, "2026-12-28", TEN), utc("2027-01-02T10:00"), tmp_path / "j.jsonl")

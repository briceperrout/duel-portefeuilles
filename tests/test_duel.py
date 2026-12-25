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
    same = rule_folder(tmp_path, "2027-01-04", TEN)
    kept = duel.apply_rule(same, utc("2027-01-02T10:00"), path)
    assert kept["garder"] and "poids" not in kept
    assert duel.apply_rule(same, utc("2027-01-03T10:00"), path) is None      # rattrapage : pas de doublon
    entry = duel.apply_rule(rule_folder(tmp_path, "2027-01-11", [*TEN[1:], "WMT"]), utc("2027-01-09T10:00"), path)
    assert "WMT" in entry["poids"] and "AMGN" not in entry["poids"] and len(entry["poids"]) == 10


def test_rule_refuses_the_wrong_week(tmp_path):
    with pytest.raises(ValueError, match="semaine à venir"):
        duel.apply_rule(rule_folder(tmp_path, "2026-12-28", TEN), utc("2027-01-02T10:00"), tmp_path / "j.jsonl")


def fake_yahoo(monkeypatch, *absent):
    import yfinance

    days = pd.bdate_range("2026-12-14", periods=12)

    def download(tickers, **_):
        frame = pd.DataFrame(100.0, index=days, columns=pd.MultiIndex.from_product([["Open", "Close"], tickers]))
        frame.loc[:, [(kind, t) for kind in ("Open", "Close") for t in absent if t in tickers]] = float("nan")
        return frame

    monkeypatch.setattr(yfinance, "download", download)


def test_a_stock_nobody_holds_may_vanish(monkeypatch, capsys):
    fake_yahoo(monkeypatch, "MMM")
    opens, closes = duel.fetch({"MSFT"}, optional={"MMM", "KO"}, now=utc("2027-01-02T15:00"))
    assert closes["MMM"].isna().all() and closes["KO"].notna().all() and "MMM" in capsys.readouterr().err


def test_a_held_stock_may_not_vanish(monkeypatch):
    fake_yahoo(monkeypatch, "MMM")
    with pytest.raises(ValueError, match="aucun cours pour MMM"):
        duel.fetch({"MMM"}, optional={"MMM", "KO"}, now=utc("2027-01-02T15:00"))


def test_the_index_and_the_euro_are_always_needed(monkeypatch):
    fake_yahoo(monkeypatch, "SPY")
    with pytest.raises(ValueError, match="aucun cours pour SPY"):
        duel.fetch({"MSFT"}, now=utc("2027-01-02T15:00"))
    fake_yahoo(monkeypatch, duel.FX)
    duel.fetch({"MSFT"}, now=utc("2027-01-02T15:00"))
    with pytest.raises(ValueError, match="EURUSD"):
        duel.fetch({"MC.PA"}, now=utc("2027-01-02T15:00"))


def test_many_missing_stocks_mean_an_outage(monkeypatch):
    gone = sorted(duel.universe()[0])[:6]
    fake_yahoo(monkeypatch, *gone)
    with pytest.raises(ValueError, match="panne"):
        duel.fetch({"SPY"}, optional=set(gone) | {"KO"}, now=utc("2027-01-02T15:00"))


def test_standings_keep_the_same_draws_without_one_stock(monkeypatch):
    names, days = sorted({*duel.universe()[0], *duel.universe()[1], duel.FX, "MC.PA"}), pd.bdate_range("2026-12-28", periods=3)
    prices = pd.DataFrame({t: [100.0, 100 + i % 7, 100 + i % 11] for i, t in enumerate(names)}, index=days)
    monkeypatch.setattr(duel, "fetch", lambda needed, optional: (prices.copy(), prices.copy()))
    before = duel.standings()["hasard"].iloc[-1]
    prices["MMM"] = float("nan")
    after = duel.standings()["hasard"].iloc[-1]
    assert after.notna().all() and ((after - before).abs() < 1e-6).mean() > .85


def test_only_finished_sessions_count(monkeypatch):
    fake_yahoo(monkeypatch)
    last = lambda hour, minute: str(duel.fetch({"MSFT"}, now=datetime(2026, 12, 29, hour, minute, tzinfo=engine.NEW_YORK))[1].index[-1].date())
    assert (last(12, 0), last(16, 19), last(16, 20)) == ("2026-12-28", "2026-12-28", "2026-12-29")


def test_the_duel_stops_on_its_last_day(monkeypatch):
    days = pd.bdate_range("2026-12-28", "2027-07-09")
    prices = pd.DataFrame(100.0, index=days, columns=[*duel.universe()[0], *duel.universe()[1], "MC.PA"])
    prices.loc["2027-06-29":] = 900.0
    monkeypatch.setattr(duel, "fetch", lambda needed, optional: (prices.copy(), prices.copy()))
    result = duel.standings()
    assert result["derniere_seance"] == duel.END and result["previsions"]["notes"]["definitif"]
    assert all(b["nav"].index[-1] == duel.END and abs(b["rendement"]) < .001 for b in result["books"].values())
    monkeypatch.setattr(duel, "fetch", lambda needed, optional: (prices[:"2027-06-25"], prices[:"2027-06-25"]))
    assert not duel.standings()["previsions"]["notes"]["definitif"]


def test_a_holiday_monday_leaves_time_to_change(tmp_path):
    path = tmp_path / "j.jsonl"
    duel.decide("vous", {"MSFT": .5}, "", utc("2027-01-16T15:00"), path)
    duel.decide("vous", {"NVDA": .5}, "", utc("2027-01-18T15:00"), path)      # lundi férié : rien n'a encore été exécuté
    with pytest.raises(ValueError, match="par semaine"):
        duel.decide("vous", {"MSFT": .5}, "", utc("2027-01-19T15:00"), path)


def test_good_friday_pushes_execution_to_the_next_week():
    assert duel.first_session(utc("2027-03-25T15:00")) == pd.Timestamp("2027-03-29")
    assert duel.week_of_execution(utc("2027-03-25T15:00")) == duel.week_of_execution(utc("2027-03-27T15:00"))


def test_agents_must_name_their_model(tmp_path):
    path = tmp_path / "j.jsonl"
    with pytest.raises(ValueError, match="modèle"):
        duel.decide("equipe", {"MSFT": .1}, "", utc("2027-01-02T15:00"), path)
    assert duel.decide("equipe", {"MSFT": .1}, "", utc("2027-01-02T15:00"), path, "claude-x")["modele"] == "claude-x"
    duel.decide("regle", {"MSFT": .1}, "", utc("2027-01-02T15:00"), path)


def test_keeping_is_sealed_but_never_trades(tmp_path):
    path = tmp_path / "j.jsonl"
    duel.decide("equipe", {"MSFT": .1}, "", utc("2026-12-26T15:00"), path)
    duel.decide("equipe", None, "rien de neuf", utc("2027-01-02T15:00"), path, "m")
    entries = duel.load_journal(path)
    assert entries[1]["garder"] is True
    assert duel.orders_of("equipe", entries, pd.bdate_range("2026-12-28", periods=20)) == [(duel.START, {"MSFT": .1})]
    with pytest.raises(ValueError, match="déjà scellée"):
        duel.decide("equipe", None, "", utc("2027-01-03T15:00"), path, "m")


@pytest.mark.parametrize("book, model", [("equipe", "m"), ("vous", "")])
def test_keeping_needs_a_first_decision_by_an_agent(tmp_path, book, model):
    with pytest.raises(ValueError, match="se scelle seul"):
        duel.decide(book, None, "", utc("2027-01-02T15:00"), tmp_path / "j.jsonl", model)


def test_keeping_still_names_its_model(tmp_path):
    path = tmp_path / "j.jsonl"
    duel.decide("solo", {"MSFT": .1}, "", utc("2026-12-26T15:00"), path)
    with pytest.raises(ValueError, match="modèle"):
        duel.decide("solo", None, "", utc("2027-01-02T15:00"), path)


def ranking(**books):
    return {k: {"label": duel.BOOKS[k], "rendement": gain, "sharpe": sharpe} for k, (gain, sharpe) in books.items()}


def test_the_best_return_wins_and_benchmarks_cannot():
    books = ranking(vous=(.10, .8), equipe=(.07, 1.2), solo=(.05, .9), regle=(.20, 2.), sp500=(.08, 1.))
    text = duel.winner(books, True)
    assert text.startswith("Gagnant : Vous (+10,00 %)") and "Corrigé du risque (Sharpe), c'est Équipe" in text
    assert text.endswith("Fait moins bien que : Règle automatique.")
    assert duel.winner(books, False).startswith("En tête, provisoire")
    assert "aussi une fois corrigé" in duel.winner(ranking(vous=(.1, 2.), equipe=(0., 0.), solo=(0., 0.), regle=(0., 0.), sp500=(0., 0.)), True)
    none = ranking(**dict.fromkeys(duel.BOOKS, (None, None)))
    assert "pas commencé" in duel.winner(none, False)

import json
from datetime import datetime, timezone

import pandas as pd
import pytest

import semaine
from test_dashboard import fake


@pytest.mark.parametrize("now, monday", [
    ("2027-01-02T15:00", "2027-01-04"),   # samedi
    ("2027-01-04T15:00", "2027-01-04"),   # rattrapage le lundi : exécution mardi, même semaine
    ("2027-01-08T15:00", "2027-01-11"),   # vendredi : exécution le lundi suivant
])
def test_next_monday(now, monday):
    assert str(semaine.next_monday(datetime.fromisoformat(now).replace(tzinfo=timezone.utc)).date()) == monday


def test_states_reveal_only_their_own_book(tmp_path):
    result = fake(5)
    result["books"]["vous"]["vise"] = {"SECRET": 1.0}
    result["books"]["equipe"]["poids"] = {"AAPL": .1499, "XLV": .26}
    semaine.write_states(result, tmp_path, pd.DataFrame({"AAPL": [.01, -.01], "XLV": [.02, 0]}))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["etat-equipe.json", "etat-solo.json"]
    assert "SECRET" not in "".join(p.read_text() for p in tmp_path.iterdir())
    team = json.loads((tmp_path / "etat-equipe.json").read_text())
    assert team["poids_actuels"] == {"XLV": 26.0, "AAPL": 14.99} and team["liquidites"] == 59.01


@pytest.fixture
def week(monkeypatch, tmp_path):
    (tmp_path / "universe.json").write_text((semaine.duel.ROOT / "universe.json").read_text())
    monkeypatch.setattr(semaine.duel, "ROOT", tmp_path)
    monkeypatch.setattr(semaine.duel, "standings", lambda: fake(5) | {"previsions": {"notes": {"terminees": 0, "en_cours": 0}, "derniere": None}, "gagnant": ""})
    monkeypatch.setattr(semaine.duel, "JOURNAL", tmp_path / "journal.jsonl")
    monkeypatch.setattr(semaine.previsions, "JOURNAL", tmp_path / "previsions.jsonl")

    def save(folder):
        folder.mkdir(parents=True)
        names = semaine.previsions.panel(pd.Timestamp("2027-01-04"))
        pd.DataFrame({"cours": [float("nan") if t == "MMM" else 1.0 for t in names]}, index=pd.Index(names, name="ticker")).to_csv(folder / "chiffres.csv")
        return pd.DataFrame({"AAPL": [.01, -.01], "XLV": [.02, 0]})

    monkeypatch.setattr(semaine.dossier, "save", save)
    return tmp_path


def test_week_asks_only_about_quoted_stocks(week):
    semaine.main(datetime(2027, 1, 2, 15, tzinfo=timezone.utc))
    asked = json.loads((week / "dossiers/2027-01-04/panel.json").read_text())
    assert len(asked) == 99 and "MMM" not in asked


def test_no_new_week_after_the_end(week, capsys):
    semaine.main(datetime(2027, 6, 26, 15, tzinfo=timezone.utc))
    assert "TERMINÉ" in capsys.readouterr().out and not (week / "dossiers").exists()


def test_an_interrupted_week_is_resumed_not_redone(week, capsys):
    now, folder = datetime(2027, 1, 2, 15, tzinfo=timezone.utc), week / "dossiers/2027-01-04"
    run = lambda: (semaine.main(now), capsys.readouterr().out.splitlines()[-1])[1]
    assert run().startswith("DOSSIER")
    for name in ("equipe", "solo"):
        (folder / f"{name}.json").write_text("{}")
    assert run().endswith("manque : solo, equipe, regle, previsions, groupe")
    journal = semaine.duel.JOURNAL
    for book in ("solo", "equipe", "regle"):
        semaine.duel.decide(book, {"MSFT": .1}, "", now, journal, "m")
    assert run().endswith("manque : previsions, groupe")
    entries = [semaine.engine.seal({"semaine": "2027-01-04"}, [])]
    entries.append(semaine.engine.seal({"semaine": "2027-01-04", "avis": []}, entries))
    semaine.previsions.JOURNAL.write_text("".join(json.dumps(e) + "\n" for e in entries))
    assert run().startswith("DÉJÀ FAIT")
    semaine.main(datetime(2027, 1, 9, 15, tzinfo=timezone.utc))
    assert "2027-01-11" in capsys.readouterr().out.splitlines()[-1]


def test_an_agent_keeps_the_reason_behind_its_lines():
    book = fake(5)["books"]["equipe"]
    keep = {"n": 9, "portefeuille": "equipe", "decide_le": "2027-01-02T15:00:00+00:00", "garder": True, "pourquoi": "rien"}
    told = semaine.state(book | {"decisions": [*book["decisions"], keep]}, pd.DataFrame({"AAPL": [.01, -.01], "XLV": [.02, 0]}))
    assert told["derniere_decision"]["pourquoi"] == book["decisions"][0]["pourquoi"] and told["garde_depuis"]["pourquoi"] == "rien"

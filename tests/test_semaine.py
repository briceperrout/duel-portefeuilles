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

import numpy as np
import pandas as pd

import dashboard
import engine


def fake(days=60, reason="Texte <b>brut</b>"):
    rng = np.random.default_rng(1)
    index = pd.bdate_range("2026-12-28", periods=days)
    books = {}
    for n, (key, label) in enumerate({"vous": "Vous", "equipe": "Équipe d'agents", "solo": "Agent seul", "regle": "Règle automatique", "sp500": "S&P 500"}.items()):
        nav = pd.Series(100_000 * np.cumprod(1 + rng.normal(.0006, .008 + n / 1000, days)), index=index) if days else pd.Series(dtype=float)
        decision = {"n": n + 1, "portefeuille": key, "decide_le": "2026-12-25T10:00:00+00:00", "poids": {"AAPL": .15, "XLV": .25}, "pourquoi": reason, "hash": "a" * 64}
        books[key] = {"label": label, "nav": nav, "trades": [], "poids": {}, "vise": {"AAPL": .15, "XLV": .25},
                      "decisions": [] if key == "sp500" else [decision], **engine.metrics(nav), "mieux_que_hasard": .6 if days else None}
    luck = pd.DataFrame(100_000 * np.cumprod(1 + rng.normal(.0004, .01, (days, 50)), axis=0), index=index) if days else pd.DataFrame()
    return {"books": books, "hasard": luck, "derniere_seance": pd.Timestamp("2026-12-24")}


def test_before_the_start():
    page = dashboard.render(fake(0))
    assert "<polyline" not in page and "Le duel commence" in page and "nan" not in page.lower()


def test_after_one_session_and_many():
    for days in (1, 60):
        page = dashboard.render(fake(days))
        assert page.count("<polyline") == 5 and "nan" not in page.lower()


def test_reason_is_escaped():
    assert "<b>brut</b>" not in dashboard.render(fake(1))


def test_french_numbers():
    assert dashboard.pct(.1234) == "+12,3 %" and dashboard.pct(None) == "–"


def test_forecast_section():
    last = {"semaine": "2026-12-28", "probabilites": {"AAPL": .56}, "pourquoi": {"AAPL": "<i>raison</i>"}}
    waiting = {"notes": {"terminees": 0, "en_cours": 20, "semaines": 0}, "derniere": last}
    page = dashboard.render(fake(1) | {"previsions": waiting})
    assert "20 prévisions en cours" in page and "56,0 %" in page and "<i>raison" not in page
    notes = {"terminees": 200, "en_cours": 80, "semaines": 10, "erreur": .246, "erreur_tendance": .251, "gain": .004, "gain_90": (-.001, .009),
             "bon_sens": .53, "bon_sens_tendance": .49, "part_reussie": .49, "classement": .04, "classement_tendance": None,
             "classement_90": (-.01, .09), "bon_sens_non": .512, "sans_cours": 0,
             "calibration": [{"tranche": "55 à 60 %", "nombre": 40, "annonce": .57, "reel": .55}]}
    page = dashboard.render(fake(60) | {"previsions": {"notes": notes, "derniere": last}})
    assert "peut venir de la chance" in page and "Provisoire" in page and "51,2 %" in page
    assert "Prévisions notées" not in dashboard.render(fake(1) | {"previsions": {"notes": waiting["notes"], "derniere": None}})


def test_group_row_and_opinions():
    last = {"semaine": "2026-12-28", "probabilites": {"AAPL": .56}, "pourquoi": {}}
    group = {"semaine": "2026-12-28", "moyenne": {"AAPL": .512}, "avis": [{"AAPL": .56}, {"AAPL": .46}]}
    team = {"nombre": 200, "erreur": .244, "bon_sens": .54, "classement": .05, "gain": .002, "gain_90": (.001, .003),
            "bon_sens_accord": .55, "bon_sens_desaccord": None}
    notes = {"terminees": 200, "en_cours": 0, "semaines": 10, "erreur": .246, "erreur_tendance": .251, "gain_90": None, "bon_sens": .53,
             "bon_sens_tendance": .49, "classement": None, "classement_tendance": None, "groupe": team, "calibration": [],
             "classement_90": None, "bon_sens_non": .512, "sans_cours": 3, "definitif": True,
             "roles": [{"role": "valorisation", "nombre": 180, "erreur": .243, "bon_sens": .55, "classement": .07}]}
    page = dashboard.render(fake(1) | {"previsions": {"notes": notes, "derniere": last, "groupe": group}})
    assert "<td>Valorisation</td><td>0,243</td>" in page and "peut venir de la chance" in page
    assert "Moyenne de cinq agents" in page and "La moyenne fait mieux que l’agent seul" in page
    assert "51,2 %" in page and "46 % à 56 %" in page and "3 sans cours" in page
    waiting = dashboard.render(fake(1) | {"previsions": {"notes": notes | {"definitif": False}, "derniere": last, "groupe": group}})
    assert "La moyenne fait mieux" not in waiting and "se jugera aussi à la fin" in waiting
    old = dashboard.render(fake(1) | {"previsions": {"notes": notes, "derniere": last, "groupe": group | {"semaine": "2026-12-21"}}})
    assert "Avis extrêmes" not in old


def test_a_kept_week_and_the_leader_are_shown():
    result = fake(5)
    keep = {"n": 9, "portefeuille": "solo", "decide_le": "2027-01-02T15:00:00+00:00", "garder": True, "pourquoi": "rien", "hash": "b" * 64}
    result["books"]["solo"]["decisions"].append(keep)
    page = dashboard.render(result | {"gagnant": "En tête, provisoire : Vous."})
    assert "Rien ne change." in page and "En tête, provisoire : Vous." in page

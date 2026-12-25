import numpy as np
import pandas as pd

import dashboard
import engine


def fake(days=60, reason="Texte <b>brut</b>"):
    rng = np.random.default_rng(1)
    index = pd.bdate_range("2026-12-28", periods=days)
    books = {}
    for n, (key, label) in enumerate({"vous": "Vous", "equipe": "Équipe d'agents", "solo": "Agent seul", "sp500": "S&P 500"}.items()):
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
        assert page.count("<polyline") == 4 and "nan" not in page.lower()


def test_reason_is_escaped():
    assert "<b>brut</b>" not in dashboard.render(fake(1))


def test_french_numbers():
    assert dashboard.pct(.1234) == "+12,3 %" and dashboard.pct(None) == "–"

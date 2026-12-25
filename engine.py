"""Moteur du duel : des fonctions pures, sans réseau ni fichier.

Un portefeuille n'est qu'une suite de décisions scellées. Sa valeur est recalculée à chaque fois
depuis la première décision, avec les prix d'ouverture qui suivent chacune d'elles.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

NEW_YORK = ZoneInfo("America/New_York")
CAPITAL = 100_000.0
COST = 0.0005          # 0,05 % du montant échangé
MAX_STOCK = 0.15
MAX_ETF = 0.25
SAME_COMPANY = {"GOOG": "GOOGL"}      # deux titres d'une même entreprise partagent un seul plafond
CLOSED = ["2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05"]
SESSION = pd.offsets.CustomBusinessDay(holidays=CLOSED)      # calendrier officiel du NYSE


def next_session(moment: datetime) -> pd.Timestamp:
    """Première séance prévue après le jour (heure de New York) de ``moment``, jours fériés compris."""
    return pd.Timestamp(moment.astimezone(NEW_YORK).date()) + SESSION


def opening(day: pd.Timestamp) -> datetime:
    return datetime(day.year, day.month, day.day, 9, 30, tzinfo=NEW_YORK)


def execution_date(decided_at: datetime, sessions: pd.DatetimeIndex) -> pd.Timestamp | None:
    """Première séance postérieure au jour (heure de New York) de la décision, None si elle n'a pas eu lieu.

    Une décision prise un jour de séance s'exécute donc le lendemain, même avant l'ouverture : la règle
    reste vraie pour Paris, qui ouvre alors qu'il fait nuit à New York.
    """
    day = pd.Timestamp(decided_at.astimezone(NEW_YORK).date())
    later = sessions[sessions > day]
    return later[0] if len(later) else None


def check_weights(weights: dict[str, float]) -> None:
    """Règles communes : pas de vente à découvert, pas de levier."""
    if any(not math.isfinite(w) or w <= 0 for w in weights.values()):
        raise ValueError("chaque poids doit être strictement positif (pas de vente à découvert)")
    if sum(weights.values()) > 1 + 1e-6:
        raise ValueError(f"la somme des poids dépasse 100 % ({sum(weights.values()):.2%}) : levier interdit")


def check_claude_limits(weights: dict[str, float], stocks, etfs) -> None:
    """Limites propres aux portefeuilles de Claude : univers fermé et plafond par ligne."""
    check_weights(weights)
    companies: dict[str, float] = {}
    for ticker, weight in weights.items():
        company = SAME_COMPANY.get(ticker, ticker)
        companies[company] = weight = companies.get(company, 0.0) + weight
        if ticker in stocks:
            cap = MAX_STOCK
        elif ticker in etfs:
            cap = MAX_ETF
        else:
            raise ValueError(f"{ticker} est hors de l'univers autorisé")
        if weight > cap + 1e-9:
            raise ValueError(f"{company} : {weight:.1%} dépasse le plafond de {cap:.0%}")


def simulate(orders: list[tuple[pd.Timestamp, dict[str, float]]], opens: pd.DataFrame, closes: pd.DataFrame,
             capital: float = CAPITAL, cost: float = COST) -> tuple[pd.Series, list[dict], dict[str, float]]:
    """Valeur à chaque clôture, liste des opérations et poids actuels.

    ``orders`` : (séance d'exécution, poids visés). Plusieurs ordres pour la même séance : le dernier gagne.
    Le reste non investi est en liquidités, non rémunérées.
    """
    by_day = dict(orders)
    if not by_day:
        return pd.Series(dtype=float), [], {}
    cash, shares, nav, trades = capital, {}, {}, []
    for day in closes.index[closes.index >= min(by_day)]:
        if day in by_day:
            target = by_day[day]
            price = {t: float(opens.at[day, t]) for t in {*shares, *target}}
            missing = [t for t, p in price.items() if not math.isfinite(p) or p <= 0]
            if missing:
                raise ValueError(f"pas de prix d'ouverture le {day.date()} pour {', '.join(sorted(missing))}")
            held = {t: n * price[t] for t, n in shares.items()}
            value = cash + sum(held.values())
            moved = {t: target.get(t, 0.0) * value - held.get(t, 0.0) for t in price}
            fees = cost * sum(abs(v) for v in moved.values())
            value -= fees      # les frais réduisent toutes les lignes, jamais de découvert
            shares = {t: w * value / price[t] for t, w in target.items()}
            cash = value * (1 - sum(target.values()))
            trades += [{"date": str(day.date()), "ticker": t, "montant": round(v, 2), "prix": round(price[t], 4)}
                       for t, v in sorted(moved.items()) if abs(v) > 1]
        nav[day] = cash + sum(n * float(closes.at[day, t]) for t, n in shares.items())
    last = closes.index[-1]
    weights = {t: n * float(closes.at[last, t]) / nav[last] for t, n in shares.items()}
    return pd.Series(nav), trades, weights


def random_navs(names: list[str], start: pd.Timestamp, opens: pd.DataFrame, closes: pd.DataFrame,
                draws: int = 500, size: int = 8, seed: int = 2026, capital: float = CAPITAL,
                cost: float = COST) -> pd.DataFrame:
    """Portefeuilles tirés au hasard, à parts égales, gardés sans y toucher : une colonne par tirage.

    ``names`` est la liste complète du départ : une action sans cours ne change que les tirages qui la contiennent,
    répartis alors sur leurs autres actions.
    """
    rng = random.Random(seed)
    names = sorted(names)
    growth = closes.loc[start:, names].div(opens.loc[start, names])
    return pd.DataFrame({i: capital * (1 - cost) * growth[rng.sample(names, size)].mean(axis=1) for i in range(draws)})


def metrics(nav: pd.Series, capital: float = CAPITAL) -> dict:
    """Rendement, perte maximale, volatilité et Sharpe (ces deux derniers après 20 séances seulement)."""
    if nav.empty:
        return {"rendement": None, "perte_max": None, "volatilite": None, "sharpe": None}
    path = pd.concat([pd.Series([capital]), nav.reset_index(drop=True)], ignore_index=True)
    daily = path.pct_change().dropna()
    enough = len(daily) >= 20 and daily.std() > 0
    return {"rendement": float(path.iloc[-1] / capital - 1),
            "perte_max": float((path / path.cummax() - 1).min()),
            "volatilite": float(daily.std() * math.sqrt(252)) if enough else None,
            "sharpe": float(daily.mean() / daily.std() * math.sqrt(252)) if enough else None}


def _digest(entry: dict) -> str:
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def seal(entry: dict, previous: list[dict]) -> dict:
    """Chaîne la décision à la précédente : modifier une ancienne décision casse toutes les suivantes."""
    sealed = {**entry, "precedent": previous[-1]["hash"] if previous else ""}
    return {**sealed, "hash": _digest(sealed)}


def verify(entries: list[dict]) -> None:
    link = ""
    for number, entry in enumerate(entries, 1):
        if entry.get("precedent") != link or entry.get("hash") != _digest(entry):
            raise ValueError(f"journal modifié après coup : décision n° {number}")
        link = entry["hash"]

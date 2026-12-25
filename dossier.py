"""Dossier chiffré commun à tous les agents.

chiffres.csv : une ligne par valeur (cours, fondamentaux, révisions des prévisions de bénéfices).
liens.csv : pour chaque valeur, sa sensibilité au marché et les actions qui bougent le plus et le moins avec elle.
correlations.csv : la matrice complète.
notice.md : date des cours et sens de chaque colonne, pour que les agents ne devinent rien.
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pandas as pd
import yfinance as yf

from duel import universe

FIELDS = {"forwardPE": "per_prevu", "trailingPE": "per_passe", "revenueGrowth": "croissance_ca", "earningsGrowth": "croissance_benef",
          "profitMargins": "marge_nette", "beta": "beta", "targetMeanPrice": "objectif_analystes", "currentPrice": "_prix"}


NOTICE = """# Notice du dossier

Cours de clôture du {seance}, dernière séance terminée à la préparation du dossier. Source : Yahoo.

- perf_1sem, 1m, 3m, 6m : variation sur 5, 21, 63 et 126 séances, dividendes compris. perf_1an : sur les douze derniers mois.
- volatilite_3m : annualisée, sur 63 séances. ecart_plus_haut_1an et ecart_moyenne_200j : écart du cours à ces repères.
- per_prevu : cours divisé par le bénéfice attendu selon Yahoo, en général celui de l'exercice suivant. Ne pas le comparer
  directement au PER à douze mois d'un indice. per_passe : sur les douze derniers mois, éléments exceptionnels compris.
- croissance_ca, croissance_benef : dernier trimestre publié contre le même trimestre un an avant. marge_nette : sur douze mois.
- rev_benef_30j, rev_benef_90j : variation, depuis 30 ou 90 jours, du bénéfice par action attendu pour l'exercice suivant
  entier. Vide si le bénéfice de départ était nul ou négatif. Ne pas comparer à une révision trimestrielle.
- analystes_hausse_30j, analystes_baisse_30j : nombre de révisions sur ce même exercice, en 30 jours.
- prochains_resultats : date indiquée par Yahoo, parfois estimée. potentiel_analystes : objectif moyen contre cours.
- Tous les écarts sont en fraction : 0,05 veut dire 5 %. Une case vide est une donnée absente, pas un zéro.
- liens.csv et correlations.csv : variations quotidiennes des 126 dernières séances.
"""


def revisions(trend: pd.DataFrame, counts: pd.DataFrame) -> dict:
    """Ce que les analystes ont changé à leur prévision de bénéfice de l'exercice suivant.

    Une variation en % n'a pas de sens quand le bénéfice de départ est nul ou négatif : on la laisse vide.
    """
    year, moves = trend.loc["+1y"], counts.loc["+1y"]
    change = lambda past: float(year["current"] / past - 1) if past and past > 0 else None
    return {"rev_benef_30j": change(year["30daysAgo"]), "rev_benef_90j": change(year["90daysAgo"]),
            "analystes_hausse_30j": moves["upLast30days"], "analystes_baisse_30j": moves["downLast30days"]}


def analysts(ticker: yf.Ticker) -> dict:
    try:
        return revisions(ticker.eps_trend, ticker.eps_revisions)
    except Exception as error:
        print(f"{ticker.ticker} : révisions absentes ({error})", file=sys.stderr)
        return {}


def links(change: pd.DataFrame, stocks) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Liens mesurés sur six mois de variations quotidiennes : résumé par valeur et matrice complète."""
    change = change.tail(126)
    matrix = change.corr(min_periods=60)
    market = change["SPY"]
    names = [t for t in stocks if t in matrix and t != "GOOG"]
    rows = {}
    for ticker in matrix:
        others = matrix.loc[[t for t in names if t != ticker and {t, ticker} != {"GOOG", "GOOGL"}], ticker].dropna().sort_values()
        show = lambda part: ", ".join(f"{t} {v:.2f}" for t, v in part.items())
        rows[ticker] = {"correlation_sp500": matrix.at[ticker, "SPY"], "beta_6m": change[ticker].cov(market) / market.var(),
                        "plus_proches": show(others.iloc[::-1].head(5)), "plus_eloignees": show(others.head(3))}
    return pd.DataFrame.from_dict(rows, orient="index"), matrix


def portfolio_risk(weights: dict[str, float], change: pd.DataFrame) -> dict:
    """Agitation du portefeuille sur six mois, et nombre de paris vraiment différents qu'il contient."""
    held = {t: w for t, w in weights.items() if t in change}
    if not held:
        return {}
    change = change.tail(126)[list(held)].fillna(0)
    share = pd.Series(held)
    total = float((change @ share).std())
    alone = float((change.std() * share).sum())
    return {"volatilite_annuelle": round(total * 252 ** .5, 3),
            "paris_differents": round((alone / total) ** 2, 1),
            "part_du_risque": {t: round(float(v), 3) for t, v in (change.cov() @ share * share / total ** 2).sort_values(ascending=False).items()}}


def info(ticker: str) -> dict:
    for _ in range(2):
        try:
            source = yf.Ticker(ticker)
            data = source.info
            stamp = data.get("earningsTimestampStart") or data.get("earningsTimestamp")
            return {name: data.get(key) for key, name in FIELDS.items()} | {
                "prochains_resultats": datetime.fromtimestamp(stamp).strftime("%Y-%m-%d") if stamp else ""} | analysts(source)
        except Exception as error:
            last = error
    print(f"{ticker} : fondamentaux absents ({last})", file=sys.stderr)
    return {}


def build() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Le tableau des chiffres et les variations quotidiennes qui ont servi à le calculer."""
    stocks, etfs = universe()
    names = [*stocks, *etfs]
    close = yf.download(names, period="1y", auto_adjust=True, progress=False, timeout=20)["Close"].dropna(how="all")
    change = close.pct_change(fill_method=None)
    table = pd.DataFrame({"cours": close.iloc[-1], **{label: close.iloc[-1] / close.iloc[-1 - n] - 1 for label, n in
                          {"perf_1sem": 5, "perf_1m": 21, "perf_3m": 63, "perf_6m": 126}.items()},
                          "perf_1an": close.iloc[-1] / close.bfill().iloc[0] - 1,
                          "volatilite_3m": change.tail(63).std() * 252 ** .5,
                          "ecart_plus_haut_1an": close.iloc[-1] / close.max() - 1,
                          "ecart_moyenne_200j": close.iloc[-1] / close.tail(200).mean() - 1})
    with ThreadPoolExecutor(8) as pool:
        facts = pd.DataFrame(dict(zip(stocks, pool.map(info, stocks)))).T
    facts["potentiel_analystes"] = pd.to_numeric(facts["objectif_analystes"]) / pd.to_numeric(facts["_prix"]) - 1
    table = table.join(facts.drop(columns=["_prix", "objectif_analystes"]))
    table.insert(0, "nom", [stocks[t][0] if t in stocks else etfs[t] for t in table.index])
    table.insert(1, "secteur", [stocks[t][1] if t in stocks else "ETF" for t in table.index])
    table.attrs["seance"] = str(close.index[-1].date())
    numbers = table.columns.difference(["nom", "secteur", "prochains_resultats"])
    table[numbers] = table[numbers].apply(pd.to_numeric, errors="coerce").round(3)
    return table, change


def save(folder: Path) -> pd.DataFrame:
    """Écrit les fichiers du dossier et rend les variations quotidiennes."""
    folder.mkdir(parents=True, exist_ok=True)
    table, change = build()
    table.to_csv(folder / "chiffres.csv", index_label="ticker")
    summary, matrix = links(change, universe()[0])
    summary.to_csv(folder / "liens.csv", index_label="ticker", float_format="%.2f")
    (folder / "notice.md").write_text(NOTICE.format(seance=table.attrs["seance"]), encoding="utf-8")
    matrix.round(2).to_csv(folder / "correlations.csv", index_label="ticker")
    print("séance", table.attrs["seance"], "| cases vides :", {k: int(v) for k, v in table.isna().sum().items() if v})
    return change


if __name__ == "__main__":
    save(Path(sys.argv[1]))

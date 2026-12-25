"""Dossier chiffré commun à tous les agents : une ligne par valeur de l'univers."""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pandas as pd
import yfinance as yf

from duel import ROOT, universe

FIELDS = {"forwardPE": "per_prevu", "trailingPE": "per_passe", "revenueGrowth": "croissance_ca", "earningsGrowth": "croissance_benef",
          "profitMargins": "marge_nette", "beta": "beta", "targetMeanPrice": "objectif_analystes", "currentPrice": "_prix"}


def info(ticker: str) -> dict:
    for _ in range(2):
        try:
            data = yf.Ticker(ticker).info
            stamp = data.get("earningsTimestampStart") or data.get("earningsTimestamp")
            return {name: data.get(key) for key, name in FIELDS.items()} | {
                "prochains_resultats": datetime.fromtimestamp(stamp).strftime("%Y-%m-%d") if stamp else ""}
        except Exception as error:
            last = error
    print(f"{ticker} : fondamentaux absents ({last})", file=sys.stderr)
    return {}


def build() -> pd.DataFrame:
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
    return table


if __name__ == "__main__":
    data = build()
    folder = ROOT / "dossiers" / (sys.argv[1] if len(sys.argv) > 1 else data.attrs["seance"])
    folder.mkdir(parents=True, exist_ok=True)
    data.to_csv(folder / "chiffres.csv", index_label="ticker")
    print(folder / "chiffres.csv", data.shape, "séance", data.attrs["seance"])
    print(data.isna().sum().to_string())

"""Tableau de bord du duel : une page HTML autonome, sans dépendance."""
from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path

import pandas as pd

import engine
from previsions import verdict

COLORS = {"vous": "--s1", "equipe": "--s2", "solo": "--s3", "regle": "--s4", "sp500": "--ink2"}
MONTHS = "janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc.".split()

STYLE = """
:root{color-scheme:light;--bg:#f6f6f4;--card:#fff;--ink:#191919;--ink2:#666;--grid:#e7e7e7;--axis:#c2c2c2;--s1:#257de0;--s2:#f47230;--s3:#00b894;--s4:#f2a600}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#111;--card:#191919;--ink:#efefef;--ink2:#9c9c9c;--grid:#303030;--axis:#474747;--s1:#338ced;--s2:#e76624;--s3:#00a888;--s4:#d28e05}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,sans-serif}
main{max-width:1000px;margin:auto;padding:28px 16px 48px}h1{font-size:26px;margin:0}h2{font-size:17px;margin:0 0 12px}
.sub{color:var(--ink2);margin:4px 0 20px}section{background:var(--card);border-radius:10px;padding:18px;margin-bottom:16px}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%}th,td{padding:7px 10px;text-align:right;border-bottom:1px solid var(--grid);font-variant-numeric:tabular-nums;white-space:nowrap}
th{color:var(--ink2);font-weight:500;font-size:13px}th:first-child,td:first-child{text-align:left}
.key{display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:8px;vertical-align:middle}
.legend{display:flex;flex-wrap:wrap;gap:6px 18px;color:var(--ink2);font-size:13px;margin-bottom:8px}
.band{height:10px;background:var(--ink2);opacity:.18}.plot{position:relative}svg{display:block;width:100%;height:auto;overflow:visible}
.tip{position:absolute;pointer-events:none;background:var(--card);border:1px solid var(--axis);border-radius:8px;padding:8px 10px;font-size:13px;display:none;white-space:nowrap}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:16px}.cols section{margin:0}
.why{border-top:1px solid var(--grid);padding:12px 0}.why p{margin:4px 0;white-space:pre-line}.meta{color:var(--ink2);font-size:13px}
@media(max-width:600px){.plot{overflow-x:auto}.plot svg{width:640px}}
details{margin-top:12px}h3{font-size:15px;margin:16px 0 8px}.text{text-align:left;white-space:normal;min-width:260px}summary{cursor:pointer;color:var(--ink2)}
"""

SCRIPT = """
const D=JSON.parse(document.getElementById('data').textContent),svg=document.querySelector('.plot svg');
if(svg){const tip=document.querySelector('.tip'),line=document.getElementById('cross'),n=D.dates.length;
svg.addEventListener('pointermove',e=>{const r=svg.getBoundingClientRect(),x=(e.clientX-r.left)*D.w/r.width;
const i=Math.max(0,Math.min(n-1,Math.round((x-D.l)/(D.w-D.l-D.r)*(n-1)))),px=D.l+(n>1?i/(n-1):0)*(D.w-D.l-D.r);
line.setAttribute('x1',px);line.setAttribute('x2',px);line.style.display='';tip.replaceChildren();
const h=document.createElement('strong');h.textContent=D.dates[i];tip.append(h);
for(const s of D.series){if(s.v[i]==null)continue;const d=document.createElement('div'),k=document.createElement('span');k.className='key';k.style.background=`var(${s.c})`;
d.append(k,`${s.n} : ${Math.round(s.v[i]).toLocaleString('fr-FR')} $`);tip.append(d)}
tip.style.display='block';const left=px*r.width/D.w;tip.style.top='8px';tip.style.left=(left>r.width/2?left-tip.offsetWidth-12:left+12)+'px'});
svg.addEventListener('pointerleave',()=>{tip.style.display='none';line.style.display='none'})}
"""


def money(value: float) -> str:
    return f"{value:,.0f} $".replace(",", "\u202f")


def pct(value: float | None, sign: bool = True) -> str:
    return "–" if value is None else (f"{value:+.1%}" if sign else f"{value:.1%}").replace(".", ",").replace("%", " %")


def day(date) -> str:
    date = pd.Timestamp(date)
    return f"{date.day} {MONTHS[date.month - 1]} {date.year}"


def chart(books: dict, luck: pd.DataFrame) -> tuple[str, dict]:
    width, height, left, right, top, bottom = 960, 340, 70, 120, 14, 28
    dates = next(b["nav"].index for b in books.values() if len(b["nav"]))
    curves = {k: [engine.CAPITAL, *b["nav"].reindex(dates)] for k, b in books.items() if len(b["nav"])}
    band = [(engine.CAPITAL, engine.CAPITAL), *zip(luck.quantile(.05, axis=1), luck.quantile(.95, axis=1))] if len(luck) else []
    values = [v for c in curves.values() for v in c if v == v] + [v for pair in band for v in pair]
    low, high = min(values), max(values)
    pad = max((high - low) * .06, 200)
    low, high, count = low - pad, high + pad, len(dates) + 1
    x = lambda i: left + i / (count - 1) * (width - left - right)
    y = lambda v: top + (high - v) / (high - low) * (height - top - bottom)
    step = next(s for s in (500, 1000, 2000, 2500, 5000, 10_000, 20_000, 50_000, 100_000) if (high - low) / s <= 6)
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="Valeur des portefeuilles">']
    tick = -(-low // step) * step
    while tick <= high:
        parts.append(f'<line x1="{left}" x2="{width - right}" y1="{y(tick):.1f}" y2="{y(tick):.1f}" stroke="var(--grid)"/>'
                     f'<text x="{left - 8}" y="{y(tick) + 4:.1f}" text-anchor="end" font-size="12" fill="var(--ink2)">{money(tick)}</text>')
        tick += step
    for i in sorted({0, (count - 1) // 2, count - 1}):
        label = "Départ" if i == 0 else day(dates[i - 1])
        parts.append(f'<text x="{x(i):.1f}" y="{height - 6}" text-anchor="{"start" if i == 0 else "middle"}" font-size="12" fill="var(--ink2)">{label}</text>')
    if band:
        points = [f"{x(i):.1f},{y(p[1]):.1f}" for i, p in enumerate(band)] + [f"{x(i):.1f},{y(p[0]):.1f}" for i, p in reversed(list(enumerate(band)))]
        parts.append(f'<polygon points="{" ".join(points)}" fill="var(--ink2)" opacity=".13"/>')
    ends = []
    for key, curve in curves.items():
        points = [(i, v) for i, v in enumerate(curve) if v == v]
        dash = ' stroke-dasharray="5 4"' if key == "sp500" else ""
        path = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in points)
        parts.append(f'<polyline points="{path}" fill="none" stroke="var({COLORS[key]})" stroke-width="2" stroke-linejoin="round"{dash}/>')
        ends.append([y(points[-1][1]), x(points[-1][0]), key])
    ends.sort()
    for before, after in zip(ends, ends[1:]):      # écarte les étiquettes qui se chevauchent
        after[0] = max(after[0], before[0] + 15)
    for shift in [max(0, ends[-1][0] - (height - bottom))]:
        for place, at, key in ends:
            parts.append(f'<text x="{at + 8:.1f}" y="{place - shift + 4:.1f}" font-size="13" fill="var(--ink)">{html.escape(books[key]["label"])}</text>')
    parts.append(f'<line id="cross" y1="{top}" y2="{height - bottom}" stroke="var(--axis)" style="display:none"/></svg>')
    data = {"w": width, "l": left, "r": right, "dates": ["Départ", *map(day, dates)],
            "series": [{"n": books[k]["label"], "c": COLORS[k], "v": [None if v != v else round(v, 2) for v in c]} for k, c in curves.items()]}
    return "".join(parts), data


def forecasts(data: dict | None) -> str:
    """Section des prévisions notées : la note d'abord, puis ce que valent les pourcentages annoncés."""
    if not data or not data["derniere"]:
        return ""
    notes, last = data["notes"], data["derniere"]
    number = lambda v: f"{v:.3f}".replace(".", ",")
    rank = lambda v: "–" if v is None else f"{v:+.2f}".replace(".", ",")
    group = data.get("groupe") if (data.get("groupe") or {}).get("semaine") == last["semaine"] else None
    if notes["terminees"]:
        team = notes.get("groupe")
        extra = "" if not team else (f'<tr><td>Moyenne de cinq agents</td><td>{number(team["erreur"])}</td><td>{pct(team["bon_sens"], False)}</td>'
                                     f'<td>{rank(team["classement"])}</td></tr>')
        gain = team and team["gain_90"]
        final = notes.get("definitif")
        helps = "" if not team else " " + (
            "L’utilité de la moyenne se jugera aussi à la fin." if not final else "Trop peu de semaines pour dire si la moyenne aide." if gain is None else "La moyenne fait mieux que l’agent seul." if gain[0] > 0 else
            "La moyenne fait moins bien que l’agent seul." if gain[1] < 0 else "La moyenne ne fait pas nettement mieux que l’agent seul.") + (
            f' Bon sens quand les cinq sont proches : {pct(team["bon_sens_accord"], False)}, quand ils divergent : {pct(team["bon_sens_desaccord"], False)}.')
        rows = (f'<tr><td>Un seul agent</td><td>{number(notes["erreur"])}</td><td>{pct(notes["bon_sens"], False)}</td><td>{rank(notes["classement"])}</td></tr>{extra}'
                f'<tr><td>« La tendance continue »</td><td>{number(notes["erreur_tendance"])}</td><td>{pct(notes["bon_sens_tendance"], False)}</td><td>{rank(notes["classement_tendance"])}</td></tr>'
                f'<tr><td>« Non » partout</td><td>–</td><td>{pct(notes["bon_sens_non"], False)}</td><td>–</td></tr>'
                f'<tr><td>Pile ou face</td><td>0,250</td><td>50,0 %</td><td>0,00</td></tr>')
        lost = f', {notes["sans_cours"]} sans cours' if notes["sans_cours"] else ""
        bands = "".join(f'<tr><td>{c["tranche"]}</td><td>{c["nombre"]}</td><td>{pct(c["annonce"], False)}</td><td>{pct(c["reel"], False)}</td></tr>'
                        for c in notes["calibration"])
        lines = "".join(f'<tr><td>{r["role"].capitalize()}</td><td>{number(r["erreur"])}</td><td>{pct(r["bon_sens"], False)}</td><td>{rank(r["classement"])}</td></tr>'
                        for r in notes.get("roles", []))
        roles = "" if not lines else (
            f'<h3>Quelle spécialité prévoit le mieux ?</h3><div class="scroll"><table><tr><th>Spécialité</th><th>Erreur</th><th>Bon sens</th><th>Classement</th></tr>'
            f'{lines}</table></div><p class="meta">{notes["roles"][0]["nombre"]} prévisions par spécialité. Avec cinq candidates, la première place peut venir de la chance.</p>')
        body = (f'<div class="scroll"><table><tr><th>Qui prévoit</th><th>Erreur (0 = parfait)</th><th>Bon sens</th><th>Classement</th></tr>{rows}</table></div>'
                f'<p class="meta">Bon sens : part des avis du bon côté de 50 %. Classement : 1 si les actions les mieux notées font toujours mieux, 0 pour le hasard ; c’est le critère principal.</p>'
                f'<p class="meta">{notes["terminees"]} prévisions terminées sur {notes["semaines"]} semaines, {notes["en_cours"]} en cours{lost}. {html.escape(verdict(notes))}{helps}</p>'
                f'<h3>Quand il annonce un pourcentage, a-t-il raison ?</h3><div class="scroll"><table><tr><th>Annoncé</th><th>Prévisions</th>'
                f'<th>Moyenne annoncée</th><th>Réussite réelle</th></tr>{bands}</table></div>{roles}')
    else:
        body = f'<p class="sub">{notes["en_cours"]} prévisions en cours. Les premières notes arrivent après vingt séances.</p>'
    whole = lambda v: f"{v:.0%}".replace("%", " %")

    def opinions(ticker: str) -> str:
        if not group:
            return ""
        views = [o[ticker] for o in group["avis"]]
        return f'<td>{pct(group["moyenne"][ticker], False)}</td><td>{whole(min(views))} à {whole(max(views))}</td>'

    heads = "<th>Un seul agent</th>" + ("<th>Moyenne des cinq</th><th>Avis extrêmes</th>" if group else "")
    items = "".join(f'<tr><td>{html.escape(t)}</td><td>{pct(p, False)}</td>{opinions(t)}<td class="text">{html.escape(last["pourquoi"].get(t, ""))}</td></tr>'
                    for t, p in sorted(last["probabilites"].items(), key=lambda i: -i[1]))
    return (f'<section style="margin-top:16px"><h2>Prévisions notées</h2><p class="meta">Chaque semaine, des agents estiment pour les actions du S&amp;P 100 '
            f'(vingt tirées au sort la première semaine) la probabilité de battre le S&amp;P 500 sur vingt séances.</p>{body}<details><summary>Dernière série, semaine du {day(last["semaine"])}'
            f'</summary><div class="scroll"><table><tr><th>Action</th>{heads}<th class="text">Raison</th></tr>{items}</table></div></details></section>')


def render(result: dict, note: str = "") -> str:
    books, luck = result["books"], result["hasard"]
    started = any(len(b["nav"]) for b in books.values())
    order = sorted(books, key=lambda k: -(books[k]["rendement"] if books[k]["rendement"] is not None else -9))
    key = lambda k: f'<span class="key" style="background:var({COLORS[k]})"></span>{html.escape(books[k]["label"])}'
    rows = "".join(
        f'<tr><td>{key(k)}</td><td>{money(b["nav"].iloc[-1]) if len(b["nav"]) else "–"}</td><td>{pct(b["rendement"])}</td>'
        f'<td>{pct(b["perte_max"])}</td><td>{pct(b["volatilite"], False)}</td>'
        f'<td>{"–" if b["sharpe"] is None else f"{b["sharpe"]:.2f}".replace(".", ",")}</td><td>{pct(b["mieux_que_hasard"], False)}</td></tr>'
        for k in order if (b := books[k]))
    if started:
        picture, data = chart(books, luck)
        head = "".join(f"<th>{html.escape(s['n'])}</th>" for s in data["series"])
        lines = "".join(f"<tr><td>{d}</td>" + "".join(f"<td>{'–' if s['v'][i] is None else money(s['v'][i])}</td>" for s in data["series"]) + "</tr>"
                        for i, d in enumerate(data["dates"]))
        plot = (f'<div class="legend">{"".join(f"<span>{key(k)}</span>" for k in books if len(books[k]["nav"]))}'
                f'<span><span class="key band"></span>90 % des tirages au hasard</span></div><div class="plot">{picture}<div class="tip"></div></div>'
                f'<details><summary>Voir les valeurs</summary><div class="scroll"><table><tr><th>Séance</th>{head}</tr>{lines}</table></div></details>')
    else:
        data, plot = {}, '<p class="sub">Le duel commence à l’ouverture du 28 décembre 2026. La courbe apparaîtra après la première clôture.</p>'
    cards = ""
    for k in ("vous", "equipe", "solo", "regle"):
        weights = books[k]["poids"] or books[k]["vise"]
        cash = 1 - sum(weights.values())
        body = "".join(f"<tr><td>{html.escape(t)}</td><td>{pct(w, False)}</td></tr>" for t, w in sorted(weights.items(), key=lambda i: -i[1]))
        body += f"<tr><td>Liquidités</td><td>{pct(cash, False)}</td></tr>" if weights and cash > .0005 else ""
        cards += f'<section><h2>{key(k)}</h2><table>{body or "<tr><td>Pas encore de décision</td><td></td></tr>"}</table></section>'
    log = "".join(f'<div class="why"><div class="meta">N° {e["n"]} · {html.escape(books[e["portefeuille"]]["label"])} · scellée le '
                  f'{datetime.fromisoformat(e["decide_le"]).astimezone().strftime("%d/%m/%Y à %H:%M")} · empreinte {e["hash"][:12]}</div>'
                  f'<p>{"<b>Rien ne change.</b> " if "garder" in e else ""}{html.escape(e["pourquoi"] or "Sans commentaire")}</p></div>'
                  for e in sorted((e for b in books.values() for e in b["decisions"]), key=lambda e: -e["n"]))
    safe = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return (f'<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Duel de portefeuilles</title><style>{STYLE}</style><main><h1>Duel de portefeuilles</h1>'
            f'<p class="sub">{html.escape(note) or f"Argent fictif, {money(engine.CAPITAL)} chacun, du 28 décembre 2026 au 28 juin 2027. Dernière séance : {day(result["derniere_seance"])}."}</p>'
            f'<section><h2>Classement</h2><div class="scroll"><table><tr><th>Portefeuille</th><th>Valeur</th><th>Rendement</th><th>Perte max.</th>'
            f'<th>Volatilité</th><th>Sharpe</th><th>Bat le hasard</th></tr>{rows}</table></div><p class="meta">« Bat le hasard » : part des 500 portefeuilles '
            f'de huit actions tirées au sort qui font moins bien. Volatilité et Sharpe après 20 séances.</p>'
            f'<p>{html.escape(result.get("gagnant", ""))}</p></section>'
            f'<section><h2>Valeur des portefeuilles</h2>{plot}</section><div class="cols">{cards}</div>'
            f'{forecasts(result.get("previsions"))}<section style="margin-top:16px"><h2>Décisions scellées</h2>{log}</section>'
            f'<p class="meta">Jeu éducatif. Rien ici n’est un conseil en investissement.</p></main>'
            f'<script type="application/json" id="data">{safe}</script><script>{SCRIPT}</script></html>')


def write(result: dict, path: Path) -> Path:
    path.write_text(render(result), encoding="utf-8")
    return path

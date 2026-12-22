"""Portable, offline HTML and machine-readable outputs."""

import csv
import json
from html import escape

import numpy as np


def fmt(x):
    return f"{x:,.2f}".replace(",", " ").replace(".", ",")


def plot(rows):
    paths = [
        (k, color)
        for k, color in (("benchmark", "#879aa9"), ("stress", "#d37938"), ("cumulative", "#037a70"))
    ]
    values = np.array([[0.0] + [row[k] for row in rows] for k, _ in paths])
    lo, hi = values.min(), values.max()
    if hi == lo:
        lo, hi = -1.0, 1.0

    def y(v):
        return 239 - 218 * (v - lo) / (hi - lo)

    width = 830
    svg = ['<svg viewBox="0 0 960 280" role="img" aria-label="Résultats cumulés">']
    for v in np.linspace(lo, hi, 5):
        svg.append(
            f'<path stroke="#dbe4e6" d="M104 {y(v)}h830"/>'
            f'<text x="95" y="{y(v) + 4}" text-anchor="end">{fmt(v)}</text>'
        )
    svg.append(f'<path stroke="#748785" stroke-dasharray="4,4" d="M104 {y(0)}h830"/>')
    for (_, color), curve in zip(paths, values):
        points = " ".join(
            f"{104 + i * width / len(rows):.2f},{y(v):.2f}" for i, v in enumerate(curve)
        )
        svg.append(f'<polyline points="{points}" stroke="{color}" stroke-width="2" fill="none"/>')
    svg.append(
        f'<text x="104" y="266">{rows[0]["date"]}</text>'
        f'<text x="934" y="266" text-anchor="end">{rows[-1]["date"]}</text></svg>'
    )
    return "".join(svg)


CSS = """
*{box-sizing:border-box}body{margin:0;background:#f1f5f4;color:#142f38;font:15px/1.55 system-ui}
main{width:min(1080px,94%);margin:32px auto}header{background:#102f3a;color:white;padding:28px 32px;
border-radius:16px}h1{font-size:clamp(24px,4vw,36px);margin:12px 0;letter-spacing:-.03em}
h2{font-size:19px;margin:0 0 14px}small{letter-spacing:.13em;color:#9fe0cc;font-weight:650}
section,article{background:white;border:1px solid #dfe7e7;border-radius:14px;padding:20px;margin-top:16px;
overflow:auto}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
strong{display:block;font-size:23px;margin-top:6px}svg{width:100%;min-width:540px;fill:#536974;font:13px system-ui}
table{width:100%;text-align:right;border-collapse:collapse;white-space:nowrap}th,td{padding:9px;
border-bottom:1px solid #e3ebeb;font-variant-numeric:tabular-nums}th:first-child,td:first-child{text-align:left}
p,footer{color:#49616d}footer{margin:20px 4px}b{color:#007568}.bad{color:#ae4212}
"""


def render(result, desc):
    plan, meta = desc["plan"], desc["snapshot"]
    s = result["summary"]
    final = s["phase"] == "final"
    title = "Test final" if final else "Sélection glissante"
    verdict = (
        "Réserve consommée"
        if final
        else (
            "Admissible au test final" if s["eligible"] else "Rejet · conserver la réserve fermée"
        )
    )
    source = escape(meta["source"])
    unit = escape(plan["currency"])
    cards = [
        ("Résultat net", fmt(s["metrics"]["net"])),
        ("Drawdown maximal", fmt(s["metrics"]["max_drawdown"])),
        (f"Coûts × {plan['stress_multiplier']:g}", fmt(s["stress"]["net"])),
        ("Transactions", str(s["trades"])),
    ]
    html = [
        '<!doctype html><html lang="fr"><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f"<title>TickerLab · {escape(plan['symbol'])}</title><style>{CSS}</style><main>",
        f"<header><small>TICKERLAB &nbsp; / &nbsp; {source}</small>",
        f"<h1>{escape(plan['symbol'])} · {title}</h1>{verdict} · {unit}</header>",
        '<div class="grid">'
        + "".join(f"<article>{a}<strong>{v}</strong></article>" for a, v in cards)
        + "</div>",
        f"<section><h2>Résultat cumulé en {unit}</h2><b>● Sélection</b> &nbsp; "
        '<span style="color:#aa531b">● Coûts majorés</span> &nbsp; '
        '<span style="color:#657989">● Achat par fenêtre</span>'
        + plot(result["daily"])
        + "<p>La référence conserve la même quantité, avec sortie et réentrée à chaque fenêtre. "
        "Le drawdown repose sur les résultats par jour.</p></section>",
    ]
    if not final:
        stats = s["bootstrap"]
        html.append(
            f"<section><h2>Contrôles avant ouverture</h2>p ajustée = {stats['p_max']:.4f} "
            f" · seuil {plan['alpha']} · borne basse de la moyenne journalière "
            f"{fmt(stats['lower_mean_day'])} {unit} · {stats['series']} séries"
        )
        for label, ok in s["checks"].items():
            flag = "<b>OK</b>" if ok else '<b class="bad">ÉCHEC</b>'
            html.append(f"<div>{flag} &nbsp; {escape(label)}</div>")
        html.append(
            "<p>Le test compare la politique à zéro sur cette grille. Il ne couvre ni les "
            "recherches antérieures ni les autres tickers.</p></section>"
        )
        html.append(
            "<section><h2>Fenêtres hors échantillon</h2><table><tr><th>Période</th>"
            "<th>Règle</th><th>Trades</th><th>Net</th><th>Stress</th><th>Drawdown</th></tr>"
        )
        for w in result["folds"]:
            html.append(
                f"<tr><td>{w['test_first']} → {w['test_last']}</td>"
                f"<td>{escape(w['rule'])}</td><td>{w['trades']}</td><td>{fmt(w['net'])}</td>"
                f"<td>{fmt(w['stress_net'])}</td><td>{fmt(w['max_drawdown'])}</td></tr>"
            )
        html.append("</table></section>")
    html.append(
        f"<footer>Dernière règle calculée · {escape(s['rule'])}. "
        "Simulation historique à taille fixe. Aucun ordre envoyé.</footer></main></html>"
    )
    return "".join(html)


def export(path, result, desc):
    (path / "summary.json").write_text(
        json.dumps(result["summary"], ensure_ascii=False, allow_nan=False, indent=2),
        encoding="utf-8",
    )
    for name, rows in result.items():
        if name == "summary":
            continue
        keys = list(rows[0]) if rows else ["timestamp", "open", "change", "position", "cost"]
        with (path / f"{name}.csv").open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=keys)
            writer.writeheader()
            writer.writerows(rows)
    (path / "report.html").write_text(render(result, desc), encoding="utf-8")

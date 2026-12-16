"""Quality report v1 (DL-59): readable by a non-technical user, exportable.

Outputs, in the chosen folder:
- `rapport_qualite.html`: summary, detail per table, detection rate of the injected defects;
- `anomalies.csv`: every anomaly (opens in a spreadsheet);
- `synthese.json`: the figures of the summary.

    uv run python -m pipelines.quality_report --data synthetic_data/output/v1_defects
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from typing import Any

from pipelines.quality import BLOCKING, Anomaly, Dataset, detect_all

DEFAULT_OUT = Path("reports/qualite")
HTML_DETAIL_LIMIT = 50  # rows per table in the HTML; the CSV holds everything.

TABLES = {
    "supplier_invoices": "Factures fournisseurs",
    "purchase_orders": "Commandes d'achat",
    "purchase_order_lines": "Lignes de commande",
    "suppliers": "Fournisseurs",
    "employees": "Collaborateurs",
    "projects": "Projets",
    "time_entries": "Saisies de temps",
}
RULES = {
    "Q-DUP": ("Doublon", "La même donnée apparaît deux fois."),
    "Q-AMOUNT": ("Montants incohérents", "Le TTC ou le HT ne correspond pas au détail."),
    "Q-MISSING": ("Information manquante", "Un champ obligatoire est vide."),
    "Q-HOURS": ("Heures impossibles", "Durée hors de 0 à 24 h, ou différente des horaires."),
    "Q-ORPHAN": ("Référence inconnue", "Fournisseur, collaborateur ou projet introuvable."),
    "Q-NO-PO": ("Facture sans commande", "Aucune commande d'achat connue pour la facture."),
    "Q-PO-GAP": ("Écart avec la commande", "Le montant facturé diffère du montant commandé."),
}
# Injected defect -> rules expected to find it (docs/QUALITY_RULES.md).
EXPECTED_RULES = {
    "DUPLICATE": {"Q-DUP"},
    "AMOUNT_MISMATCH": {"Q-AMOUNT", "Q-PO-GAP"},
    "MISSING_FIELD": {"Q-MISSING"},
    "HOURS_OUT_OF_RANGE": {"Q-HOURS"},
    "UNKNOWN_SUPPLIER": {"Q-ORPHAN"},
    "UNKNOWN_EMPLOYEE": {"Q-ORPHAN"},
    "INVOICE_WITHOUT_PO": {"Q-NO-PO"},
}
DEFECT_LABELS = {
    "DUPLICATE": "Doublons",
    "AMOUNT_MISMATCH": "Montants faussés",
    "MISSING_FIELD": "Champs vidés",
    "HOURS_OUT_OF_RANGE": "Heures hors limites",
    "UNKNOWN_SUPPLIER": "Fournisseurs inconnus",
    "UNKNOWN_EMPLOYEE": "Collaborateurs inconnus",
    "INVOICE_WITHOUT_PO": "Factures sans commande",
}


# --- Figures ----------------------------------------------------------------------------


def detection_rates(
    anomalies: list[Anomaly], defects: list[dict[str, Any]]
) -> dict[str, dict[str, int]]:
    """Per injected defect type: how many were injected, how many an expected rule found."""
    found: dict[str, set[str]] = defaultdict(set)
    for a in anomalies:
        found[a.rule].add(a.record_id)
    rates: dict[str, dict[str, int]] = {}
    for defect in defects:
        kind = defect["defect_type"]
        rules = EXPECTED_RULES.get(kind, set())
        ids = {defect["record_id"]}
        if kind == "DUPLICATE":  # the copy or its original may be the one flagged
            ids.add(str(defect["original_value"]))
        hit = any(ids & found[rule] for rule in rules)
        entry = rates.setdefault(kind, {"injected": 0, "detected": 0})
        entry["injected"] += 1
        entry["detected"] += int(hit)
    return rates


def summarize(
    dataset: Dataset, anomalies: list[Anomaly], defects: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    tables = []
    for name, rows in dataset.items():
        mine = [a for a in anomalies if a.object == name]
        blocked = {a.record_id for a in mine if a.severity == BLOCKING}
        warned = {a.record_id for a in mine} - blocked
        tables.append(
            {
                "table": name,
                "label": TABLES.get(name, name),
                "records": len(rows),
                "blocked": len(blocked),
                "warned": len(warned),
                "clean": len(rows) - len(blocked) - len(warned),
                "by_rule": dict(Counter(a.rule for a in mine)),
            }
        )
    total = sum(t["records"] for t in tables)
    clean = sum(t["clean"] for t in tables)
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "records": total,
        "clean": clean,
        "clean_rate": round(100 * clean / total, 1) if total else 100.0,
        "blocked": sum(t["blocked"] for t in tables),
        "anomalies": len(anomalies),
        "by_rule": dict(Counter(a.rule for a in anomalies)),
        "tables": tables,
        "detection": detection_rates(anomalies, defects) if defects is not None else None,
    }


# --- Rendering --------------------------------------------------------------------------

CSS = """
body{font-family:system-ui,sans-serif;max-width:1000px;margin:2rem auto;padding:0 1rem;color:#1f2933}
h1{margin-bottom:.2rem}.muted{color:#616e7c}
.kpis{display:flex;gap:1rem;flex-wrap:wrap;margin:1.5rem 0}
.kpi{border:1px solid #d9e2ec;border-radius:8px;padding:.8rem 1.2rem;min-width:150px}
.kpi b{display:block;font-size:1.6rem}
table{border-collapse:collapse;width:100%;margin:.5rem 0 1.5rem}
th,td{border-bottom:1px solid #e4e7eb;padding:.4rem .6rem;text-align:left;vertical-align:top}
th{background:#f5f7fa}td.n{text-align:right;font-variant-numeric:tabular-nums}
.bad{color:#b42318;font-weight:600}.ok{color:#067647;font-weight:600}
"""


def _rate(detected: int, injected: int) -> str:
    return f"{100 * detected / injected:.0f} %" if injected else "–"


def render_html(summary: dict[str, Any], anomalies: list[Anomaly]) -> str:
    e = escape
    parts = [
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>Rapport de qualité des données</title><style>{CSS}</style></head><body>",
        "<h1>Rapport de qualité des données</h1>",
        f"<p class='muted'>Généré le {e(summary['generated_at'])} par DataLift.</p>",
        "<h2>Synthèse</h2><div class='kpis'>",
        f"<div class='kpi'><b>{summary['records']}</b>enregistrements contrôlés</div>",
        f"<div class='kpi'><b>{summary['clean_rate']} %</b>sans anomalie</div>",
        f"<div class='kpi'><b class='bad'>{summary['blocked']}</b>bloqués avant envoi</div>",
        f"<div class='kpi'><b>{summary['anomalies']}</b>anomalies au total</div></div>",
        (
            "<p>Un enregistrement <b>bloqué</b> n'est pas envoyé vers IFS tant qu'il n'est pas "
            "corrigé. Un <b>avertissement</b> n'empêche pas l'envoi.</p>"
        ),
        (
            "<h2>Anomalies par type</h2><table><tr><th>Type</th><th>Ce que cela veut dire</th>"
            "<th>Nombre</th></tr>"
        ),
    ]
    for rule, count in sorted(summary["by_rule"].items(), key=lambda kv: -kv[1]):
        label, meaning = RULES.get(rule, (rule, ""))
        parts.append(f"<tr><td>{e(label)}</td><td>{e(meaning)}</td><td class='n'>{count}</td></tr>")
    parts.append("</table>")

    if summary["detection"]:
        parts.append(
            "<h2>Contrôle du contrôle : défauts volontaires retrouvés</h2>"
            "<p>Des erreurs connues ont été glissées dans les données de test. Ce tableau montre "
            "la part que DataLift a retrouvée (objectif : au moins 90 %).</p>"
            "<table><tr><th>Défaut glissé</th><th>Glissés</th><th>Retrouvés</th><th>Taux</th></tr>"
        )
        for kind, figures in summary["detection"].items():
            injected, detected = figures["injected"], figures["detected"]
            ok = injected and detected / injected >= 0.9
            parts.append(
                f"<tr><td>{e(DEFECT_LABELS.get(kind, kind))}</td><td class='n'>{injected}</td>"
                f"<td class='n'>{detected}</td><td class='n {'ok' if ok else 'bad'}'>"
                f"{_rate(detected, injected)}</td></tr>"
            )
        parts.append("</table>")

    parts.append(
        "<h2>Détail par table</h2><table><tr><th>Table</th><th>Enregistrements</th>"
        "<th>Sans anomalie</th><th>Bloqués</th><th>Avertissements</th></tr>"
    )
    for t in summary["tables"]:
        parts.append(
            f"<tr><td>{e(t['label'])}</td><td class='n'>{t['records']}</td>"
            f"<td class='n'>{t['clean']}</td><td class='n'>{t['blocked']}</td>"
            f"<td class='n'>{t['warned']}</td></tr>"
        )
    parts.append("</table>")

    for t in summary["tables"]:
        mine = [a for a in anomalies if a.object == t["table"]]
        if not mine:
            continue
        shown = mine[:HTML_DETAIL_LIMIT]
        parts.append(
            f"<h3>{e(t['label'])} : {len(mine)} anomalies</h3><table><tr><th>Type</th>"
            "<th>Champ</th><th>Gravité</th><th>Explication</th><th>Identifiant</th></tr>"
        )
        for a in shown:
            gravity = "Bloquant" if a.severity == BLOCKING else "Avertissement"
            parts.append(
                f"<tr><td>{e(RULES.get(a.rule, (a.rule, ''))[0])}</td><td>{e(a.field)}</td>"
                f"<td>{gravity}</td><td>{e(a.detail)}</td><td class='muted'>"
                f"{e(a.record_id)}</td></tr>"
            )
        parts.append("</table>")
        if len(mine) > len(shown):
            parts.append(
                f"<p class='muted'>{len(shown)} premières anomalies sur {len(mine)} : la liste "
                "complète est dans <code>anomalies.csv</code>.</p>"
            )
    parts.append("</body></html>")
    return "\n".join(parts)


def write_csv(anomalies: list[Anomaly], path: Path) -> None:
    """Semicolon and UTF-8 BOM: opens directly in a French spreadsheet."""
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(
            ["table", "type", "regle", "champ", "gravite", "explication", "identifiant"]
        )
        for a in anomalies:
            writer.writerow(
                [
                    TABLES.get(a.object, a.object),
                    RULES.get(a.rule, (a.rule, ""))[0],
                    a.rule,
                    a.field,
                    "bloquant" if a.severity == BLOCKING else "avertissement",
                    a.detail,
                    a.record_id,
                ]
            )


def build(dataset: Dataset, out_dir: Path, defects: list[dict] | None = None) -> dict[str, Any]:
    anomalies = detect_all(dataset)
    summary = summarize(dataset, anomalies, defects)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "rapport_qualite.html").write_text(render_html(summary, anomalies), "utf-8")
    write_csv(anomalies, out_dir / "anomalies.csv")
    (out_dir / "synthese.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", "utf-8"
    )
    return summary


def load_folder(folder: Path) -> tuple[Dataset, list[dict] | None]:
    """Silver JSON files of a folder (one per table), plus ground_truth.json if present."""
    dataset = {
        p.stem: json.loads(p.read_text("utf-8"))
        for p in sorted(folder.glob("*.json"))
        if p.name != "ground_truth.json"
    }
    truth = folder / "ground_truth.json"
    defects = json.loads(truth.read_text("utf-8"))["defects"] if truth.exists() else None
    return dataset, defects


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Quality report v1 (HTML, CSV, JSON).")
    parser.add_argument("--data", type=Path, required=True, help="folder of silver JSON files")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    dataset, defects = load_folder(args.data)
    summary = build(dataset, args.out, defects)
    print(
        f"{summary['records']} enregistrements, {summary['anomalies']} anomalies, "
        f"{summary['blocked']} bloqués -> {args.out / 'rapport_qualite.html'}"
    )


if __name__ == "__main__":
    main()

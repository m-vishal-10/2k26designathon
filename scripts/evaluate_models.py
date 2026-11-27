"""Evaluate the seeded pipeline against synthetic ground truth.

Prints a summary and writes docs/evaluation_report.json + docs/evaluation_report.md.
All figures describe behaviour on SYNTHETIC data only.

Usage: python scripts/evaluate_models.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))


def pct(v):
    return "—" if v is None else f"{v * 100:.1f}%"


def main() -> int:
    import logging
    logging.disable(logging.WARNING)
    from app.database import SessionLocal, init_db
    from app.services.analytics import evaluation

    init_db()
    with SessionLocal() as db:
        ev = evaluation(db)
    if not ev.get("available"):
        print(ev.get("message"))
        return 1
    ev["generated_at"] = datetime.now(timezone.utc).isoformat()
    out_json = ROOT / "docs" / "evaluation_report.json"
    out_json.write_text(json.dumps(ev, indent=2))

    cm = ev["confusion_matrix"]
    lines = [
        "# SENTINEL — synthetic evaluation report", "",
        f"> {ev['disclaimer']}", "",
        f"Generated {ev['generated_at']} from {ev['labelled_sessions']} labelled sessions "
        f"({ev['genuine']} genuine, {ev['fraud']} fraud).", "",
        f"**Positive class:** {ev['positive_definition']}.", "",
        "| Metric | Value |", "|---|---:|",
        f"| Accuracy | {pct(ev['accuracy'])} |", f"| Precision | {pct(ev['precision'])} |",
        f"| Recall | {pct(ev['recall'])} |", f"| F1 | {ev['f1']:.3f} |",
        f"| False positive rate | {pct(ev['false_positive_rate'])} |",
        f"| False negative rate | {pct(ev['false_negative_rate'])} |",
        f"| False rejection rate (genuine → rejection candidate) | {pct(ev['false_rejection_rate'])} |",
        f"| Genuine auto-approval rate | {pct(ev['genuine_auto_approval_rate'])} |",
        f"| Retroactive cluster escalations | {ev['retroactive_escalations']} |", "",
        "## Confusion matrix", "", "| | Predicted not flagged | Predicted flagged |", "|---|---:|---:|",
        f"| Actual genuine | {cm['tn']} | {cm['fp']} |", f"| Actual fraud | {cm['fn']} | {cm['tp']} |", "",
        "## Detection by fraud type", "", "| Type | Flagged | Recall | Decisions |", "|---|---:|---:|---|",
    ]
    for t in ev["by_fraud_type"]:
        lines.append(f"| {t['type']} | {t['flagged']}/{t['total']} | {pct(t['recall'])} | "
                     + ", ".join(f"{k}: {v}" for k, v in t["decisions"].items()) + " |")
    lines += ["", "## Agent-level performance", "",
              "| Agent | Targets | ROC AUC | Precision@50 | Recall@50 | FPR@50 | Avg time |", "|---|---|---:|---:|---:|---:|---:|"]
    for a in ev["agents"]:
        auc = "—" if a["roc_auc"] is None else f"{a['roc_auc']:.3f}"
        lines.append(f"| {a['label']} | {', '.join(a['target_fraud_types'])} | {auc} | {pct(a['precision_at_50'])} | "
                     f"{pct(a['recall_at_50'])} | {pct(a['false_positive_rate_at_50'])} | {a['avg_time_ms']:.0f} ms |")
    (ROOT / "docs" / "evaluation_report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())

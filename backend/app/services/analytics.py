"""Dashboard metrics and evaluation against synthetic ground truth."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta

import numpy as np
from sklearn.metrics import confusion_matrix, roc_auc_score
from sqlalchemy.orm import Session

from app.models import AgentResultRecord, OnboardingSession, utcnow
from app.orchestrator.fusion import AGENT_LABELS
from app.orchestrator.policy import DECISION_LABELS
from app.services.serializers import session_summary

FLAGGED = {"live_verification", "human_review", "reject"}
AGENT_TARGETS = {  # fraud types each agent is designed to catch
    "liveness_agent": {"replay_attack", "face_swap"},
    "document_agent": {"document_tampering"},
    "identity_agent": {"face_mismatch", "document_tampering", "face_swap"},
    "device_agent": {"fraud_ring", "document_reuse"},
    "graph_agent": {"fraud_ring", "document_reuse"},
}
DISCLAIMER = ("Metrics are computed on SENTINEL's synthetic evaluation dataset with planted ground-truth labels. "
              "They describe behaviour on synthetic data only and are not estimates of real-world performance.")


def _flagged(s: OnboardingSession) -> bool:
    return s.decision in FLAGGED or bool((s.trace or {}).get("retroactive_escalation"))


def _rate(n: float, d: float) -> float | None:
    return round(n / d, 4) if d else None


def evaluation(db: Session) -> dict:
    sessions = (db.query(OnboardingSession).filter(OnboardingSession.ground_truth_label.isnot(None))
                .filter(OnboardingSession.decision.isnot(None)).all())
    if not sessions:
        return {"available": False, "disclaimer": DISCLAIMER, "message": "No labelled synthetic sessions; run the seeder"}
    y_true = np.array([1 if s.ground_truth_label == "fraud" else 0 for s in sessions])
    y_pred = np.array([1 if _flagged(s) else 0 for s in sessions])
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    genuine = [s for s in sessions if s.ground_truth_label == "genuine"]
    fraud = [s for s in sessions if s.ground_truth_label == "fraud"]
    precision = _rate(tp, tp + fp)
    recall = _rate(tp, tp + fn)
    f1 = round(2 * precision * recall / (precision + recall), 4) if precision and recall else 0.0
    by_type = defaultdict(lambda: {"total": 0, "flagged": 0, "decisions": Counter()})
    for s in fraud:
        t = by_type[s.ground_truth_type or "fraud"]
        t["total"] += 1
        t["flagged"] += _flagged(s)
        t["decisions"][s.decision] += 1
    decision_matrix = defaultdict(Counter)
    for s in sessions:
        decision_matrix[s.ground_truth_type or s.ground_truth_label][s.decision] += 1

    # agent-level performance on the initial-phase results
    ids = [s.id for s in sessions]
    label_of = {s.id: s for s in sessions}
    agent_perf = []
    recs = db.query(AgentResultRecord).filter(AgentResultRecord.session_id.in_(ids),
                                              AgentResultRecord.phase == "initial").all()
    by_agent = defaultdict(list)
    for r in recs:
        by_agent[r.agent_name].append(r)
    for name, rows in by_agent.items():
        targets = AGENT_TARGETS.get(name, set())
        scored = [r for r in rows if r.status not in ("unavailable", "error", "skipped")]
        relevant = [r for r in rows if label_of[r.session_id].ground_truth_label == "genuine"
                    or label_of[r.session_id].ground_truth_type in targets]
        yt = np.array([1 if label_of[r.session_id].ground_truth_type in targets else 0 for r in relevant])
        ys = np.array([r.risk_score if r.status not in ("unavailable", "error") else 0 for r in relevant])
        auc = float(roc_auc_score(yt, ys)) if len(set(yt)) == 2 else None
        hits = ys >= 50
        tp_a = int(np.sum(hits & (yt == 1)))
        agent_perf.append({
            "agent": name, "label": AGENT_LABELS.get(name, name), "target_fraud_types": sorted(targets),
            "runs": len(rows), "available_rate": _rate(len(scored), len(rows)),
            "skipped": sum(r.status == "skipped" for r in rows),
            "avg_time_ms": round(float(np.mean([r.execution_time_ms for r in rows])), 1),
            "roc_auc": round(auc, 3) if auc is not None else None,
            "precision_at_50": _rate(tp_a, int(hits.sum())), "recall_at_50": _rate(tp_a, int(np.sum(yt == 1))),
            "false_positive_rate_at_50": _rate(int(np.sum(hits & (yt == 0))), int(np.sum(yt == 0))),
        })
    agent_perf.sort(key=lambda a: list(AGENT_LABELS).index(a["agent"]) if a["agent"] in AGENT_LABELS else 99)
    return {
        "available": True, "disclaimer": DISCLAIMER, "dataset": "synthetic", "labelled_sessions": len(sessions),
        "genuine": len(genuine), "fraud": len(fraud),
        "positive_definition": "Automated decision is live verification, human review or rejection candidate, "
                               "or the session was retroactively escalated by link analysis",
        "retroactive_escalations": sum(1 for s in sessions if (s.trace or {}).get("retroactive_escalation")),
        "confusion_matrix": {"tp": int(tp), "fp": int(fp), "tn": int(tn), "fn": int(fn)},
        "accuracy": _rate(tp + tn, len(sessions)), "precision": precision, "recall": recall, "f1": f1,
        "false_positive_rate": _rate(fp, fp + tn), "false_negative_rate": _rate(fn, fn + tp),
        "false_rejection_rate": _rate(sum(s.decision == "reject" for s in genuine), len(genuine)),
        "genuine_auto_approval_rate": _rate(sum(s.decision == "approve" for s in genuine), len(genuine)),
        "genuine_friction_rate": _rate(sum(s.decision != "approve" for s in genuine), len(genuine)),
        "by_fraud_type": [{"type": k, "total": v["total"], "flagged": v["flagged"], "recall": _rate(v["flagged"], v["total"]),
                           "decisions": dict(v["decisions"])} for k, v in sorted(by_type.items())],
        "decision_matrix": {k: dict(v) for k, v in decision_matrix.items()},
        "agents": agent_perf,
    }


def dashboard(db: Session) -> dict:
    sessions = db.query(OnboardingSession).filter(OnboardingSession.decision.isnot(None)).all()
    total_all = db.query(OnboardingSession).count()
    decisions = Counter(s.decision for s in sessions)
    review = Counter(s.review_status for s in sessions)
    times = [s.verification_ms for s in sessions if s.verification_ms]
    hist = [0] * 10
    for s in sessions:
        hist[min(9, int((s.risk_score or 0) // 10))] += 1
    now = utcnow()
    days = defaultdict(Counter)
    for s in sessions:
        if now - s.created_at <= timedelta(days=30):
            days[s.created_at.date().isoformat()][s.decision] += 1
    trend = []
    for i in range(29, -1, -1):
        d = (now - timedelta(days=i)).date().isoformat()
        c = days.get(d, Counter())
        trend.append({"date": d, "total": sum(c.values()), **{k: c.get(k, 0) for k in DECISION_LABELS}})
    agent_rows = db.query(AgentResultRecord).all()
    agent_stats = defaultdict(lambda: {"runs": 0, "time": [], "flagged": 0, "unavailable": 0, "skipped": 0})
    for r in agent_rows:
        a = agent_stats[r.agent_name]
        a["runs"] += 1
        a["time"].append(r.execution_time_ms)
        a["flagged"] += r.risk_score >= 50
        a["unavailable"] += r.status in ("unavailable", "error")
        a["skipped"] += r.status == "skipped"
    agents = [{"agent": k, "label": AGENT_LABELS.get(k, k), "runs": v["runs"],
               "avg_time_ms": round(float(np.mean(v["time"])), 1) if v["time"] else 0,
               "flag_rate": _rate(v["flagged"], v["runs"]), "unavailable": v["unavailable"], "skipped": v["skipped"]}
              for k, v in agent_stats.items()]
    agents.sort(key=lambda a: list(AGENT_LABELS).index(a["agent"]) if a["agent"] in AGENT_LABELS else 99)
    suspicious = sorted([s for s in sessions if (s.risk_score or 0) >= 45], key=lambda s: s.created_at, reverse=True)[:8]
    ev = evaluation(db)
    return {
        "totals": {
            "sessions": total_all, "decided": len(sessions), "approved": review.get("approved", 0),
            "under_review": review.get("pending_review", 0) + review.get("live_verification", 0),
            "recapture": review.get("recapture_requested", 0), "rejected": review.get("rejected", 0),
            "high_risk": sum(1 for s in sessions if (s.risk_score or 0) >= 65),
            "avg_verification_ms": round(float(np.mean(times)), 0) if times else None,
            "live_sessions": sum(1 for s in sessions if s.source == "live"),
        },
        "decision_distribution": [{"decision": k, "label": v, "count": decisions.get(k, 0)} for k, v in DECISION_LABELS.items()],
        "risk_distribution": [{"bucket": f"{i * 10}-{i * 10 + 9}", "count": c} for i, c in enumerate(hist)],
        "trend": trend, "agents": agents, "recent_suspicious": [session_summary(s) for s in suspicious],
        "fraud_metrics": {k: ev.get(k) for k in ("recall", "precision", "false_rejection_rate", "genuine_friction_rate",
                                                 "f1", "available", "disclaimer")},
    }

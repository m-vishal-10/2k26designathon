# SENTINEL — synthetic evaluation report

> Metrics are computed on SENTINEL's synthetic evaluation dataset with planted ground-truth labels. They describe behaviour on synthetic data only and are not estimates of real-world performance.

Generated 2026-11-27T17:17:05.266793+00:00 from 204 labelled sessions (125 genuine, 79 fraud).

**Positive class:** Automated decision is live verification, human review or rejection candidate, or the session was retroactively escalated by link analysis.

| Metric | Value |
|---|---:|
| Accuracy | 98.0% |
| Precision | 97.5% |
| Recall | 97.5% |
| F1 | 0.975 |
| False positive rate | 1.6% |
| False negative rate | 2.5% |
| False rejection rate (genuine → rejection candidate) | 0.0% |
| Genuine auto-approval rate | 92.0% |
| Retroactive cluster escalations | 6 |

## Confusion matrix

| | Predicted not flagged | Predicted flagged |
|---|---:|---:|
| Actual genuine | 123 | 2 |
| Actual fraud | 2 | 77 |

## Detection by fraud type

| Type | Flagged | Recall | Decisions |
|---|---:|---:|---|
| document_reuse | 5/5 | 100.0% | human_review: 5 |
| document_tampering | 19/19 | 100.0% | human_review: 17, reject: 2 |
| face_mismatch | 10/10 | 100.0% | human_review: 9, live_verification: 1 |
| face_swap | 6/8 | 75.0% | approve: 2, live_verification: 5, human_review: 1 |
| fraud_ring | 22/22 | 100.0% | approve: 6, human_review: 14, live_verification: 2 |
| replay_attack | 15/15 | 100.0% | live_verification: 15 |

## Agent-level performance

| Agent | Targets | ROC AUC | Precision@50 | Recall@50 | FPR@50 | Avg time |
|---|---|---:|---:|---:|---:|---:|
| Liveness & deepfake | face_swap, replay_attack | 0.953 | 95.0% | 82.6% | 0.8% | 213 ms |
| Document forensics | document_tampering | 1.000 | 100.0% | 100.0% | 0.0% | 1670 ms |
| Identity cross-check | document_tampering, face_mismatch, face_swap | 0.852 | 75.0% | 64.9% | 6.4% | 45 ms |
| Device & velocity | document_reuse, fraud_ring | 0.926 | 100.0% | 77.8% | 0.0% | 19 ms |
| Identity graph | document_reuse, fraud_ring | 0.812 | 100.0% | 48.1% | 0.0% | 9 ms |

"""Load synthetic applications (and demo scenarios) through the real agent pipeline.

Each application is created as a session with its original timestamp, its
evidence is validated/stored exactly like an upload, and the orchestrator runs
synchronously. Results therefore come from the actual agents, not from labels.

Usage: python scripts/seed_database.py [--reset] [--limit N] [--no-demo]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="drop and recreate the database first")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-demo", action="store_true")
    args = ap.parse_args()

    import logging
    logging.basicConfig(level=logging.WARNING)
    import shutil

    from app.config import get_settings
    from app.database import SessionLocal, init_db, reset_db
    from app.models import utcnow
    from app.orchestrator.engine import Orchestrator
    from app.schemas.api import OnboardingCreate
    from app.services.storage import store_upload
    from app.services.verification import create_session

    if args.reset:
        reset_db()
        shutil.rmtree(get_settings().upload_dir, ignore_errors=True)
        get_settings().upload_dir.mkdir(parents=True, exist_ok=True)
    init_db()

    manifest_path = ROOT / "backend" / "data" / "synthetic" / "manifest.json"
    if not manifest_path.exists():
        print("No synthetic manifest found. Run scripts/generate_synthetic_data.py first.")
        return 1
    apps = json.loads(manifest_path.read_text())["applications"]
    if args.limit:
        apps = apps[: args.limit]
    # shift timestamps so the newest synthetic application is ~1 hour old
    stamps = [datetime.fromisoformat(a["created_at"]) for a in apps]
    shift = (utcnow() - timedelta(hours=1)) - max(stamps)
    base_dir = manifest_path.parent

    def ingest(app: dict, files_dir: Path, scenario: str | None, ground_truth: tuple[str, str], created_at: datetime):
        db = SessionLocal()
        try:
            payload = OnboardingCreate.model_validate({"applicant": app["applicant"], "device": app["device"]})
            s = create_session(db, payload, source="synthetic", created_at=created_at, scenario=scenario,
                               ground_truth=ground_truth)
            kinds = {"document": "id_document", "selfie": "selfie", "video": "video"}
            for key, kind in kinds.items():
                if key in app["files"]:
                    store_upload(db, s.id, kind, (files_dir / app["files"][key]).read_bytes())
            s.status = "evidence_uploaded"
            db.commit()
            Orchestrator(db, s.id).run()
            return s.id, s.decision, s.risk_score
        finally:
            db.close()

    t0 = time.time()
    for i, app in enumerate(apps, 1):
        created = datetime.fromisoformat(app["created_at"]) + shift
        sid, decision, score = ingest(app, base_dir, None, (app["label"], app["fraud_type"]), created)
        print(f"[{i:3d}/{len(apps)}] {app['fraud_type']:20s} -> {decision:18s} {score:5.1f}  {sid}", flush=True)

    if not args.no_demo:
        demo_path = ROOT / "backend" / "data" / "demo" / "scenarios.json"
        if demo_path.exists():
            for j, sc in enumerate(json.loads(demo_path.read_text())["scenarios"]):
                gt = (sc["ground_truth"]["label"], sc["ground_truth"]["type"])
                sid, decision, score = ingest(sc, demo_path.parent, sc["id"], gt, utcnow() - timedelta(minutes=40 - j * 5))
                status = "✓" if decision == sc["expected"] else "≠"
                print(f"[demo {sc['id']}] {sc['title']:30s} -> {decision:18s} {score:5.1f} expected {sc['expected']} {status}")
        else:
            print("Demo scenarios not generated (run scripts/generate_demo_cases.py)")
    print(f"Seeded in {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())

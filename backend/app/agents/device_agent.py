"""Device, network and velocity agent (synthetic device metadata only)."""
from __future__ import annotations

from collections import defaultdict
import re
from datetime import timedelta

from rapidfuzz import fuzz

from app.agents.base import AgentContext, AgentInputError, BaseAgent, clamp, ramp
from app.models import Applicant, DeviceRecord, OnboardingSession
from app.schemas.agent import AgentResult, EvidenceItem, status_from_risk


def _norm(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z ]", " ", (name or "").upper())).strip()


def _subnet(ip: str) -> str:
    parts = ip.split(".")
    return ".".join(parts[:3]) if len(parts) == 4 else ip.rsplit(":", 1)[0]


class DeviceAgent(BaseAgent):
    name = "device_agent"
    version = "1.1.0"
    description = "Detects device/IP/phone/email reuse and application velocity bursts"

    def analyse(self, ctx: AgentContext) -> AgentResult:
        if not ctx.device_id or not ctx.ip_address:
            raise AgentInputError("Device ID and IP address are required for device analysis")
        db = ctx.db
        me = ctx.applicant
        now = ctx.submitted_at

        prior = (db.query(DeviceRecord, OnboardingSession, Applicant)
                 .join(OnboardingSession, DeviceRecord.session_id == OnboardingSession.id)
                 .join(Applicant, OnboardingSession.applicant_id == Applicant.id)
                 .filter(OnboardingSession.id != ctx.session_id)
                 .filter(OnboardingSession.created_at <= now)
                 .all())

        related: dict[str, dict] = {}
        shared = defaultdict(set)  # identifier type -> applicant ids

        my_name = _norm(me.full_name)

        def same_identity(app: Applicant) -> bool:
            # Re-applications by the same person are not cross-identity reuse.
            return app.id == me.applicant_id or (
                app.document_number_hash == me.document_number_hash
                and fuzz.token_sort_ratio(_norm(app.full_name), my_name) >= 85)

        def link(app: Applicant, via: str, session_id: str, display: str) -> None:
            if same_identity(app):
                return
            entry = related.setdefault(app.id, {"applicant_id": app.id, "name": app.full_name,
                                                "session_id": session_id, "shared": []})
            if via not in [s["type"] for s in entry["shared"]]:
                entry["shared"].append({"type": via, "identifier": display})
            shared[via].add(app.id)

        dev_1h = ip_1h = dev_24h = ip_24h = subnet_10m = 0
        for rec, sess, app in prior:
            if same_identity(app):
                continue
            dt = now - sess.created_at
            if rec.device_id == ctx.device_id:
                link(app, "device", sess.id, ctx.device_id)
                dev_24h += dt <= timedelta(hours=24)
                dev_1h += dt <= timedelta(hours=1)
            if rec.ip_address == ctx.ip_address:
                link(app, "ip", sess.id, ctx.ip_address)
                ip_24h += dt <= timedelta(hours=24)
                ip_1h += dt <= timedelta(hours=1)
            if _subnet(rec.ip_address) == _subnet(ctx.ip_address) and dt <= timedelta(minutes=10):
                subnet_10m += 1
        seen_apps = {app.id: (app, sess.id) for _, sess, app in prior}
        for app, sid in seen_apps.values():
            if same_identity(app):
                continue
            if app.phone_hash == self._phone_hash(ctx):
                link(app, "phone", sid, "phone ••" + me.phone[-4:])
            if app.email_hash == self._email_hash(ctx):
                link(app, "email", sid, me.email.split("@")[0][:2] + "•••@" + me.email.split("@")[-1])
            if app.document_number_hash == me.document_number_hash:
                link(app, "document", sid, me.document_number_masked)

        n_dev, n_ip = len(shared["device"]), len(shared["ip"])
        n_phone, n_email, n_doc = len(shared["phone"]), len(shared["email"]), len(shared["document"])
        device_risk = ramp(n_dev, 0, 3)
        network_risk = clamp(ramp(n_ip, 1, 6) * 0.8 + ramp(subnet_10m, 2, 8) * 0.2)
        velocity_risk = clamp(max(ramp(dev_1h + ip_1h, 1, 6), ramp(dev_24h + ip_24h, 3, 12) * 0.8))
        reuse_risk = max(ramp(n_phone, 0, 2) * 0.75, ramp(n_email, 0, 2) * 0.7, 90.0 if n_doc else 0.0)

        evidence = [
            EvidenceItem(signal="device_reuse", kind="rule", risk=device_risk, value=n_dev,
                         description=f"Device used by {n_dev} other applicant(s)" if n_dev else "Device not seen before"),
            EvidenceItem(signal="ip_reuse", kind="rule", risk=network_risk, value=n_ip,
                         description=f"IP shared with {n_ip} other applicant(s); {subnet_10m} applications from the same /24 in 10 min"
                         if n_ip or subnet_10m else "IP address not shared with other applicants"),
            EvidenceItem(signal="velocity", kind="rule", risk=velocity_risk,
                         value={"device_1h": dev_1h, "ip_1h": ip_1h, "device_24h": dev_24h, "ip_24h": ip_24h},
                         description=f"{dev_1h + ip_1h} application(s) from this device/IP in the last hour"
                         if dev_1h + ip_1h else "No recent application burst from this device/IP"),
            EvidenceItem(signal="identifier_reuse", kind="rule", risk=reuse_risk,
                         value={"phone": n_phone, "email": n_email, "document": n_doc},
                         description=("Phone/email/document number already used by a different applicant"
                                      if (n_phone or n_email or n_doc) else "Phone, email and document number are unique")),
        ]
        p_clean = 1.0
        for r, rel in ((device_risk, 0.85), (network_risk, 0.6), (velocity_risk, 0.7), (reuse_risk, 0.9)):
            p_clean *= 1 - r / 100 * rel
        risk = clamp((1 - p_clean) * 100)
        reasons = []
        if n_dev:
            reasons.append(f"Same device ID used by {n_dev} other applicant(s)")
        if n_ip >= 2:
            reasons.append(f"Same IP address used by {n_ip} other applicant(s)")
        if dev_1h + ip_1h >= 2:
            reasons.append(f"Application burst: {dev_1h + ip_1h} applications from this device/IP within one hour")
        if n_phone or n_email:
            reasons.append("Contact details reused across different identities")
        if n_doc:
            reasons.append("Document number already submitted by a different applicant")
        if not reasons:
            reasons.append("No device, network or velocity anomalies")
        return AgentResult(
            agent_name=self.name, risk_score=risk, confidence=0.8, status=status_from_risk(risk, 0.8),
            evidence=evidence, reasons=reasons, model_version=self.model_version(),
            details={"device_risk": round(device_risk, 1), "network_risk": round(network_risk, 1),
                     "velocity_risk": round(velocity_risk, 1), "identifier_reuse_risk": round(reuse_risk, 1),
                     "related_applicants": list(related.values())[:25], "related_count": len(related),
                     "shared_counts": {"device": n_dev, "ip": n_ip, "phone": n_phone, "email": n_email, "document": n_doc},
                     "data_source": "synthetic device/network metadata supplied with the session"},
        )

    @staticmethod
    def _phone_hash(ctx: AgentContext) -> str:
        from app.utils.identifiers import hash_identifier, normalise_phone
        return hash_identifier("phone", normalise_phone(ctx.applicant.phone))

    @staticmethod
    def _email_hash(ctx: AgentContext) -> str:
        from app.utils.identifiers import hash_identifier
        return hash_identifier("email", ctx.applicant.email.lower())

"""Identity graph construction (NetworkX) shared by the graph agent and API."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime

import networkx as nx
from sqlalchemy.orm import Session

from app.models import Applicant, DeviceRecord, OnboardingSession
from app.utils.identifiers import mask_email, mask_phone

FLAGGED_DECISIONS = {"human_review", "reject"}
FLAGGED_REVIEW = {"rejected"}


def is_flagged(sess: OnboardingSession) -> bool:
    if sess.review_status == "approved":
        return False
    return (sess.decision in FLAGGED_DECISIONS or sess.review_status in FLAGGED_REVIEW
            or (sess.risk_score or 0) >= 65)


def identity_key(app: Applicant) -> str:
    """Repeat applications by the same person (same document + name) collapse into one identity node."""
    name = re.sub(r"[^A-Z]", "", (app.full_name or "").upper())
    return f"{app.document_number_hash[:20]}:{name}"


def applicant_node(app: Applicant) -> str:
    return f"applicant:{identity_key(app)}"


def build_graph(db: Session, until: datetime | None = None, exclude_session: str | None = None) -> nx.Graph:
    q = (db.query(OnboardingSession, Applicant, DeviceRecord)
         .join(Applicant, OnboardingSession.applicant_id == Applicant.id)
         .outerjoin(DeviceRecord, DeviceRecord.session_id == OnboardingSession.id)
         .order_by(OnboardingSession.created_at))
    if until is not None:
        q = q.filter(OnboardingSession.created_at <= until)
    g = nx.Graph()
    for sess, app, dev in q.all():
        a = applicant_node(app)
        flagged = sess.id != exclude_session and is_flagged(sess)
        attrs = dict(type="applicant", label=app.full_name, applicant_id=app.id, session_id=sess.id,
                     risk=sess.risk_score, decision=sess.decision, review_status=sess.review_status,
                     created_at=sess.created_at.isoformat(), source=sess.source, ground_truth=sess.ground_truth_label)
        if a not in g:
            g.add_node(a, flagged=flagged, sessions=[sess.id], **attrs)
        else:
            node = g.nodes[a]
            node["flagged"] = node["flagged"] or flagged
            node["sessions"].append(sess.id)
            if sess.id != exclude_session:  # latest session represents the identity
                node.update(attrs)
        idents = [
            ("phone", app.phone_hash, mask_phone(app.phone)),
            ("email", app.email_hash, mask_email(app.email)),
            ("document", app.document_number_hash, app.document_number_masked),
        ]
        if dev is not None:
            idents += [("device", dev.device_id, dev.device_id), ("ip", dev.ip_address, dev.ip_address)]
        for kind, key, label in idents:
            node = f"{kind}:{key}"
            if node not in g:
                g.add_node(node, type=kind, label=label)
            g.add_edge(a, node, relation=kind)
    return g


def shared_subgraph(g: nx.Graph) -> nx.Graph:
    """Keep applicants and only identifiers shared by 2+ applicants."""
    keep = [n for n, d in g.nodes(data=True) if d["type"] == "applicant" or g.degree(n) >= 2]
    return g.subgraph(keep).copy()


def cluster_id(members: list[str]) -> str:
    return "CL-" + hashlib.sha1("|".join(sorted(members)).encode()).hexdigest()[:8].upper()


def cluster_summary(g: nx.Graph, component: set[str]) -> dict:
    apps = [n for n in component if g.nodes[n]["type"] == "applicant"]
    idents = [n for n in component if g.nodes[n]["type"] != "applicant"]
    flagged = [n for n in apps if g.nodes[n].get("flagged")]
    hub_degrees = {n: g.degree(n) for n in idents}
    types = sorted({g.nodes[n]["type"] for n in idents})
    from app.agents.base import ramp  # local import to avoid cycle
    size_risk = ramp(len(apps), 2, 7)
    flag_risk = ramp(len(flagged), 0, 3)
    hub_risk = ramp(max(hub_degrees.values(), default=0), 2, 6)
    diversity = ramp(len(types), 1, 3)
    p = 1.0
    for r, rel in ((size_risk, 0.7), (flag_risk, 0.8), (hub_risk, 0.6), (diversity, 0.4)):
        p *= 1 - r / 100 * rel
    risk = (1 - p) * 100 if len(apps) > 1 else 0.0
    return {
        "cluster_id": cluster_id([g.nodes[n]["applicant_id"] for n in apps]),
        "size": len(apps), "applicants": [g.nodes[n]["applicant_id"] for n in apps],
        "flagged_count": len(flagged), "shared_identifier_types": types,
        "hub_identifiers": sorted(((g.nodes[n]["type"], g.nodes[n]["label"], d) for n, d in hub_degrees.items()),
                                  key=lambda x: -x[2])[:6],
        "risk": round(risk, 1),
        "components": {"size": round(size_risk, 1), "flagged": round(flag_risk, 1),
                       "hubs": round(hub_risk, 1), "identifier_diversity": round(diversity, 1)},
    }


def graph_payload(db: Session, min_cluster_size: int = 2, include_singletons: bool = False) -> dict:
    g = shared_subgraph(build_graph(db))
    clusters = []
    node_cluster: dict[str, str] = {}
    for comp in nx.connected_components(g):
        apps = [n for n in comp if g.nodes[n]["type"] == "applicant"]
        if len(apps) < min_cluster_size and not include_singletons:
            continue
        summary = cluster_summary(g, comp)
        clusters.append(summary)
        for n in comp:
            node_cluster[n] = summary["cluster_id"]
    clusters.sort(key=lambda c: (-c["risk"], -c["size"]))
    nodes, edges = [], []
    for n, d in g.nodes(data=True):
        if n not in node_cluster:
            continue
        nodes.append({"id": n, "cluster_id": node_cluster[n], "degree": g.degree(n),
                      **d})
    for u, v, d in g.edges(data=True):
        if u in node_cluster and v in node_cluster:
            edges.append({"source": u, "target": v, "relation": d.get("relation")})
    return {"nodes": nodes, "edges": edges, "clusters": clusters,
            "stats": {"clusters": len(clusters), "suspicious_clusters": sum(c["risk"] >= 50 for c in clusters),
                      "applicants_in_clusters": sum(c["size"] for c in clusters)}}

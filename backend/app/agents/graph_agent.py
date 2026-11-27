"""Synthetic identity graph agent: finds rings of linked applications."""
from __future__ import annotations

import networkx as nx

from app.agents.base import AgentContext, BaseAgent
from app.schemas.agent import AgentResult, EvidenceItem, status_from_risk
from app.models import Applicant
from app.services.graph_service import applicant_node, build_graph, cluster_summary, shared_subgraph


class GraphAgent(BaseAgent):
    name = "graph_agent"
    version = "1.0.0"
    description = "NetworkX link analysis over applicants and shared identifiers"

    def model_version(self) -> str:
        return f"{self.name}@{self.version}|networkx-{nx.__version__}"

    def analyse(self, ctx: AgentContext) -> AgentResult:
        g = shared_subgraph(build_graph(ctx.db, until=ctx.submitted_at, exclude_session=ctx.session_id))
        me = applicant_node(ctx.db.get(Applicant, ctx.applicant.applicant_id))
        if me not in g:
            return AgentResult(agent_name=self.name, risk_score=0, confidence=0.7, status="clear",
                               reasons=["Applicant has no recorded identifiers yet"], model_version=self.model_version(),
                               evidence=[EvidenceItem(signal="cluster", kind="rule", risk=0,
                                                      description="Not linked to any other application")])
        comp = nx.node_connected_component(g, me)
        summary = cluster_summary(g, comp)
        others = [n for n in comp if g.nodes[n]["type"] == "applicant" and n != me]
        risk = summary["risk"]
        direct = []
        for ident in g.neighbors(me):
            for nb in g.neighbors(ident):
                if nb != me:
                    nd = g.nodes[nb]
                    direct.append({"applicant_id": nd["applicant_id"], "name": nd["label"], "via": g.nodes[ident]["type"],
                                   "identifier": g.nodes[ident]["label"], "flagged": nd.get("flagged", False),
                                   "session_id": nd.get("session_id")})
        flagged_direct = [d for d in direct if d["flagged"]]
        evidence = [
            EvidenceItem(signal="cluster_size", kind="rule", risk=summary["components"]["size"], value=summary["size"],
                         description=f"Applicant belongs to cluster {summary['cluster_id']} with {summary['size']} applicant(s)"
                         if others else "Applicant is not linked to other applications"),
            EvidenceItem(signal="flagged_neighbours", kind="rule", risk=summary["components"]["flagged"],
                         value=summary["flagged_count"],
                         description=f"{summary['flagged_count']} previously flagged applicant(s) in the same cluster"
                         if summary["flagged_count"] else "No previously flagged applicants in the cluster"),
            EvidenceItem(signal="hub_identifiers", kind="rule", risk=summary["components"]["hubs"],
                         value=[{"type": t, "identifier": l, "degree": d} for t, l, d in summary["hub_identifiers"]],
                         description="Highly connected identifiers: " + ", ".join(
                             f"{t} ({d} links)" for t, _, d in summary["hub_identifiers"][:3])
                         if summary["hub_identifiers"] else "No highly connected identifiers"),
        ]
        reasons = []
        if len(others) >= 2:
            reasons.append(f"Linked to {len(others)} other applications through shared "
                           f"{', '.join(summary['shared_identifier_types'])}")
        elif others:
            reasons.append("Linked to one other application through a shared identifier")
        if flagged_direct:
            reasons.append(f"Directly linked to {len(flagged_direct)} previously flagged applicant(s)")
        if not reasons:
            reasons.append("No suspicious identity relationships found")
        return AgentResult(
            agent_name=self.name, risk_score=risk, confidence=0.8, status=status_from_risk(risk, 0.8),
            evidence=evidence, reasons=reasons, model_version=self.model_version(),
            details={"cluster": {**summary, "hub_identifiers": [
                {"type": t, "identifier": l, "degree": d} for t, l, d in summary["hub_identifiers"]]},
                "related_applicants": direct[:30], "graph_risk_contribution": round(risk, 1)},
        )

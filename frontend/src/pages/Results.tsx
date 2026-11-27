import { Link, useParams } from "react-router-dom";
import { ArrowUpRight, ClipboardList, Fingerprint, GitBranch, ListTree, Network, ScanSearch, Users } from "lucide-react";
import { api } from "@/services/api";
import { useApi } from "@/hooks/useApi";
import { Badge, Button, Card, CardBody, CardHeader, EmptyState, ErrorBanner, Skeleton } from "@/components/ui";
import {
  AGENT_ICONS,
  AgentResultCard,
  ContributionChart,
  DecisionBadge,
  EvidenceImage,
  ExecutionTimeline,
  ExplanationPanel,
  FieldComparison,
  MetaRow,
  ReviewBadge,
  RiskGauge,
  ScoreHistory,
} from "@/components/sentinel";
import { ChallengePanel } from "@/components/ChallengePanel";
import { ReportButtons, ReviewActionBar } from "@/components/ReviewActions";
import { PageHeader } from "@/layouts/AppLayout";
import { AGENT_LABELS, TONE_TEXT, cn, fmtDate, fmtMs, riskTone, titleCase } from "@/lib/utils";
import type { AgentResult, SessionDetail } from "@/types";

export function useSessionDetail(id: string, mode: "results" | "investigation") {
  return useApi(() => (mode === "results" ? api.results(id) : api.investigation(id)), [id, mode]);
}

export function finalAssessment(d: SessionDetail) {
  return d.assessments.find((a) => a.id === d.final_assessment_id) ?? d.assessments[d.assessments.length - 1];
}

export function agentMap(d: SessionDetail) {
  const m: Record<string, AgentResult> = {};
  for (const r of d.agent_results) m[r.agent_name] = r;
  return m;
}

export function file(d: SessionDetail, kind: string) {
  return [...d.evidence_files].reverse().find((f) => f.kind === kind)?.document_id;
}

export default function Results() {
  const { id = "" } = useParams();
  const { data: d, error, loading, reload } = useSessionDetail(id, "results");

  if (error) return <ErrorBanner error={error} onRetry={() => reload()} />;
  if (loading || !d) return <div className="space-y-4"><Skeleton className="h-20" /><Skeleton className="h-72" /><Skeleton className="h-72" /></div>;

  const fa = finalAssessment(d);
  const agents = agentMap(d);
  const awaiting = d.status === "awaiting_challenge";
  const challenge = d.challenges[d.challenges.length - 1];

  return (
    <>
      <PageHeader
        eyebrow={<span className="font-mono normal-case tracking-normal">{d.session_id}</span>}
        title={<span className="flex flex-wrap items-center gap-3">{d.applicant.full_name} <DecisionBadge decision={d.decision} className="text-[13px]" /></span>}
        subtitle={<>Submitted {fmtDate(d.submitted_at)} · verified in {fmtMs(d.verification_ms)} · {d.source === "synthetic" ? "synthetic record" : "live session"}{d.scenario && ` · demo scenario ${d.scenario}`}</>}
        actions={
          <>
            <ReportButtons sessionId={d.session_id} />
            <Button size="sm" variant="secondary" asChild><Link to={`/review/${d.session_id}`}><ScanSearch /> Investigation view</Link></Button>
          </>
        }
      />

      {awaiting && challenge && (
        <div className="mb-5"><ChallengePanel sessionId={d.session_id} initial={challenge} onDone={() => reload()} /></div>
      )}

      <div className="grid gap-5 xl:grid-cols-[340px_minmax(0,1fr)]">
        <Card>
          <CardHeader title="Identity-risk assessment" />
          <CardBody className="space-y-4">
            <div className="flex justify-center"><RiskGauge score={d.risk_score} /></div>
            <div className="divide-y divide-line/70">
              <MetaRow label="Decision"><DecisionBadge decision={d.decision} /></MetaRow>
              <MetaRow label="Review status"><ReviewBadge status={d.review_status} /></MetaRow>
              <MetaRow label="Evidence quality"><span className="num">{d.evidence_quality?.toFixed(2) ?? "—"}</span></MetaRow>
              <MetaRow label="Weighted base score"><span className="num">{fa?.base_score.toFixed(1) ?? "—"}</span></MetaRow>
              {d.ground_truth && <MetaRow label="Synthetic ground truth"><Badge tone={d.ground_truth.label === "fraud" ? "bad" : "ok"}>{titleCase(d.ground_truth.type)}</Badge></MetaRow>}
            </div>
            {fa && <ScoreHistory assessments={d.assessments} />}
            <div className="space-y-2 border-t border-line pt-4">
              <div className="label-xs">Actions</div>
              <ReviewActionBar sessionId={d.session_id} automated={d.decision} actions={["approve", "request_recapture", "request_verification", "send_to_review", "reject"]} onDone={() => reload()} />
            </div>
          </CardBody>
        </Card>

        <div className="space-y-5">
          {fa && (
            <Card>
              <CardHeader title="Why this decision" subtitle="Traceable to agent evidence and policy rules" icon={<ClipboardList />} />
              <CardBody><ExplanationPanel assessment={fa} /></CardBody>
            </Card>
          )}
          <div className="grid gap-5 lg:grid-cols-[minmax(0,1.25fr)_1fr]">
            {fa && (
              <Card>
                <CardHeader title="Weighted risk contributions" subtitle="Confidence-aware weights · configurable per deployment" icon={<GitBranch />} />
                <CardBody><ContributionChart assessment={fa} /></CardBody>
              </Card>
            )}
            <Card>
              <CardHeader title="Agent scores" subtitle="Risk · confidence" />
              <CardBody className="grid grid-cols-2 gap-2">
                {d.agent_results.map((r) => {
                  const Icon = AGENT_ICONS[r.agent_name];
                  const tone = ["unavailable", "skipped", "error"].includes(r.status) ? "neutral" : riskTone(r.risk_score);
                  return (
                    <div key={r.id} className="rounded-lg border border-line bg-surface-2/60 p-3">
                      <div className="flex items-center gap-1.5 text-[11.5px] text-fg-muted">{Icon && <Icon className="size-3.5" />}{AGENT_LABELS[r.agent_name]}</div>
                      <div className="mt-1 flex items-baseline gap-2">
                        <span className={cn("num text-xl font-semibold", TONE_TEXT[tone])}>{["unavailable", "skipped"].includes(r.status) ? "—" : r.risk_score.toFixed(0)}</span>
                        <span className="num text-[11px] text-fg-subtle">conf {r.confidence.toFixed(2)}</span>
                      </div>
                      <div className="mt-0.5 text-[11px] text-fg-subtle">{titleCase(r.status)}</div>
                    </div>
                  );
                })}
              </CardBody>
            </Card>
          </div>
        </div>
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader title="Extracted document information & cross-check" icon={<Fingerprint />} />
          <CardBody className="space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <EvidenceImage documentId={file(d, "face_crop") ?? file(d, "selfie")} alt="Selfie face" caption="Applicant selfie" />
              <EvidenceImage documentId={file(d, "doc_face")} alt="Document photo" caption="Document photo" />
            </div>
            <FieldComparison identity={agents.identity_agent} document={agents.document_agent} />
          </CardBody>
        </Card>
        <RelatedApplicants detail={d} />
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-[minmax(0,1fr)_1.3fr]">
        <Card>
          <CardHeader title="Agent execution timeline" subtitle="Executed, skipped and adaptively triggered agents" icon={<ListTree />} />
          <CardBody><ExecutionTimeline trace={d.trace} /></CardBody>
        </Card>
        <Card>
          <CardHeader title="Agent evidence" subtitle="Expand an agent to inspect every signal and its provenance" />
          <CardBody className="space-y-2">
            {d.agent_results.map((r, i) => <AgentResultCard key={r.id} result={r} defaultOpen={i === 0 && r.risk_score >= 40} />)}
          </CardBody>
        </Card>
      </div>
    </>
  );
}

export function RelatedApplicants({ detail }: { detail: SessionDetail }) {
  const agents = agentMap(detail);
  const device = agents.device_agent?.details ?? {};
  const graph = agents.graph_agent?.details ?? {};
  const related: { applicant_id: string; name: string; session_id?: string; shared?: { type: string; identifier: string }[]; via?: string; identifier?: string; flagged?: boolean }[] =
    (graph.related_applicants?.length ? graph.related_applicants : device.related_applicants) ?? [];
  const cluster = graph.cluster;
  return (
    <Card>
      <CardHeader
        title="Related applicants"
        subtitle={cluster ? `Cluster ${cluster.cluster_id} · ${cluster.size} applicant(s) · cluster risk ${cluster.risk}` : "Shared device, network and identifier links"}
        icon={<Users />}
        action={cluster && cluster.size > 1 && <Button size="sm" variant="ghost" asChild><Link to={`/graph?cluster=${cluster.cluster_id}`}><Network /> Graph</Link></Button>}
      />
      <CardBody>
        {device.shared_counts && (
          <div className="mb-3 flex flex-wrap gap-2">
            {Object.entries(device.shared_counts as Record<string, number>).map(([k, v]) => (
              <Badge key={k} tone={v > 0 ? "warn" : "neutral"}>{titleCase(k)} shared · {v}</Badge>
            ))}
          </div>
        )}
        {related.length === 0 ? (
          <EmptyState icon={<Users />} title="No linked applications" text="No device, IP, phone, email or document number is shared with another identity." />
        ) : (
          <ul className="divide-y divide-line/70">
            {related.slice(0, 12).map((r, i) => (
              <li key={`${r.applicant_id}-${i}`} className="flex items-center justify-between gap-3 py-2 text-[13px]">
                <div className="min-w-0">
                  <div className="font-medium">{r.name} {r.flagged && <Badge tone="bad" className="ml-1">Flagged</Badge>}</div>
                  <div className="truncate text-[12px] text-fg-muted">
                    via {r.shared ? r.shared.map((s) => `${s.type} ${s.identifier}`).join(", ") : `${r.via} ${r.identifier}`}
                  </div>
                </div>
                {r.session_id && (
                  <Link to={`/review/${r.session_id}`} className="shrink-0 text-[12px] text-info hover:underline">
                    Open <ArrowUpRight className="inline size-3" />
                  </Link>
                )}
              </li>
            ))}
          </ul>
        )}
        {device.velocity_risk != null && (
          <div className="mt-3 grid grid-cols-3 gap-2 text-center text-[12px]">
            {(["device_risk", "network_risk", "velocity_risk"] as const).map((k) => (
              <div key={k} className="rounded-md border border-line bg-surface-2/60 py-2">
                <div className={cn("num text-[15px] font-semibold", TONE_TEXT[riskTone(device[k])])}>{Math.round(device[k])}</div>
                <div className="text-fg-subtle">{titleCase(k)}</div>
              </div>
            ))}
          </div>
        )}
      </CardBody>
    </Card>
  );
}

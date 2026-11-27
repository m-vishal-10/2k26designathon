import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Clock, FileSearch, GitBranch, History, ScanFace, Smartphone, TriangleAlert } from "lucide-react";
import { Badge, Button, Card, CardBody, CardHeader, ErrorBanner, Skeleton } from "@/components/ui";
import {
  AgentResultCard,
  ContributionChart,
  DecisionBadge,
  EvidenceImage,
  ExecutionTimeline,
  FieldComparison,
  MetaRow,
  ReviewBadge,
  RiskGauge,
} from "@/components/sentinel";
import { ReportButtons, ReviewActionBar } from "@/components/ReviewActions";
import { PageHeader } from "@/layouts/AppLayout";
import { RelatedApplicants, agentMap, file, finalAssessment, useSessionDetail } from "@/pages/Results";
import { fmtDate, titleCase } from "@/lib/utils";

export default function Investigation() {
  const { id = "" } = useParams();
  const { data: d, error, loading, reload } = useSessionDetail(id, "investigation");
  if (error) return <ErrorBanner error={error} onRetry={() => reload()} />;
  if (loading || !d) return <div className="space-y-4"><Skeleton className="h-20" /><Skeleton className="h-96" /></div>;

  const fa = finalAssessment(d);
  const agents = agentMap(d);
  const doc = agents.document_agent;
  const live = agents.liveness_agent;
  const frames = d.evidence_files.filter((f) => f.kind === "evidence_frame");
  const ratios = (doc?.details?.field_error_ratios ?? {}) as Record<string, number>;
  const escalation = d.trace?.retroactive_escalation;

  return (
    <>
      <div className="mb-3">
        <Button variant="ghost" size="sm" asChild><Link to="/review"><ArrowLeft /> Back to queue</Link></Button>
      </div>
      <PageHeader
        eyebrow={<span className="font-mono normal-case tracking-normal">{d.session_id} · investigation</span>}
        title={<span className="flex flex-wrap items-center gap-3">{d.applicant.full_name} <DecisionBadge decision={d.decision} className="text-[13px]" /> <ReviewBadge status={d.review_status} /></span>}
        subtitle={fa?.explanation.summary}
        actions={<ReportButtons sessionId={d.session_id} />}
      />

      {escalation && (
        <div className="mb-5 flex items-start gap-3 rounded-lg border border-warn/40 bg-warn-soft/40 px-4 py-3 text-[13px]">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warn" />
          <div>
            <b>Retroactively escalated.</b> {escalation.reason} (cluster {escalation.cluster_id}, triggered by{" "}
            <Link className="text-info hover:underline" to={`/review/${escalation.by_session}`}>{escalation.by_session}</Link>).
          </div>
        </div>
      )}

      <Card className="sticky top-16 z-20 mb-5 flex flex-wrap items-center justify-between gap-3 px-5 py-3">
        <div className="text-[13px] text-fg-muted">
          Reviewer decision · automated recommendation <b className="text-fg">{d.decision_label}</b>
        </div>
        <ReviewActionBar sessionId={d.session_id} automated={d.decision} actions={["approve", "reject", "request_verification"]} onDone={() => reload()} />
      </Card>

      <div className="grid gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader title="Applicant selfie vs document photo" subtitle={agents.identity_agent?.details?.face?.cosine_similarity != null ? `SFace cosine similarity ${agents.identity_agent.details.face.cosine_similarity.toFixed(2)} (not a probability)` : "Face comparison"} icon={<ScanFace />} />
          <CardBody className="grid grid-cols-2 gap-3">
            <EvidenceImage documentId={file(d, "selfie")} alt="Applicant selfie" caption={<span>Selfie · liveness risk <b>{live?.risk_score.toFixed(0) ?? "—"}</b></span>} />
            <EvidenceImage documentId={file(d, "doc_face")} alt="Document photo" caption="Photo extracted from document" />
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Original document vs ELA heatmap" subtitle="Luminance error-level analysis (q90); bright regions recompress differently" icon={<FileSearch />} />
          <CardBody className="grid grid-cols-2 gap-3">
            <EvidenceImage documentId={file(d, "ela_annotated") ?? file(d, "id_document")} alt="Identity document" caption={file(d, "ela_annotated") ? "Document · flagged fields outlined" : "Submitted document"} />
            <EvidenceImage documentId={file(d, "ela_heatmap")} alt="ELA heatmap" caption={<span>ELA heatmap · document risk <b>{doc?.risk_score.toFixed(0) ?? "—"}</b></span>} />
          </CardBody>
          {Object.keys(ratios).length > 0 && (
            <div className="flex flex-wrap gap-2 px-5 pb-5">
              {Object.entries(ratios).map(([k, v]) => (
                <Badge key={k} tone={v >= 1.25 ? "bad" : "neutral"}>{titleCase(k)} · error ×{v.toFixed(2)}</Badge>
              ))}
            </div>
          )}
        </Card>
      </div>

      {frames.length > 0 && (
        <Card className="mt-5">
          <CardHeader title="Suspicious video frames" subtitle="Timestamped frames flagged by the liveness agent" icon={<Clock />} />
          <CardBody className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {frames.map((f) => (
              <EvidenceImage key={f.document_id} documentId={f.document_id} alt="Video frame" caption={`t = ${Number(f.meta?.timestamp_s ?? 0).toFixed(2)}s`} />
            ))}
          </CardBody>
        </Card>
      )}

      <div className="mt-5 grid gap-5 xl:grid-cols-[minmax(0,1.2fr)_1fr]">
        <Card>
          <CardHeader title="OCR-extracted fields vs applicant-submitted information" subtitle="Field-level mismatches; document numbers compared via salted hash" />
          <CardBody><FieldComparison identity={agents.identity_agent} document={doc} /></CardBody>
        </Card>
        <Card>
          <CardHeader title="Applicant & device" icon={<Smartphone />} />
          <CardBody className="divide-y divide-line/70">
            <MetaRow label="Name">{d.applicant.full_name}</MetaRow>
            <MetaRow label="Date of birth">{d.applicant.date_of_birth}</MetaRow>
            <MetaRow label="Document">{d.applicant.document_type.toUpperCase()} · <span className="font-mono">{d.applicant.document_number}</span></MetaRow>
            <MetaRow label="Phone">{d.applicant.phone}</MetaRow>
            <MetaRow label="Email">{d.applicant.email}</MetaRow>
            <MetaRow label="Device ID"><span className="font-mono text-[12px]">{d.device?.device_id}</span></MetaRow>
            <MetaRow label="IP address"><span className="font-mono text-[12px]">{d.device?.ip_address}</span></MetaRow>
            <MetaRow label="Device data">{d.device?.synthetic_metadata ? <Badge tone="warn">Synthetic metadata</Badge> : "Live"}</MetaRow>
          </CardBody>
        </Card>
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-[minmax(0,1fr)_1fr]">
        <RelatedApplicants detail={d} />
        <Card>
          <CardHeader title="Risk score breakdown" icon={<GitBranch />} action={<RiskGauge score={d.risk_score} size={120} label="Risk" />} />
          <CardBody>{fa && <ContributionChart assessment={fa} />}</CardBody>
        </Card>
      </div>

      <Card className="mt-5">
        <CardHeader title="Individual agent evidence" subtitle="Provenance per signal: model prediction, heuristic, rule, simulated or unavailable" />
        <CardBody className="grid gap-2 lg:grid-cols-2">
          {d.agent_results.map((r) => <AgentResultCard key={r.id} result={r} defaultOpen={r.risk_score >= 50} />)}
        </CardBody>
      </Card>

      <div className="mt-5 grid gap-5 xl:grid-cols-2">
        <Card>
          <CardHeader title="Verification history" subtitle="Orchestrator execution trace" icon={<History />} />
          <CardBody><ExecutionTimeline trace={d.trace} /></CardBody>
        </Card>
        <Card>
          <CardHeader title="Reviewer actions & audit log" subtitle="Immutable record of who did what, when" />
          <CardBody className="space-y-4">
            {d.reviewer_actions.length > 0 && (
              <ul className="space-y-2">
                {d.reviewer_actions.map((a) => (
                  <li key={a.id} className="rounded-lg border border-line bg-surface-2/60 px-3 py-2 text-[12.5px]">
                    <div className="flex flex-wrap items-center gap-2">
                      <b>{titleCase(a.action)}</b> by <span className="font-mono">{a.reviewer_id}</span>
                      <Badge>{titleCase(a.reviewer_role)}</Badge>
                      {a.is_override && <Badge tone="warn">Override</Badge>}
                      <span className="ml-auto text-fg-subtle">{fmtDate(a.created_at)}</span>
                    </div>
                    {a.reason && <p className="mt-1 text-fg-muted">“{a.reason}”</p>}
                  </li>
                ))}
              </ul>
            )}
            <ol className="max-h-80 space-y-1.5 overflow-y-auto pr-1">
              {(d.audit_log ?? []).map((e) => (
                <li key={e.id} className="flex items-center gap-3 text-[12px]">
                  <span className="num w-28 shrink-0 text-fg-subtle">{fmtDate(e.created_at)}</span>
                  <span className="font-mono text-fg-muted">{e.actor}</span>
                  <span className="text-fg">{titleCase(e.event_type)}</span>
                </li>
              ))}
            </ol>
          </CardBody>
        </Card>
      </div>
    </>
  );
}

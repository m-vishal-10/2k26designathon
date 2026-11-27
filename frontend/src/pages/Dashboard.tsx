import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, ArrowUpRight, Clock, Gauge, ListChecks, Plus, ShieldAlert, ShieldCheck, Users, UserX } from "lucide-react";
import { useApi } from "@/hooks/useApi";
import { api } from "@/services/api";
import { Badge, Button, Card, CardBody, CardHeader, ErrorBanner, Skeleton } from "@/components/ui";
import { DecisionBadge, RiskPill } from "@/components/sentinel";
import { AgentPerformanceChart, DecisionDonut, RiskDistributionChart, TrendChart } from "@/charts";
import { PageHeader } from "@/layouts/AppLayout";
import { cn, fmtDate, fmtMs, fmtPct, type Tone, TONE_TEXT } from "@/lib/utils";

function Stat({ label, value, sub, icon: Icon, tone = "neutral" }: { label: string; value: React.ReactNode; sub?: React.ReactNode; icon: React.ComponentType<{ className?: string }>; tone?: Tone }) {
  return (
    <Card className="p-4">
      <div className="flex items-center justify-between">
        <span className="label-xs">{label}</span>
        <Icon className={cn("size-4", TONE_TEXT[tone])} />
      </div>
      <div className="num mt-2 text-[26px] font-semibold tracking-tight">{value}</div>
      {sub && <div className="mt-0.5 text-[12px] text-fg-muted">{sub}</div>}
    </Card>
  );
}

export default function DashboardPage() {
  const navigate = useNavigate();
  const { data, error, loading, reload } = useApi(() => api.analytics(), []);
  const d = data?.dashboard;
  const ev = data?.evaluation;

  return (
    <>
      <PageHeader
        eyebrow="Executive overview"
        title="Onboarding risk posture"
        subtitle="Every onboarding session is screened by six independent agents. Metrics below are computed live from the backend database."
        actions={
          <Button variant="primary" size="lg" onClick={() => navigate("/verify")}>
            <Plus /> Start new verification
          </Button>
        }
      />
      {!!error && <ErrorBanner error={error} onRetry={() => reload()} />}
      {loading || !d ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-28" />)}
        </div>
      ) : (
        <div className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Stat label="Onboarding sessions" value={d.totals.sessions} sub={`${d.totals.live_sessions} live · ${d.totals.sessions - d.totals.live_sessions} synthetic`} icon={Users} tone="info" />
            <Stat label="Approved" value={d.totals.approved} sub={`${fmtPct(d.totals.decided ? d.totals.approved / d.totals.decided : 0, 0)} of decided sessions`} icon={ShieldCheck} tone="ok" />
            <Stat label="Under review" value={d.totals.under_review} sub={`${d.totals.recapture} recapture requested`} icon={ListChecks} tone="warn" />
            <Stat label="High-risk applications" value={d.totals.high_risk} sub="identity-risk score ≥ 65" icon={ShieldAlert} tone="bad" />
          </div>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Stat label="Fraud detection rate" value={fmtPct(d.fraud_metrics.recall)} sub="recall on synthetic ground truth" icon={Gauge} tone="ok" />
            <Stat label="False rejection rate" value={fmtPct(d.fraud_metrics.false_rejection_rate)} sub="genuine → rejection candidate" icon={UserX} tone="info" />
            <Stat label="Genuine friction" value={fmtPct(d.fraud_metrics.genuine_friction_rate)} sub="genuine not auto-approved (mostly recapture)" icon={Users} tone="warn" />
            <Stat label="Avg verification time" value={fmtMs(d.totals.avg_verification_ms)} sub="all agents, end to end" icon={Clock} tone="violet" />
          </div>
          {d.fraud_metrics.disclaimer && (
            <p className="text-[11.5px] text-fg-subtle">{d.fraud_metrics.disclaimer}</p>
          )}

          <div className="grid gap-5 xl:grid-cols-3">
            <Card className="xl:col-span-2">
              <CardHeader title="Application trends" subtitle="Automated decisions per day, last 30 days" />
              <CardBody><TrendChart data={d.trend} /></CardBody>
            </Card>
            <Card>
              <CardHeader title="Decision distribution" subtitle="Risk-based adaptive outcomes" />
              <CardBody><DecisionDonut data={d.decision_distribution} /></CardBody>
            </Card>
          </div>

          <div className="grid gap-5 xl:grid-cols-3">
            <Card>
              <CardHeader title="Risk distribution" subtitle="Final identity-risk scores" />
              <CardBody><RiskDistributionChart data={d.risk_distribution} /></CardBody>
            </Card>
            <Card>
              <CardHeader title="Agent performance" subtitle="Average execution time and flag rate" action={<Link to="/analytics" className="text-[12px] text-info hover:underline">Details</Link>} />
              <CardBody><AgentPerformanceChart data={d.agents} /></CardBody>
            </Card>
            <Card>
              <CardHeader title="Fraud detection by type" subtitle="Synthetic evaluation set" />
              <CardBody className="space-y-2.5">
                {(ev?.by_fraud_type ?? []).map((t) => (
                  <div key={t.type}>
                    <div className="mb-1 flex justify-between text-[12.5px]">
                      <span className="text-fg-muted">{t.type.replace(/_/g, " ")}</span>
                      <span className="num">{t.flagged}/{t.total}</span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-surface-3">
                      <div className="h-full rounded-full bg-gradient-to-r from-emerald-500 to-emerald-400" style={{ width: `${(t.recall ?? 0) * 100}%` }} />
                    </div>
                  </div>
                ))}
              </CardBody>
            </Card>
          </div>

          <Card>
            <CardHeader
              title="Recent suspicious applications"
              subtitle="Identity-risk score ≥ 45"
              action={<Button variant="ghost" size="sm" onClick={() => navigate("/review")}>Open queue <ArrowRight /></Button>}
            />
            <div className="overflow-x-auto">
              <table className="w-full text-[13px]">
                <thead>
                  <tr className="border-y border-line text-left text-[11.5px] uppercase tracking-wider text-fg-subtle">
                    <th className="px-5 py-2.5 font-medium">Applicant</th>
                    <th className="px-3 py-2.5 font-medium">Risk</th>
                    <th className="px-3 py-2.5 font-medium">Decision</th>
                    <th className="px-3 py-2.5 font-medium">Primary reason</th>
                    <th className="px-5 py-2.5 text-right font-medium">Submitted</th>
                  </tr>
                </thead>
                <tbody>
                  {d.recent_suspicious.map((s) => (
                    <tr key={s.session_id} onClick={() => navigate(`/review/${s.session_id}`)} className="cursor-pointer border-b border-line/60 hover:bg-surface-2/70">
                      <td className="px-5 py-3">
                        <div className="font-medium">{s.applicant_name}</div>
                        <div className="font-mono text-[11px] text-fg-subtle">{s.session_id}{s.scenario && <Badge tone="info" className="ml-2">Scenario {s.scenario}</Badge>}</div>
                      </td>
                      <td className="px-3 py-3"><RiskPill score={s.risk_score} /></td>
                      <td className="px-3 py-3"><DecisionBadge decision={s.decision} /></td>
                      <td className="max-w-md truncate px-3 py-3 text-fg-muted">{s.primary_reason}</td>
                      <td className="px-5 py-3 text-right text-fg-muted">
                        {fmtDate(s.submitted_at)} <ArrowUpRight className="ml-1 inline size-3.5" />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </>
  );
}

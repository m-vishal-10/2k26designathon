import { FlaskConical, Info } from "lucide-react";
import { api } from "@/services/api";
import { useApi } from "@/hooks/useApi";
import { Badge, Card, CardBody, CardHeader, EmptyState, ErrorBanner, Skeleton } from "@/components/ui";
import { ConfusionMatrix, DECISION_COLORS } from "@/charts";
import { PageHeader } from "@/layouts/AppLayout";
import { DECISION_META, cn, fmtMs, fmtPct, titleCase } from "@/lib/utils";
import type { Decision } from "@/types";

function Metric({ label, value, hint, good }: { label: string; value: string; hint: string; good?: boolean }) {
  return (
    <div className="rounded-lg border border-line bg-surface-2/60 p-4">
      <div className="label-xs">{label}</div>
      <div className={cn("num mt-1.5 text-2xl font-semibold", good === true && "text-ok", good === false && "text-warn")}>{value}</div>
      <div className="mt-0.5 text-[11.5px] text-fg-subtle">{hint}</div>
    </div>
  );
}

export default function Analytics() {
  const { data, error, loading, reload } = useApi(() => api.analytics(), []);
  const ev = data?.evaluation;
  const decisions: Decision[] = ["approve", "recapture", "live_verification", "human_review", "reject"];
  return (
    <>
      <PageHeader eyebrow="Analytics" title="Model & policy performance" subtitle="End-to-end evaluation of the agent pipeline and decision policy against planted ground-truth labels." />
      <div className="mb-5 flex items-start gap-3 rounded-lg border border-info/30 bg-info-soft/40 px-4 py-3 text-[13px]">
        <Info className="mt-0.5 size-4 shrink-0 text-info" />
        <div>
          <b>Synthetic test performance — not real-world performance.</b>{" "}
          <span className="text-fg-muted">{ev?.disclaimer ?? "Metrics are computed on synthetic data."} The synthetic generator and the heuristics were developed together, so these figures overstate what to expect on real fraud.</span>
        </div>
      </div>
      {!!error && <ErrorBanner error={error} onRetry={() => reload()} />}
      {loading || !ev ? (
        <Skeleton className="h-96" />
      ) : !ev.available ? (
        <Card><EmptyState icon={<FlaskConical />} title="No evaluation data" text={ev.message} /></Card>
      ) : (
        <div className="space-y-5">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Metric label="Accuracy" value={fmtPct(ev.accuracy)} hint={`${ev.labelled_sessions} labelled sessions`} />
            <Metric label="Precision" value={fmtPct(ev.precision)} hint="flagged sessions that are fraud" />
            <Metric label="Recall" value={fmtPct(ev.recall)} hint="fraud sessions flagged" />
            <Metric label="F1 score" value={ev.f1?.toFixed(3) ?? "—"} hint="harmonic mean of P and R" />
            <Metric label="False positive rate" value={fmtPct(ev.false_positive_rate)} hint="genuine routed to verification/review" />
            <Metric label="False negative rate" value={fmtPct(ev.false_negative_rate)} hint="fraud approved or sent to recapture" />
            <Metric label="False rejection rate" value={fmtPct(ev.false_rejection_rate)} hint="genuine → rejection candidate" good={(ev.false_rejection_rate ?? 0) === 0} />
            <Metric label="Genuine auto-approval" value={fmtPct(ev.genuine_auto_approval_rate)} hint={`${ev.retroactive_escalations ?? 0} retroactive cluster escalations`} />
          </div>
          <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_1.2fr]">
            <Card>
              <CardHeader title="Confusion matrix" subtitle={ev.positive_definition} />
              <CardBody>{ev.confusion_matrix && <ConfusionMatrix cm={ev.confusion_matrix} />}</CardBody>
            </Card>
            <Card>
              <CardHeader title="Decisions by ground-truth type" subtitle="How the adaptive policy routed each class" />
              <CardBody className="space-y-2.5">
                {Object.entries(ev.decision_matrix ?? {}).sort().map(([type, counts]) => {
                  const total = Object.values(counts).reduce((a, b) => a + b, 0);
                  return (
                    <div key={type}>
                      <div className="mb-1 flex justify-between text-[12.5px]"><span className="text-fg-muted">{titleCase(type)}</span><span className="num text-fg-subtle">{total}</span></div>
                      <div className="flex h-3 overflow-hidden rounded-full bg-surface-3">
                        {decisions.map((d) => counts[d] ? <div key={d} title={`${DECISION_META[d].label}: ${counts[d]}`} style={{ width: `${(counts[d] / total) * 100}%`, background: DECISION_COLORS[d] }} /> : null)}
                      </div>
                    </div>
                  );
                })}
                <div className="flex flex-wrap gap-3 pt-2 text-[11.5px] text-fg-muted">
                  {decisions.map((d) => <span key={d} className="flex items-center gap-1.5"><span className="size-2 rounded-sm" style={{ background: DECISION_COLORS[d] }} />{DECISION_META[d].label}</span>)}
                </div>
              </CardBody>
            </Card>
          </div>
          <Card>
            <CardHeader title="Agent-level performance" subtitle="Each agent scored against the fraud types it is designed to detect (genuine sessions as negatives); threshold 50 for precision/recall" />
            <div className="overflow-x-auto">
              <table className="w-full text-[13px]">
                <thead>
                  <tr className="border-y border-line text-left text-[11.5px] uppercase tracking-wider text-fg-subtle">
                    <th className="px-5 py-2.5 font-medium">Agent</th>
                    <th className="px-3 py-2.5 font-medium">Target fraud types</th>
                    <th className="px-3 py-2.5 text-right font-medium">ROC AUC</th>
                    <th className="px-3 py-2.5 text-right font-medium">Precision@50</th>
                    <th className="px-3 py-2.5 text-right font-medium">Recall@50</th>
                    <th className="px-3 py-2.5 text-right font-medium">FPR@50</th>
                    <th className="px-3 py-2.5 text-right font-medium">Availability</th>
                    <th className="px-5 py-2.5 text-right font-medium">Avg time</th>
                  </tr>
                </thead>
                <tbody>
                  {(ev.agents ?? []).map((a) => (
                    <tr key={a.agent} className="border-b border-line/60">
                      <td className="px-5 py-3 font-medium">{a.label}</td>
                      <td className="px-3 py-3"><div className="flex flex-wrap gap-1">{a.target_fraud_types.map((t) => <Badge key={t}>{titleCase(t)}</Badge>)}</div></td>
                      <td className="num px-3 py-3 text-right">{a.roc_auc?.toFixed(3) ?? "—"}</td>
                      <td className="num px-3 py-3 text-right">{fmtPct(a.precision_at_50)}</td>
                      <td className="num px-3 py-3 text-right">{fmtPct(a.recall_at_50)}</td>
                      <td className="num px-3 py-3 text-right">{fmtPct(a.false_positive_rate_at_50)}</td>
                      <td className="num px-3 py-3 text-right">{fmtPct(a.available_rate, 0)}{a.skipped ? <span className="text-fg-subtle"> · {a.skipped} skipped</span> : null}</td>
                      <td className="num px-5 py-3 text-right">{fmtMs(a.avg_time_ms)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          <Card>
            <CardHeader title="Detection by fraud type" />
            <CardBody className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {(ev.by_fraud_type ?? []).map((t) => (
                <div key={t.type} className="rounded-lg border border-line bg-surface-2/60 p-3">
                  <div className="text-[12.5px] text-fg-muted">{titleCase(t.type)}</div>
                  <div className="num mt-1 text-xl font-semibold">{fmtPct(t.recall, 0)}</div>
                  <div className="text-[11.5px] text-fg-subtle">{t.flagged} of {t.total} flagged</div>
                </div>
              ))}
            </CardBody>
          </Card>
        </div>
      )}
    </>
  );
}

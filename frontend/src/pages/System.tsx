import { CheckCircle2, CircleDashed, Scale } from "lucide-react";
import { api } from "@/services/api";
import { useApi } from "@/hooks/useApi";
import { Card, CardBody, CardHeader, ErrorBanner, Skeleton } from "@/components/ui";
import { AGENT_ICONS, KindBadge } from "@/components/sentinel";
import { PageHeader } from "@/layouts/AppLayout";
import { AGENT_LABELS } from "@/lib/utils";

const POLICY = [
  ["0–24", "Approve", "text-ok"],
  ["25–44", "Request recapture", "text-info"],
  ["45–64", "Live verification", "text-warn"],
  ["65–79", "Human review", "text-warn"],
  ["80–100", "High-risk rejection candidate (reviewer confirms)", "text-bad"],
];
const RULES = [
  ["MULTIPLE_INDEPENDENT_INDICATORS", "≥2 independent signal families with strong indicators → minimum 80"],
  ["DOCUMENT_TAMPER_WITH_MISMATCH", "Document tampering corroborated by a field mismatch → minimum 65"],
  ["IDENTITY_MISMATCH / LINKED_FRAUD_NETWORK", "Strong face/field mismatch, or a suspicious cluster → minimum 65"],
  ["BIOMETRIC_INDICATORS_UNCONFIRMED", "Heuristic replay/deepfake indicators → minimum 45 and a live challenge"],
  ["SINGLE_SIGNAL_CAP", "A single signal family can never produce a rejection (max 79)"],
  ["LOW_EVIDENCE_QUALITY / CRITICAL_EVIDENCE_MISSING", "Poor capture or missing evidence → recapture, never rejection"],
  ["SIMULATED_CHALLENGE", "Simulated challenge outcomes always route to a human reviewer"],
];

export default function SystemPage() {
  const { data, error, loading } = useApi(() => api.system(), []);
  return (
    <>
      <PageHeader eyebrow="Transparency" title="Agents & capabilities" subtitle="What SENTINEL actually runs: pretrained models, heuristics, deterministic rules, and the capabilities that are explicitly unavailable." />
      {!!error && <ErrorBanner error={error} />}
      {loading || !data ? <Skeleton className="h-96" /> : (
        <div className="space-y-5">
          <div className="grid gap-5 xl:grid-cols-2">
            <Card>
              <CardHeader title="Capability register" subtitle="Provenance labels used throughout the evidence views" />
              <CardBody className="space-y-2">
                {data.capabilities.map((c) => (
                  <div key={c.name} className="flex items-start gap-3 rounded-lg border border-line bg-surface-2/60 px-3 py-2.5">
                    {c.available ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-ok" /> : <CircleDashed className="mt-0.5 size-4 shrink-0 text-fg-subtle" />}
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2 text-[13px] font-medium">{c.name} <KindBadge kind={c.kind} /></div>
                      <div className="mt-0.5 break-words font-mono text-[11px] text-fg-muted">{c.detail}</div>
                    </div>
                  </div>
                ))}
              </CardBody>
            </Card>
            <Card>
              <CardHeader title="Risk weights & decision policy" subtitle="Weights are configurable via SENTINEL_RISK_WEIGHTS" icon={<Scale />} />
              <CardBody className="space-y-5">
                <div className="space-y-2">
                  {Object.entries(data.weights).map(([k, w]) => (
                    <div key={k} className="grid grid-cols-[170px_1fr_44px] items-center gap-3 text-[12.5px]">
                      <span className="text-fg-muted">{AGENT_LABELS[k]}</span>
                      <div className="h-2 overflow-hidden rounded-full bg-surface-3"><div className="h-full rounded-full bg-info" style={{ width: `${w * 100 * 3}%` }} /></div>
                      <span className="num text-right">{(w * 100).toFixed(0)}%</span>
                    </div>
                  ))}
                </div>
                <div>
                  <div className="label-xs mb-2">Score bands</div>
                  {POLICY.map(([r, l, c]) => (
                    <div key={r} className="flex justify-between border-b border-line/60 py-1.5 text-[12.5px]"><span className="num text-fg-muted">{r}</span><span className={c}>{l}</span></div>
                  ))}
                </div>
                <div>
                  <div className="label-xs mb-2">Hard override rules</div>
                  {RULES.map(([r, d]) => (
                    <div key={r} className="py-1.5 text-[12.5px]"><div className="font-mono text-[11px] text-warn">{r}</div><div className="text-fg-muted">{d}</div></div>
                  ))}
                </div>
              </CardBody>
            </Card>
          </div>
          <Card>
            <CardHeader title="Independent agents" subtitle="Each agent returns the standard schema: risk_score, confidence, status, evidence, reasons, execution_time_ms, model_version" />
            <CardBody className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              {data.agents.map((a) => {
                const Icon = AGENT_ICONS[a.name];
                return (
                  <div key={a.name} className="rounded-lg border border-line bg-surface-2/60 p-4">
                    <div className="flex items-center gap-2 text-[13.5px] font-semibold">{Icon && <Icon className="size-4 text-info" />}{AGENT_LABELS[a.name]}</div>
                    <p className="mt-1 text-[12.5px] text-fg-muted">{a.description}</p>
                    <p className="mt-2 break-all font-mono text-[10.5px] text-fg-subtle">{a.version}</p>
                  </div>
                );
              })}
            </CardBody>
          </Card>
        </div>
      )}
    </>
  );
}

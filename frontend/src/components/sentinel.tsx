import { useState } from "react";
import { motion } from "framer-motion";
import {
  AlertTriangle,

  Bot,
  Brain,
  CheckCircle2,
  ChevronDown,
  CircleDashed,
  Clock,
  Cpu,
  FileSearch,
  Fingerprint,
  FlaskConical,
  ImageOff,
  Loader2,
  Network,
  ScanFace,
  ShieldAlert,
  Smartphone,
  Sparkles,
  Zap,
} from "lucide-react";
import { useAuthedImage } from "@/hooks/useApi";
import { Badge, Tip } from "@/components/ui";
import {
  AGENT_LABELS,
  DECISION_META,
  REVIEW_META,
  STATUS_META,
  TONE_HEX,
  TONE_TEXT,
  cn,
  fmtDate,
  fmtMs,
  riskTone,
  titleCase,
} from "@/lib/utils";
import type {
  AgentProgress,
  AgentResult,
  AgentStatus,
  Assessment,
  Contribution,
  Decision,
  EvidenceItem,
  EvidenceKind,
  ReviewStatus,
  Trace,
} from "@/types";

export const AGENT_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  liveness_agent: ScanFace,
  document_agent: FileSearch,
  identity_agent: Fingerprint,
  device_agent: Smartphone,
  graph_agent: Network,
  challenge_agent: Zap,
};

/* ---------------------------------------------------------------- badges */
export function DecisionBadge({ decision, className }: { decision: Decision | null | undefined; className?: string }) {
  if (!decision) return <Badge>Pending</Badge>;
  const m = DECISION_META[decision];
  return (
    <Badge tone={m.tone} dot className={className}>
      {m.label}
    </Badge>
  );
}

export function ReviewBadge({ status }: { status: ReviewStatus }) {
  const m = REVIEW_META[status] ?? REVIEW_META.none;
  return <Badge tone={m.tone}>{m.label}</Badge>;
}

export function AgentStatusBadge({ status }: { status: AgentStatus }) {
  const m = STATUS_META[status];
  return <Badge tone={m.tone}>{m.label}</Badge>;
}

const KIND_META: Record<EvidenceKind, { label: string; icon: React.ComponentType<{ className?: string }>; tone: "info" | "violet" | "neutral" | "warn"; tip: string }> = {
  model_prediction: { label: "Model", icon: Brain, tone: "info", tip: "Output of a pretrained model (YuNet, SFace, Tesseract)" },
  heuristic: { label: "Heuristic", icon: FlaskConical, tone: "violet", tip: "Signal-processing indicator. Suggestive, never proof on its own." },
  rule: { label: "Rule", icon: Cpu, tone: "neutral", tip: "Deterministic check (format, checksum, reuse, policy)" },
  simulated: { label: "Simulated", icon: Bot, tone: "warn", tip: "Demonstration outcome chosen by an operator — not validated evidence" },
  unavailable: { label: "Unavailable", icon: CircleDashed, tone: "neutral", tip: "Evidence could not be produced; excluded from scoring" },
};

export function KindBadge({ kind }: { kind: EvidenceKind }) {
  const m = KIND_META[kind];
  const Icon = m.icon;
  return (
    <Tip content={m.tip}>
      <span>
        <Badge tone={m.tone} className="gap-1 px-1.5 py-0 text-[10.5px]">
          <Icon className="size-3" />
          {m.label}
        </Badge>
      </span>
    </Tip>
  );
}

/* ------------------------------------------------------------ risk gauge */
export function RiskGauge({ score, size = 168, label = "Identity risk" }: { score: number | null | undefined; size?: number; label?: string }) {
  const s = score ?? 0;
  const tone = riskTone(score);
  const r = size / 2 - 12;
  const c = Math.PI * r; // half circle
  const pct = Math.max(0, Math.min(100, s)) / 100;
  return (
    <div className="relative flex flex-col items-center" style={{ width: size }}>
      <svg width={size} height={size / 2 + 14} viewBox={`0 0 ${size} ${size / 2 + 14}`} role="img" aria-label={`${label} ${s.toFixed(0)} of 100`}>
        <defs>
          <linearGradient id="gauge-track" x1="0" x2="1">
            <stop offset="0%" stopColor="#10b981" stopOpacity="0.25" />
            <stop offset="45%" stopColor="#f59e0b" stopOpacity="0.25" />
            <stop offset="100%" stopColor="#ef4444" stopOpacity="0.25" />
          </linearGradient>
        </defs>
        <path d={`M 12 ${size / 2} A ${r} ${r} 0 0 1 ${size - 12} ${size / 2}`} fill="none" stroke="url(#gauge-track)" strokeWidth="10" strokeLinecap="round" />
        <motion.path
          d={`M 12 ${size / 2} A ${r} ${r} 0 0 1 ${size - 12} ${size / 2}`}
          fill="none"
          stroke={TONE_HEX[tone]}
          strokeWidth="10"
          strokeLinecap="round"
          strokeDasharray={c}
          initial={{ strokeDashoffset: c }}
          animate={{ strokeDashoffset: c * (1 - pct) }}
          transition={{ duration: 0.9, ease: "easeOut" }}
          style={{ filter: `drop-shadow(0 0 8px ${TONE_HEX[tone]}66)` }}
        />
      </svg>
      <div className="absolute top-[38%] flex flex-col items-center">
        <span className={cn("num text-[34px] font-semibold leading-none tracking-tight", TONE_TEXT[tone])}>{score == null ? "—" : s.toFixed(0)}</span>
        <span className="mt-1 text-[11px] text-fg-subtle">{label} / 100</span>
      </div>
    </div>
  );
}

export function RiskPill({ score }: { score: number | null | undefined }) {
  const tone = riskTone(score);
  return (
    <span className="inline-flex items-center gap-2">
      <span className="relative h-1.5 w-14 overflow-hidden rounded-full bg-surface-3">
        <span className="absolute inset-y-0 left-0 rounded-full" style={{ width: `${score ?? 0}%`, background: TONE_HEX[tone] }} />
      </span>
      <span className={cn("num w-7 text-right text-[13px] font-semibold", TONE_TEXT[tone])}>{score == null ? "—" : Math.round(score)}</span>
    </span>
  );
}

/* --------------------------------------------------------- evidence image */
export function EvidenceImage({
  documentId,
  alt,
  className,
  caption,
}: {
  documentId: string | null | undefined;
  alt: string;
  className?: string;
  caption?: React.ReactNode;
}) {
  const { url, error } = useAuthedImage(documentId);
  return (
    <figure className={cn("overflow-hidden rounded-lg border border-line bg-surface-2", className)}>
      <div className="grid aspect-[4/3] place-items-center bg-[repeating-conic-gradient(#0f1729_0_25%,#0c1322_0_50%)] bg-[length:16px_16px]">
        {url ? (
          <img src={url} alt={alt} className="max-h-full max-w-full object-contain" />
        ) : documentId && !error ? (
          <Loader2 className="size-5 animate-spin text-fg-subtle" />
        ) : (
          <div className="flex flex-col items-center gap-1 text-fg-subtle">
            <ImageOff className="size-5" />
            <span className="text-[11px]">Not available</span>
          </div>
        )}
      </div>
      {caption && <figcaption className="border-t border-line px-3 py-2 text-[12px] text-fg-muted">{caption}</figcaption>}
    </figure>
  );
}

/* ------------------------------------------------- contribution chart */
export function ContributionChart({ assessment }: { assessment: Assessment }) {
  const rows = [...assessment.contributions].sort((a, b) => b.contribution - a.contribution);
  const max = Math.max(25, ...rows.map((r) => r.contribution));
  const policyDelta = assessment.final_score - assessment.base_score;
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between text-[11.5px] text-fg-subtle">
        <span>{assessment.explanation?.chart_label ?? "Weighted risk contributions (not SHAP values)"}</span>
        <span className="num">points of final score</span>
      </div>
      {rows.map((c) => (
        <ContributionRow key={c.agent} c={c} max={max} />
      ))}
      {Math.abs(policyDelta) >= 0.5 && (
        <div className="grid grid-cols-[150px_1fr_52px] items-center gap-3">
          <span className="truncate text-[12.5px] text-fg-muted">Policy adjustment</span>
          <div className="relative h-6 rounded bg-surface-2">
            <motion.div
              className="absolute inset-y-0 left-0 rounded bg-[repeating-linear-gradient(135deg,#f59e0b55_0_6px,#f59e0b22_6px_12px)] ring-1 ring-warn/40"
              initial={{ width: 0 }}
              animate={{ width: `${(Math.abs(policyDelta) / Math.max(max, Math.abs(policyDelta))) * 100}%` }}
            />
          </div>
          <span className="num text-right text-[12.5px] font-semibold text-warn">{policyDelta > 0 ? "+" : ""}{policyDelta.toFixed(1)}</span>
        </div>
      )}
      <div className="flex items-center justify-between border-t border-line pt-3 text-[12.5px]">
        <span className="text-fg-muted">
          Weighted base <span className="num font-medium text-fg">{assessment.base_score.toFixed(1)}</span>
          {Math.abs(policyDelta) >= 0.5 && <> → policy-adjusted</>}
        </span>
        <span className="num font-semibold">{assessment.final_score.toFixed(1)} / 100</span>
      </div>
    </div>
  );
}

function ContributionRow({ c, max }: { c: Contribution; max: number }) {
  const Icon = AGENT_ICONS[c.agent] ?? Sparkles;
  const tone = riskTone(c.adjusted_risk);
  const missing = c.availability === "missing" || c.availability === "failed";
  return (
    <Tip
      content={
        <div className="space-y-0.5">
          <div className="font-medium">{c.label}</div>
          <div>Weight {c.weight.toFixed(2)} · confidence {c.confidence.toFixed(2)} → effective {c.effective_weight.toFixed(3)}</div>
          <div>Risk {c.risk.toFixed(1)}{c.adjusted_risk !== c.risk && ` → ${c.adjusted_risk.toFixed(1)}`}</div>
          {c.note && <div className="text-fg-muted">{c.note}</div>}
        </div>
      }
    >
      <div className="grid grid-cols-[150px_1fr_52px] items-center gap-3">
        <span className="flex min-w-0 items-center gap-2 text-[12.5px]">
          <Icon className="size-3.5 shrink-0 text-fg-subtle" />
          <span className={cn("truncate", missing && "text-fg-subtle line-through")}>{c.label}</span>
        </span>
        <div className="relative h-6 rounded bg-surface-2">
          {missing ? (
            <span className="absolute inset-0 flex items-center px-2 text-[11px] text-fg-subtle">{c.availability === "failed" ? "agent failed — excluded" : "missing evidence — weight redistributed"}</span>
          ) : (
            <>
              <motion.div
                className="absolute inset-y-0 left-0 rounded"
                style={{ background: `linear-gradient(90deg, ${TONE_HEX[tone]}cc, ${TONE_HEX[tone]}77)` }}
                initial={{ width: 0 }}
                animate={{ width: `${(c.contribution / max) * 100}%` }}
                transition={{ duration: 0.6 }}
              />
              <span className="absolute inset-y-0 right-2 flex items-center text-[10.5px] text-fg-subtle num">
                risk {c.adjusted_risk.toFixed(0)} · conf {c.confidence.toFixed(2)}
                {c.availability === "skipped_not_required" && " · skipped"}
              </span>
            </>
          )}
        </div>
        <span className={cn("num text-right text-[12.5px] font-semibold", missing ? "text-fg-subtle" : TONE_TEXT[tone])}>
          {missing ? "—" : c.contribution.toFixed(1)}
        </span>
      </div>
    </Tip>
  );
}

/* ------------------------------------------------------- live progress */
export function AgentProgressList({ agents, current }: { agents: Record<string, AgentProgress>; current?: string | null }) {
  const order = ["document_agent", "liveness_agent", "identity_agent", "device_agent", "graph_agent", "challenge_agent"];
  const keys = order.filter((k) => agents[k]);
  return (
    <ol className="space-y-2">
      {keys.map((k, i) => {
        const a = agents[k];
        const Icon = AGENT_ICONS[k] ?? Sparkles;
        const running = a.state === "running" || (a.state === "awaiting_input" && current === k);
        const done = a.state === "done";
        const skipped = a.state === "skipped" || a.state === "queued_skip";
        const tone = done ? riskTone(a.risk) : "neutral";
        return (
          <motion.li
            key={k}
            initial={{ opacity: 0, x: -6 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ delay: i * 0.04 }}
            className={cn(
              "flex items-center gap-3 rounded-lg border px-3 py-2.5 transition-colors",
              running ? "border-info/50 bg-info-soft/40" : "border-line bg-surface-2/60",
            )}
          >
            <div className={cn("grid size-8 shrink-0 place-items-center rounded-md", running ? "bg-info/20 text-info" : done ? "bg-surface-3 " + TONE_TEXT[tone] : "bg-surface-3 text-fg-subtle")}>
              {running ? <Loader2 className="size-4 animate-spin" /> : <Icon className="size-4" />}
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <span className="text-[13px] font-medium">{a.label ?? AGENT_LABELS[k]}</span>
                {done && a.status && <AgentStatusBadge status={a.status} />}
                {skipped && <Badge>Skipped</Badge>}
                {a.state === "awaiting_input" && <Badge tone="warn">Awaiting applicant</Badge>}
                {a.state === "failed" && <Badge tone="neutral">Failed · excluded</Badge>}
              </div>
              <p className="truncate text-[12px] text-fg-muted">
                {running ? (a.state === "awaiting_input" ? "Randomised challenge issued" : "Analysing evidence…") : a.headline ?? a.reason ?? (a.state === "pending" ? "Queued" : "")}
              </p>
            </div>
            {done && (
              <div className="text-right">
                <div className={cn("num text-[15px] font-semibold", TONE_TEXT[tone])}>{a.risk?.toFixed(0)}</div>
                <div className="num text-[10.5px] text-fg-subtle">{fmtMs(a.time_ms)}</div>
              </div>
            )}
          </motion.li>
        );
      })}
    </ol>
  );
}

/* ----------------------------------------------------------- timeline */
export function ExecutionTimeline({ trace }: { trace: Trace }) {
  type Item = { at: string; kind: "plan" | "exec" | "skip" | "trigger" | "score" | "final"; title: string; text: string; agent?: string; risk?: number; status?: AgentStatus };
  const items: Item[] = [];
  if (trace.started_at) items.push({ at: trace.started_at, kind: "plan", title: "Orchestrator planned execution", text: (trace.plan ?? []).map((p) => `${AGENT_LABELS[p.agent]}: ${p.execute === null ? "adaptive" : p.execute ? "run" : "skip"}`).join(" · ") });
  for (const s of trace.steps ?? []) {
    if (s.action === "executed") items.push({ at: s.at, kind: "exec", title: `${AGENT_LABELS[s.agent]} executed`, text: s.reason, agent: s.agent, risk: s.risk, status: s.status });
    else if (s.action === "skipped") items.push({ at: s.at, kind: "skip", title: `${AGENT_LABELS[s.agent]} skipped`, text: s.reason, agent: s.agent });
    else if (s.action === "challenge_issued") items.push({ at: s.at, kind: "trigger", title: "Adaptive challenge issued", text: s.reason, agent: s.agent });
  }
  for (const t of trace.adaptive_triggers ?? []) {
    if (t.agent === "graph_agent") items.push({ at: t.at, kind: "trigger", title: t.reason.startsWith("Retroactive") ? "Retroactive cluster escalation" : "Adaptive trigger: identity graph", text: t.reason, agent: t.agent });
  }
  for (const sc of trace.intermediate_scores ?? []) items.push({ at: sc.at, kind: "score", title: `${titleCase(sc.stage)} assessment`, text: `Score ${sc.score.toFixed(1)} (weighted base ${sc.base.toFixed(1)}) → ${DECISION_META[sc.decision]?.label}` });
  if (trace.final) items.push({ at: trace.final.at, kind: "final", title: "Final decision", text: trace.final.explanation });
  items.sort((a, b) => a.at.localeCompare(b.at));
  const dot: Record<Item["kind"], string> = { plan: "bg-info", exec: "bg-fg-muted", skip: "bg-surface-3 ring-1 ring-line-strong", trigger: "bg-warn", score: "bg-violet", final: "bg-ok" };
  return (
    <ol className="relative space-y-4 border-l border-line pl-5">
      {items.map((it, i) => (
        <li key={i} className="relative">
          <span className={cn("absolute -left-[26px] top-1 size-2.5 rounded-full", dot[it.kind], it.kind === "exec" && it.risk != null && "!bg-[var(--c)]")} style={it.risk != null ? ({ "--c": TONE_HEX[riskTone(it.risk)] } as React.CSSProperties) : undefined} />
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[13px] font-medium">{it.title}</span>
            {it.status && <AgentStatusBadge status={it.status} />}
            {it.risk != null && <span className={cn("num text-[12px] font-semibold", TONE_TEXT[riskTone(it.risk)])}>risk {it.risk.toFixed(0)}</span>}
            <span className="num ml-auto text-[11px] text-fg-subtle">{new Date(it.at).toLocaleTimeString()}</span>
          </div>
          <p className="mt-0.5 text-[12.5px] leading-relaxed text-fg-muted">{it.text}</p>
        </li>
      ))}
    </ol>
  );
}

/* --------------------------------------------------- agent evidence card */
export function AgentResultCard({ result, defaultOpen = false }: { result: AgentResult; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const Icon = AGENT_ICONS[result.agent_name] ?? Sparkles;
  const tone = result.status === "unavailable" || result.status === "skipped" || result.status === "error" ? "neutral" : riskTone(result.risk_score);
  return (
    <div className="rounded-lg border border-line bg-surface-2/50">
      <button onClick={() => setOpen((o) => !o)} className="flex w-full cursor-pointer items-center gap-3 px-4 py-3 text-left" aria-expanded={open}>
        <div className={cn("grid size-9 shrink-0 place-items-center rounded-md bg-surface-3", TONE_TEXT[tone])}>
          <Icon className="size-4" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[13.5px] font-semibold">{AGENT_LABELS[result.agent_name] ?? result.agent_name}</span>
            <AgentStatusBadge status={result.status} />
            {result.phase !== "initial" && <Badge tone="violet">{titleCase(result.phase)}</Badge>}
          </div>
          <p className="mt-0.5 truncate text-[12.5px] text-fg-muted">{result.reasons[0]}</p>
        </div>
        <div className="hidden text-right sm:block">
          <div className={cn("num text-[17px] font-semibold", TONE_TEXT[tone])}>{result.risk_score.toFixed(0)}</div>
          <div className="num text-[10.5px] text-fg-subtle">conf {result.confidence.toFixed(2)} · {fmtMs(result.execution_time_ms)}</div>
        </div>
        <ChevronDown className={cn("size-4 text-fg-subtle transition-transform", open && "rotate-180")} />
      </button>
      {open && (
        <div className="space-y-3 border-t border-line px-4 py-3">
          {result.reasons.length > 1 && (
            <ul className="space-y-1">
              {result.reasons.map((r, i) => (
                <li key={i} className="flex gap-2 text-[12.5px] text-fg-muted">
                  <span className="mt-1.5 size-1 shrink-0 rounded-full bg-fg-subtle" />
                  {r}
                </li>
              ))}
            </ul>
          )}
          <EvidenceTable items={result.evidence} />
          <div className="font-mono text-[10.5px] text-fg-subtle break-all">{result.model_version}</div>
        </div>
      )}
    </div>
  );
}

export function EvidenceTable({ items }: { items: EvidenceItem[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[12.5px]">
        <thead>
          <tr className="text-left text-fg-subtle">
            <th className="py-1.5 pr-3 font-medium">Signal</th>
            <th className="py-1.5 pr-3 font-medium">Type</th>
            <th className="py-1.5 pr-3 text-right font-medium">Risk</th>
            <th className="py-1.5 font-medium">Finding</th>
          </tr>
        </thead>
        <tbody>
          {items.map((e, i) => (
            <tr key={i} className="border-t border-line/70 align-top">
              <td className="py-2 pr-3 font-mono text-[11.5px] text-fg-muted whitespace-nowrap">
                {e.signal}
                {e.timestamp_s != null && <span className="ml-1 text-warn">@{e.timestamp_s.toFixed(2)}s</span>}
              </td>
              <td className="py-2 pr-3"><KindBadge kind={e.kind} /></td>
              <td className={cn("num py-2 pr-3 text-right font-semibold", e.risk == null ? "text-fg-subtle" : TONE_TEXT[riskTone(e.risk)])}>{e.risk == null ? "—" : e.risk.toFixed(0)}</td>
              <td className="py-2 text-fg">{e.description}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ------------------------------------------------- field comparison */
export function FieldComparison({ identity, document }: { identity?: AgentResult; document?: AgentResult }) {
  const fields = (identity?.details?.fields ?? {}) as Record<string, { submitted?: string; document?: string | null; status: string; similarity?: number; ocr_corrected?: boolean }>;
  const extracted = (document?.details?.extracted_fields ?? {}) as Record<string, string>;
  const face = identity?.details?.face as { status: string; cosine_similarity?: number; threshold?: number; note?: string } | undefined;
  const suspicious: string[] = document?.details?.suspicious_fields ?? [];
  const rows = Object.entries(fields);
  if (!rows.length && !face) return <p className="text-[13px] text-fg-muted">Cross-check unavailable.</p>;
  const statusTone = (s: string) => (s === "match" || s === "valid" ? "ok" : s === "partial" ? "warn" : s === "mismatch" || s === "expired" ? "bad" : "neutral");
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[12.5px]">
        <thead>
          <tr className="text-left text-fg-subtle">
            <th className="py-1.5 pr-3 font-medium">Field</th>
            <th className="py-1.5 pr-3 font-medium">Applicant entered</th>
            <th className="py-1.5 pr-3 font-medium">Document (OCR)</th>
            <th className="py-1.5 font-medium">Result</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([k, v]) => (
            <tr key={k} className="border-t border-line/70">
              <td className="py-2 pr-3 text-fg-muted">
                {titleCase(k)}
                {suspicious.includes(k) && (
                  <Tip content="Forensic anomaly detected on this field">
                    <AlertTriangle className="ml-1.5 inline size-3.5 text-bad" />
                  </Tip>
                )}
              </td>
              <td className="py-2 pr-3 font-medium">{v.submitted ?? "—"}</td>
              <td className="py-2 pr-3 font-medium">{k === "document_number" ? extracted.document_number ?? "—" : v.document ?? extracted[k] ?? "—"}</td>
              <td className="py-2">
                <Badge tone={statusTone(v.status)}>
                  {titleCase(v.status)}
                  {v.similarity != null && v.status !== "match" && ` · ${v.similarity.toFixed(0)}%`}
                </Badge>
                {v.ocr_corrected && <span className="ml-2 text-[11px] text-fg-subtle">OCR-corrected</span>}
              </td>
            </tr>
          ))}
          {face && (
            <tr className="border-t border-line/70">
              <td className="py-2 pr-3 text-fg-muted">Face</td>
              <td className="py-2 pr-3 font-medium">Selfie</td>
              <td className="py-2 pr-3 font-medium">Document photo</td>
              <td className="py-2">
                <Badge tone={statusTone(face.status)}>
                  {titleCase(face.status)}
                  {face.cosine_similarity != null && ` · cos ${face.cosine_similarity.toFixed(2)}`}
                </Badge>
              </td>
            </tr>
          )}
        </tbody>
      </table>
      {face?.note && <p className="mt-2 text-[11.5px] text-fg-subtle">{face.note}. Reference threshold {face.threshold}.</p>}
    </div>
  );
}

/* --------------------------------------------------- explanation block */
export function ExplanationPanel({ assessment }: { assessment: Assessment }) {
  const e = assessment.explanation;
  return (
    <div className="space-y-4">
      <p className="text-[13.5px] leading-relaxed">{e.summary}</p>
      {e.policy_rules.length > 0 && (
        <div className="space-y-1.5">
          <div className="label-xs">Policy rules applied</div>
          {e.policy_rules.map((r, i) => (
            <div key={i} className="flex items-start gap-2 rounded-md border border-warn/25 bg-warn-soft/30 px-3 py-2 text-[12.5px]">
              <ShieldAlert className="mt-0.5 size-3.5 shrink-0 text-warn" />
              <div>
                <span className="font-mono text-[11px] text-warn">{r.rule}</span>
                <div className="text-fg">{r.description}</div>
                <div className="text-fg-subtle">→ {r.effect}</div>
              </div>
            </div>
          ))}
        </div>
      )}
      <div className="grid gap-4 md:grid-cols-2">
        <FindingList title="Risk indicators" items={e.negative_findings} icon={<AlertTriangle className="size-3.5 text-bad" />} empty="No risk indicators" />
        <FindingList title="Supporting findings" items={e.positive_findings} icon={<CheckCircle2 className="size-3.5 text-ok" />} empty="—" />
      </div>
      {e.missing_evidence.length > 0 && (
        <FindingList title="Missing or unavailable evidence" items={e.missing_evidence} icon={<CircleDashed className="size-3.5 text-fg-subtle" />} empty="" />
      )}
    </div>
  );
}

function FindingList({ title, items, icon, empty }: { title: string; items: string[]; icon: React.ReactNode; empty: string }) {
  return (
    <div>
      <div className="label-xs mb-2">{title}</div>
      {items.length === 0 ? (
        <p className="text-[12.5px] text-fg-subtle">{empty}</p>
      ) : (
        <ul className="space-y-1.5">
          {items.map((t, i) => (
            <li key={i} className="flex gap-2 text-[12.5px] leading-relaxed text-fg-muted">
              <span className="mt-0.5 shrink-0">{icon}</span>
              {t}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function ScoreHistory({ assessments }: { assessments: Assessment[] }) {
  if (assessments.length < 2) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 text-[12.5px]">
      {assessments.map((a, i) => (
        <span key={a.id} className="flex items-center gap-2">
          {i > 0 && <span className="text-fg-subtle">→</span>}
          <span className="rounded-md border border-line bg-surface-2 px-2 py-1">
            <span className="text-fg-subtle">{titleCase(a.stage)}</span>{" "}
            <span className={cn("num font-semibold", TONE_TEXT[riskTone(a.final_score)])}>{a.final_score.toFixed(0)}</span>{" "}
            <span className="text-fg-muted">{DECISION_META[a.decision].short}</span>
          </span>
        </span>
      ))}
    </div>
  );
}

export function MetaRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 py-1.5 text-[13px]">
      <span className="text-fg-muted">{label}</span>
      <span className="min-w-0 text-right font-medium break-words">{children}</span>
    </div>
  );
}

export function TimeAgo({ iso }: { iso: string }) {
  return (
    <span className="inline-flex items-center gap-1 text-fg-muted">
      <Clock className="size-3" />
      {fmtDate(iso)}
    </span>
  );
}



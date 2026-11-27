import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Dashboard, Decision } from "@/types";
import { DECISION_META, TONE_HEX, cn } from "@/lib/utils";

const AXIS = { stroke: "#5f6e8c", fontSize: 11, tickLine: false, axisLine: false } as const;
const GRID = { stroke: "#1d2a45", strokeDasharray: "3 4", vertical: false } as const;
export const DECISION_COLORS: Record<Decision, string> = {
  approve: TONE_HEX.ok,
  recapture: TONE_HEX.info,
  live_verification: "#fbbf24",
  human_review: "#f97316",
  reject: TONE_HEX.bad,
};

function TooltipBox({ active, payload, label }: { active?: boolean; payload?: { name: string; value: number; color?: string; fill?: string }[]; label?: string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md border border-line-strong bg-surface-3 px-3 py-2 text-[12px] shadow-xl">
      {label && <div className="mb-1 font-medium">{label}</div>}
      {payload.map((p) => (
        <div key={p.name} className="flex items-center gap-2 text-fg-muted">
          <span className="size-2 rounded-sm" style={{ background: p.color ?? p.fill }} />
          {p.name}: <span className="num font-medium text-fg">{p.value}</span>
        </div>
      ))}
    </div>
  );
}

export function RiskDistributionChart({ data }: { data: Dashboard["risk_distribution"] }) {
  const color = (i: number) => (i >= 8 ? TONE_HEX.bad : i >= 6 ? "#f97316" : i >= 4 ? TONE_HEX.warn : i >= 2 ? TONE_HEX.info : TONE_HEX.ok);
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data} margin={{ top: 8, right: 4, left: -20, bottom: 0 }}>
        <CartesianGrid {...GRID} />
        <XAxis dataKey="bucket" {...AXIS} interval={0} tick={{ fontSize: 10 }} tickFormatter={(b: string) => b.split("-")[0]} />
        <YAxis {...AXIS} allowDecimals={false} />
        <Tooltip content={<TooltipBox />} cursor={{ fill: "#ffffff08" }} />
        <Bar dataKey="count" name="Sessions" radius={[4, 4, 0, 0]}>
          {data.map((_, i) => (
            <Cell key={i} fill={color(i)} fillOpacity={0.85} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function TrendChart({ data }: { data: Dashboard["trend"] }) {
  const series: Decision[] = ["approve", "recapture", "live_verification", "human_review", "reject"];
  const fmt = (d: string) => new Date(d).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  return (
    <ResponsiveContainer width="100%" height={240}>
      <BarChart data={data} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
        <CartesianGrid {...GRID} />
        <XAxis dataKey="date" {...AXIS} tickFormatter={fmt} minTickGap={24} />
        <YAxis {...AXIS} allowDecimals={false} />
        <Tooltip content={<TooltipBox />} labelFormatter={fmt} cursor={{ fill: "#ffffff08" }} />
        {series.map((s, i) => (
          <Bar key={s} dataKey={s} name={DECISION_META[s].short} stackId="1" fill={DECISION_COLORS[s]} fillOpacity={0.85} radius={i === series.length - 1 ? [3, 3, 0, 0] : 0} />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

export function DecisionDonut({ data }: { data: Dashboard["decision_distribution"] }) {
  const total = data.reduce((s, d) => s + d.count, 0);
  return (
    <div className="flex items-center gap-6">
      <div className="relative size-[168px] shrink-0">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={data} dataKey="count" nameKey="label" innerRadius={56} outerRadius={78} paddingAngle={2} stroke="none">
              {data.map((d) => (
                <Cell key={d.decision} fill={DECISION_COLORS[d.decision]} />
              ))}
            </Pie>
            <Tooltip content={<TooltipBox />} />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 grid place-items-center text-center">
          <div>
            <div className="num text-2xl font-semibold">{total}</div>
            <div className="text-[11px] text-fg-subtle">decided</div>
          </div>
        </div>
      </div>
      <ul className="min-w-0 flex-1 space-y-2">
        {data.map((d) => (
          <li key={d.decision} className="flex items-center gap-2 text-[12.5px]">
            <span className="size-2.5 rounded-sm" style={{ background: DECISION_COLORS[d.decision] }} />
            <span className="flex-1 truncate text-fg-muted" title={d.label}>{DECISION_META[d.decision].short}</span>
            <span className="num font-medium">{d.count}</span>
            <span className="num w-10 text-right text-fg-subtle">{total ? Math.round((d.count / total) * 100) : 0}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function AgentPerformanceChart({ data }: { data: Dashboard["agents"] }) {
  const maxT = Math.max(1, ...data.map((a) => a.avg_time_ms));
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-[120px_1fr_48px_48px] gap-3 text-[10.5px] uppercase tracking-wider text-fg-subtle">
        <span>Agent</span><span>Avg execution time</span><span className="text-right">ms</span><span className="text-right">Flag</span>
      </div>
      {data.map((a) => (
        <div key={a.agent} className="grid grid-cols-[120px_1fr_48px_48px] items-center gap-3 text-[12.5px]">
          <span className="truncate text-fg-muted">{a.label}</span>
          <div className="h-2 overflow-hidden rounded-full bg-surface-3">
            <div className="h-full rounded-full bg-info" style={{ width: `${Math.max(2, (a.avg_time_ms / maxT) * 100)}%` }} />
          </div>
          <span className="num text-right">{Math.round(a.avg_time_ms)}</span>
          <span className="num text-right text-violet">{Math.round((a.flag_rate ?? 0) * 100)}%</span>
        </div>
      ))}
      <p className="text-[11px] text-fg-subtle">Flag = share of runs with agent risk ≥ 50. Graph agent is skipped when no shared identifiers exist.</p>
    </div>
  );
}

export function ConfusionMatrix({ cm }: { cm: { tp: number; fp: number; tn: number; fn: number } }) {
  const cells = [
    { label: "True negative", sub: "genuine → not flagged", v: cm.tn, good: true },
    { label: "False positive", sub: "genuine → flagged", v: cm.fp, good: false },
    { label: "False negative", sub: "fraud → not flagged", v: cm.fn, good: false },
    { label: "True positive", sub: "fraud → flagged", v: cm.tp, good: true },
  ];
  const max = Math.max(...cells.map((c) => c.v), 1);
  return (
    <div>
      <div className="grid grid-cols-[72px_1fr_1fr] gap-2 text-[11px] text-fg-subtle">
        <div />
        <div className="text-center">Predicted: not flagged</div>
        <div className="text-center">Predicted: flagged</div>
      </div>
      {[0, 1].map((row) => (
        <div key={row} className="mt-2 grid grid-cols-[72px_1fr_1fr] gap-2">
          <div className="flex items-center text-[11px] text-fg-subtle">Actual: {row === 0 ? "genuine" : "fraud"}</div>
          {cells.slice(row * 2, row * 2 + 2).map((c) => (
            <div
              key={c.label}
              className={cn("rounded-lg border p-4 text-center", c.good ? "border-ok/30" : "border-bad/30")}
              style={{ background: `${c.good ? TONE_HEX.ok : TONE_HEX.bad}${Math.round(10 + (c.v / max) * 40).toString(16).padStart(2, "0")}` }}
            >
              <div className="num text-2xl font-semibold">{c.v}</div>
              <div className="mt-1 text-[12px] font-medium">{c.label}</div>
              <div className="text-[11px] text-fg-muted">{c.sub}</div>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

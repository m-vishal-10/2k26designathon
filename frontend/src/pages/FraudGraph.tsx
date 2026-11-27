import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { forceCenter, forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type SimulationLinkDatum, type SimulationNodeDatum } from "d3-force";
import { type LucideIcon, ArrowUpRight, Mail, Maximize2, Minus, Network, Phone, Plus, Router, Smartphone, UserRound, IdCard } from "lucide-react";
import { api } from "@/services/api";
import { useApi } from "@/hooks/useApi";
import { Badge, Button, Card, CardBody, CardHeader, EmptyState, ErrorBanner, Skeleton } from "@/components/ui";
import { DecisionBadge, RiskPill } from "@/components/sentinel";
import { PageHeader } from "@/layouts/AppLayout";
import { TONE_HEX, cn, riskTone, titleCase } from "@/lib/utils";
import type { GraphCluster, GraphNode } from "@/types";

type SimNode = GraphNode & SimulationNodeDatum;
type SimLink = SimulationLinkDatum<SimNode> & { relation: string };

const TYPE_STYLE: Record<GraphNode["type"], { color: string; icon: LucideIcon; label: string }> = {
  applicant: { color: "#e6ebf5", icon: UserRound, label: "Applicant" },
  device: { color: "#8b5cf6", icon: Smartphone, label: "Device" },
  ip: { color: "#3b82f6", icon: Router, label: "IP address" },
  phone: { color: "#14b8a6", icon: Phone, label: "Phone" },
  email: { color: "#ec4899", icon: Mail, label: "Email" },
  document: { color: "#f59e0b", icon: IdCard, label: "Document no." },
};

const W = 1100;
const H = 720;

function layout(nodes: GraphNode[], edges: { source: string; target: string; relation: string }[], clusters: GraphCluster[]) {
  const sn: SimNode[] = nodes.map((n) => ({ ...n }));
  const byId = new Map(sn.map((n) => [n.id, n]));
  const links: SimLink[] = edges.filter((e) => byId.has(e.source) && byId.has(e.target)).map((e) => ({ source: e.source, target: e.target, relation: e.relation }));
  // Arrange clusters on a grid so they separate visually.
  // Suspicious (large) clusters get the top row; small benign links fill the rows below.
  const big = clusters.filter((c) => c.size >= 4);
  const small = clusters.filter((c) => c.size < 4);
  const M = 90;
  const centre = new Map<string, { x: number; y: number }>();
  big.forEach((c, i) => centre.set(c.cluster_id, { x: M + ((i + 0.5) * (W - 2 * M)) / Math.max(1, big.length), y: big.length ? H * 0.3 : H / 2 }));
  const cols = Math.max(1, Math.min(6, small.length));
  const rows = Math.ceil(small.length / cols);
  small.forEach((c, i) => centre.set(c.cluster_id, {
    x: M + (((i % cols) + 0.5) * (W - 2 * M)) / cols,
    y: (big.length ? H * 0.62 : M) + ((Math.floor(i / cols) + 0.5) * (H * (big.length ? 0.38 : 1) - M)) / Math.max(1, rows),
  }));
  for (const n of sn) {
    const c = centre.get(n.cluster_id) ?? { x: W / 2, y: H / 2 };
    n.x = c.x + (Math.random() - 0.5) * 40;
    n.y = c.y + (Math.random() - 0.5) * 40;
  }
  const sim = forceSimulation(sn)
    .force("link", forceLink<SimNode, SimLink>(links).id((d) => d.id).distance(58).strength(0.7))
    .force("charge", forceManyBody().strength(-150).distanceMax(220))
    .force("collide", forceCollide(20))
    .force("x", forceX<SimNode>((d) => centre.get(d.cluster_id)?.x ?? W / 2).strength(0.18))
    .force("y", forceY<SimNode>((d) => centre.get(d.cluster_id)?.y ?? H / 2).strength(0.18))
    .force("center", forceCenter(W / 2, H / 2).strength(0.02))
    .stop();
  for (let i = 0; i < 320; i++) sim.tick();
  return { nodes: sn, links };
}

export default function FraudGraph() {
  const [params, setParams] = useSearchParams();
  const { data, error, loading, reload } = useApi(() => api.graph(), []);
  const [selected, setSelected] = useState<string | null>(null);
  const activeCluster = params.get("cluster");
  const [view, setView] = useState({ k: 1, x: 0, y: 0 });
  const drag = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);

  const graph = useMemo(() => (data ? layout(data.nodes, data.edges, data.clusters) : null), [data]);
  const node = graph?.nodes.find((n) => n.id === selected) ?? null;
  const cluster = data?.clusters.find((c) => c.cluster_id === (activeCluster ?? node?.cluster_id)) ?? null;

  const focusCluster = (id: string | null) => {
    if (id) setParams({ cluster: id });
    else setParams({});
    if (!graph || !id) return setView({ k: 1, x: 0, y: 0 });
    const ns = graph.nodes.filter((n) => n.cluster_id === id);
    const xs = ns.map((n) => n.x ?? 0);
    const ys = ns.map((n) => n.y ?? 0);
    const [minX, maxX, minY, maxY] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const k = Math.min(2.6, Math.max(0.8, Math.min(W / (maxX - minX + 160), H / (maxY - minY + 160))));
    setView({ k, x: W / 2 - ((minX + maxX) / 2) * k, y: H / 2 - ((minY + maxY) / 2) * k });
  };

  useEffect(() => {
    if (graph && activeCluster) focusCluster(activeCluster);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [graph]);

  const neighbours = useMemo(() => {
    if (!graph || !selected) return new Set<string>();
    const s = new Set<string>([selected]);
    for (const l of graph.links) {
      const a = (l.source as SimNode).id, b = (l.target as SimNode).id;
      if (a === selected) s.add(b);
      if (b === selected) s.add(a);
    }
    return s;
  }, [graph, selected]);

  const onWheel = (e: React.WheelEvent) => {
    const rect = svgRef.current!.getBoundingClientRect();
    const mx = ((e.clientX - rect.left) / rect.width) * W;
    const my = ((e.clientY - rect.top) / rect.height) * H;
    const k = Math.min(4, Math.max(0.4, view.k * (e.deltaY < 0 ? 1.12 : 1 / 1.12)));
    setView({ k, x: mx - ((mx - view.x) / view.k) * k, y: my - ((my - view.y) / view.k) * k });
  };

  return (
    <>
      <PageHeader
        eyebrow="Synthetic identity link analysis"
        title="Fraud network graph"
        subtitle="Applicants connected through shared devices, IP addresses, phone numbers, emails and document numbers (NetworkX connected components). Only identifiers shared by two or more identities are shown."
      />
      {!!error && <ErrorBanner error={error} onRetry={() => reload()} />}
      {loading || !data || !graph ? (
        <Skeleton className="h-[600px]" />
      ) : data.nodes.length === 0 ? (
        <Card><EmptyState icon={<Network />} title="No linked applications yet" text="Clusters appear once identities share devices or identifiers." /></Card>
      ) : (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
          <Card className="relative overflow-hidden">
            <div className="absolute left-4 top-4 z-10 flex flex-wrap gap-1.5">
              {Object.entries(TYPE_STYLE).map(([k, s]) => (
                <span key={k} className="flex items-center gap-1.5 rounded-md border border-line bg-surface/90 px-2 py-1 text-[11px] text-fg-muted">
                  <span className="size-2 rounded-full" style={{ background: s.color }} /> {s.label}
                </span>
              ))}
              <span className="flex items-center gap-1.5 rounded-md border border-line bg-surface/90 px-2 py-1 text-[11px] text-fg-muted">
                <span className="size-2 rounded-full ring-2 ring-bad" /> Flagged applicant
              </span>
            </div>
            <div className="absolute right-4 top-4 z-10 flex gap-1">
              <Button size="icon" variant="secondary" aria-label="Zoom in" onClick={() => setView((v) => ({ ...v, k: Math.min(4, v.k * 1.2) }))}><Plus /></Button>
              <Button size="icon" variant="secondary" aria-label="Zoom out" onClick={() => setView((v) => ({ ...v, k: Math.max(0.4, v.k / 1.2) }))}><Minus /></Button>
              <Button size="icon" variant="secondary" aria-label="Reset view" onClick={() => { setSelected(null); focusCluster(null); }}><Maximize2 /></Button>
            </div>
            <svg
              ref={svgRef}
              viewBox={`0 0 ${W} ${H}`}
              className="h-[640px] w-full cursor-grab touch-none select-none active:cursor-grabbing"
              onWheel={onWheel}
              onPointerDown={(e) => { drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y }; }}
              onPointerMove={(e) => {
                if (!drag.current) return;
                const rect = svgRef.current!.getBoundingClientRect();
                const s = W / rect.width;
                setView((v) => ({ ...v, x: drag.current!.vx + (e.clientX - drag.current!.x) * s, y: drag.current!.vy + (e.clientY - drag.current!.y) * s }));
              }}
              onPointerUp={() => (drag.current = null)}
              onPointerLeave={() => (drag.current = null)}
              role="img"
              aria-label="Fraud network graph"
            >
              <defs>
                <radialGradient id="hot" r="0.5"><stop offset="0%" stopColor="#ef4444" stopOpacity="0.22" /><stop offset="100%" stopColor="#ef4444" stopOpacity="0" /></radialGradient>
              </defs>
              <g transform={`translate(${view.x},${view.y}) scale(${view.k})`}>
                {data.clusters.filter((c) => c.risk >= 50).map((c) => {
                  const ns = graph.nodes.filter((n) => n.cluster_id === c.cluster_id);
                  const cx = ns.reduce((s, n) => s + (n.x ?? 0), 0) / ns.length;
                  const cy = ns.reduce((s, n) => s + (n.y ?? 0), 0) / ns.length;
                  const r = Math.max(60, ...ns.map((n) => Math.hypot((n.x ?? 0) - cx, (n.y ?? 0) - cy))) + 30;
                  const active = cluster?.cluster_id === c.cluster_id;
                  return (
                    <g key={c.cluster_id} onClick={() => focusCluster(c.cluster_id)} className="cursor-pointer">
                      <circle cx={cx} cy={cy} r={r} fill="url(#hot)" />
                      <circle cx={cx} cy={cy} r={r} fill="none" stroke="#ef4444" strokeOpacity={active ? 0.8 : 0.3} strokeDasharray="4 6" strokeWidth={active ? 1.6 : 1} />
                      <text x={cx} y={cy - r - 6} textAnchor="middle" fontSize="11" fill="#ef4444" fillOpacity={0.9} className="font-mono">{c.cluster_id} · risk {c.risk.toFixed(0)}</text>
                    </g>
                  );
                })}
                {graph.links.map((l, i) => {
                  const s = l.source as SimNode, t = l.target as SimNode;
                  const hl = selected ? neighbours.has(s.id) && neighbours.has(t.id) : cluster ? s.cluster_id === cluster.cluster_id : true;
                  return <line key={i} x1={s.x} y1={s.y} x2={t.x} y2={t.y} stroke={TYPE_STYLE[t.type]?.color ?? "#5f6e8c"} strokeOpacity={hl ? 0.55 : 0.08} strokeWidth={hl ? 1.4 : 1} />;
                })}
                {graph.nodes.map((n) => {
                  const dim = selected ? !neighbours.has(n.id) : cluster ? n.cluster_id !== cluster.cluster_id : false;
                  const isApp = n.type === "applicant";
                  const color = isApp ? TONE_HEX[riskTone(n.risk)] : TYPE_STYLE[n.type].color;
                  const r = isApp ? 9 : 5 + Math.min(6, n.degree);
                  return (
                    <g key={n.id} transform={`translate(${n.x},${n.y})`} opacity={dim ? 0.18 : 1} className="cursor-pointer" onClick={(e) => { e.stopPropagation(); setSelected(n.id === selected ? null : n.id); }}>
                      {isApp ? (
                        <>
                          {n.flagged && <circle r={r + 4} fill="none" stroke="#ef4444" strokeWidth={1.5} />}
                          <circle r={r} fill={color} fillOpacity={0.9} stroke={n.id === selected ? "#fff" : "#070b16"} strokeWidth={2} />
                        </>
                      ) : (
                        <rect x={-r} y={-r} width={r * 2} height={r * 2} rx={n.type === "device" ? 2 : r} transform={n.type === "ip" ? "rotate(45)" : undefined} fill="#0c1222" stroke={color} strokeWidth={2} />
                      )}
                      {(isApp || n.degree >= 3 || n.id === selected) && (
                        <text y={r + 12} textAnchor="middle" fontSize="9.5" fill="#93a1bd" className={isApp ? "" : "font-mono"}>
                          {n.label.length > 20 ? n.label.slice(0, 18) + "…" : n.label}
                        </text>
                      )}
                    </g>
                  );
                })}
              </g>
            </svg>
          </Card>

          <div className="space-y-5">
            <Card>
              <CardHeader title="Clusters" subtitle={`${data.stats.clusters} clusters · ${data.stats.suspicious_clusters} suspicious · ${data.stats.applicants_in_clusters} linked identities`} />
              <div className="max-h-[300px] overflow-y-auto px-2 pb-2">
                {data.clusters.map((c) => (
                  <button key={c.cluster_id} onClick={() => { setSelected(null); focusCluster(c.cluster_id); }} className={cn("flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-3 py-2 text-left hover:bg-surface-2", cluster?.cluster_id === c.cluster_id && "bg-surface-3")}>
                    <div className="min-w-0">
                      <div className="font-mono text-[12px]">{c.cluster_id}</div>
                      <div className="truncate text-[11.5px] text-fg-muted">{c.size} identities · {c.shared_identifier_types.join(", ")}</div>
                    </div>
                    <RiskPill score={c.risk} />
                  </button>
                ))}
              </div>
            </Card>
            {node ? <NodeInspector node={node} graphNodes={graph.nodes} links={graph.links} /> : cluster ? <ClusterInspector cluster={cluster} nodes={graph.nodes} /> : (
              <Card><EmptyState icon={<Network />} title="Select a node or cluster" text="Click any applicant or identifier to inspect its relationships." /></Card>
            )}
          </div>
        </div>
      )}
    </>
  );
}

function ClusterInspector({ cluster, nodes }: { cluster: GraphCluster; nodes: SimNode[] }) {
  const apps = nodes.filter((n) => n.cluster_id === cluster.cluster_id && n.type === "applicant");
  return (
    <Card>
      <CardHeader title={<span className="font-mono">{cluster.cluster_id}</span>} subtitle="Cluster-level risk indicators" action={<RiskPill score={cluster.risk} />} />
      <CardBody className="space-y-4">
        <div className="grid grid-cols-2 gap-2 text-center text-[11.5px]">
          {Object.entries(cluster.components).map(([k, v]) => (
            <div key={k} className="rounded-md border border-line bg-surface-2/60 py-2">
              <div className="num text-[15px] font-semibold" style={{ color: TONE_HEX[riskTone(v)] }}>{Math.round(v)}</div>
              <div className="text-fg-subtle">{titleCase(k)}</div>
            </div>
          ))}
        </div>
        <div>
          <div className="label-xs mb-1.5">Hub identifiers</div>
          {cluster.hub_identifiers.map(([t, l, d]) => (
            <div key={t + l} className="flex justify-between py-1 text-[12.5px]"><span className="text-fg-muted">{titleCase(t)} <span className="font-mono">{l}</span></span><span className="num">{d} links</span></div>
          ))}
        </div>
        <div>
          <div className="label-xs mb-1.5">Applicants ({apps.length}) · {cluster.flagged_count} flagged</div>
          <ul className="space-y-1">
            {apps.map((a) => (
              <li key={a.id} className="flex items-center justify-between gap-2 text-[12.5px]">
                <span className="truncate">{a.label} {a.flagged && <Badge tone="bad" className="ml-1">Flagged</Badge>}</span>
                <Link to={`/review/${a.session_id}`} className="shrink-0 text-info hover:underline">Open <ArrowUpRight className="inline size-3" /></Link>
              </li>
            ))}
          </ul>
        </div>
      </CardBody>
    </Card>
  );
}

function NodeInspector({ node, graphNodes, links }: { node: SimNode; graphNodes: SimNode[]; links: SimLink[] }) {
  const style = TYPE_STYLE[node.type];
  const Icon = style.icon;
  const neighbourIds = links.flatMap((l) => {
    const a = (l.source as SimNode).id, b = (l.target as SimNode).id;
    return a === node.id ? [b] : b === node.id ? [a] : [];
  });
  const neighbours = graphNodes.filter((n) => neighbourIds.includes(n.id));
  return (
    <Card>
      <CardHeader title={<span className="flex items-center gap-2"><Icon className="size-4" style={{ color: style.color } as React.CSSProperties} /> {node.label}</span>} subtitle={`${style.label} · ${node.degree} relationship(s) · ${node.cluster_id}`} />
      <CardBody className="space-y-3">
        {node.type === "applicant" && node.summary && (
          <div className="space-y-2 rounded-lg border border-line bg-surface-2/60 p-3 text-[12.5px]">
            <div className="flex items-center justify-between"><DecisionBadge decision={node.summary.decision} /><RiskPill score={node.summary.risk_score} /></div>
            <p className="text-fg-muted">{node.summary.primary_reason}</p>
            {node.ground_truth && <div className="text-fg-subtle">Synthetic ground truth: {node.ground_truth}</div>}
            <Button size="sm" variant="secondary" asChild className="w-full"><Link to={`/review/${node.session_id}`}>Open investigation <ArrowUpRight /></Link></Button>
          </div>
        )}
        <div className="label-xs">{node.type === "applicant" ? "Shared identifiers" : "Identities using this identifier"}</div>
        <ul className="space-y-1.5">
          {neighbours.map((n) => {
            const s = TYPE_STYLE[n.type];
            return (
              <li key={n.id} className="flex items-center justify-between gap-2 text-[12.5px]">
                <span className="flex min-w-0 items-center gap-2"><span className="size-2 shrink-0 rounded-full" style={{ background: n.type === "applicant" ? TONE_HEX[riskTone(n.risk)] : s.color }} /><span className={cn("truncate", n.type !== "applicant" && "font-mono")}>{n.label}</span></span>
                {n.type === "applicant" ? (
                  <Link to={`/review/${n.session_id}`} className="shrink-0 text-info hover:underline">Open</Link>
                ) : (
                  <span className="text-fg-subtle">{s.label}</span>
                )}
              </li>
            );
          })}
        </ul>
      </CardBody>
    </Card>
  );
}

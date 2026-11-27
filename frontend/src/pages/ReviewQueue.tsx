import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowDown, ArrowUp, ChevronsUpDown, Inbox, Search } from "lucide-react";
import { api, type QueueFilter } from "@/services/api";
import { useApi } from "@/hooks/useApi";
import { Badge, Card, EmptyState, ErrorBanner, Input, Select, Skeleton, Tabs } from "@/components/ui";
import { DecisionBadge, ReviewBadge, RiskPill } from "@/components/sentinel";
import { PageHeader } from "@/layouts/AppLayout";
import { cn, fmtDate, titleCase } from "@/lib/utils";

type SortKey = "risk_score" | "submitted_at" | "applicant_name";

const FILTERS: { value: QueueFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "high_risk", label: "High risk" },
  { value: "pending_review", label: "Pending review" },
  { value: "recapture_requested", label: "Recapture requested" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
];

const CATEGORY_TONE: Record<string, "ok" | "info" | "warn" | "bad" | "neutral"> = { low: "ok", moderate: "info", elevated: "warn", high: "bad", critical: "bad", unscored: "neutral" };

export default function ReviewQueue() {
  const navigate = useNavigate();
  const [filter, setFilter] = useState<QueueFilter>("pending_review");
  const [sort, setSort] = useState<SortKey>("risk_score");
  const [order, setOrder] = useState<"asc" | "desc">("desc");
  const [search, setSearch] = useState("");
  const [source, setSource] = useState("all");
  const { data, error, loading, reload } = useApi(() => api.queue({ filter, sort, order, search: search.trim() || undefined, source }), [filter, sort, order, search, source]);

  const toggleSort = (k: SortKey) => {
    if (sort === k) setOrder((o) => (o === "asc" ? "desc" : "asc"));
    else {
      setSort(k);
      setOrder(k === "applicant_name" ? "asc" : "desc");
    }
  };
  const items = data?.items ?? [];
  const tabItems = useMemo(() => FILTERS.map((f) => ({ ...f, count: data?.counts?.[f.value] })), [data]);

  const SortHead = ({ k, children, className }: { k: SortKey; children: React.ReactNode; className?: string }) => (
    <th className={cn("px-3 py-2.5 font-medium", className)} aria-sort={sort === k ? (order === "asc" ? "ascending" : "descending") : "none"}>
      <button className="inline-flex cursor-pointer items-center gap-1 hover:text-fg" onClick={() => toggleSort(k)}>
        {children}
        {sort === k ? order === "asc" ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" /> : <ChevronsUpDown className="size-3 opacity-50" />}
      </button>
    </th>
  );

  return (
    <>
      <PageHeader eyebrow="Human-in-the-loop" title="Reviewer queue" subtitle="Cases routed by the decision policy. Open a case for side-by-side evidence, then approve, reject or request additional verification." />
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <Tabs value={filter} onChange={setFilter} items={tabItems} />
        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-fg-subtle" />
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search name or session" className="w-60 pl-9" aria-label="Search" />
          </div>
          <Select value={source} onChange={(e) => setSource(e.target.value)} className="w-36" aria-label="Source">
            <option value="all">All sources</option>
            <option value="live">Live sessions</option>
            <option value="synthetic">Synthetic</option>
          </Select>
        </div>
      </div>
      {!!error && <ErrorBanner error={error} onRetry={() => reload()} />}
      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead>
              <tr className="border-b border-line text-left text-[11.5px] uppercase tracking-wider text-fg-subtle">
                <th className="px-5 py-2.5 font-medium">Session</th>
                <SortHead k="applicant_name">Applicant</SortHead>
                <SortHead k="risk_score">Risk score</SortHead>
                <th className="px-3 py-2.5 font-medium">Category</th>
                <th className="px-3 py-2.5 font-medium">Automated decision</th>
                <th className="px-3 py-2.5 font-medium">Primary risk reason</th>
                <SortHead k="submitted_at">Submitted</SortHead>
                <th className="px-5 py-2.5 font-medium">Review status</th>
              </tr>
            </thead>
            <tbody>
              {loading && !data
                ? Array.from({ length: 8 }).map((_, i) => (
                    <tr key={i} className="border-b border-line/60"><td colSpan={8} className="px-5 py-3"><Skeleton className="h-6" /></td></tr>
                  ))
                : items.map((s) => (
                    <tr key={s.session_id} onClick={() => navigate(`/review/${s.session_id}`)} className="cursor-pointer border-b border-line/60 transition-colors hover:bg-surface-2/70">
                      <td className="whitespace-nowrap px-5 py-3 font-mono text-[11.5px] text-fg-muted">
                        {s.session_id}
                        {s.scenario && <Badge tone="info" className="ml-2 font-sans">Scenario {s.scenario}</Badge>}
                        {s.source === "live" && <Badge tone="violet" className="ml-2 font-sans">Live</Badge>}
                      </td>
                      <td className="whitespace-nowrap px-3 py-3 font-medium">{s.applicant_name}</td>
                      <td className="px-3 py-3"><RiskPill score={s.risk_score} /></td>
                      <td className="px-3 py-3"><Badge tone={CATEGORY_TONE[s.risk_category]}>{titleCase(s.risk_category)}</Badge></td>
                      <td className="px-3 py-3"><DecisionBadge decision={s.decision} /></td>
                      <td className="max-w-[340px] truncate px-3 py-3 text-fg-muted" title={s.primary_reason ?? ""}>{s.primary_reason}</td>
                      <td className="whitespace-nowrap px-3 py-3 text-fg-muted">{fmtDate(s.submitted_at)}</td>
                      <td className="whitespace-nowrap px-5 py-3"><ReviewBadge status={s.review_status} /></td>
                    </tr>
                  ))}
            </tbody>
          </table>
          {!loading && items.length === 0 && <EmptyState icon={<Inbox />} title="Queue is empty" text="No sessions match this filter." />}
        </div>
        {data && <div className="border-t border-line px-5 py-2.5 text-[12px] text-fg-subtle">{data.total} session(s)</div>}
      </Card>
    </>
  );
}

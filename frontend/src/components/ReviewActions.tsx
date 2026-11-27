import { useState } from "react";
import { Ban, CheckCircle2, FileJson, FileText, Loader2, RefreshCcw, ShieldQuestion, UserCheck } from "lucide-react";
import { useAuth } from "@/hooks/useAuth";
import { api, downloadReport } from "@/services/api";
import { Button, Dialog, DialogClose, DialogContent, ErrorBanner, Field, Textarea, Tip } from "@/components/ui";
import type { Decision } from "@/types";

export type ReviewAction = "approve" | "reject" | "request_verification" | "request_recapture" | "send_to_review";

const ACTIONS: Record<ReviewAction, { label: string; icon: React.ComponentType<{ className?: string }>; variant: "ok" | "bad" | "warn" | "info" | "secondary" }> = {
  approve: { label: "Approve", icon: CheckCircle2, variant: "ok" },
  request_recapture: { label: "Request recapture", icon: RefreshCcw, variant: "info" },
  request_verification: { label: "Live verification", icon: ShieldQuestion, variant: "warn" },
  send_to_review: { label: "Send to review", icon: UserCheck, variant: "secondary" },
  reject: { label: "Reject", icon: Ban, variant: "bad" },
};

export function isOverride(action: ReviewAction, automated: Decision | null) {
  return (action === "approve" && automated !== "approve") || (action === "reject" && ["approve", "recapture", "live_verification"].includes(automated ?? ""));
}

export function ReviewActionBar({
  sessionId,
  automated,
  actions,
  onDone,
}: {
  sessionId: string;
  automated: Decision | null;
  actions: ReviewAction[];
  onDone: () => void;
}) {
  const { canDecide, reviewer } = useAuth();
  const [pending, setPending] = useState<ReviewAction | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const override = pending ? isOverride(pending, automated) : false;
  const needsReason = override || pending === "reject";
  const seniorOnly = pending === "approve" && automated === "reject" && reviewer?.role !== "senior_reviewer";

  const submit = async () => {
    if (!pending) return;
    setBusy(true);
    setError(null);
    try {
      await api.decide(sessionId, pending, reason);
      setPending(null);
      setReason("");
      onDone();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-2">
      {actions.map((a) => {
        const m = ACTIONS[a];
        const Icon = m.icon;
        const btn = (
          <Button key={a} size="sm" variant={m.variant} disabled={!canDecide} onClick={() => { setPending(a); setError(null); }}>
            <Icon /> {m.label}
          </Button>
        );
        return canDecide ? btn : <Tip key={a} content="Analysts have read-only access"><span>{btn}</span></Tip>;
      })}
      <Dialog open={!!pending} onOpenChange={(o) => !o && setPending(null)}>
        {pending && (
          <DialogContent
            title={`${ACTIONS[pending].label} — ${sessionId}`}
            description={override ? "This overrides the automated recommendation. A reason is mandatory and recorded in the audit trail." : "Your decision is recorded with your reviewer ID and a timestamp."}
          >
            <div className="space-y-4">
              <div className="rounded-lg border border-line bg-surface-2 px-3 py-2 text-[12.5px] text-fg-muted">
                Automated recommendation: <b className="text-fg">{automated ?? "—"}</b> · Reviewer: <b className="text-fg">{reviewer?.reviewer_id}</b> ({reviewer?.role})
              </div>
              <Field label={needsReason ? "Reason (required, min. 10 characters)" : "Reason (optional)"} htmlFor="reason">
                <Textarea id="reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Explain what you verified and why…" />
              </Field>
              {seniorOnly && <ErrorBanner error="Approving a high-risk rejection candidate requires a senior reviewer." />}
              {!!error && <ErrorBanner error={error} />}
              <div className="flex justify-end gap-2">
                <DialogClose asChild><Button variant="ghost">Cancel</Button></DialogClose>
                <Button variant={ACTIONS[pending].variant === "secondary" ? "primary" : ACTIONS[pending].variant} disabled={busy || seniorOnly || (needsReason && reason.trim().length < 10)} onClick={submit}>
                  {busy && <Loader2 className="animate-spin" />} Confirm {ACTIONS[pending].label.toLowerCase()}
                </Button>
              </div>
            </div>
          </DialogContent>
        )}
      </Dialog>
    </div>
  );
}

export function ReportButtons({ sessionId }: { sessionId: string }) {
  const [busy, setBusy] = useState<"pdf" | "json" | null>(null);
  const [error, setError] = useState<unknown>(null);
  const get = async (f: "pdf" | "json") => {
    setBusy(f);
    setError(null);
    try {
      await downloadReport(sessionId, f);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="flex items-center gap-2">
      <Button size="sm" variant="outline" onClick={() => get("pdf")} disabled={!!busy}>
        {busy === "pdf" ? <Loader2 className="animate-spin" /> : <FileText />} PDF report
      </Button>
      <Button size="sm" variant="outline" onClick={() => get("json")} disabled={!!busy}>
        {busy === "json" ? <Loader2 className="animate-spin" /> : <FileJson />} JSON
      </Button>
      {!!error && <span className="text-[12px] text-bad">{error instanceof Error ? error.message : "Report failed"}</span>}
    </div>
  );
}

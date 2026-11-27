import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import type { AgentStatus, Decision, ReviewStatus } from "@/types";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export type Tone = "ok" | "warn" | "bad" | "info" | "neutral" | "violet";

export function riskTone(score: number | null | undefined): Tone {
  if (score == null) return "neutral";
  if (score >= 65) return "bad";
  if (score >= 45) return "warn";
  if (score >= 25) return "info";
  return "ok";
}

export const DECISION_META: Record<Decision, { label: string; tone: Tone; short: string }> = {
  approve: { label: "Approve", tone: "ok", short: "Approved" },
  recapture: { label: "Request recapture", tone: "info", short: "Recapture" },
  live_verification: { label: "Live verification", tone: "warn", short: "Live verify" },
  human_review: { label: "Human review", tone: "warn", short: "Review" },
  reject: { label: "High-risk rejection candidate", tone: "bad", short: "Reject cand." },
};

export const REVIEW_META: Record<ReviewStatus, { label: string; tone: Tone }> = {
  approved: { label: "Approved", tone: "ok" },
  rejected: { label: "Rejected", tone: "bad" },
  pending_review: { label: "Pending review", tone: "warn" },
  recapture_requested: { label: "Recapture requested", tone: "info" },
  live_verification: { label: "Live verification", tone: "warn" },
  none: { label: "—", tone: "neutral" },
};

export const STATUS_META: Record<AgentStatus, { label: string; tone: Tone }> = {
  clear: { label: "Clear", tone: "ok" },
  suspicious: { label: "Suspicious", tone: "warn" },
  high_risk: { label: "High risk", tone: "bad" },
  inconclusive: { label: "Inconclusive", tone: "info" },
  unavailable: { label: "Unavailable", tone: "neutral" },
  error: { label: "Error", tone: "neutral" },
  skipped: { label: "Skipped", tone: "neutral" },
};

export const AGENT_LABELS: Record<string, string> = {
  liveness_agent: "Liveness & deepfake",
  document_agent: "Document forensics",
  identity_agent: "Identity cross-check",
  device_agent: "Device & velocity",
  graph_agent: "Identity graph",
  challenge_agent: "Adaptive challenge",
};

export const TONE_TEXT: Record<Tone, string> = {
  ok: "text-ok",
  warn: "text-warn",
  bad: "text-bad",
  info: "text-info",
  neutral: "text-fg-muted",
  violet: "text-violet",
};

export const TONE_HEX: Record<Tone, string> = {
  ok: "#10b981",
  warn: "#f59e0b",
  bad: "#ef4444",
  info: "#3b82f6",
  neutral: "#5f6e8c",
  violet: "#8b5cf6",
};

export function fmtDate(iso: string | null | undefined, withTime = true) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    ...(withTime ? { hour: "2-digit", minute: "2-digit" } : { year: "numeric" }),
  });
}

export function fmtPct(v: number | null | undefined, digits = 1) {
  return v == null ? "—" : `${(v * 100).toFixed(digits)}%`;
}

export function fmtMs(ms: number | null | undefined) {
  if (ms == null) return "—";
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${Math.round(ms)}ms`;
}

export function titleCase(s: string) {
  return s.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

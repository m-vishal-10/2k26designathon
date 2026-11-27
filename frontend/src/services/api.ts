import type {
  Dashboard,
  DemoScenario,
  Evaluation,
  GraphPayload,
  Reviewer,
  SessionDetail,
  SessionSummary,
  StatusResponse,
  SystemStatus,
  Challenge,
} from "@/types";

const TOKEN_KEY = "sentinel.token";

/** Backend origin. Empty in local dev (Vite proxies /api); set VITE_API_BASE for split deployments. */
export const API_BASE = ((import.meta.env.VITE_API_BASE as string | undefined) ?? "").replace(/\/+$/, "");

export function apiUrl(path: string) {
  return path.startsWith("/api") ? `${API_BASE}${path}` : path;
}

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable */
  }
}

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  let res: Response;
  try {
    res = await fetch(apiUrl(path), { ...init, headers });
  } catch {
    throw new ApiError(0, `Cannot reach the SENTINEL API${API_BASE ? ` at ${API_BASE}` : " (is the backend running on port 8000?)"}. It may still be starting up.`);
  }
  if (!res.ok) {
    let body: { error?: string; detail?: unknown } = {};
    try {
      body = await res.json();
    } catch {
      /* not json */
    }
    let message = body.error ?? res.statusText;
    if (Array.isArray(body.detail)) {
      message = (body.detail as { field: string; message: string }[])
        .map((d) => `${d.field}: ${d.message}`)
        .join("; ");
    }
    throw new ApiError(res.status, message, body.detail);
  }
  const type = res.headers.get("content-type") ?? "";
  return (type.includes("application/json") ? res.json() : res.blob()) as Promise<T>;
}

export interface CreatePayload {
  applicant: {
    full_name: string;
    date_of_birth: string;
    phone: string;
    email: string;
    document_type: string;
    document_number: string;
  };
  device: { device_id: string; ip_address: string; user_agent?: string; metadata?: Record<string, unknown> };
}

export type QueueFilter = "all" | "high_risk" | "pending_review" | "recapture_requested" | "approved" | "rejected";

export const api = {
  me: () => request<Reviewer>("/api/auth/me"),
  system: () => request<SystemStatus>("/api/system/status"),
  createSession: (p: CreatePayload) =>
    request<{ session_id: string; applicant_id: string; status: string }>("/api/onboarding/create", {
      method: "POST",
      body: JSON.stringify(p),
    }),
  upload: (sessionId: string, kind: "documents" | "selfie" | "video", file: Blob, name = "upload") => {
    const fd = new FormData();
    fd.append("file", file, name);
    return request<{ document_id: string; size_bytes: number; sha256: string }>(
      `/api/onboarding/${sessionId}/${kind}`,
      { method: "POST", body: fd },
    );
  },
  verify: (sessionId: string) => request<{ status: string }>(`/api/onboarding/${sessionId}/verify`, { method: "POST" }),
  status: (sessionId: string) => request<StatusResponse>(`/api/onboarding/${sessionId}/status`),
  results: (sessionId: string) => request<SessionDetail>(`/api/onboarding/${sessionId}/results`),
  queue: (params: { filter: QueueFilter; sort: string; order: string; search?: string; source?: string }) => {
    const q = new URLSearchParams({ filter: params.filter, sort: params.sort, order: params.order, limit: "500" });
    if (params.search) q.set("search", params.search);
    if (params.source) q.set("source", params.source);
    return request<{ total: number; counts: Record<QueueFilter, number>; items: SessionSummary[] }>(
      `/api/review/queue?${q}`,
    );
  },
  investigation: (sessionId: string) => request<SessionDetail>(`/api/review/${sessionId}`),
  decide: (sessionId: string, action: string, reason?: string) =>
    request<{ review_status: string; is_override: boolean }>(`/api/review/${sessionId}/decision`, {
      method: "POST",
      body: JSON.stringify({ action, reason: reason || null }),
    }),
  graph: () => request<GraphPayload>("/api/graph"),
  analytics: () => request<{ dashboard: Dashboard; evaluation: Evaluation }>("/api/analytics"),
  challenge: (sessionId: string) =>
    request<Challenge>("/api/challenge/generate", { method: "POST", body: JSON.stringify({ session_id: sessionId }) }),
  submitChallenge: (
    sessionId: string,
    body: {
      challenge_id: string;
      mode: "live_camera" | "simulated";
      frames?: string[][];
      spoken_transcript?: string | null;
      simulated_outcome?: "pass" | "fail";
    },
  ) =>
    request<{ status: string; decision: string; risk_score: number; challenge: Challenge }>(
      `/api/challenge/${sessionId}/submit`,
      { method: "POST", body: JSON.stringify(body) },
    ),
  demoScenarios: () => request<{ scenarios: DemoScenario[] }>("/api/demo/scenarios"),
  file: (documentId: string) => request<Blob>(`/api/files/${documentId}`),
  report: (sessionId: string, format: "pdf" | "json") => request<Blob>(`/api/reports/${sessionId}/${format}`),
};

export async function downloadReport(sessionId: string, format: "pdf" | "json") {
  const blob = await api.report(sessionId, format);
  const data = format === "json" && !(blob instanceof Blob) ? new Blob([JSON.stringify(blob, null, 2)]) : blob;
  const url = URL.createObjectURL(data as Blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `sentinel_${sessionId}.${format}`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

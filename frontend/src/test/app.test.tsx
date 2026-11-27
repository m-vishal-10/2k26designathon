import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { validateApplicant } from "@/pages/NewVerification";
import { ContributionChart, DecisionBadge, KindBadge } from "@/components/sentinel";
import { AuthProvider } from "@/hooks/useAuth";
import { AppRoutes } from "@/App";
import { isOverride } from "@/components/ReviewActions";
import type { Assessment } from "@/types";

const json = (body: unknown, status = 200) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }));

function mockFetch(routes: Record<string, unknown>) {
  return vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
    const url = typeof input === "string" ? input : (input as Request).url;
    const key = Object.keys(routes).find((k) => url.startsWith(k));
    if (!key) return json({ error: "not found" }, 404);
    const v = routes[key];
    return typeof v === "number" ? json({ error: "unauthorised" }, v) : json(v);
  });
}

const QUEUE_ITEM = {
  session_id: "SES-ABC", applicant_name: "Rahul Mehta", applicant_id: "APL-1", status: "completed", decision: "human_review",
  decision_label: "Human review", review_status: "pending_review", risk_score: 65, risk_category: "high",
  primary_reason: "Document forensics: possible edit", submitted_at: "2026-11-27T10:00:00Z", completed_at: null,
  source: "synthetic", scenario: "B", document_type: "pan",
};

describe("form validation", () => {
  const ok = { full_name: "Priya Nair", date_of_birth: "1993-08-21", phone: "9845012876", email: "p@example.com", document_type: "pan" as const, document_number: "ABCPE1234F" };
  it("accepts a valid applicant", () => expect(validateApplicant(ok)).toEqual({}));
  it("flags invalid fields", () => {
    const e = validateApplicant({ ...ok, email: "bad", phone: "1", document_number: "123", full_name: "" });
    expect(Object.keys(e).sort()).toEqual(["document_number", "email", "full_name", "phone"]);
  });
  it("enforces document formats", () => {
    expect(validateApplicant({ ...ok, document_number: "ABC1234567" }).document_number).toBeDefined();
    expect(validateApplicant({ ...ok, document_type: "aadhaar", document_number: "528190473618" })).toEqual({});
  });
  it("rejects implausible dates of birth", () => {
    expect(validateApplicant({ ...ok, date_of_birth: "2020-01-01" }).date_of_birth).toBeDefined();
  });
});

describe("override rules", () => {
  it("matches backend override semantics", () => {
    expect(isOverride("approve", "human_review")).toBe(true);
    expect(isOverride("approve", "approve")).toBe(false);
    expect(isOverride("reject", "human_review")).toBe(false);
    expect(isOverride("reject", "approve")).toBe(true);
  });
});

describe("components", () => {
  it("renders decision and provenance badges", () => {
    render(<><DecisionBadge decision="reject" /><KindBadge kind="heuristic" /></>);
    expect(screen.getByText("High-risk rejection candidate")).toBeInTheDocument();
    expect(screen.getByText("Heuristic")).toBeInTheDocument();
  });
  it("labels contributions as non-SHAP and shows policy adjustment", () => {
    const a = {
      id: "R", version: 1, stage: "final", base_score: 36.9, final_score: 65, decision: "human_review", decision_label: "Human review",
      evidence_quality: 0.7, overrides: [], weights: {}, is_final: true, created_at: "",
      explanation: { chart_label: "Weighted risk contributions (not SHAP values)" },
      contributions: [
        { agent: "document_agent", label: "Document forensics", weight: 0.25, effective_weight: 0.22, risk: 96, adjusted_risk: 96, confidence: 0.8, contribution: 25.2, availability: "available", evidence_kinds: {}, note: "" },
        { agent: "liveness_agent", label: "Liveness & deepfake", weight: 0.25, effective_weight: 0, risk: 0, adjusted_risk: 0, confidence: 0, contribution: 0, availability: "missing", evidence_kinds: {}, note: "" },
      ],
    } as unknown as Assessment;
    render(<ContributionChart assessment={a} />);
    expect(screen.getByText(/not SHAP values/)).toBeInTheDocument();
    expect(screen.getByText("Policy adjustment")).toBeInTheDocument();
    expect(screen.getByText(/weight redistributed/)).toBeInTheDocument();
  });
});

describe("navigation & reviewer workflow", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
  });

  it("redirects to login without a token and signs in", async () => {
    mockFetch({ "/api/auth/me": { reviewer_id: "reviewer1", role: "reviewer", display_name: "Ravi Reviewer" }, "/api/analytics": 500 });
    render(<AuthProvider><MemoryRouter initialEntries={["/"]}><AppRoutes /></MemoryRouter></AuthProvider>);
    expect(await screen.findByText("Reviewer sign-in")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Access token"), { target: { value: "tok" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByText("Onboarding risk posture")).toBeInTheDocument();
  });

  it("shows an error state when the login is rejected", async () => {
    mockFetch({ "/api/auth/me": 401 });
    render(<AuthProvider><MemoryRouter initialEntries={["/login"]}><AppRoutes /></MemoryRouter></AuthProvider>);
    fireEvent.change(await screen.findByLabelText("Access token"), { target: { value: "bad" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });

  it("renders the reviewer queue with filters", async () => {
    localStorage.setItem("sentinel.token", "tok");
    const spy = mockFetch({
      "/api/auth/me": { reviewer_id: "reviewer1", role: "reviewer", display_name: "Ravi Reviewer" },
      "/api/review/queue": { total: 1, counts: { all: 1, high_risk: 1, pending_review: 1, recapture_requested: 0, approved: 0, rejected: 0 }, items: [QUEUE_ITEM] },
    });
    render(<AuthProvider><MemoryRouter initialEntries={["/review"]}><AppRoutes /></MemoryRouter></AuthProvider>);
    expect(await screen.findByText("Rahul Mehta")).toBeInTheDocument();
    expect(screen.getByText("Scenario B")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: /High risk/ }));
    await waitFor(() => expect(spy.mock.calls.some(([u]) => String(u).includes("filter=high_risk"))).toBe(true));
  });
});

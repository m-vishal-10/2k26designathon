import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  FileImage,
  FlaskConical,
  Loader2,
  Play,
  RefreshCcw,
  ScanFace,
  Shuffle,
  Smartphone,
  Upload,
  UserRound,
  Video,
  X,
} from "lucide-react";
import { api, apiUrl } from "@/services/api";
import { useApi, usePolling } from "@/hooks/useApi";
import { Badge, Button, Card, CardBody, CardHeader, ErrorBanner, Field, Input, Select } from "@/components/ui";
import { AgentProgressList, DecisionBadge, RiskGauge } from "@/components/sentinel";
import { ChallengePanel } from "@/components/ChallengePanel";
import { PageHeader } from "@/layouts/AppLayout";
import { cn } from "@/lib/utils";
import type { DemoScenario, StatusResponse } from "@/types";

type DocType = "pan" | "aadhaar" | "generic";
interface Applicant {
  full_name: string;
  date_of_birth: string;
  phone: string;
  email: string;
  document_type: DocType;
  document_number: string;
}
interface Device {
  device_id: string;
  ip_address: string;
  user_agent: string;
  metadata: string;
}
type Files = { document: File | null; selfie: File | null; video: File | null };

const EMPTY: Applicant = { full_name: "", date_of_birth: "", phone: "", email: "", document_type: "pan", document_number: "" };
const STEPS = [
  { title: "Applicant", icon: UserRound },
  { title: "Identity evidence", icon: ScanFace },
  { title: "Device", icon: Smartphone },
  { title: "Verification", icon: Play },
];
const DOC_HINT: Record<DocType, string> = {
  pan: "PAN-style: 5 letters, 4 digits, 1 letter (e.g. ABCPE1234F)",
  aadhaar: "Aadhaar-style: 12 digits with Verhoeff checksum",
  generic: "6–16 letters/digits",
};

export function validateApplicant(a: Applicant): Partial<Record<keyof Applicant, string>> {
  const e: Partial<Record<keyof Applicant, string>> = {};
  if (a.full_name.trim().length < 2) e.full_name = "Enter the full name as on the document";
  if (!a.date_of_birth) e.date_of_birth = "Date of birth is required";
  else {
    const age = (Date.now() - new Date(a.date_of_birth).getTime()) / (365.25 * 864e5);
    if (age < 16 || age > 110) e.date_of_birth = "Applicant must be between 16 and 110 years old";
  }
  if (!/^\+?[0-9 ()-]{7,20}$/.test(a.phone.trim())) e.phone = "Enter a valid phone number";
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(a.email.trim())) e.email = "Enter a valid email address";
  const n = a.document_number.replace(/[\s-]/g, "").toUpperCase();
  if (n.length < 4) e.document_number = "Document number is required";
  else if (a.document_type === "pan" && !/^[A-Z]{5}[0-9]{4}[A-Z]$/.test(n)) e.document_number = DOC_HINT.pan;
  else if (a.document_type === "aadhaar" && !/^[2-9][0-9]{11}$/.test(n)) e.document_number = DOC_HINT.aadhaar;
  return e;
}

function randomDevice(): Device {
  const hex = () => Math.floor(Math.random() * 0xffffffff).toString(16).toUpperCase().padStart(8, "0");
  const ip = `${[49, 106, 117, 157][Math.floor(Math.random() * 4)]}.${Math.floor(Math.random() * 255)}.${Math.floor(Math.random() * 255)}.${1 + Math.floor(Math.random() * 253)}`;
  return { device_id: `WEB-DEMO-${hex()}`, ip_address: ip, user_agent: navigator.userAgent.slice(0, 200), metadata: "" };
}

export default function NewVerification() {
  const navigate = useNavigate();
  const [step, setStep] = useState(0);
  const [applicant, setApplicant] = useState<Applicant>(EMPTY);
  const [touched, setTouched] = useState(false);
  const [files, setFiles] = useState<Files>({ document: null, selfie: null, video: null });
  const [device, setDevice] = useState<Device>(randomDevice);
  const [scenario, setScenario] = useState<DemoScenario | null>(null);
  const [loadingScenario, setLoadingScenario] = useState<string | null>(null);
  const scenarios = useApi(() => api.demoScenarios(), []);

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [status, setStatus] = useState<StatusResponse | null>(null);
  const [runError, setRunError] = useState<unknown>(null);
  const [phase, setPhase] = useState<"idle" | "creating" | "uploading" | "running" | "done">("idle");

  const errors = useMemo(() => validateApplicant(applicant), [applicant]);
  const step0Valid = Object.keys(errors).length === 0;
  const step1Valid = !!(files.document || files.selfie || files.video);
  const step2Valid = device.device_id.trim().length >= 3 && /^(\d{1,3}\.){3}\d{1,3}$|:/.test(device.ip_address.trim());

  const loadScenario = async (sc: DemoScenario) => {
    setLoadingScenario(sc.id);
    try {
      const fetchFile = async (url: string | undefined, name: string, type: string) => {
        if (!url) return null;
        const res = await fetch(apiUrl(url));
        if (!res.ok) throw new Error(`Could not load demo file ${name}`);
        const blob = await res.blob();
        return new File([blob], name, { type: blob.type || type });
      };
      const [doc, selfie, video] = await Promise.all([
        fetchFile(sc.files.document, `${sc.id}_document.jpg`, "image/jpeg"),
        fetchFile(sc.files.selfie, `${sc.id}_selfie.jpg`, "image/jpeg"),
        fetchFile(sc.files.video, `${sc.id}_video.mp4`, "video/mp4"),
      ]);
      setApplicant({ ...sc.applicant });
      setFiles({ document: doc, selfie, video });
      setDevice({ ...sc.device, metadata: JSON.stringify({ scenario: sc.id }) });
      setScenario(sc);
      setTouched(false);
    } finally {
      setLoadingScenario(null);
    }
  };

  const start = async () => {
    setRunError(null);
    setStatus(null);
    try {
      setPhase("creating");
      let metadata: Record<string, unknown> = {};
      if (device.metadata.trim()) {
        try { metadata = JSON.parse(device.metadata); } catch { metadata = { note: device.metadata }; }
      }
      const created = await api.createSession({
        applicant: { ...applicant, email: applicant.email.trim(), phone: applicant.phone.trim(), document_number: applicant.document_number.trim() },
        device: { device_id: device.device_id.trim(), ip_address: device.ip_address.trim(), user_agent: device.user_agent, metadata },
      });
      setSessionId(created.session_id);
      setPhase("uploading");
      if (files.document) await api.upload(created.session_id, "documents", files.document, files.document.name);
      if (files.selfie) await api.upload(created.session_id, "selfie", files.selfie, files.selfie.name);
      if (files.video) await api.upload(created.session_id, "video", files.video, files.video.name);
      await api.verify(created.session_id);
      setPhase("running");
    } catch (e) {
      setRunError(e);
      setPhase("idle");
    }
  };

  usePolling(
    async () => {
      if (!sessionId) return;
      try {
        const s = await api.status(sessionId);
        setStatus(s);
        if (s.status === "completed" || s.status === "failed") setPhase("done");
      } catch (e) {
        setRunError(e);
      }
    },
    450,
    phase === "running" && !!sessionId && status?.status !== "awaiting_challenge",
  );

  const reset = () => {
    setStep(0);
    setApplicant(EMPTY);
    setFiles({ document: null, selfie: null, video: null });
    setDevice(randomDevice());
    setScenario(null);
    setSessionId(null);
    setStatus(null);
    setPhase("idle");
    setRunError(null);
  };

  const next = () => {
    if (step === 0 && !step0Valid) {
      setTouched(true);
      return;
    }
    setStep((s) => Math.min(3, s + 1));
  };

  return (
    <>
      <PageHeader
        eyebrow="Onboarding"
        title="New verification"
        subtitle="Submit applicant details and evidence. The orchestrator decides which agents to run, may trigger a live challenge, and produces an explainable decision."
        actions={phase === "done" && <Button variant="secondary" onClick={reset}><RefreshCcw /> New session</Button>}
      />

      <Card className="mb-5 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2 text-[13px] font-medium">
            <FlaskConical className="size-4 text-info" /> Load a reproducible demo scenario
          </div>
          <div className="flex flex-wrap gap-2">
            {(scenarios.data?.scenarios ?? []).map((sc) => (
              <Button key={sc.id} size="sm" variant={scenario?.id === sc.id ? "info" : "outline"} disabled={phase !== "idle" || !!loadingScenario} onClick={() => loadScenario(sc)}>
                {loadingScenario === sc.id ? <Loader2 className="animate-spin" /> : <span className="num font-semibold">{sc.id}</span>} {sc.title}
              </Button>
            ))}
            {scenarios.data && !scenarios.data.scenarios.length && <span className="text-[12.5px] text-fg-subtle">Run scripts/generate_demo_cases.py to enable scenarios.</span>}
          </div>
        </div>
        {scenario && (
          <p className="mt-3 text-[12.5px] text-fg-muted">
            <b className="text-fg">Scenario {scenario.id}:</b> {scenario.description} Expected result: <Badge tone="info">{scenario.expected_label}</Badge>
          </p>
        )}
      </Card>

      <ol className="mb-5 grid grid-cols-2 gap-2 md:grid-cols-4">
        {STEPS.map((s, i) => {
          const Icon = s.icon;
          const done = i < step;
          return (
            <li key={s.title}>
              <button
                type="button"
                disabled={phase !== "idle" || i > step}
                onClick={() => setStep(i)}
                className={cn(
                  "flex w-full items-center gap-3 rounded-lg border px-3 py-2.5 text-left transition-colors",
                  i === step ? "border-info/60 bg-info-soft/40" : done ? "border-ok/30 bg-surface-2/60" : "border-line bg-surface-2/40 opacity-70",
                  "disabled:cursor-default",
                )}
              >
                <span className={cn("grid size-7 place-items-center rounded-md text-[12px] font-semibold", i === step ? "bg-info text-white" : done ? "bg-ok/20 text-ok" : "bg-surface-3 text-fg-subtle")}>
                  {done ? <Check className="size-3.5" /> : <Icon className="size-3.5" />}
                </span>
                <span>
                  <span className="block text-[11px] text-fg-subtle">Step {i + 1}</span>
                  <span className="block text-[13px] font-medium">{s.title}</span>
                </span>
              </button>
            </li>
          );
        })}
      </ol>

      <AnimatePresence mode="wait">
        <motion.div key={step} initial={{ opacity: 0, x: 8 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -8 }} transition={{ duration: 0.18 }}>
          {step === 0 && <ApplicantStep value={applicant} onChange={setApplicant} errors={touched ? errors : {}} />}
          {step === 1 && <EvidenceStep files={files} onChange={setFiles} />}
          {step === 2 && <DeviceStep value={device} onChange={setDevice} />}
          {step === 3 && (
            <RunStep
              applicant={applicant}
              files={files}
              device={device}
              phase={phase}
              status={status}
              sessionId={sessionId}
              error={runError}
              onStart={start}
              onChallengeDone={() => setStatus((s) => (s ? { ...s, status: "running" } : s))}
              onOpen={() => sessionId && navigate(`/sessions/${sessionId}`)}
              scenario={scenario}
            />
          )}
        </motion.div>
      </AnimatePresence>

      {step < 3 && (
        <div className="mt-5 flex items-center justify-between">
          <Button variant="ghost" disabled={step === 0} onClick={() => setStep((s) => s - 1)}>
            <ArrowLeft /> Back
          </Button>
          <Button variant="primary" onClick={next} disabled={(step === 1 && !step1Valid) || (step === 2 && !step2Valid)}>
            Continue <ArrowRight />
          </Button>
        </div>
      )}
    </>
  );
}

function ApplicantStep({ value, onChange, errors }: { value: Applicant; onChange: (a: Applicant) => void; errors: Partial<Record<keyof Applicant, string>> }) {
  const set = (k: keyof Applicant) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => onChange({ ...value, [k]: e.target.value });
  return (
    <Card>
      <CardHeader title="Applicant information" subtitle="Exactly as the applicant entered it. Document numbers are hashed with a salt and only stored masked." icon={<UserRound />} />
      <CardBody>
        <form className="grid gap-4 md:grid-cols-2" onSubmit={(e) => e.preventDefault()} noValidate>
          <Field label="Full name" htmlFor="full_name" error={errors.full_name}>
            <Input id="full_name" value={value.full_name} onChange={set("full_name")} aria-invalid={!!errors.full_name} placeholder="Priya Nair" />
          </Field>
          <Field label="Date of birth" htmlFor="dob" error={errors.date_of_birth}>
            <Input id="dob" type="date" value={value.date_of_birth} onChange={set("date_of_birth")} aria-invalid={!!errors.date_of_birth} />
          </Field>
          <Field label="Phone number" htmlFor="phone" error={errors.phone}>
            <Input id="phone" inputMode="tel" value={value.phone} onChange={set("phone")} aria-invalid={!!errors.phone} placeholder="98450 12876" />
          </Field>
          <Field label="Email" htmlFor="email" error={errors.email}>
            <Input id="email" type="email" value={value.email} onChange={set("email")} aria-invalid={!!errors.email} placeholder="name@example.com" />
          </Field>
          <Field label="Document type" htmlFor="doctype">
            <Select id="doctype" value={value.document_type} onChange={set("document_type")}>
              <option value="pan">PAN-style card</option>
              <option value="aadhaar">Aadhaar-style card</option>
              <option value="generic">Generic identity document</option>
            </Select>
          </Field>
          <Field label="Document number" htmlFor="docnum" error={errors.document_number} hint={DOC_HINT[value.document_type]}>
            <Input id="docnum" value={value.document_number} onChange={set("document_number")} aria-invalid={!!errors.document_number} className="font-mono uppercase" />
          </Field>
        </form>
      </CardBody>
    </Card>
  );
}

function DropZone({ label, icon: Icon, accept, file, onFile, hint }: { label: string; icon: React.ComponentType<{ className?: string }>; accept: string; file: File | null; onFile: (f: File | null) => void; hint: string }) {
  const ref = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const [preview, setPreview] = useState<string | null>(null);
  useEffect(() => {
    if (!file) return setPreview(null);
    const u = URL.createObjectURL(file);
    setPreview(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  return (
    <div
      onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
      onDragLeave={() => setDrag(false)}
      onDrop={(e) => { e.preventDefault(); setDrag(false); const f = e.dataTransfer.files[0]; if (f) onFile(f); }}
      className={cn("relative flex flex-col overflow-hidden rounded-xl border border-dashed transition-colors", drag ? "border-info bg-info-soft/30" : file ? "border-ok/40 bg-surface-2/60" : "border-line-strong bg-surface-2/40")}
    >
      <input ref={ref} type="file" accept={accept} className="hidden" onChange={(e) => onFile(e.target.files?.[0] ?? null)} aria-label={label} />
      <div className="grid aspect-[4/3] place-items-center">
        {preview ? (
          file?.type.startsWith("video") ? (
            <video src={preview} className="max-h-full max-w-full" controls muted />
          ) : (
            <img src={preview} alt={label} className="max-h-full max-w-full object-contain" />
          )
        ) : (
          <button type="button" onClick={() => ref.current?.click()} className="flex cursor-pointer flex-col items-center gap-2 p-6 text-center">
            <div className="rounded-xl border border-line bg-surface-3 p-3"><Icon className="size-5 text-fg-muted" /></div>
            <div className="text-[13px] font-medium">{label}</div>
            <div className="text-[12px] text-fg-subtle">{hint}</div>
          </button>
        )}
      </div>
      <div className="flex items-center justify-between gap-2 border-t border-line px-3 py-2 text-[12px]">
        <span className="truncate text-fg-muted">{file ? `${file.name} · ${(file.size / 1024).toFixed(0)} KB` : label}</span>
        {file ? (
          <button type="button" className="cursor-pointer text-fg-subtle hover:text-bad" onClick={() => onFile(null)} aria-label={`Remove ${label}`}><X className="size-4" /></button>
        ) : (
          <button type="button" className="cursor-pointer text-info hover:underline" onClick={() => ref.current?.click()}><Upload className="mr-1 inline size-3.5" />Browse</button>
        )}
      </div>
    </div>
  );
}

function EvidenceStep({ files, onChange }: { files: Files; onChange: (f: Files) => void }) {
  return (
    <Card>
      <CardHeader title="Identity evidence" subtitle="Files are validated server-side (type signature, size limits) and stored under opaque names." icon={<ScanFace />} />
      <CardBody className="grid gap-4 md:grid-cols-3">
        <DropZone label="Identity document" icon={FileImage} accept="image/jpeg,image/png,image/webp" file={files.document} onFile={(f) => onChange({ ...files, document: f })} hint="JPEG, PNG or WEBP · up to 8 MB" />
        <DropZone label="Selfie" icon={ScanFace} accept="image/jpeg,image/png,image/webp" file={files.selfie} onFile={(f) => onChange({ ...files, selfie: f })} hint="Front-facing photo · up to 8 MB" />
        <DropZone label="Video (optional)" icon={Video} accept="video/mp4,video/webm,video/quicktime" file={files.video} onFile={(f) => onChange({ ...files, video: f })} hint="MP4 / WEBM / MOV · up to 40 MB" />
      </CardBody>
    </Card>
  );
}

function DeviceStep({ value, onChange }: { value: Device; onChange: (d: Device) => void }) {
  const set = (k: keyof Device) => (e: React.ChangeEvent<HTMLInputElement>) => onChange({ ...value, [k]: e.target.value });
  return (
    <Card>
      <CardHeader
        title="Device & network"
        subtitle="Synthetic demo metadata. SENTINEL does not access real device-intelligence feeds."
        icon={<Smartphone />}
        action={<Button size="sm" variant="outline" onClick={() => onChange(randomDevice())}><Shuffle /> Fresh device</Button>}
      />
      <CardBody className="grid gap-4 md:grid-cols-2">
        <Field label="Demo device ID" htmlFor="device"><Input id="device" value={value.device_id} onChange={set("device_id")} className="font-mono" /></Field>
        <Field label="Demo IP address" htmlFor="ip"><Input id="ip" value={value.ip_address} onChange={set("ip_address")} className="font-mono" /></Field>
        <Field label="User agent" htmlFor="ua"><Input id="ua" value={value.user_agent} onChange={set("user_agent")} /></Field>
        <Field label="Optional metadata (JSON)" htmlFor="meta" hint='e.g. {"channel": "mobile_app"}'><Input id="meta" value={value.metadata} onChange={set("metadata")} className="font-mono" /></Field>
      </CardBody>
    </Card>
  );
}

function RunStep({
  applicant, files, device, phase, status, sessionId, error, onStart, onChallengeDone, onOpen, scenario,
}: {
  applicant: Applicant; files: Files; device: Device; phase: string; status: StatusResponse | null; sessionId: string | null;
  error: unknown; onStart: () => void; onChallengeDone: () => void; onOpen: () => void; scenario: DemoScenario | null;
}) {
  const agents = status?.progress?.agents ?? {};
  const awaiting = status?.status === "awaiting_challenge" && status.challenge;
  return (
    <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_380px]">
      <div className="min-w-0 space-y-5">
        {phase === "idle" ? (
          <Card>
            <CardHeader title="Ready to verify" subtitle="Review the submission, then start the multi-agent verification." icon={<Play />} />
            <CardBody className="space-y-4">
              <div className="grid gap-3 text-[13px] sm:grid-cols-3">
                <Summary label="Applicant" value={applicant.full_name} sub={`${applicant.document_type.toUpperCase()} · DOB ${applicant.date_of_birth}`} />
                <Summary label="Evidence" value={[files.document && "Document", files.selfie && "Selfie", files.video && "Video"].filter(Boolean).join(" · ") || "None"} sub={`${[files.document, files.selfie, files.video].filter(Boolean).length} file(s)`} />
                <Summary label="Device" value={device.device_id} sub={device.ip_address} mono />
              </div>
              {!!error && <ErrorBanner error={error} />}
              <Button variant="primary" size="lg" onClick={onStart}><Play /> Start verification</Button>
            </CardBody>
          </Card>
        ) : (
          <>
            {awaiting && sessionId && status?.challenge && (
              <ChallengePanel sessionId={sessionId} initial={status.challenge} onDone={onChallengeDone} />
            )}
            <Card>
              <CardHeader
                title="Agent execution"
                subtitle={<span>Live state from the orchestrator {sessionId && <span className="font-mono text-fg-subtle">· {sessionId}</span>}</span>}
                action={phase !== "done" && <Badge tone="info"><Loader2 className="size-3 animate-spin" /> {phase === "running" ? (awaiting ? "Awaiting challenge" : "Running") : phase === "uploading" ? "Uploading evidence" : "Creating session"}</Badge>}
              />
              <CardBody>
                {Object.keys(agents).length ? <AgentProgressList agents={agents} current={status?.progress?.current} /> : (
                  <div className="flex items-center gap-2 py-6 text-[13px] text-fg-muted"><Loader2 className="size-4 animate-spin" /> Preparing execution plan…</div>
                )}
                {!!error && <div className="mt-3"><ErrorBanner error={error} /></div>}
              </CardBody>
            </Card>
          </>
        )}
      </div>
      <Card className="h-fit">
        <CardHeader title="Outcome" subtitle="Updates as agents complete" />
        <CardBody className="flex flex-col items-center gap-4">
          <RiskGauge score={status?.risk_score ?? null} />
          <div className="flex flex-col items-center gap-2">
            {status?.decision ? <DecisionBadge decision={status.decision} className="text-[13px]" /> : <Badge>{phase === "idle" ? "Not started" : "Assessing…"}</Badge>}
            {status?.status === "awaiting_challenge" && <span className="text-[12px] text-warn">Provisional — live challenge pending</span>}
            {status?.status === "failed" && <span className="text-[12px] text-bad">Verification failed: {status.progress?.error}</span>}
            {scenario && phase === "done" && (
              <span className="text-[12px] text-fg-muted">Scenario {scenario.id} expected: <b>{scenario.expected_label}</b></span>
            )}
          </div>
          {phase === "done" && (
            <Button variant="primary" className="w-full" onClick={onOpen}>View explainable results <ArrowRight /></Button>
          )}
        </CardBody>
      </Card>
    </div>
  );
}

function Summary({ label, value, sub, mono }: { label: string; value: string; sub?: string; mono?: boolean }) {
  return (
    <div className="rounded-lg border border-line bg-surface-2/60 p-3">
      <div className="label-xs">{label}</div>
      <div className={cn("mt-1 truncate font-medium", mono && "font-mono text-[12.5px]")}>{value}</div>
      {sub && <div className="truncate text-[12px] text-fg-muted">{sub}</div>}
    </div>
  );
}

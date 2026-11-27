import { useCallback, useEffect, useRef, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Bot, Camera, CameraOff, CheckCircle2, Loader2, Mic, ShieldQuestion, Timer, XCircle } from "lucide-react";
import { Badge, Button, ErrorBanner } from "@/components/ui";
import { api } from "@/services/api";
import type { Challenge } from "@/types";
import { cn } from "@/lib/utils";

const FRAMES_PER_STEP = 5;
const STEP_SECONDS = 3;

type SpeechRec = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: (e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
  start: () => void;
  stop: () => void;
};

function getSpeechRecognition(): (new () => SpeechRec) | null {
  const w = window as unknown as { SpeechRecognition?: new () => SpeechRec; webkitSpeechRecognition?: new () => SpeechRec };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export function ChallengePanel({ sessionId, initial, onDone }: { sessionId: string; initial: Challenge; onDone: () => void }) {
  const [challenge, setChallenge] = useState(initial);
  const [camera, setCamera] = useState<"off" | "starting" | "on" | "denied">("off");
  const [step, setStep] = useState(-1);
  const [countdown, setCountdown] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const secondsLeft = (iso: string) => Math.max(0, Math.round((new Date(iso).getTime() - Date.now()) / 1000));
  const [remaining, setRemaining] = useState(() => secondsLeft(initial.expires_at));
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const transcriptRef = useRef<string>("");

  useEffect(() => {
    setRemaining(secondsLeft(challenge.expires_at));
    const t = setInterval(() => setRemaining(secondsLeft(challenge.expires_at)), 500);
    return () => clearInterval(t);
  }, [challenge.expires_at]);

  useEffect(() => () => streamRef.current?.getTracks().forEach((t) => t.stop()), []);

  const startCamera = useCallback(async () => {
    setCamera("starting");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480, facingMode: "user" }, audio: false });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
      }
      setCamera("on");
    } catch {
      setCamera("denied");
    }
  }, []);

  const grab = () => {
    const v = videoRef.current!;
    const c = document.createElement("canvas");
    c.width = 480;
    c.height = Math.round((480 * v.videoHeight) / Math.max(1, v.videoWidth));
    // Draw the raw (unmirrored) camera frame; the preview is mirrored only via CSS.
    c.getContext("2d")!.drawImage(v, 0, 0, c.width, c.height);
    return c.toDataURL("image/jpeg", 0.75);
  };

  const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

  const runLive = async () => {
    setError(null);
    const frames: string[][] = [];
    const SR = getSpeechRecognition();
    for (let i = 0; i < challenge.actions.length; i++) {
      setStep(i);
      const action = challenge.actions[i].action;
      let rec: SpeechRec | null = null;
      if (action === "read_number" && SR) {
        rec = new SR();
        rec.lang = "en-IN";
        rec.interimResults = false;
        rec.continuous = true;
        rec.onresult = (e) => {
          transcriptRef.current = Array.from(e.results).map((r) => r[0].transcript).join(" ");
        };
        try { rec.start(); } catch { rec = null; }
      }
      for (let s = STEP_SECONDS; s > 0; s--) {
        setCountdown(s);
        await sleep(600);
      }
      setCountdown(0);
      const set: string[] = [];
      for (let f = 0; f < FRAMES_PER_STEP; f++) {
        set.push(grab());
        await sleep(260);
      }
      frames.push(set);
      if (rec) { try { rec.stop(); } catch { /* ignore */ } }
    }
    setStep(challenge.actions.length);
    await submit({ mode: "live_camera", frames, spoken_transcript: transcriptRef.current || null });
  };

  const submit = async (body: { mode: "live_camera" | "simulated"; frames?: string[][]; spoken_transcript?: string | null; simulated_outcome?: "pass" | "fail" }) => {
    setSubmitting(true);
    try {
      await api.submitChallenge(sessionId, { challenge_id: challenge.challenge_id, ...body });
      streamRef.current?.getTracks().forEach((t) => t.stop());
      onDone();
    } catch (e) {
      setError(e);
      setStep(-1);
    } finally {
      setSubmitting(false);
    }
  };

  const reissue = async () => {
    try {
      setChallenge(await api.challenge(sessionId));
      setError(null);
    } catch (e) {
      setError(e);
    }
  };

  const expired = remaining <= 0;
  const running = step >= 0 && step < challenge.actions.length;

  return (
    <div className="rounded-xl border border-warn/40 bg-gradient-to-b from-warn-soft/40 to-surface p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="grid size-10 place-items-center rounded-lg bg-warn/15 text-warn">
            <ShieldQuestion className="size-5" />
          </div>
          <div>
            <h3 className="text-[15px] font-semibold">Adaptive liveness challenge</h3>
            <p className="mt-0.5 max-w-xl text-[12.5px] text-fg-muted">
              The orchestrator requested additional verification: {challenge.trigger_reasons.join("; ")}.
            </p>
          </div>
        </div>
        <Badge tone={expired ? "bad" : "warn"}>
          <Timer className="size-3" /> {expired ? "Expired" : `${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, "0")}`}
        </Badge>
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="relative aspect-[4/3] overflow-hidden rounded-lg border border-line bg-black">
          <video ref={videoRef} muted playsInline className={cn("size-full object-cover -scale-x-100", camera !== "on" && "hidden")} />
          {camera !== "on" && (
            <div className="absolute inset-0 grid place-items-center text-center">
              <div className="space-y-3">
                {camera === "denied" ? <CameraOff className="mx-auto size-8 text-bad" /> : <Camera className="mx-auto size-8 text-fg-subtle" />}
                <p className="text-[13px] text-fg-muted">
                  {camera === "denied" ? "Camera unavailable or permission denied." : "Live camera validation runs server-side on captured frames."}
                </p>
                {camera !== "denied" && (
                  <Button variant="primary" onClick={startCamera} disabled={camera === "starting" || expired}>
                    {camera === "starting" ? <Loader2 className="animate-spin" /> : <Camera />} Enable camera
                  </Button>
                )}
              </div>
            </div>
          )}
          <AnimatePresence>
            {running && (
              <motion.div key={step} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/90 to-transparent p-5">
                <div className="text-[12px] font-medium uppercase tracking-wider text-warn">Step {step + 1} of {challenge.actions.length}</div>
                <div className="mt-1 text-xl font-semibold">{challenge.actions[step].instruction}</div>
                <div className="mt-1 text-[13px] text-fg-muted">{countdown > 0 ? `Capturing in ${countdown}…` : "Capturing frames…"}</div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
        <div className="space-y-3">
          <div className="label-xs">Randomised sequence · nonce-bound</div>
          <ol className="space-y-1.5">
            {challenge.actions.map((a, i) => (
              <li key={a.step} className={cn("flex items-center gap-2.5 rounded-md border px-3 py-2 text-[13px]", i === step ? "border-warn/60 bg-warn/10" : i < step ? "border-ok/30 text-fg-muted" : "border-line")}>
                {i < step ? <CheckCircle2 className="size-4 text-ok" /> : a.action === "read_number" ? <Mic className="size-4 text-fg-subtle" /> : <span className="num grid size-4 place-items-center text-[11px] text-fg-subtle">{a.step}</span>}
                {a.instruction}
              </li>
            ))}
          </ol>
          <Button variant="warn" className="w-full" disabled={camera !== "on" || running || submitting || expired} onClick={runLive}>
            {submitting ? <Loader2 className="animate-spin" /> : <Camera />} Start live challenge
          </Button>
          <div className="rounded-lg border border-dashed border-line-strong p-3">
            <div className="mb-2 flex items-center gap-1.5 text-[12px] font-medium text-fg-muted">
              <Bot className="size-3.5" /> Demo controls — recorded as <b className="text-warn">simulated</b>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <Button size="sm" variant="outline" disabled={submitting || running || expired} onClick={() => submit({ mode: "simulated", simulated_outcome: "pass" })}>
                <CheckCircle2 className="text-ok" /> Simulate pass
              </Button>
              <Button size="sm" variant="outline" disabled={submitting || running || expired} onClick={() => submit({ mode: "simulated", simulated_outcome: "fail" })}>
                <XCircle className="text-bad" /> Simulate fail
              </Button>
            </div>
            <p className="mt-2 text-[11px] leading-relaxed text-fg-subtle">A simulated outcome is never treated as validated evidence and always routes the case to a human reviewer.</p>
          </div>
          {expired && <Button size="sm" variant="secondary" className="w-full" onClick={reissue}>Issue a new challenge</Button>}
        </div>
      </div>
      {!!error && <div className="mt-4"><ErrorBanner error={error} /></div>}
    </div>
  );
}

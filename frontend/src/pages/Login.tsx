import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { KeyRound, Loader2, Lock } from "lucide-react";
import { useAuth } from "@/hooks/useAuth";
import { Button, Card, ErrorBanner, Field, Input } from "@/components/ui";
import { Logo } from "@/layouts/AppLayout";

export default function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [token, setTokenValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(token);
      navigate("/");
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid min-h-full place-items-center px-4 py-12">
      <div className="w-full max-w-md">
        <Logo className="mb-8 justify-center" />
        <Card className="p-7">
          <div className="mb-5 flex items-center gap-2">
            <Lock className="size-4 text-info" />
            <h1 className="text-[17px] font-semibold">Reviewer sign-in</h1>
          </div>
          <form onSubmit={submit} className="space-y-4">
            <Field label="Access token" htmlFor="token" hint="Tokens are configured in backend/.env (SENTINEL_REVIEWERS).">
              <Input id="token" type="password" autoComplete="off" value={token} onChange={(e) => setTokenValue(e.target.value)} placeholder="reviewer access token" required />
            </Field>
            {!!error && <ErrorBanner error={error} />}
            <Button type="submit" variant="primary" className="w-full" size="lg" disabled={busy || !token}>
              {busy ? <Loader2 className="animate-spin" /> : <KeyRound />} Sign in
            </Button>
          </form>
          <p className="mt-5 text-[12px] leading-relaxed text-fg-subtle">
            Roles: <b className="text-fg-muted">analyst</b> (read-only), <b className="text-fg-muted">reviewer</b> (decide),{" "}
            <b className="text-fg-muted">senior reviewer</b> (may approve rejection candidates). Every action is written to the audit log.
          </p>
        </Card>
      </div>
    </div>
  );
}

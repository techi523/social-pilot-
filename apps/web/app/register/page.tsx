"use client";

import { useState } from "react";
import { ApiError, login, register } from "../../lib/api";
import { Button, Card, Field, Input } from "../../lib/ui";
import { Icon } from "../../lib/icons";

export default function RegisterPage() {
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await register(email, password, fullName);
      setOk(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Registration failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-bg px-6 py-16">
      <div className="w-full max-w-sm">
        <a href="/" className="mb-8 flex items-center justify-center gap-2.5">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 text-base font-bold text-white">
            SP
          </span>
          <span className="text-lg font-semibold tracking-tight text-fg">SocialPilot AI</span>
        </a>
        <Card className="p-6 shadow-card">
          {ok ? (
            <>
              <h1 className="flex items-center gap-2 text-lg font-semibold text-fg">
                <Icon.Check className="h-5 w-5 text-success" />
                Account created
              </h1>
              <div className="mt-4 rounded-lg border border-success/30 bg-successsoft px-4 py-3 text-sm leading-relaxed text-success">
                Email verification is required before login — in this deployment the verification
                link is printed to the API server log. Fetch it with:
                <pre className="mt-2 overflow-x-auto rounded-md bg-surface p-2 font-mono text-xs text-muted">
                  docker compose logs api | Select-String &quot;verify-email&quot;
                </pre>
                Open the printed link (it verifies automatically), then{" "}
                <a href="/login" className="font-medium underline">
                  log in
                </a>
                .
              </div>
            </>
          ) : (
            <>
              <h1 className="text-lg font-semibold text-fg">Create your account</h1>
              <p className="mt-0.5 text-sm text-muted">Start managing your Facebook Pages in minutes.</p>
              <form onSubmit={submit} className="mt-5 space-y-4">
                <Field label="Full name">
                  <Input required autoComplete="name" value={fullName} onChange={(e) => setFullName(e.target.value)} />
                </Field>
                <Field label="Email">
                  <Input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
                </Field>
                <Field label="Password" hint="10+ characters, letters and numbers">
                  <Input type="password" required autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />
                </Field>
                {error && (
                  <div role="alert" className="flex items-start gap-2 rounded-lg border border-danger/30 bg-dangersoft px-3.5 py-2.5 text-sm text-danger">
                    <Icon.Alert className="mt-0.5 h-4 w-4 shrink-0" />
                    {error}
                  </div>
                )}
                <Button type="submit" size="lg" disabled={busy} className="w-full">
                  {busy ? "Creating…" : "Create account"}
                </Button>
              </form>
            </>
          )}
          <p className="mt-4 text-center text-sm text-muted">
            Already registered?{" "}
            <a href="/login" className="font-medium text-primary hover:underline">
              Log in
            </a>
          </p>
        </Card>
      </div>
    </main>
  );
}

"use client";

import { useState } from "react";
import { ApiError, login } from "../../lib/api";
import { Button, Field, Input } from "../../lib/ui";
import { Icon } from "../../lib/icons";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
      window.location.href = "/workspace";
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Login failed");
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
        <div className="rounded-xl border border-line bg-surface p-6 shadow-card">
          <h1 className="text-lg font-semibold text-fg">Welcome back</h1>
          <p className="mt-0.5 text-sm text-muted">Log in to manage your Facebook Pages.</p>
          <form onSubmit={submit} className="mt-5 space-y-4">
            <Field label="Email">
              <Input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            <Field label="Password">
              <Input type="password" required autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
            </Field>
            {error && (
              <div role="alert" className="flex items-start gap-2 rounded-lg border border-danger/30 bg-dangersoft px-3.5 py-2.5 text-sm text-danger">
                <Icon.Alert className="mt-0.5 h-4 w-4 shrink-0" />
                {error}
              </div>
            )}
            <Button type="submit" size="lg" disabled={busy} className="w-full">
              {busy ? "Logging in…" : "Log in"}
            </Button>
          </form>
          <p className="mt-4 text-center text-sm text-muted">
            No account?{" "}
            <a href="/register" className="font-medium text-primary hover:underline">
              Register
            </a>
            {" · "}
            <a href="/forgot-password" className="font-medium text-primary hover:underline">
              Forgot password?
            </a>
          </p>
        </div>
      </div>
    </main>
  );
}

"use client";

import { useState } from "react";
import { ApiError, api } from "../../lib/api";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState(false);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/auth/forgot-password", {
        method: "POST",
        body: { email },
        auth: false,
      });
      setOk(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Request failed");
    }
    setBusy(false);
  }

  return (
    <main className="mx-auto max-w-sm px-6 py-24">
      <h1 className="text-2xl font-bold tracking-tight text-fg">Reset password</h1>
      <p className="mt-1 text-sm text-muted">
        We will email a reset link if that account exists.
      </p>
      {ok ? (
        <div className="mt-6 rounded-md border border-success/30 bg-successsoft px-4 py-3 text-sm text-success">
          If an account exists for <b>{email}</b>, a password reset link has been sent.
          Check your inbox (and spam folder).
        </div>
      ) : (
        <form onSubmit={submit} className="mt-6 space-y-4">
          <div>
            <label className="text-sm font-medium text-muted">Email</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1 w-full rounded-md border border-line px-3 py-2 text-sm"
            />
          </div>
          {error && (
            <div className="rounded-md border border-danger/30 bg-dangersoft px-4 py-3 text-sm text-danger">
              {error}
            </div>
          )}
          <button
            type="submit"
            disabled={busy}
            className="w-full rounded-md bg-primary px-4 py-2.5 text-sm font-medium text-white hover:bg-primary-strong disabled:opacity-50"
          >
            {busy ? "Sending…" : "Send reset link"}
          </button>
        </form>
      )}
      <p className="mt-4 text-sm text-muted">
        <a href="/login" className="font-medium text-fg underline">
          Back to log in
        </a>
      </p>
    </main>
  );
}
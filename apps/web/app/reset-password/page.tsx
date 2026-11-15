"use client";

import { useState } from "react";
import { ApiError, api } from "../../lib/api";

export default function ResetPasswordPage() {
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState(false);

  const token = typeof window !== "undefined"
    ? new URLSearchParams(window.location.search).get("token") ?? ""
    : "";

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (password !== confirm) {
      setError("Passwords do not match");
      return;
    }
    setError(null);
    try {
      await api("/auth/reset-password", {
        method: "POST",
        body: { token, new_password: password },
        auth: false,
      });
      setOk(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Reset failed");
    }
  }

  return (
    <main className="mx-auto max-w-sm px-6 py-24">
      <h1 className="text-2xl font-bold tracking-tight text-fg">Reset password</h1>
      {!token && !ok && (
        <p className="mt-4 rounded-md border border-danger/30 bg-dangersoft px-4 py-3 text-sm text-danger">
          This page must be opened from the reset link emailed to you (it contains the token).
        </p>
      )}
      {ok ? (
        <div className="mt-6 rounded-md border border-success/30 bg-successsoft px-4 py-3 text-sm text-success">
          Password updated.{" "}
          <a href="/login" className="font-medium underline">
            Log in
          </a>
        </div>
      ) : (
        token && (
          <form onSubmit={submit} className="mt-6 space-y-4">
            <div>
              <label className="text-sm font-medium text-muted">New password</label>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1 w-full rounded-md border border-line px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="text-sm font-medium text-muted">Confirm password</label>
              <input
                type="password"
                required
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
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
              className="w-full rounded-md bg-primary px-4 py-2.5 text-sm font-medium text-white hover:bg-primary-strong"
            >
              Update password
            </button>
          </form>
        )
      )}
    </main>
  );
}

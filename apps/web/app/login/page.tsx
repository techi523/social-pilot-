"use client";

import { useState } from "react";
import { ApiError, login } from "../../lib/api";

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
    <main className="mx-auto max-w-sm px-6 py-24">
      <h1 className="text-2xl font-bold tracking-tight text-slate-900">Log in</h1>
      <p className="mt-1 text-sm text-slate-500">SocialPilot AI</p>
      <form onSubmit={submit} className="mt-6 space-y-4">
        <div>
          <label className="text-sm font-medium text-slate-700">Email</label>
          <input
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        <div>
          <label className="text-sm font-medium text-slate-700">Password</label>
          <input
            type="password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </div>
        <div
          className="my-3 rounded-md border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-800"
          style={{ display: error ? "block" : "none" }}
        >
          {error}
        </div>
        <button
          type="submit"
          disabled={busy}
          className="w-full rounded-md bg-slate-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          {busy ? "Logging inâ€¦" : "Log in"}
        </button>
      </form>
      <p className="mt-4 text-sm text-slate-600">
        <a href="/forgot-password" className="font-medium text-slate-900 underline">
          Forgot password?
        </a>
      </p>
      <p className="mt-2 text-sm text-slate-600">
        No account?{" "}
        <a href="/register" className="font-medium text-slate-900 underline">
          Register
        </a>
      </p>
    </main>
  );
}

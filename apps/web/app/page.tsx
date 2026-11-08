"use client";

import { useEffect, useState } from "react";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

type Health = { status: string; version: string };
type Ready = { status: string; components: Record<string, string>; integrations: Record<string, string> };

export default function Home() {
  const [health, setHealth] = useState<Health | null>(null);
  const [ready, setReady] = useState<Ready | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const [h, r] = await Promise.all([
          fetch(`${API_URL}/health`).then((res) => res.json()),
          fetch(`${API_URL}/ready`).then((res) => res.json()),
        ]);
        setHealth(h);
        setReady(r);
      } catch {
        setError("API unreachable — is the backend running on " + API_URL + "?");
      }
    })();
  }, []);

  return (
    <main className="mx-auto max-w-3xl px-6 py-16">
      <h1 className="text-3xl font-bold tracking-tight">SocialPilot AI</h1>
      <p className="mt-2 text-slate-600">Create. Publish. Engage. Grow.</p>

      <section className="mt-10 rounded-lg border border-slate-200 p-6">
        <h2 className="font-semibold">System status</h2>
        {error && <p className="mt-2 text-sm text-red-600">{error}</p>}
        {!health && !error && <p className="mt-2 text-sm text-slate-500">Loading…</p>}
        {health && (
          <dl className="mt-4 grid grid-cols-2 gap-2 text-sm">
            <dt className="text-slate-500">API</dt>
            <dd data-testid="api-status">{health.status} ({health.version})</dd>
            {ready && (
              <>
                <dt className="text-slate-500">Overall</dt>
                <dd data-testid="system-status">{ready.status}</dd>
                {Object.entries(ready.components).map(([k, v]) => (
                  <div key={k} className="contents">
                    <dt className="text-slate-500">{k}</dt>
                    <dd>{v}</dd>
                  </div>
                ))}
              </>
            )}
          </dl>
        )}
      </section>

      <p className="mt-8 text-xs text-slate-400">
        Dashboard modules (Pages, Content Studio, Inbox, Analytics…) are being
        built milestone by milestone.
      </p>
    </main>
  );
}

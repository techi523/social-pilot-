"use client";

import { isLoggedIn } from "../lib/api";

export default function Home() {
  return (
    <main className="mx-auto max-w-3xl px-6 py-20">
      <h1 className="text-4xl font-bold tracking-tight text-slate-900">SocialPilot AI</h1>
      <p className="mt-3 text-lg text-slate-600">
        AI-powered Facebook Pages management: create, approve, publish, engage, grow.
      </p>
      <div className="mt-8 flex gap-3">
        {isLoggedIn() ? (
          <>
            <a
              href="/app"
              className="rounded-md bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800"
            >
              Open dashboard
            </a>
            <a
              href="/login"
              className="rounded-md border border-slate-300 px-5 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-100"
            >
              Switch account
            </a>
          </>
        ) : (
          <>
            <a
              href="/login"
              className="rounded-md bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800"
            >
              Log in
            </a>
            <a
              href="/register"
              className="rounded-md border border-slate-300 px-5 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-100"
            >
              Create account
            </a>
          </>
        )}
      </div>
      <ul className="mt-10 grid grid-cols-2 gap-4 text-sm text-slate-600">
        <li className="rounded-lg border border-slate-200 p-4">
          <b className="text-slate-900">Content Studio</b> — generate post copy and hashtags with AI,
          reviewed by deterministic QC.
        </li>
        <li className="rounded-lg border border-slate-200 p-4">
          <b className="text-slate-900">Human approvals</b> — every reply and post is gated by a
          human decision. No silent publishing.
        </li>
        <li className="rounded-lg border border-slate-200 p-4">
          <b className="text-slate-900">Scheduling & publishing</b> — timezone-aware schedule slots,
          idempotent publishing workers.
        </li>
        <li className="rounded-lg border border-slate-200 p-4">
          <b className="text-slate-900">Inbox & analytics</b> — community triage with suggested
          replies, evidence-based growth recommendations.
        </li>
      </ul>
    </main>
  );
}

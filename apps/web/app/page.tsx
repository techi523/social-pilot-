import { AuthButtons } from "./auth-buttons";

export default function Home() {
  return (
    <main>
      <section className="bg-gradient-to-br from-blue-700 via-indigo-700 to-violet-700 px-6 py-24 text-white">
        <div className="mx-auto max-w-4xl">
          <p className="text-xs font-semibold uppercase tracking-widest text-blue-200">
            Facebook-first · Hyperlocal marketing
          </p>
          <h1 className="mt-2 text-5xl font-bold tracking-tight">SocialPilot AI</h1>
          <p className="mt-4 max-w-2xl text-lg text-blue-100">
            Reach the people in the towns and neighbourhoods you serve. AI content, human-approved
            publishing, locally targeted Meta ads and evidence-based growth — for businesses built
            on a local market, not a global one.
          </p>
          <AuthButtons />
        </div>
      </section>
      <section className="mx-auto max-w-4xl px-6 py-16">
        <ul className="grid grid-cols-2 gap-4">
          {[
            {
              t: "Hyperlocal targeting",
              d: "Location profiles with county, town, estate, postal code and radius — multiple service areas per Facebook Page (e.g. Elburgon first, Molo, Njoro and Nakuru as secondary).",
            },
            {
              t: "Local AI content",
              d: "A hyperlocal strategist that writes with your areas, terminology and seasonality — and never invents local events, statistics or prices.",
            },
            {
              t: "Human-approved ads",
              d: "Meta Ads drafts with explicit budget confirmation and approval before launch, spending limits, and one-click pause-everything.",
            },
            {
              t: "Honest analytics",
              d: "Geographic performance labelled verified / aggregated / user-entered. No fabricated audience data, ever.",
            },
          ].map((f) => (
            <li key={f.t} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <p className="font-semibold text-slate-900">{f.t}</p>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">{f.d}</p>
            </li>
          ))}
        </ul>
        <div className="mt-10 grid grid-cols-3 gap-4 text-sm text-slate-600">
          <div className="rounded-lg border border-slate-200 p-4">
            <b className="text-slate-900">Content Studio</b> — AI copy with deterministic QC and an
            approvals queue.
          </div>
          <div className="rounded-lg border border-slate-200 p-4">
            <b className="text-slate-900">Publishing engine</b> — timezone-aware scheduling, idempotent
            Facebook posting workers.
          </div>
          <div className="rounded-lg border border-slate-200 p-4">
            <b className="text-slate-900">Inbox & leads</b> — community triage with suggested replies and
            local lead tracking.
          </div>
        </div>
      </section>
    </main>
  );
}

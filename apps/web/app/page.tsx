import { AuthButtons } from "./auth-buttons";
import { Icon } from "../lib/icons";

export default function Home() {
  return (
    <main className="min-h-screen bg-bg">
      {/* Header */}
      <header className="sticky top-0 z-40 border-b border-line bg-surface/80 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-5xl items-center justify-between px-6">
          <a href="/" className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 text-sm font-bold text-white">
              SP
            </span>
            <span className="text-[15px] font-semibold tracking-tight text-fg">SocialPilot AI</span>
          </a>
          <a
            href="/login"
            className="rounded-md px-3.5 py-2 text-sm font-medium text-muted transition-colors hover:bg-surface2 hover:text-fg"
          >
            Log in
          </a>
        </div>
      </header>

      {/* Hero */}
      <section className="relative overflow-hidden">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 bg-gradient-to-br from-indigo-600/95 via-indigo-700 to-violet-800"
        />
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 opacity-[0.08]"
          style={{
            backgroundImage:
              "radial-gradient(circle at 1px 1px, white 1px, transparent 0)",
            backgroundSize: "28px 28px",
          }}
        />
        <div className="relative mx-auto max-w-5xl px-6 py-24 text-white sm:py-32">
          <p className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-[11px] font-semibold uppercase tracking-widest backdrop-blur">
            <Icon.MapPin className="h-3.5 w-3.5" />
            Facebook-first · Hyperlocal marketing
          </p>
          <h1 className="mt-5 max-w-2xl text-4xl font-bold leading-tight tracking-tight sm:text-5xl">
            Reach the people in the towns and neighbourhoods you serve.
          </h1>
          <p className="mt-5 max-w-2xl text-lg leading-relaxed text-white/85">
            AI content with human-approved publishing, locally targeted Meta ads and
            evidence-based growth — for businesses built on a local market, not a global one.
          </p>
          <AuthButtons />
        </div>
      </section>

      {/* Feature grid */}
      <section className="mx-auto max-w-5xl px-6 py-20">
        <h2 className="text-xs font-semibold uppercase tracking-widest text-faint">
          Everything a local business needs
        </h2>
        <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2">
          {[
            {
              icon: <Icon.MapPin className="h-5 w-5" />,
              t: "Hyperlocal targeting",
              d: "Location profiles with county, town, estate, postal code and radius — multiple service areas per Facebook Page (e.g. Elburgon first, then Molo, Njoro and Nakuru as secondary).",
            },
            {
              icon: <Icon.Sparkles className="h-5 w-5" />,
              t: "Local AI content",
              d: "A hyperlocal strategist that writes with your areas, terminology and seasonality — and never invents local events, statistics or prices.",
            },
            {
              icon: <Icon.Megaphone className="h-5 w-5" />,
              t: "Human-approved ads",
              d: "Meta Ads drafts with explicit budget confirmation and approval before launch, spending limits, and one-click pause-everything.",
            },
            {
              icon: <Icon.Chart className="h-5 w-5" />,
              t: "Honest analytics",
              d: "Geographic performance labelled verified / aggregated / user-entered. No fabricated audience data, ever.",
            },
          ].map((f) => (
            <div
              key={f.t}
              className="rounded-xl border border-line bg-surface p-6 shadow-card transition-colors hover:border-primary/40"
            >
              <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-primarysoft text-primary">
                {f.icon}
              </div>
              <p className="mt-4 font-semibold text-fg">{f.t}</p>
              <p className="mt-2 text-sm leading-relaxed text-muted">{f.d}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Platform strip */}
      <section className="border-t border-line bg-surface">
        <div className="mx-auto max-w-5xl px-6 py-16">
          <h2 className="text-xs font-semibold uppercase tracking-widest text-faint">
            The platform behind it
          </h2>
          <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-3">
            {[
              ["Content Studio", "AI copy with deterministic QC and a two-person approvals queue."],
              ["Publishing engine", "Timezone-aware scheduling and idempotent Facebook posting workers with post-publish verification."],
              ["Inbox & leads", "Community triage with AI-suggested replies and local lead tracking per area."],
            ].map(([t, d]) => (
              <div key={t} className="rounded-xl border border-line bg-surface p-5 shadow-card">
                <b className="text-sm text-fg">{t}</b>
                <p className="mt-2 text-sm leading-relaxed text-muted">{d}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* CTA + footer */}
      <section className="border-t border-line">
        <div className="mx-auto flex max-w-5xl flex-col items-center gap-4 px-6 py-14 text-center">
          <h2 className="text-xl font-semibold tracking-tight text-fg">
            Own your local market on Facebook.
          </h2>
          <p className="max-w-md text-sm text-muted">
            Create an account, connect your Page, and let the hyperlocal engine go to work — every
            post and ad stays under your approval.
          </p>
          <AuthButtons />
        </div>
      </section>
      <footer className="border-t border-line bg-surface">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-6 text-xs text-faint">
          <span>© {new Date().getFullYear()} SocialPilot AI</span>
          <span>Content · Publishing · Engagement · Analytics</span>
        </div>
      </footer>
    </main>
  );
}

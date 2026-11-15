"use client";

import { useEffect, useState } from "react";
import { api, ApiError, isLoggedIn, me, type MeResponse } from "./api";
import { AppShell, Button, Spinner } from "./ui";

export function Page({
  active,
  title,
  children,
  actions,
  subtitle,
}: {
  active: string;
  title: string;
  children: React.ReactNode;
  actions?: React.ReactNode;
  subtitle?: string;
}) {
  const [state, setState] = useState<{ user: MeResponse | null; done: boolean }>({
    user: null,
    done: false,
  });

  useEffect(() => {
    (async () => {
      if (!isLoggedIn()) {
        window.location.href = "/login";
        return;
      }
      try {
        const profile = await me();
        setState({ user: profile, done: true });
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          window.location.href = "/login";
          return;
        }
        setState({ user: null, done: true });
      }
    })();
  }, []);

  if (!state.done) return <Spinner label="Loading…" />;
  if (!state.user) {
    return (
      <main className="mx-auto max-w-md px-6 py-24">
        <h1 className="text-xl font-semibold text-fg">Unable to load session</h1>
        <p className="mt-2 text-sm text-muted">
          The app could not reach the API or load your account. Check that the backend is running and try again.
        </p>
        <div className="mt-4 flex gap-3">
          <a href="/login">
            <Button>Log in</Button>
          </a>
          <Button variant="secondary" onClick={() => window.location.reload()}>
            Retry
          </Button>
        </div>
      </main>
    );
  }
  return (
    <AppShell active={active} user={state.user}>
      <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-fg sm:text-2xl">{title}</h1>
          {subtitle && <p className="mt-0.5 text-sm text-muted">{subtitle}</p>}
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
      {children}
    </AppShell>
  );
}

export async function orgSetupNeeded(): Promise<boolean> {
  try {
    const orgs = await api<{ id: string; name: string }[]>("/organizations");
    return orgs.length === 0;
  } catch {
    return false;
  }
}

"use client";

import { useEffect, useState } from "react";
import { api, ApiError, isLoggedIn, me, type MeResponse } from "./api";
import { AppShell, Spinner } from "./ui";

export function Page({
  active,
  title,
  children,
  actions,
}: {
  active: string;
  title: string;
  children: React.ReactNode;
  actions?: React.ReactNode;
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
        <h1 className="text-xl font-semibold text-slate-900">Unable to load session</h1>
        <p className="mt-2 text-sm text-slate-600">
          The app could not reach the API or load your account. Check that the backend is running and try again.
        </p>
        <div className="mt-4 flex gap-3">
          <a href="/login" className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800">
            Log in
          </a>
          <button
            onClick={() => window.location.reload()}
            className="rounded-md border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
          >
            Retry
          </button>
        </div>
      </main>
    );
  }
  return (
    <AppShell active={active} user={state.user}>
      <div className="mb-6 flex items-center justify-between">
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">{title}</h1>
        <div className="flex gap-2">{actions}</div>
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

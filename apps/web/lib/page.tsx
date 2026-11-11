"use client";

import { useEffect, useState } from "react";
import { api, ApiError, isLoggedIn, me, type MeResponse } from "./api";
import { AppShell, Spinner } from "./ui";

/** Page-level guard + shell: returns null while resolving. */
export function usePage(): MeResponse | null {
  const [user, setUser] = useState<MeResponse | null>(null);
  const [done, setDone] = useState(false);
  useEffect(() => {
    (async () => {
      if (!isLoggedIn()) {
        window.location.href = "/login";
        return;
      }
      try {
        const profile = await me();
        setUser(profile);
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          window.location.href = "/login";
          return;
        }
        setUser(null);
      }
      setDone(true);
    })();
  }, []);
  if (!done) return null;
  return user;
}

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
  const user = usePage();
  if (!user) return <Spinner label="Loading…" />;
  return (
    <AppShell active={active} user={user}>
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

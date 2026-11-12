"use client";

import { useEffect, useState } from "react";
import { api, ApiError, getOrgId, isLoggedIn, logout, me, setOrgId, type MeResponse } from "./api";

export function StatusPill({ value }: { value: string }) {
  const color =
    value === "published"
      ? "bg-emerald-100 text-emerald-800"
      : value === "pending_approval"
      ? "bg-amber-100 text-amber-800"
      : value === "approved"
      ? "bg-sky-100 text-sky-800"
      : value === "scheduled" || value === "queued"
      ? "bg-indigo-100 text-indigo-800"
      : value === "failed"
      ? "bg-red-100 text-red-800"
      : value === "active" || value === "connected"
      ? "bg-emerald-100 text-emerald-800"
      : value === "changes_requested" || value === "rejected" || value === "expired"
      ? "bg-orange-100 text-orange-800"
      : value === "draft"
      ? "bg-slate-100 text-slate-700"
      : "bg-slate-100 text-slate-600";
  return (
    <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${color}`}>
      {value.replace(/_/g, " ")}
    </span>
  );
}

export function ErrorNote({ message }: { message: string | null }) {
  if (!message) return null;
  const is503 = /not configured|awaiting credentials/i.test(message);
  return (
    <div
      className={`my-3 rounded-md border px-4 py-3 text-sm ${
        is503 ? "border-amber-300 bg-amber-50 text-amber-900" : "border-red-300 bg-red-50 text-red-800"
      }`}
    >
      {message}
    </div>
  );
}

export function Spinner({ label = "Loadingâ€¦" }: { label?: string }) {
  return (
    <div className="my-6 text-sm text-slate-500">
      <span className="mr-2 inline-block h-3 w-3 animate-spin rounded-full border-2 border-slate-300 border-t-slate-600" />
      {label}
    </div>
  );
}

export function useAuthGuard(): MeResponse | null {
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
        if (!getOrgId()) {
          const active = profile.memberships.find((m) => m.is_active);
          if (active) setOrgId(active.organization_id);
        }
        setUser(profile);
        setDone(true);
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          window.location.href = "/login";
          return;
        }
        setUser(null);
        setDone(true);
      }
    })();
  }, []);
  if (!done) return null;
  return user;
}

export function AppShell({
  active,
  user,
  children,
}: {
  active: string;
  user: MeResponse | null;
  children: React.ReactNode;
}) {
  const nav = [
    ["Dashboard", "/workspace", "dashboard"],
    ["Pages", "/workspace/pages", "pages"],
    ["Content Studio", "/workspace/studio", "studio"],
    ["Approvals", "/workspace/approvals", "approvals"],
    ["Publishing", "/workspace/publishing", "publishing"],
    ["Inbox", "/workspace/inbox", "inbox"],
    ["Analytics", "/workspace/analytics", "analytics"],
  ];
  const memberships = user?.memberships.filter((m) => m.is_active) ?? [];
  const [currentOrgId, setCurrentOrgId] = useState<string | null>(null);
  useEffect(() => {
    setCurrentOrgId(getOrgId());
  }, []);
  return (
    <div className="flex min-h-screen bg-slate-50">
      <aside className="w-56 shrink-0 border-r border-slate-200 bg-white">
        <div className="px-4 py-4">
          <a href="/workspace" className="text-lg font-bold tracking-tight text-slate-900">
            SocialPilot AI
          </a>
        </div>
        {memberships.length > 0 && (
          <div className="px-4 pb-3">
            <label className="text-xs font-medium uppercase tracking-wide text-slate-400">Workspace</label>
            <select
              className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm"
              value={currentOrgId ?? ""}
              onChange={(e) => {
                const next = e.target.value || null;
                setOrgId(next);
                setCurrentOrgId(next);
                window.location.reload();
              }}
            >
              {memberships.map((m) => (
                <option key={m.organization_id} value={m.organization_id}>
                  {m.organization_name}
                </option>
              ))}
            </select>
          </div>
        )}
        <nav className="px-2 pb-4">
          {nav.map(([label, href, key]) => (
            <a
              key={key}
              href={href}
              className={`block rounded-md px-3 py-2 text-sm ${
                active === key
                  ? "bg-slate-900 font-medium text-white"
                  : "text-slate-700 hover:bg-slate-100"
              }`}
            >
              {label}
            </a>
          ))}
        </nav>
        <div className="mt-auto px-4 pb-4 text-xs text-slate-500">
          {user && <p className="mb-2 truncate">{user.user.email}</p>}
          <button
            className="rounded-md border border-slate-300 px-3 py-1.5 text-slate-700 hover:bg-slate-100"
            onClick={async () => {
              await logout();
              window.location.href = "/login";
            }}
          >
            Log out
          </button>
        </div>
      </aside>
      <main className="flex-1 px-8 py-6">{children}</main>
    </div>
  );
}

export function PageHeader({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="mb-6 flex items-center justify-between">
      <h1 className="text-2xl font-bold tracking-tight text-slate-900">{title}</h1>
      <div className="flex gap-2">{children}</div>
    </div>
  );
}

export function Card({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <div className={`rounded-lg border border-slate-200 bg-white p-5 ${className}`}>{children}</div>;
}

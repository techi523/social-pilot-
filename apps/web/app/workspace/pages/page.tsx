"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "../../../lib/api";
import { Card, ErrorNote, Spinner, StatusPill } from "../../../lib/ui";
import { Page } from "../../../lib/page";

type PageItem = {
  id: string;
  name: string;
  category: string | null;
  username: string | null;
  status: string;
  is_selected: boolean;
  timezone: string | null;
  connected_at: string;
};

export default function PagesPage() {
  const [pages, setPages] = useState<PageItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [metaConfigured, setMetaConfigured] = useState<boolean | null>(null);
  const [connecting, setConnecting] = useState(false);

  async function load() {
    try {
      setError(null);
      const [list, status] = await Promise.all([
        api<PageItem[]>("/pages"),
        api<{ configured: boolean }>("/integrations/meta/status"),
      ]);
      setPages(list);
      setMetaConfigured(status.configured);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load pages");
      setPages([]);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function toggleSelect(page: PageItem) {
    try {
      await api(`/pages/${page.id}/select`, {
        method: "PATCH",
        body: { is_selected: !page.is_selected },
      });
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Update failed");
    }
  }

  async function connect() {
    setConnecting(true);
    setError(null);
    try {
      const res = await api<{ authorization_url: string }>("/integrations/meta/connect");
      window.location.href = res.authorization_url;
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Connect failed");
      setConnecting(false);
    }
  }

  return (
    <Page active="pages" title="Pages">
      <ErrorNote message={error} />
      <div className="mb-4 flex items-center gap-3">
        <button
          onClick={connect}
          disabled={connecting || metaConfigured === false}
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-40"
        >
          {connecting ? "Redirecting…" : "Connect Facebook"}
        </button>
        {metaConfigured === false && (
          <p className="text-sm text-amber-700">
            Meta credentials are not configured on this deployment (META_APP_ID / META_APP_SECRET).
          </p>
        )}
      </div>

      {!pages && !error && <Spinner />}
      {pages !== null && pages.length === 0 && (
        <Card>
          <p className="text-sm text-slate-600">
            No Facebook Pages connected yet. Use <b>Connect Facebook</b> to authorize your account
            (requires configured Meta credentials), or ask an admin to import pages.
          </p>
        </Card>
      )}
      {pages !== null && pages.length > 0 && (
        <table className="w-full rounded-lg border border-slate-200 bg-white text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-slate-400">
              <th className="px-4 py-3">Page</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Selected</th>
              <th className="px-4 py-3">Connected</th>
              <th className="px-4 py-3"></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {pages.map((p) => (
              <tr key={p.id}>
                <td className="px-4 py-3">
                  <div className="font-medium text-slate-900">{p.name}</div>
                  <div className="text-xs text-slate-500">
                    {p.category ?? "—"} {p.username ? `· @${p.username}` : ""}
                  </div>
                </td>
                <td className="px-4 py-3">
                  <StatusPill value={p.status} />
                </td>
                <td className="px-4 py-3">{p.is_selected ? "Yes" : "No"}</td>
                <td className="px-4 py-3 text-slate-500">{p.connected_at?.slice(0, 10)}</td>
                <td className="px-4 py-3 text-right">
                  <button
                    onClick={() => toggleSelect(p)}
                    className="rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                  >
                    {p.is_selected ? "Deselect" : "Select"}
                  </button>
                  <button
                    onClick={async () => {
                      try {
                        await api(`/pages/${p.id}/disconnect`, { method: "DELETE" });
                        await load();
                      } catch (e) {
                        setError(e instanceof ApiError ? e.detail : "Disconnect failed");
                      }
                    }}
                    className="ml-2 rounded-md border border-red-300 px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50"
                  >
                    Disconnect
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Page>
  );
}

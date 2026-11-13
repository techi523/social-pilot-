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

type Eligibility = {
  direct_api_creation_available: boolean;
  reason: string;
  meta_configured: boolean;
  manual_creation_url: string;
  supported_flow: string;
  auto_setup_after_connection: string[];
};

type CreationRequest = {
  id: string;
  page_name: string;
  category: string;
  description: string | null;
  status: string;
  manual_steps_completed: string[];
  manual_creation_url: string;
  api_attempt_error: { reason?: string; detail?: string } | null;
  connected_page_id: string | null;
};

const STEPS = [
  ["created_page_on_facebook", "Create the Page on Facebook"],
  ["added_profile_cover", "Add profile + cover images"],
  ["filled_about_contact", "Fill About + contact details"],
  ["reconnected_oauth", "Reconnect Facebook to grant us access"],
];

const input = "w-full rounded-md border border-slate-300 px-3 py-2 text-sm";

export default function PagesPage() {
  const [pages, setPages] = useState<PageItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [metaConfigured, setMetaConfigured] = useState<boolean | null>(null);
  const [connecting, setConnecting] = useState(false);
  const [eligibility, setEligibility] = useState<Eligibility | null>(null);
  const [requests, setRequests] = useState<CreationRequest[] | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState({ page_name: "", category: "", description: "", website: "" });
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      setError(null);
      const [list, status, elig, reqs] = await Promise.all([
        api<PageItem[]>("/pages"),
        api<{ configured: boolean }>("/integrations/meta/status"),
        api<Eligibility>("/page-factory/eligibility").catch(() => null),
        api<CreationRequest[]>("/page-factory/requests").catch(() => null),
      ]);
      setPages(list);
      setMetaConfigured(status.configured);
      setEligibility(elig);
      setRequests(reqs);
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

  async function createRequest() {
    setBusy(true);
    setError(null);
    try {
      await api("/page-factory/requests", {
        method: "POST",
        body: {
          page_name: form.page_name,
          category: form.category,
          description: form.description || null,
          website: form.website || null,
        },
      });
      setForm({ page_name: "", category: "", description: "", website: "" });
      setShowCreate(false);
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Could not save the request");
    }
    setBusy(false);
  }

  async function completeStep(reqId: string, step: string) {
    try {
      await api(`/page-factory/requests/${reqId}/complete-manual-step`, {
        method: "POST",
        body: { step },
      });
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Update failed");
    }
  }

  async function linkPage(reqId: string) {
    const pageId = window.prompt("Paste the internal id of the connected Page to link:");
    if (!pageId) return;
    try {
      await api(`/page-factory/requests/${reqId}/link-page`, {
        method: "POST",
        body: { connected_page_id: pageId },
      });
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Link failed");
    }
  }

  return (
    <Page active="pages" title="Pages">
      <ErrorNote message={error} />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <button
          onClick={connect}
          disabled={connecting || metaConfigured === false}
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-40"
        >
          {connecting ? "Redirecting…" : "Connect Facebook"}
        </button>
        <button
          onClick={() => setShowCreate((s) => !s)}
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
        >
          {showCreate ? "Cancel" : "+ Create a Page"}
        </button>
        {metaConfigured === false && (
          <p className="text-sm text-amber-700">
            Meta credentials are not configured on this deployment (META_APP_ID / META_APP_SECRET).
          </p>
        )}
      </div>

      {eligibility && showCreate && (
        <Card className="mb-4 border-blue-200 bg-blue-50">
          <p className="text-sm text-blue-900">
            {eligibility.direct_api_creation_available
              ? "Direct API creation may be available for this app."
              : eligibility.reason}
          </p>
          <p className="mt-1 text-xs text-blue-700">
            Assisted flow: we keep your Page details and checklist, you create the Page at{" "}
            <a href={eligibility.manual_creation_url} target="_blank" rel="noreferrer" className="underline">
              facebook.com/pages/create
            </a>
            , then reconnect Facebook here and we link and set it up automatically (
            {eligibility.auto_setup_after_connection.join(", ")}).
          </p>
        </Card>
      )}

      {showCreate && (
        <Card className="mb-4">
          <div className="grid grid-cols-2 gap-3">
            <input className={input} placeholder="Page name *" value={form.page_name} onChange={(e) => setForm({ ...form, page_name: e.target.value })} />
            <input className={input} placeholder="Business category *" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} />
            <input className={input} placeholder="Website (https://…)" value={form.website} onChange={(e) => setForm({ ...form, website: e.target.value })} />
            <input className={input} placeholder="Short description" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </div>
          <button onClick={createRequest} disabled={busy || !form.page_name || !form.category} className="mt-3 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-40">
            Save creation request
          </button>
        </Card>
      )}

      {requests !== null && requests.length > 0 && (
        <div className="mb-6 space-y-2">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">Page creation requests</h2>
          {requests.map((r) => (
            <Card key={r.id}>
              <div className="flex items-start justify-between">
                <div>
                  <p className="font-medium text-slate-900">
                    {r.page_name} <span className="text-xs text-slate-500">· {r.category}</span>
                  </p>
                  {r.description && <p className="text-xs text-slate-600">{r.description}</p>}
                  <div className="mt-2 flex flex-wrap gap-2">
                    {STEPS.map(([key, label]) => {
                      const done = r.manual_steps_completed.includes(key);
                      return (
                        <button
                          key={key}
                          onClick={() => !done && completeStep(r.id, key)}
                          className={`rounded-full px-3 py-1 text-xs font-medium ${
                            done ? "bg-emerald-100 text-emerald-700" : "bg-slate-100 text-slate-500 hover:bg-slate-200"
                          }`}
                        >
                          {done ? "✓" : "○"} {label}
                        </button>
                      );
                    })}
                  </div>
                  {r.api_attempt_error?.reason && (
                    <p className="mt-2 text-xs text-amber-700">
                      Meta API attempt rejected: {r.api_attempt_error.detail ?? r.api_attempt_error.reason}
                    </p>
                  )}
                </div>
                <div className="flex flex-col items-end gap-2">
                  <StatusPill value={r.status} />
                  {r.status !== "connected" && (
                    <button onClick={() => linkPage(r.id)} className="rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100">
                      Link connected Page
                    </button>
                  )}
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      {!pages && !error && <Spinner />}
      {pages !== null && pages.length === 0 && (
        <Card>
          <p className="text-sm text-slate-600">
            No Facebook Pages connected yet. Use <b>Connect Facebook</b> to authorize your account
            (requires configured Meta credentials), or <b>+ Create a Page</b> to start the assisted
            creation flow.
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

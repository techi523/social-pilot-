"use client";

import { useEffect, useState } from "react";
import { api, ApiError, formatDateTime } from "../../../lib/api";
import { Card, ErrorNote, Spinner, StatusPill } from "../../../lib/ui";
import { Page } from "../../../lib/page";

type Content = {
  id: string;
  title: string | null;
  body: string | null;
  status: string;
  created_at: string;
};
type HistoryEntry = {
  action: string;
  note: string | null;
  actor_user_id: string | null;
  created_at: string;
};

export default function ApprovalsPage() {
  const [items, setItems] = useState<Content[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [historyFor, setHistoryFor] = useState<string | null>(null);
  const [history, setHistory] = useState<HistoryEntry[] | null>(null);

  async function load() {
    try {
      setError(null);
      const res = await api<{ items: Content[] }>("/approvals/pending?limit=100");
      setItems(res.items);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load approvals");
      setItems([]);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function decide(id: string, path: string) {
    try {
      await api(`/content/${id}/${path}`, { method: "POST", body: {} });
      setHistoryFor(null);
      setHistory(null);
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Decision failed");
    }
  }

  async function openHistory(id: string) {
    setHistoryFor(id);
    setHistory(null);
    try {
      const res = await api<{ items: HistoryEntry[] }>(`/approvals/history/${id}`);
      setHistory(res.items);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load history");
    }
  }

  return (
    <Page active="approvals" title="Approvals">
      <ErrorNote message={error} />
      <p className="mb-4 text-sm text-slate-600">
        Human gate: content reaches publishing only after a member with the approve permission
        approves it. The author cannot approve their own submission.
      </p>
      {!items && !error && <Spinner />}
      {items !== null && items.length === 0 && (
        <Card>
          <p className="text-sm text-slate-600">Nothing pending. Submit drafts from the Studio.</p>
        </Card>
      )}
      {items !== null && items.length > 0 && (
        <div className="space-y-4">
          {items.map((c) => (
            <Card key={c.id}>
              <div className="flex items-start justify-between">
                <div>
                  <p className="font-medium text-slate-900">{c.title || "(untitled)"}</p>
                  <p className="mt-1 whitespace-pre-wrap text-sm text-slate-600">{c.body}</p>
                  <p className="mt-2 text-xs text-slate-400">
                    submitted {formatDateTime(c.created_at)}
                  </p>
                </div>
                <StatusPill value={c.status} />
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  onClick={() => decide(c.id, "approve")}
                  className="rounded-md bg-emerald-600 px-3 py-2 text-sm font-medium text-white hover:bg-emerald-500"
                >
                  Approve
                </button>
                <button
                  onClick={() => decide(c.id, "request-changes")}
                  className="rounded-md border border-orange-400 px-3 py-2 text-sm text-orange-700 hover:bg-orange-50"
                >
                  Request changes
                </button>
                <button
                  onClick={() => decide(c.id, "reject")}
                  className="rounded-md border border-red-400 px-3 py-2 text-sm text-red-700 hover:bg-red-50"
                >
                  Reject
                </button>
                <button
                  onClick={() => openHistory(c.id)}
                  className="rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-700 hover:bg-slate-100"
                >
                  History
                </button>
              </div>
              {historyFor === c.id && (
                <div className="mt-3 rounded-md border border-slate-200 bg-slate-50 p-3 text-sm">
                  <p className="font-medium text-slate-700">Approval history</p>
                  {!history && <p className="text-slate-500">Loadingâ€¦</p>}
                  {history && history.length === 0 && (
                    <p className="text-slate-500">No decisions recorded yet.</p>
                  )}
                  {history &&
                    history.map((h, i) => (
                      <p key={i} className="mt-1 text-slate-600">
                        <StatusPill value={h.action} /> {h.note ?? ""} Â· {formatDateTime(h.created_at)}
                      </p>
                    ))}
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
    </Page>
  );
}

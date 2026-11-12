"use client";

import { useEffect, useState } from "react";
import { api, ApiError, formatDateTime } from "../../../lib/api";
import { Card, ErrorNote, Spinner, StatusPill } from "../../../lib/ui";
import { Page } from "../../../lib/page";

type Slot = {
  schedule_id: string;
  content_id: string;
  page_id: string;
  status: string;
  scheduled_at: string;
  published_external_post_id: string | null;
  published_at: string | null;
  failure_reason: string | null;
  content_preview: string | null;
};

export default function PublishingPage() {
  const [items, setItems] = useState<Slot[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    try {
      setError(null);
      const res = await api<{ items: Slot[] }>("/publish/history?limit=100");
      setItems(res.items);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load publishing history");
      setItems([]);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function cancel(s: Slot) {
    try {
      await api(`/publish/${s.schedule_id}`, { method: "DELETE" });
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Cancel failed");
    }
  }

  async function reschedule(s: Slot) {
    const when = window.prompt("Reschedule to (ISO datetime, e.g. 2026-12-01T09:00:00Z)", s.scheduled_at);
    if (!when) return;
    try {
      await api(`/publish/${s.schedule_id}`, {
        method: "PATCH",
        body: { scheduled_at: new Date(when).toISOString() },
      });
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Reschedule failed");
    }
  }

  return (
    <Page active="publishing" title="Publishing">
      <ErrorNote message={error} />
      {!items && !error && <Spinner />}
      {items !== null && items.length === 0 && (
        <Card>
          <p className="text-sm text-slate-600">No publishing activity yet.</p>
        </Card>
      )}
      {items !== null && items.length > 0 && (
        <table className="w-full rounded-lg border border-slate-200 bg-white text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-slate-400">
              <th className="px-4 py-3">Preview</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Scheduled for</th>
              <th className="px-4 py-3">Post</th>
              <th className="px-4 py-3"></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {items.map((s) => (
              <tr key={s.schedule_id}>
                <td className="px-4 py-3 text-slate-700">{s.content_preview ?? "—"}</td>
                <td className="px-4 py-3">
                  <StatusPill value={s.status} />
                  {s.failure_reason && (
                    <div className="mt-1 text-xs text-red-600">{s.failure_reason}</div>
                  )}
                </td>
                <td className="px-4 py-3 text-slate-500">{formatDateTime(s.scheduled_at)}</td>
                <td className="px-4 py-3 text-slate-500">
                  {s.published_external_post_id ? (
                    <span className="font-mono text-xs">{s.published_external_post_id}</span>
                  ) : (
                    "—"
                  )}
                </td>
                <td className="px-4 py-3 text-right">
                  {s.status === "scheduled" && (
                    <>
                      <button
                        onClick={() => reschedule(s)}
                        className="rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                      >
                        Reschedule
                      </button>
                      <button
                        onClick={() => cancel(s)}
                        className="ml-2 rounded-md border border-red-300 px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50"
                      >
                        Cancel
                      </button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Page>
  );
}

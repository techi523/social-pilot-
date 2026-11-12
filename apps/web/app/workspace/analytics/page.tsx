"use client";

import { useEffect, useState } from "react";
import { api, ApiError, formatDateTime } from "../../../lib/api";
import { Card, ErrorNote, Spinner, StatusPill } from "../../../lib/ui";
import { Page } from "../../../lib/page";

type PageItem = { id: string; name: string; is_selected: boolean };
type Metrics = { series?: Record<string, { value: number; delta?: number }[]>; latest?: Record<string, number>; delta?: Record<string, number> };
type Rec = { id: string; kind: string; title: string; evidence: Record<string, unknown>; action: string; status: string; created_at?: string };

function formatMetric(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") {
    if (Number.isInteger(value)) return value.toLocaleString();
    return value.toLocaleString(undefined, { maximumFractionDigits: 2 });
  }
  return String(value);
}

export default function AnalyticsPage() {
  const [pages, setPages] = useState<PageItem[]>([]);
  const [pageId, setPageId] = useState("");
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [recs, setRecs] = useState<Rec[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const list = await api<PageItem[]>("/pages");
        setPages(list);
        if (list.length) setPageId(list[0].id);
      } catch (e) {
        setError(e instanceof ApiError ? e.detail : "Failed to load pages");
      }
    })();
  }, []);

  async function loadPageData(id: string) {
    setMetrics(null);
    setRecs([]);
    try {
      const m = await api<Metrics>(`/analytics/pages/${id}/metrics`);
      setMetrics(m);
      const r = await api<{ items: Rec[] }>(`/analytics/pages/${id}/recommendations`);
      setRecs(r.items);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load analytics");
    }
  }

  useEffect(() => {
    if (pageId) loadPageData(pageId);
  }, [pageId]);

  async function fetchInsights() {
    if (!pageId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api<{ upserted?: number; fetched_at?: string }>(
        `/analytics/pages/${pageId}/fetch`,
        { method: "POST", body: {} }
      );
      setNotice("Insights refreshed from Meta Graph API.");
      await loadPageData(pageId);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Fetch failed");
    }
    setBusy(false);
  }

  async function generateRecs() {
    if (!pageId) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ created: number }>(`/analytics/pages/${pageId}/recommendations`, {
        method: "POST",
        body: {},
      });
      setNotice(`${res.created} recommendation(s) generated.`);
      await loadPageData(pageId);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Generation failed");
    }
    setBusy(false);
  }

  async function setRecStatus(id: string, status: string) {
    try {
      await api(`/analytics/recommendations/${id}`, { method: "PATCH", body: { status } });
      await loadPageData(pageId);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Update failed");
    }
  }

  return (
    <Page
      active="analytics"
      title="Analytics"
      actions={
        <>
          <button
            onClick={fetchInsights}
            disabled={busy || !pageId}
            className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-40"
          >
            Refresh insights
          </button>
          <button
            onClick={generateRecs}
            disabled={busy || !pageId}
            className="rounded-md border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-40"
          >
            Generate recommendations
          </button>
        </>
      }
    >
      <ErrorNote message={error} />
      {notice && (
        <div className="mb-3 rounded-md border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          {notice}
        </div>
      )}
      {pages.length === 0 ? (
        <Card>
          <p className="text-sm text-slate-600">Connect a page first — analytics is per page.</p>
        </Card>
      ) : (
        <>
          <select
            value={pageId}
            onChange={(e) => setPageId(e.target.value)}
            className="mb-4 rounded-md border border-slate-300 px-3 py-2 text-sm"
          >
            {pages.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>

          {!metrics && !error && <Spinner />}
          {metrics && (
            <div className="grid grid-cols-4 gap-4">
              {Object.entries(metrics.latest ?? {}).map(([metric, value]) => {
                const delta = metrics.delta?.[metric];
                return (
                  <Card key={metric}>
                    <p className="text-xs font-medium uppercase tracking-wide text-slate-400">
                      {metric.replace(/_/g, " ")}
                    </p>
                    <p className="mt-1 text-2xl font-bold text-slate-900">{formatMetric(value)}</p>
                    {delta !== undefined && (
                      <p className={`mt-1 text-xs ${delta >= 0 ? "text-emerald-600" : "text-red-600"}`}>
                        {delta >= 0 ? "▲" : "▼"} {Math.round(Math.abs(delta))}% vs previous period
                      </p>
                    )}
                  </Card>
                );
              })}
              {Object.keys(metrics.latest ?? {}).length === 0 && (
                <Card className="col-span-4">
                  <p className="text-sm text-slate-600">
                    No metric snapshots yet — use <b>Refresh insights</b> (requires a page access
                    token with read_insights).
                  </p>
                </Card>
              )}
            </div>
          )}

          <h2 className="mb-2 mt-8 font-semibold text-slate-900">Growth recommendations</h2>
          {recs.length === 0 && (
            <Card>
              <p className="text-sm text-slate-600">
                None yet — generate recommendations from the latest snapshots.
              </p>
            </Card>
          )}
          <div className="space-y-3">
            {recs.map((r) => (
              <Card key={r.id}>
                <div className="flex items-start justify-between">
                  <div>
                    <p className="font-medium text-slate-900">{r.title}</p>
                    <p className="mt-1 text-sm text-slate-600">{r.action}</p>
                    {Object.keys(r.evidence ?? {}).length > 0 && (
                      <p className="mt-2 rounded bg-slate-50 p-2 font-mono text-xs text-slate-500">
                        {JSON.stringify(r.evidence)}
                      </p>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusPill value={r.status} />
                    {r.status === "new" && (
                      <>
                        <button
                          onClick={() => setRecStatus(r.id, "accepted")}
                          className="rounded-md border border-emerald-400 px-3 py-1.5 text-xs text-emerald-700 hover:bg-emerald-50"
                        >
                          Accept
                        </button>
                        <button
                          onClick={() => setRecStatus(r.id, "dismissed")}
                          className="rounded-md border border-slate-300 px-3 py-1.5 text-xs text-slate-600 hover:bg-slate-100"
                        >
                          Dismiss
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </Card>
            ))}
          </div>
        </>
      )}
    </Page>
  );
}

"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "../../../lib/api";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorNote, LoadingBlock, Select, StatusPill, toast, TrendChart } from "../../../lib/ui";
import { Icon } from "../../../lib/icons";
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
  const [busy, setBusy] = useState(false);
  const [loadingData, setLoadingData] = useState(false);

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
    setLoadingData(true);
    setMetrics(null);
    setRecs([]);
    try {
      const [m, r] = await Promise.all([
        api<Metrics>(`/analytics/pages/${id}/metrics`),
        api<{ items: Rec[] }>(`/analytics/pages/${id}/recommendations`),
      ]);
      setMetrics(m);
      setRecs(r.items);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load analytics");
    }
    setLoadingData(false);
  }

  useEffect(() => {
    if (pageId) loadPageData(pageId);
  }, [pageId]);

  async function fetchInsights() {
    if (!pageId) return;
    setBusy(true);
    setError(null);
    try {
      await api(`/analytics/pages/${pageId}/fetch`, { method: "POST", body: {} });
      toast("Insights refreshed from Meta Graph API");
      await loadPageData(pageId);
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : "Fetch failed", "error");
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
      toast(res.created ? `${res.created} recommendation${res.created === 1 ? "" : "s"} generated` : "No new recommendations");
      await loadPageData(pageId);
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : "Generation failed", "error");
    }
    setBusy(false);
  }

  async function setRecStatus(id: string, status: string) {
    try {
      await api(`/analytics/recommendations/${id}`, { method: "PATCH", body: { status } });
      toast(status === "accepted" ? "Recommendation accepted" : "Recommendation dismissed");
      await loadPageData(pageId);
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : "Update failed", "error");
    }
  }

  const metricEntries = Object.entries(metrics?.latest ?? {});
  const seriesMetric =
    metrics?.series && Object.entries(metrics.series).find(([, s]) => s.length > 1);

  return (
    <Page
      active="analytics"
      title="Analytics"
      subtitle="Per-page growth metrics pulled from the Meta Graph API"
      actions={
        <>
          <Button variant="secondary" onClick={generateRecs} disabled={busy || !pageId}>
            <Icon.Sparkles className="h-4 w-4" />
            Generate recommendations
          </Button>
          <Button onClick={fetchInsights} disabled={busy || !pageId}>
            <Icon.Refresh className="h-4 w-4" />
            Refresh insights
          </Button>
        </>
      }
    >
      <ErrorNote message={error} />
      {pages.length === 0 && !error ? (
        <Card>
          <EmptyState
            icon={<Icon.Facebook className="h-5 w-5" />}
            title="Connect a page first"
            description="Analytics is per page — connect a Facebook Page to start collecting metric snapshots."
            action={<Button onClick={() => (window.location.href = "/workspace/pages")}>Open Social Accounts</Button>}
          />
        </Card>
      ) : (
        <>
          <div className="mb-5 w-64">
            <Select value={pageId} onChange={(e) => setPageId(e.target.value)} aria-label="Select page">
              {pages.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          </div>

          {loadingData && !metrics && <Card><LoadingBlock rows={4} /></Card>}
          {metrics && (
            <div className={`grid grid-cols-2 gap-4 ${metricEntries.length >= 4 ? "lg:grid-cols-4" : ""}`}>
              {metricEntries.map(([metric, value]) => {
                const delta = metrics.delta?.[metric];
                return (
                  <Card key={metric} className="p-4">
                    <p className="truncate text-xs font-medium text-muted">{metric.replace(/_/g, " ")}</p>
                    <p className="mt-1 text-2xl font-semibold tracking-tight text-fg">{formatMetric(value)}</p>
                    {delta !== undefined && (
                      <p className={`mt-1 text-xs font-medium ${delta >= 0 ? "text-success" : "text-danger"}`}>
                        {delta >= 0 ? "▲" : "▼"} {Math.round(Math.abs(delta))}% vs previous period
                      </p>
                    )}
                  </Card>
                );
              })}
              {metricEntries.length === 0 && (
                <Card className="col-span-2 lg:col-span-4">
                  <EmptyState
                    icon={<Icon.Chart className="h-5 w-5" />}
                    title="No metric snapshots yet"
                    description="Use Refresh insights — requires a page access token with read_insights."
                    action={<Button onClick={fetchInsights} disabled={busy}>Refresh now</Button>}
                  />
                </Card>
              )}
              {seriesMetric && (
                <Card className="col-span-2 lg:col-span-4">
                  <CardHeader
                    title={`${seriesMetric[0].replace(/_/g, " ")} trend`}
                    subtitle="Snapshot history for this page"
                  />
                  <div className="p-5">
                    <TrendChart
                      data={seriesMetric[1].map((p) => ({ label: "", value: p.value }))}
                      height={120}
                      format={(v) => formatMetric(v)}
                    />
                  </div>
                </Card>
              )}
            </div>
          )}

          <h2 className="mb-3 mt-8 text-sm font-semibold text-fg">Growth recommendations</h2>
          {!loadingData && recs.length === 0 && metrics && (
            <Card>
              <EmptyState
                icon={<Icon.Sparkles className="h-5 w-5" />}
                title="No recommendations yet"
                description="Generate recommendations from the latest snapshots."
                action={<Button variant="secondary" onClick={generateRecs} disabled={busy}>Generate now</Button>}
              />
            </Card>
          )}
          <div className="space-y-3">
            {recs.map((r) => (
              <Card key={r.id}>
                <div className="flex flex-col gap-3 p-5 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <Badge tone="info">{r.kind.replace(/_/g, " ")}</Badge>
                      <StatusPill value={r.status} />
                    </div>
                    <p className="mt-1.5 font-medium text-fg">{r.title}</p>
                    <p className="mt-1 text-sm leading-relaxed text-muted">{r.action}</p>
                    {Object.keys(r.evidence ?? {}).length > 0 && (
                      <p className="mt-2 truncate rounded-md bg-surface2 p-2 font-mono text-[11px] text-muted" title={JSON.stringify(r.evidence)}>
                        {JSON.stringify(r.evidence)}
                      </p>
                    )}
                  </div>
                  {r.status === "new" && (
                    <div className="flex shrink-0 gap-2">
                      <Button size="sm" onClick={() => setRecStatus(r.id, "accepted")}>
                        Accept
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => setRecStatus(r.id, "dismissed")}>
                        Dismiss
                      </Button>
                    </div>
                  )}
                </div>
              </Card>
            ))}
          </div>
        </>
      )}
    </Page>
  );
}

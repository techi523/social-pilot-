"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "../../../lib/api";
import { Card, ErrorNote, Spinner } from "../../../lib/ui";
import { Page } from "../../../lib/page";
import { Money, SourceBadge, StatCard } from "../hyperlocal-ui";

type Row = {
  id: string;
  location: string;
  date: string;
  source: string;
  reach: number | null;
  impressions: number | null;
  engagement: number | null;
  clicks: number | null;
  leads: number | null;
  spend_minor: number | null;
  currency: string | null;
  cost_per_result_minor: number | null;
};
type Report = { items: Row[]; summary: { source: string; rows: number; reach: number; clicks: number; leads: number; spend_minor: number }[]; note: string };

export default function GeographicPerformancePage() {
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  async function load() {
    try {
      const res = await api<Report>("/hyperlocal/performance");
      setReport(res);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load performance");
    }
    setLoaded(true);
  }
  useEffect(() => {
    load();
  }, []);

  return (
    <Page active="performance" title="Geographic Performance">
      <ErrorNote message={error} />
      {!loaded && <Spinner />}
      {report && (
        <>
          <div className="mb-4 grid grid-cols-5 gap-3">
            {report.summary.length === 0 && (
              <div className="col-span-5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
                No permitted geographic data yet. When Meta insights are authorized and synced, verified rows
                appear here — clearly labelled. Nothing is estimated or invented in the meantime.
              </div>
            )}
            {report.summary.map((b) => (
              <StatCard
                key={b.source}
                label={b.source.replace(/_/g, " ")}
                value={b.rows}
                accent={b.source === "verified" ? "emerald" : b.source === "user_entered" ? "slate" : "blue"}
                sub={`${b.reach.toLocaleString()} reach · ${b.clicks} clicks`}
              />
            ))}
          </div>
          <Card className="mb-4">
            <p className="text-xs text-slate-500">{report.note}</p>
          </Card>
          {report.items.length > 0 && (
            <Card>
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="text-slate-500">
                    <th className="py-2">Location</th>
                    <th>Date</th>
                    <th>Source</th>
                    <th>Reach</th>
                    <th>Impressions</th>
                    <th>Clicks</th>
                    <th>Leads</th>
                    <th>Spend</th>
                    <th>Cost / result</th>
                  </tr>
                </thead>
                <tbody>
                  {report.items.map((r) => (
                    <tr key={r.id} className="border-t border-slate-100">
                      <td className="py-2 font-medium text-slate-800">{r.location}</td>
                      <td>{r.date}</td>
                      <td><SourceBadge source={r.source} /></td>
                      <td>{r.reach ?? "—"}</td>
                      <td>{r.impressions ?? "—"}</td>
                      <td>{r.clicks ?? "—"}</td>
                      <td>{r.leads ?? "—"}</td>
                      <td><Money minor={r.spend_minor} currency={r.currency} /></td>
                      <td><Money minor={r.cost_per_result_minor} currency={r.currency} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
          <p className="mt-3 text-xs text-slate-400">
            Organic reach never geographically excludes anyone: these rows show what data Meta actually
            provides, labelled by source. Individual-level location is never inferred from engagement.
          </p>
        </>
      )}
    </Page>
  );
}

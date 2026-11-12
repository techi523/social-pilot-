"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "../../../lib/api";
import { Card, ErrorNote, Spinner, StatusPill } from "../../../lib/ui";
import { Page } from "../../../lib/page";
import { Money, SourceBadge, StatCard } from "../hyperlocal-ui";

type Status = { platform_configured: boolean; client_available: boolean; explanation: string };
type Account = { id: string; external_account_id: string; name: string; currency: string; status: string };
type Campaign = {
  id: string;
  name: string;
  status: string;
  objective: string;
  budget_mode: string;
  budget_minor: number;
  currency: string;
  budget_confirmed: boolean;
  locations: { label: string; radius_km?: number | null }[];
  meta_campaign_id: string | null;
  launch_error?: string | null;
};
type Insight = { location: string; source: string; reach: number | null; clicks: number | null; spend_minor: number | null; currency: string | null };

export default function AdsManagerPage() {
  const [status, setStatus] = useState<Status | null>(null);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({ name: "", account_id: "", objective: "outcome_traffic", budget: 5000, currency: "USD", location_label: "", radius_km: 8 });
  const [insights, setInsights] = useState<{ campaignId: string; items: Insight[]; note: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);

  async function load() {
    try {
      const st = await api<Status>("/ads/status");
      setStatus(st);
      const accs = await api<{ items: Account[] }>("/ads/accounts");
      setAccounts(accs.items);
      const cs = await api<{ items: Campaign[] }>("/ads/campaigns");
      setCampaigns(cs.items);
      if (accs.items.length && !form.account_id) setForm((f) => ({ ...f, account_id: accs.items[0].id }));
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load ads data");
    }
    setLoaded(true);
  }
  useEffect(() => {
    load();
  }, []);

  async function act(id: string, action: string, body: Record<string, unknown> = {}) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api<Campaign>(`/ads/campaigns/${id}/${action}`, { method: "POST", body });
      setNotice(`${action} → ${res.status.replace(/_/g, " ")}`);
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : `${action} failed`);
    }
    setBusy(false);
  }

  async function pauseAll() {
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ ads_paused: number; organic_paused: number }>("/ads/campaigns/pause-all", { method: "POST", body: {} });
      setNotice(`Emergency pause: ${res.ads_paused} ad + ${res.organic_paused} organic campaign(s) paused.`);
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Pause-all failed");
    }
    setBusy(false);
  }

  async function connectAccount() {
    setBusy(true);
    setError(null);
    try {
      await api("/ads/accounts", { method: "POST", body: { external_account_id: accountExternalId } });
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Connect failed");
    }
    setBusy(false);
  }

  const [accountExternalId, setAccountExternalId] = useState("");

  async function createCampaign() {
    setBusy(true);
    setError(null);
    try {
      await api("/ads/campaigns", {
        method: "POST",
        body: {
          name: form.name,
          account_id: form.account_id,
          objective: form.objective,
          budget_mode: "daily",
          budget_minor: Number(form.budget),
          currency: form.currency,
          locations: [{ label: form.location_label, radius_km: Number(form.radius_km) }],
        },
      });
      setShowForm(false);
      setForm((f) => ({ ...f, name: "", location_label: "" }));
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Create failed");
    }
    setBusy(false);
  }

  async function loadInsights(c: Campaign) {
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ items: Insight[]; note: string }>(`/ads/campaigns/${c.id}/insights`);
      setInsights({ campaignId: c.id, items: res.items, note: res.note });
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Insights failed");
    }
    setBusy(false);
  }

  const input = "w-full rounded-md border border-slate-300 px-3 py-2 text-sm";
  const labelCls = "text-xs font-semibold uppercase tracking-wide text-slate-500";

  return (
    <Page
      active="ads"
      title="Meta Ads Manager"
      actions={
        <>
          <button onClick={pauseAll} className="rounded-md border border-red-300 px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-50">
            Pause all spending
          </button>
          <button
            onClick={() => setShowForm((s) => !s)}
            className="rounded-md bg-gradient-to-r from-blue-600 to-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-sm hover:from-blue-700 hover:to-indigo-700"
          >
            {showForm ? "Cancel" : "+ New campaign draft"}
          </button>
        </>
      }
    >
      <ErrorNote message={error} />
      {notice && <div className="mb-3 rounded-md border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">{notice}</div>}
      {!loaded && <Spinner />}

      {status && (
        <div
          className={`mb-4 rounded-xl border px-4 py-3 text-sm ${
            status.client_available ? "border-emerald-300 bg-emerald-50 text-emerald-900" : "border-amber-300 bg-amber-50 text-amber-900"
          }`}
        >
          <b>Meta Ads:</b> {status.explanation}
        </div>
      )}

      <div className="mb-4 grid grid-cols-4 gap-4">
        <StatCard label="Ad accounts" value={accounts.length} accent="blue" />
        <StatCard label="Drafts" value={campaigns.filter((c) => c.status === "draft" || c.status === "pending_approval").length} accent="amber" />
        <StatCard label="Active" value={campaigns.filter((c) => c.status === "active").length} accent="emerald" />
        <StatCard label="Total budget" value={`$${(campaigns.reduce((s, c) => s + c.budget_minor, 0) / 100).toLocaleString()}`} accent="violet" sub="draft + committed" />
      </div>

      <div className="grid grid-cols-2 gap-4">
        <Card>
          <p className={labelCls}>Connect an advertising account</p>
          <div className="mt-2 flex gap-2">
            <input className={input} placeholder="act id, e.g. 1234567890" value={accountExternalId} onChange={(e) => setAccountExternalId(e.target.value)} />
            <button onClick={connectAccount} disabled={busy || !accountExternalId} className="whitespace-nowrap rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-40">
              Connect
            </button>
          </div>
          <div className="mt-3 space-y-2">
            {accounts.map((a) => (
              <div key={a.id} className="flex items-center justify-between rounded-md border border-slate-200 px-3 py-2 text-sm">
                <span className="font-medium text-slate-800">{a.name || a.external_account_id}</span>
                <span className="text-xs text-slate-500">{a.currency} · {a.status}</span>
              </div>
            ))}
            {accounts.length === 0 && <p className="text-sm text-slate-500">No advertising accounts connected.</p>}
          </div>
        </Card>

        {showForm && (
          <Card>
            <p className={labelCls}>Campaign draft</p>
            <div className="mt-2 grid grid-cols-2 gap-2">
              <input className={input} placeholder="Campaign name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
              <select className={input} value={form.account_id} onChange={(e) => setForm({ ...form, account_id: e.target.value })}>
                <option value="">Choose ad account…</option>
                {accounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name || a.external_account_id}
                  </option>
                ))}
              </select>
              <select className={input} value={form.objective} onChange={(e) => setForm({ ...form, objective: e.target.value })}>
                <option value="outcome_traffic">Traffic</option>
                <option value="outcome_engagement">Engagement</option>
                <option value="outcome_awareness">Awareness</option>
                <option value="outcome_leads">Leads</option>
              </select>
              <input type="number" className={input} placeholder="Daily budget (minor units)" value={form.budget} onChange={(e) => setForm({ ...form, budget: Number(e.target.value) })} />
              <input className={input} placeholder="Location label (e.g. Elburgon)" value={form.location_label} onChange={(e) => setForm({ ...form, location_label: e.target.value })} />
              <input type="number" className={input} placeholder="Radius km" value={form.radius_km} onChange={(e) => setForm({ ...form, radius_km: Number(e.target.value) })} />
            </div>
            <button onClick={createCampaign} disabled={busy || !form.name || !form.account_id || !form.location_label} className="mt-3 w-full rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-40">
              Save draft (nothing is spent)
            </button>
            <p className="mt-2 text-[11px] text-slate-400">
              Launch requires: submit for approval → confirm the exact budget → approve → launch. No money is
              ever spent without those explicit steps.
            </p>
          </Card>
        )}
      </div>

      <h2 className="mb-2 mt-8 font-semibold text-slate-900">Campaigns</h2>
      {campaigns.length === 0 && (
        <Card>
          <p className="text-sm text-slate-600">No ad campaign drafts yet.</p>
        </Card>
      )}
      <div className="space-y-3">
        {campaigns.map((c) => (
          <Card key={c.id}>
            <div className="flex items-start justify-between">
              <div>
                <div className="flex items-center gap-2">
                  <p className="font-semibold text-slate-900">{c.name}</p>
                  <StatusPill value={c.status} />
                  {c.budget_confirmed && <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">budget confirmed</span>}
                </div>
                <p className="mt-1 text-xs text-slate-500">
                  {c.objective.replace(/_/g, " ")} · <Money minor={c.budget_minor} currency={c.currency} /> {c.budget_mode} ·{" "}
                  {c.locations.map((l) => `${l.label}${l.radius_km ? ` (${l.radius_km} km)` : ""}`).join(", ")}
                </p>
                {c.launch_error && <p className="mt-1 text-xs text-red-600">{c.launch_error}</p>}
              </div>
              <div className="flex flex-wrap items-center justify-end gap-2">
                {c.status === "draft" && (
                  <button onClick={() => act(c.id, "submit-approval")} disabled={busy} className="rounded-md bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-40">
                    Submit for approval
                  </button>
                )}
                {c.status === "pending_approval" && !c.budget_confirmed && (
                  <button onClick={() => act(c.id, "confirm-budget", { budget_minor: c.budget_minor })} disabled={busy} className="rounded-md border border-emerald-400 px-3 py-1.5 text-xs text-emerald-700 hover:bg-emerald-50 disabled:opacity-40">
                    Confirm budget
                  </button>
                )}
                {c.status === "pending_approval" && c.budget_confirmed && (
                  <button onClick={() => act(c.id, "approve")} disabled={busy} className="rounded-md bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-40">
                    Approve
                  </button>
                )}
                {c.status === "approved" && (
                  <button onClick={() => act(c.id, "launch")} disabled={busy} className="rounded-md bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-40">
                    Launch
                  </button>
                )}
                {c.status === "active" && (
                  <>
                    <button onClick={() => act(c.id, "pause")} disabled={busy} className="rounded-md border border-amber-400 px-3 py-1.5 text-xs text-amber-700 hover:bg-amber-50 disabled:opacity-40">
                      Pause
                    </button>
                    <button onClick={() => loadInsights(c)} disabled={busy} className="rounded-md border border-slate-300 px-3 py-1.5 text-xs text-slate-600 hover:bg-slate-100 disabled:opacity-40">
                      Insights
                    </button>
                  </>
                )}
                {c.status === "paused" && (
                  <>
                    <button onClick={() => act(c.id, "resume")} disabled={busy} className="rounded-md border border-emerald-400 px-3 py-1.5 text-xs text-emerald-700 hover:bg-emerald-50 disabled:opacity-40">
                      Resume
                    </button>
                    <button onClick={() => loadInsights(c)} disabled={busy} className="rounded-md border border-slate-300 px-3 py-1.5 text-xs text-slate-600 hover:bg-slate-100 disabled:opacity-40">
                      Insights
                    </button>
                  </>
                )}
                {(c.status === "active" || c.status === "paused" || c.status === "approved") && (
                  <button onClick={() => act(c.id, "stop")} disabled={busy} className="rounded-md border border-red-300 px-3 py-1.5 text-xs text-red-700 hover:bg-red-50 disabled:opacity-40">
                    Stop
                  </button>
                )}
              </div>
            </div>
          </Card>
        ))}
      </div>

      {insights && (
        <Card className="mt-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Campaign insights</p>
          <p className="mt-1 text-xs text-slate-500">{insights.note}</p>
          <table className="mt-2 w-full text-left text-xs">
            <thead>
              <tr className="text-slate-500">
                <th className="py-1">Location</th>
                <th>Source</th>
                <th>Reach</th>
                <th>Clicks</th>
                <th>Spend</th>
              </tr>
            </thead>
            <tbody>
              {insights.items.map((row, i) => (
                <tr key={i} className="border-t border-slate-100">
                  <td className="py-1 font-medium text-slate-800">{row.location}</td>
                  <td><SourceBadge source={row.source} /></td>
                  <td>{row.reach ?? "—"}</td>
                  <td>{row.clicks ?? "—"}</td>
                  <td><Money minor={row.spend_minor} currency={row.currency} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </Page>
  );
}

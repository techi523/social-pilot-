"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "../../../lib/api";
import { Card, ErrorNote, Spinner } from "../../../lib/ui";
import { Page } from "../../../lib/page";
import { StatCard } from "../hyperlocal-ui";

type Lead = {
  id: string;
  name: string;
  phone?: string | null;
  email?: string | null;
  source: string;
  location_label?: string | null;
  message?: string | null;
  status: string;
  created_at: string;
};

const STATUSES = ["new", "contacted", "qualified", "won", "lost"];
const STATUS_COLORS: Record<string, string> = {
  new: "bg-blue-100 text-blue-700",
  contacted: "bg-amber-100 text-amber-800",
  qualified: "bg-violet-100 text-violet-700",
  won: "bg-emerald-100 text-emerald-700",
  lost: "bg-slate-100 text-slate-500",
};

export default function LocalLeadsPage() {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [form, setForm] = useState({ name: "", phone: "", email: "", location_label: "", source: "manual", message: "" });
  const [showForm, setShowForm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);

  async function load() {
    try {
      const res = await api<{ items: Lead[] }>("/hyperlocal/leads");
      setLeads(res.items);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load leads");
    }
    setLoaded(true);
  }
  useEffect(() => {
    load();
  }, []);

  async function create() {
    setBusy(true);
    setError(null);
    try {
      await api("/hyperlocal/leads", {
        method: "POST",
        body: {
          name: form.name,
          phone: form.phone || null,
          email: form.email || null,
          location_label: form.location_label || null,
          source: form.source,
          message: form.message || null,
        },
      });
      setForm({ name: "", phone: "", email: "", location_label: "", source: "manual", message: "" });
      setShowForm(false);
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Create failed");
    }
    setBusy(false);
  }

  async function setStatus(lead: Lead, status: string) {
    try {
      await api(`/hyperlocal/leads/${lead.id}`, { method: "PATCH", body: { status } });
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Update failed");
    }
  }

  const counts: Record<string, number> = {};
  for (const s of STATUSES) counts[s] = leads.filter((l) => l.status === s).length;
  const input = "w-full rounded-md border border-slate-300 px-3 py-2 text-sm";
  const labelCls = "text-xs font-semibold uppercase tracking-wide text-slate-500";

  return (
    <Page
      active="leads"
      title="Local Lead Tracking"
      actions={
        <button
          onClick={() => setShowForm((s) => !s)}
          className="rounded-md bg-gradient-to-r from-blue-600 to-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-sm hover:from-blue-700 hover:to-indigo-700"
        >
          {showForm ? "Cancel" : "+ Add lead"}
        </button>
      }
    >
      <div className="mb-4 grid grid-cols-5 gap-3">
        {STATUSES.map((s) => (
          <StatCard key={s} label={s} value={counts[s]} accent={s === "won" ? "emerald" : s === "new" ? "blue" : "slate"} />
        ))}
      </div>
      <ErrorNote message={error} />
      {showForm && (
        <Card className="mb-4">
          <div className="grid grid-cols-3 gap-3">
            <div>
              <p className={labelCls}>Name *</p>
              <input className={input} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </div>
            <div>
              <p className={labelCls}>Phone</p>
              <input className={input} value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
            </div>
            <div>
              <p className={labelCls}>Email</p>
              <input className={input} value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
            </div>
            <div>
              <p className={labelCls}>Location</p>
              <input className={input} value={form.location_label} onChange={(e) => setForm({ ...form, location_label: e.target.value })} placeholder="Elburgon" />
            </div>
            <div>
              <p className={labelCls}>Source</p>
              <select className={input} value={form.source} onChange={(e) => setForm({ ...form, source: e.target.value })}>
                <option value="manual">Manual</option>
                <option value="organic">Organic</option>
                <option value="paid">Paid</option>
                <option value="message">Message</option>
                <option value="form">Form</option>
              </select>
            </div>
            <div>
              <p className={labelCls}>Notes</p>
              <input className={input} value={form.message} onChange={(e) => setForm({ ...form, message: e.target.value })} />
            </div>
          </div>
          <button onClick={create} disabled={busy || !form.name} className="mt-3 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-40">
            Save lead
          </button>
        </Card>
      )}
      {!loaded && <Spinner />}
      {loaded && leads.length === 0 && (
        <Card>
          <p className="text-sm text-slate-600">No leads tracked yet. Add enquiries from messages, calls or forms.</p>
        </Card>
      )}
      <div className="space-y-2">
        {leads.map((l) => (
          <Card key={l.id}>
            <div className="flex items-center justify-between">
              <div>
                <p className="font-medium text-slate-900">{l.name}</p>
                <p className="text-xs text-slate-500">
                  {[l.phone, l.email].filter(Boolean).join(" · ") || "no contact info"} · {l.location_label ?? "—"} ·{" "}
                  {l.source} · {new Date(l.created_at).toLocaleDateString()}
                </p>
                {l.message && <p className="mt-1 text-xs text-slate-600">{l.message}</p>}
              </div>
              <div className="flex items-center gap-1">
                {STATUSES.map((s) => (
                  <button
                    key={s}
                    onClick={() => setStatus(l, s)}
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                      l.status === s ? STATUS_COLORS[s] : "bg-slate-50 text-slate-400 hover:bg-slate-100"
                    }`}
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          </Card>
        ))}
      </div>
    </Page>
  );
}

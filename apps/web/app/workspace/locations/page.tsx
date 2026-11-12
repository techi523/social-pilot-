"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "../../../lib/api";
import { Card, ErrorNote, Spinner } from "../../../lib/ui";
import { Page } from "../../../lib/page";
import { StatCard } from "../hyperlocal-ui";

type Profile = {
  id: string;
  name: string;
  country: string;
  county?: string | null;
  town?: string | null;
  estate?: string | null;
  postal_code?: string | null;
  radius_km?: number | null;
  primary_service_area?: string | null;
  secondary_service_areas?: string[];
  excluded_areas?: string[];
  languages?: string[];
  audience_notes?: string | null;
  is_default?: boolean;
  label?: string;
};

const EMPTY_FORM = {
  name: "",
  country: "Kenya",
  county: "",
  town: "",
  estate: "",
  postal_code: "",
  radius_km: 10,
  primary_service_area: "",
  secondary_service_areas: "",
  excluded_areas: "",
  languages: "en",
  audience_notes: "",
  is_default: false,
};

export default function LocationProfilesPage() {
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [form, setForm] = useState({ ...EMPTY_FORM });
  const [showForm, setShowForm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);

  async function load() {
    try {
      const res = await api<{ items: Profile[] }>("/hyperlocal/locations");
      setProfiles(res.items);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load location profiles");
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
      const payload = {
        name: form.name,
        country: form.country,
        county: form.county || null,
        town: form.town || null,
        estate: form.estate || null,
        postal_code: form.postal_code || null,
        radius_km: Number(form.radius_km) || null,
        primary_service_area: form.primary_service_area || null,
        secondary_service_areas: form.secondary_service_areas
          ? form.secondary_service_areas.split(",").map((s) => s.trim()).filter(Boolean)
          : [],
        excluded_areas: form.excluded_areas
          ? form.excluded_areas.split(",").map((s) => s.trim()).filter(Boolean)
          : [],
        languages: form.languages.split(",").map((s) => s.trim()).filter(Boolean),
        audience_notes: form.audience_notes || null,
        is_default: form.is_default,
      };
      await api("/hyperlocal/locations", { method: "POST", body: payload });
      setForm({ ...EMPTY_FORM });
      setShowForm(false);
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Create failed");
    }
    setBusy(false);
  }

  async function makeDefault(p: Profile) {
    try {
      await api(`/hyperlocal/locations/${p.id}`, { method: "PATCH", body: { is_default: true } });
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Update failed");
    }
  }

  async function remove(p: Profile) {
    if (!confirm(`Delete location profile "${p.name}"?`)) return;
    try {
      await api(`/hyperlocal/locations/${p.id}`, { method: "DELETE" });
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Delete failed");
    }
  }

  const input =
    "w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none";
  const labelCls = "text-xs font-semibold uppercase tracking-wide text-slate-500";

  return (
    <Page
      active="locations"
      title="Location Profiles"
      actions={
        <button
          onClick={() => setShowForm((s) => !s)}
          className="rounded-md bg-gradient-to-r from-blue-600 to-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-sm hover:from-blue-700 hover:to-indigo-700"
        >
          {showForm ? "Cancel" : "+ New location"}
        </button>
      }
    >
      <div className="mb-4 grid grid-cols-3 gap-4">
        <StatCard label="Locations" value={profiles.length} accent="blue" />
        <StatCard
          label="Default"
          value={profiles.find((p) => p.is_default)?.name ?? "—"}
          accent="violet"
        />
        <StatCard
          label="Languages"
          value={new Set(profiles.flatMap((p) => p.languages ?? [])).size}
          accent="emerald"
          sub="across all profiles"
        />
      </div>
      <ErrorNote message={error} />

      {showForm && (
        <Card className="mb-4">
          <div className="grid grid-cols-3 gap-3">
            <div>
              <p className={labelCls}>Name *</p>
              <input className={input} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Elburgon HQ" />
            </div>
            <div>
              <p className={labelCls}>Country</p>
              <input className={input} value={form.country} onChange={(e) => setForm({ ...form, country: e.target.value })} />
            </div>
            <div>
              <p className={labelCls}>County / region</p>
              <input className={input} value={form.county} onChange={(e) => setForm({ ...form, county: e.target.value })} placeholder="Nakuru" />
            </div>
            <div>
              <p className={labelCls}>Town / city</p>
              <input className={input} value={form.town} onChange={(e) => setForm({ ...form, town: e.target.value })} placeholder="Elburgon" />
            </div>
            <div>
              <p className={labelCls}>Estate / neighbourhood</p>
              <input className={input} value={form.estate} onChange={(e) => setForm({ ...form, estate: e.target.value })} />
            </div>
            <div>
              <p className={labelCls}>Postal code</p>
              <input className={input} value={form.postal_code} onChange={(e) => setForm({ ...form, postal_code: e.target.value })} />
            </div>
            <div>
              <p className={labelCls}>Target radius (km)</p>
              <input type="number" min={1} max={100} className={input} value={form.radius_km} onChange={(e) => setForm({ ...form, radius_km: Number(e.target.value) })} />
            </div>
            <div>
              <p className={labelCls}>Primary service area</p>
              <input className={input} value={form.primary_service_area} onChange={(e) => setForm({ ...form, primary_service_area: e.target.value })} />
            </div>
            <div>
              <p className={labelCls}>Languages (comma-sep)</p>
              <input className={input} value={form.languages} onChange={(e) => setForm({ ...form, languages: e.target.value })} placeholder="en, sw" />
            </div>
            <div className="col-span-2">
              <p className={labelCls}>Secondary service areas (comma-sep)</p>
              <input className={input} value={form.secondary_service_areas} onChange={(e) => setForm({ ...form, secondary_service_areas: e.target.value })} placeholder="Molo, Njoro, Nakuru" />
            </div>
            <div>
              <p className={labelCls}>Excluded areas (comma-sep)</p>
              <input className={input} value={form.excluded_areas} onChange={(e) => setForm({ ...form, excluded_areas: e.target.value })} />
            </div>
            <div className="col-span-3">
              <p className={labelCls}>Local audience notes</p>
              <textarea className={`${input} h-20`} value={form.audience_notes} onChange={(e) => setForm({ ...form, audience_notes: e.target.value })} placeholder="Who lives and shops here? (descriptive only — no personal data)" />
            </div>
          </div>
          <div className="mt-3 flex items-center gap-4">
            <label className="flex items-center gap-2 text-sm text-slate-700">
              <input type="checkbox" checked={form.is_default} onChange={(e) => setForm({ ...form, is_default: e.target.checked })} />
              Make default profile
            </label>
            <button
              onClick={create}
              disabled={busy || !form.name}
              className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-40"
            >
              Save location
            </button>
          </div>
        </Card>
      )}

      {!loaded && <Spinner />}
      {loaded && profiles.length === 0 && (
        <Card>
          <p className="text-sm text-slate-600">
            No location profiles yet. Create one to unlock hyperlocal targeting — e.g. Elburgon as
            primary with Molo, Njoro and Nakuru as secondary service areas.
          </p>
        </Card>
      )}
      <div className="grid grid-cols-2 gap-4">
        {profiles.map((p) => (
          <Card key={p.id} className={p.is_default ? "border-blue-300 ring-1 ring-blue-200" : ""}>
            <div className="flex items-start justify-between">
              <div>
                <p className="font-semibold text-slate-900">
                  {p.name}
                  {p.is_default && (
                    <span className="ml-2 rounded-full bg-blue-100 px-2 py-0.5 text-[10px] font-semibold uppercase text-blue-700">
                      default
                    </span>
                  )}
                </p>
                <p className="mt-0.5 text-sm text-slate-600">{p.label}</p>
                <p className="mt-2 text-xs text-slate-500">
                  {p.radius_km ? `Radius ${p.radius_km} km · ` : ""}
                  {(p.languages ?? []).join(", ") || "en"}
                </p>
                <p className="mt-1 text-xs text-slate-500">
                  Primary: {p.primary_service_area ?? p.town ?? "—"}
                  {(p.secondary_service_areas ?? []).length > 0 && (
                    <> · Secondary: {(p.secondary_service_areas ?? []).join(", ")}</>
                  )}
                </p>
                {(p.excluded_areas ?? []).length > 0 && (
                  <p className="mt-1 text-xs text-red-500">Excluded: {(p.excluded_areas ?? []).join(", ")}</p>
                )}
              </div>
              <div className="flex flex-col items-end gap-2">
                {!p.is_default && (
                  <button onClick={() => makeDefault(p)} className="text-xs text-blue-600 underline hover:text-blue-800">
                    Set default
                  </button>
                )}
                <button onClick={() => remove(p)} className="text-xs text-red-600 underline hover:text-red-800">
                  Delete
                </button>
              </div>
            </div>
          </Card>
        ))}
      </div>
    </Page>
  );
}

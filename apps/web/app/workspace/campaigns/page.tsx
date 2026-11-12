"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "../../../lib/api";
import { Card, ErrorNote, Spinner, StatusPill } from "../../../lib/ui";
import { Page } from "../../../lib/page";

type PageItem = { id: string; name: string; is_selected: boolean };
type Profile = { id: string; name: string; label?: string };
type Campaign = {
  id: string;
  name: string;
  status: string;
  objective?: string | null;
  locations: { location_profile_id: string | null; role: string; radius_km?: number | null }[];
  variants?: { id: string; body: string; hashtags: string[]; status: string; location?: string | null; duplicate_of?: string | null }[];
};
type VariantRes = {
  variants: { caption: string; hashtags: string[]; location_profile_id?: string; duplicate_of?: string | null }[];
  duplication_guard: { checked: number; flagged_duplicates: number; note: string };
};

export default function HyperlocalCampaignsPage() {
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [pages, setPages] = useState<PageItem[]>([]);
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState("");
  const [pageId, setPageId] = useState("");
  const [picked, setPicked] = useState<{ id: string; role: string }[]>([]);
  const [genTopic, setGenTopic] = useState("");
  const [variants, setVariants] = useState<VariantRes | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);

  async function load() {
    try {
      const res = await api<{ items: Campaign[] }>("/hyperlocal/campaigns");
      setCampaigns(res.items);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load campaigns");
    }
    setLoaded(true);
  }
  useEffect(() => {
    (async () => {
      try {
        const list = await api<PageItem[]>("/pages");
        setPages(list);
        if (list.length) setPageId(list[0].id);
        const locs = await api<{ items: Profile[] }>("/hyperlocal/locations");
        setProfiles(locs.items);
        await load();
      } catch (e) {
        setError(e instanceof ApiError ? e.detail : "Failed to load data");
        setLoaded(true);
      }
    })();
  }, []);

  async function create() {
    setBusy(true);
    setError(null);
    try {
      await api("/hyperlocal/campaigns", {
        method: "POST",
        body: {
          name,
          page_id: pageId,
          locations: picked.map((p) => ({ location_profile_id: p.id, role: p.role })),
        },
      });
      setShowForm(false);
      setName("");
      setPicked([]);
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Create failed");
    }
    setBusy(false);
  }

  async function generateVariants(c: Campaign) {
    setBusy(true);
    setError(null);
    setVariants(null);
    try {
      const res = await api<VariantRes>(`/hyperlocal/campaigns/${c.id}/generate-variants`, {
        method: "POST",
        body: { topic: genTopic || c.name, post_format: "text" },
      });
      setVariants(res);
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Generation failed");
    }
    setBusy(false);
  }

  async function pause(c: Campaign) {
    try {
      await api(`/hyperlocal/campaigns/${c.id}/pause`, { method: "POST", body: {} });
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Pause failed");
    }
  }

  async function pauseAll() {
    try {
      await api("/hyperlocal/pause-all", { method: "POST", body: {} });
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Pause-all failed");
    }
  }

  const profileName = (id: string | null) => profiles.find((p) => p.id === id)?.name ?? "—";

  return (
    <Page
      active="campaigns"
      title="Hyperlocal Campaigns"
      actions={
        <>
          <button onClick={pauseAll} className="rounded-md border border-red-300 px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-50">
            Pause everything
          </button>
          <button
            onClick={() => setShowForm((s) => !s)}
            className="rounded-md bg-gradient-to-r from-blue-600 to-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-sm hover:from-blue-700 hover:to-indigo-700"
          >
            {showForm ? "Cancel" : "+ New campaign"}
          </button>
        </>
      }
    >
      <ErrorNote message={error} />
      {showForm && (
        <Card className="mb-4">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Campaign name</p>
              <input className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm" value={name} onChange={(e) => setName(e.target.value)} placeholder="Elburgon market-day push" />
            </div>
            <div>
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Facebook Page</p>
              <select value={pageId} onChange={(e) => setPageId(e.target.value)} className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm">
                {pages.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <p className="mt-3 text-xs font-semibold uppercase tracking-wide text-slate-500">Locations</p>
          <div className="mt-1 flex flex-wrap gap-2">
            {profiles.map((p) => {
              const on = picked.find((x) => x.id === p.id);
              return (
                <button
                  key={p.id}
                  onClick={() =>
                    setPicked((prev) =>
                      on ? prev.filter((x) => x.id !== p.id) : [...prev, { id: p.id, role: prev.length === 0 ? "primary" : "secondary" }]
                    )
                  }
                  className={`rounded-full border px-3 py-1.5 text-sm ${
                    on ? "border-blue-500 bg-blue-50 text-blue-700" : "border-slate-300 text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  {p.name}
                  {on && <span className="ml-1 text-[10px] font-semibold uppercase">{on.role}</span>}
                </button>
              );
            })}
          </div>
          <button onClick={create} disabled={busy || !name || picked.length === 0} className="mt-3 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-40">
            Create campaign
          </button>
        </Card>
      )}
      {!loaded && <Spinner />}
      {loaded && campaigns.length === 0 && (
        <Card>
          <p className="text-sm text-slate-600">
            No hyperlocal campaigns yet. Create separate campaigns per location — different budgets,
            schedules and creatives while keeping one brand voice.
          </p>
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
                </div>
                <p className="mt-1 text-xs text-slate-500">
                  {c.locations.map((l) => `${profileName(l.location_profile_id)} (${l.role})`).join(" · ") || "no locations"}
                </p>
              </div>
              <div className="flex gap-2">
                <input
                  className="w-44 rounded-md border border-slate-300 px-2 py-1.5 text-xs"
                  placeholder="Topic for variants"
                  value={genTopic}
                  onChange={(e) => setGenTopic(e.target.value)}
                />
                <button onClick={() => generateVariants(c)} disabled={busy} className="rounded-md bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-40">
                  Generate variants
                </button>
                {c.status !== "paused" && (
                  <button onClick={() => pause(c)} className="rounded-md border border-slate-300 px-3 py-1.5 text-xs text-slate-600 hover:bg-slate-100">
                    Pause
                  </button>
                )}
              </div>
            </div>
            {(c.variants ?? []).length > 0 && (
              <div className="mt-3 space-y-2 border-t border-slate-100 pt-3">
                {c.variants!.map((v) => (
                  <div key={v.id} className="rounded-md bg-slate-50 p-2 text-xs text-slate-700">
                    <span className="font-semibold">{v.location ?? "variant"}:</span> {v.body.slice(0, 160)}
                    {v.duplicate_of && <span className="ml-2 rounded bg-amber-100 px-1 text-[10px] text-amber-800">duplicate of {v.duplicate_of}</span>}
                  </div>
                ))}
              </div>
            )}
          </Card>
        ))}
      </div>
      {variants && (
        <Card className="mt-4 border-emerald-200 bg-emerald-50/40">
          <p className="text-xs font-semibold uppercase tracking-wide text-emerald-700">Duplication guard</p>
          <p className="mt-1 text-sm text-slate-700">{variants.duplication_guard.note}</p>
          {variants.variants.map((v, i) => (
            <p key={i} className="mt-2 rounded bg-white p-2 text-xs text-slate-600">
              {v.caption.slice(0, 140)}…
            </p>
          ))}
        </Card>
      )}
    </Page>
  );
}

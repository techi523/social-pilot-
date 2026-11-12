"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "../../../lib/api";
import { Card, ErrorNote, Spinner } from "../../../lib/ui";
import { Page } from "../../../lib/page";
import { AreaMap } from "../hyperlocal-ui";

type Profile = { id: string; name: string; label?: string; radius_km?: number | null; is_default?: boolean };
type PageItem = { id: string; name: string; is_selected: boolean };
type Area = { id: string; location_profile_id: string | null; area_label: string; role: string; priority: number };

export default function TargetAreasPage() {
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [pages, setPages] = useState<PageItem[]>([]);
  const [pageId, setPageId] = useState("");
  const [areas, setAreas] = useState<Area[]>([]);
  const [selectedProfile, setSelectedProfile] = useState<string | null>(null);
  const [role, setRole] = useState("primary");
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const locs = await api<{ items: Profile[] }>("/hyperlocal/locations");
        setProfiles(locs.items);
        const list = await api<PageItem[]>("/pages");
        setPages(list);
        if (list.length) setPageId(list[0].id);
      } catch (e) {
        setError(e instanceof ApiError ? e.detail : "Failed to load data");
      }
      setLoaded(true);
    })();
  }, []);

  async function loadAreas(id: string) {
    if (!id) return setAreas([]);
    try {
      const res = await api<{ items: Area[] }>(`/hyperlocal/pages/${id}/areas`);
      setAreas(res.items);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load areas");
    }
  }
  useEffect(() => {
    loadAreas(pageId);
  }, [pageId]);

  async function addArea() {
    if (!pageId || !selectedProfile) return;
    setError(null);
    const existing = areas.filter((a) => a.location_profile_id !== selectedProfile);
    try {
      await api(`/hyperlocal/pages/${pageId}/areas`, {
        method: "PUT",
        body: {
          areas: [
            ...existing.map((a) => ({ location_profile_id: a.location_profile_id, role: a.role, priority: a.priority })),
            { location_profile_id: selectedProfile, role, priority: role === "primary" ? 10 : 5 },
          ],
        },
      });
      await loadAreas(pageId);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to save areas");
    }
  }

  async function removeArea(area: Area) {
    if (!pageId) return;
    try {
      await api(`/hyperlocal/pages/${pageId}/areas`, {
        method: "PUT",
        body: {
          areas: areas
            .filter((a) => a.id !== area.id)
            .map((a) => ({ location_profile_id: a.location_profile_id, role: a.role, priority: a.priority })),
        },
      });
      await loadAreas(pageId);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to save areas");
    }
  }

  const mapped = areas
    .filter((a) => a.location_profile_id)
    .map((a) => {
      const p = profiles.find((x) => x.id === a.location_profile_id);
      return { id: a.location_profile_id!, name: p?.name ?? a.area_label, radius_km: p?.radius_km ?? null, is_default: p?.is_default };
    });

  return (
    <Page active="areas" title="Target Areas">
      <div className="grid grid-cols-2 gap-4">
        <div>
          <AreaMap profiles={mapped} onPick={setSelectedProfile} selectedId={selectedProfile} />
        </div>
        <div>
          <ErrorNote message={error} />
          {pages.length === 0 ? (
            <Card>
              <p className="text-sm text-slate-600">Connect a Facebook Page first — target areas are per page.</p>
            </Card>
          ) : (
            <>
              <div className="mb-3">
                <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Facebook Page</p>
                <select
                  value={pageId}
                  onChange={(e) => setPageId(e.target.value)}
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                >
                  {pages.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </div>
              <Card>
                <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Add a target area</p>
                <div className="flex gap-2">
                  <select
                    value={selectedProfile ?? ""}
                    onChange={(e) => setSelectedProfile(e.target.value || null)}
                    className="flex-1 rounded-md border border-slate-300 px-3 py-2 text-sm"
                  >
                    <option value="">Choose location…</option>
                    {profiles.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} {p.radius_km ? `(${p.radius_km} km)` : ""}
                      </option>
                    ))}
                  </select>
                  <select value={role} onChange={(e) => setRole(e.target.value)} className="rounded-md border border-slate-300 px-3 py-2 text-sm">
                    <option value="primary">Primary</option>
                    <option value="secondary">Secondary</option>
                    <option value="excluded">Excluded</option>
                  </select>
                  <button
                    onClick={addArea}
                    disabled={!selectedProfile}
                    className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-40"
                  >
                    Add
                  </button>
                </div>
                <div className="mt-3 space-y-2">
                  {areas.map((a) => (
                    <div key={a.id} className="flex items-center justify-between rounded-md border border-slate-200 px-3 py-2">
                      <div>
                        <p className="text-sm font-medium text-slate-800">{a.area_label}</p>
                        <p className="text-xs text-slate-500">priority {a.priority}</p>
                      </div>
                      <div className="flex items-center gap-3">
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                            a.role === "primary"
                              ? "bg-blue-100 text-blue-700"
                              : a.role === "excluded"
                              ? "bg-red-100 text-red-700"
                              : "bg-slate-100 text-slate-600"
                          }`}
                        >
                          {a.role}
                        </span>
                        <button onClick={() => removeArea(a)} className="text-xs text-red-600 underline">
                          Remove
                        </button>
                      </div>
                    </div>
                  ))}
                  {areas.length === 0 && (
                    <p className="text-sm text-slate-500">No target areas on this page yet.</p>
                  )}
                </div>
              </Card>
              <p className="mt-3 text-xs text-slate-500">
                Each Facebook Page keeps its own independent location preferences. Organic publishing reaches
                your followers — it does not geographically exclude anyone; use Meta Ads (when authorized) for
                true geographic delivery.
              </p>
            </>
          )}
        </div>
      </div>
      {!loaded && <Spinner />}
    </Page>
  );
}

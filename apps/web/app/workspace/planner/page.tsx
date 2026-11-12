"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "../../../lib/api";
import { Card, ErrorNote, Spinner } from "../../../lib/ui";
import { Page } from "../../../lib/page";

type PageItem = { id: string; name: string; is_selected: boolean };
type Profile = { id: string; name: string; label?: string };
type Strategy = {
  id: string;
  location_profile_id: string | null;
  topics: string[];
  seasonal_opportunities: { season?: string; note?: string }[];
  local_terminology: Record<string, string>;
  community_notes: string | null;
  language: string;
};
type VariantResult = {
  content_id?: string;
  caption?: string;
  hashtags?: string[];
  qc?: { ok?: boolean; findings?: string[] };
  location_profile_id?: string;
};

export default function LocalPlannerPage() {
  const [pages, setPages] = useState<PageItem[]>([]);
  const [pageId, setPageId] = useState("");
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [profileId, setProfileId] = useState("");
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [form, setForm] = useState({ topics: "", community_notes: "", language: "en" });
  const [genTopic, setGenTopic] = useState("");
  const [variant, setVariant] = useState<VariantResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const list = await api<PageItem[]>("/pages");
        setPages(list);
        if (list.length) setPageId(list[0].id);
        const locs = await api<{ items: Profile[] }>("/hyperlocal/locations");
        setProfiles(locs.items);
        if (locs.items.length) setProfileId(locs.items[0].id);
      } catch (e) {
        setError(e instanceof ApiError ? e.detail : "Failed to load planner data");
      }
      setLoaded(true);
    })();
  }, []);

  async function loadStrategies(id: string) {
    if (!id) return;
    try {
      const res = await api<{ items: Strategy[] }>(`/hyperlocal/pages/${id}/strategies`);
      setStrategies(res.items);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load strategies");
    }
  }
  useEffect(() => {
    loadStrategies(pageId);
  }, [pageId]);

  async function saveStrategy() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api(`/hyperlocal/pages/${pageId}/strategies`, {
        method: "PUT",
        body: {
          location_profile_id: profileId || null,
          topics: form.topics.split(",").map((s) => s.trim()).filter(Boolean),
          seasonal_opportunities: [],
          local_terminology: {},
          community_notes: form.community_notes || null,
          language: form.language,
        },
      });
      setNotice("Location content strategy saved.");
      await loadStrategies(pageId);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Save failed");
    }
    setBusy(false);
  }

  async function generate() {
    setBusy(true);
    setError(null);
    setVariant(null);
    try {
      const res = await api<VariantResult>("/hyperlocal/generate-variant", {
        method: "POST",
        body: {
          page_id: pageId,
          location_profile_id: profileId,
          topic: genTopic,
          post_format: "text",
        },
      });
      setVariant(res);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Generation failed");
    }
    setBusy(false);
  }

  const input = "w-full rounded-md border border-slate-300 px-3 py-2 text-sm";

  return (
    <Page active="planner" title="Local Content Planner">
      <ErrorNote message={error} />
      {notice && <div className="mb-3 rounded-md border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">{notice}</div>}
      {!loaded && <Spinner />}
      {loaded && pages.length === 0 && (
        <Card>
          <p className="text-sm text-slate-600">Connect a Facebook Page first.</p>
        </Card>
      )}
      {loaded && pages.length > 0 && (
        <div className="grid grid-cols-2 gap-4">
          <div>
            <Card className="mb-4">
              <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Page & location</p>
              <div className="flex gap-2">
                <select value={pageId} onChange={(e) => setPageId(e.target.value)} className={input}>
                  {pages.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                <select value={profileId} onChange={(e) => setProfileId(e.target.value)} className={input}>
                  {profiles.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </div>
            </Card>
            <Card>
              <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                Location strategy (topics, community notes)
              </p>
              <input className={`${input} mb-2`} placeholder="Topics, comma-separated (e.g. produce prices, market days)" value={form.topics} onChange={(e) => setForm({ ...form, topics: e.target.value })} />
              <textarea className={`${input} h-20`} placeholder="Community notes (verified facts only — never invented)" value={form.community_notes} onChange={(e) => setForm({ ...form, community_notes: e.target.value })} />
              <div className="mt-2 flex items-center justify-between">
                <select value={form.language} onChange={(e) => setForm({ ...form, language: e.target.value })} className="rounded-md border border-slate-300 px-3 py-2 text-sm">
                  <option value="en">English</option>
                  <option value="sw">Kiswahili</option>
                </select>
                <button onClick={saveStrategy} disabled={busy} className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-40">
                  Save strategy
                </button>
              </div>
            </Card>
            {strategies.length > 0 && (
              <div className="mt-4 space-y-2">
                {strategies.map((s) => (
                  <Card key={s.id}>
                    <p className="text-sm font-medium text-slate-800">
                      {profiles.find((p) => p.id === s.location_profile_id)?.name ?? "General"}
                    </p>
                    <p className="mt-1 text-xs text-slate-500">Topics: {s.topics.join(", ") || "—"}</p>
                    {s.community_notes && <p className="mt-1 text-xs text-slate-500">{s.community_notes}</p>}
                  </Card>
                ))}
              </div>
            )}
          </div>
          <div>
            <Card className="mb-4">
              <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                Hyperlocal AI strategist
              </p>
              <input
                className={input}
                placeholder="Topic (e.g. weekend fresh produce offer)"
                value={genTopic}
                onChange={(e) => setGenTopic(e.target.value)}
              />
              <button
                onClick={generate}
                disabled={busy || !genTopic || !profileId}
                className="mt-2 w-full rounded-md bg-gradient-to-r from-blue-600 to-indigo-600 px-4 py-2 text-sm font-medium text-white hover:from-blue-700 hover:to-indigo-700 disabled:opacity-40"
              >
                {busy ? "Generating…" : "Generate location content"}
              </button>
              <p className="mt-2 text-[11px] text-slate-400">
                The AI only uses facts from your brief and location profile. It never invents local events,
                statistics, businesses or prices.
              </p>
            </Card>
            {variant && (
              <Card className="border-blue-200 bg-blue-50/50">
                <p className="text-xs font-semibold uppercase tracking-wide text-blue-600">Generated draft</p>
                <p className="mt-2 whitespace-pre-wrap text-sm text-slate-800">{variant.caption}</p>
                <div className="mt-2 flex flex-wrap gap-1">
                  {(variant.hashtags ?? []).map((t) => (
                    <span key={t} className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-600">
                      {t}
                    </span>
                  ))}
                </div>
                {variant.qc?.ok === false && variant.qc.findings && (
                  <p className="mt-2 rounded bg-amber-50 p-2 text-xs text-amber-800">
                    QC: {variant.qc.findings.join("; ")}
                  </p>
                )}
                {variant.content_id && (
                  <a href="/workspace/approvals" className="mt-3 inline-block text-xs text-blue-600 underline">
                    Open approvals to submit →
                  </a>
                )}
              </Card>
            )}
          </div>
        </div>
      )}
    </Page>
  );
}

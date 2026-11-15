"use client";

import { useEffect, useState } from "react";
import { api, ApiError } from "../../../lib/api";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorNote, Field, Input, LoadingBlock, Select, Textarea, toast } from "../../../lib/ui";
import { Icon } from "../../../lib/icons";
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
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const [list, locs] = await Promise.all([api<PageItem[]>("/pages"), api<{ items: Profile[] }>("/hyperlocal/locations")]);
        setPages(list);
        if (list.length) setPageId(list[0].id);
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

  function selectStrategy(s: Strategy) {
    setProfileId(s.location_profile_id ?? "");
    setForm({
      topics: s.topics.join(", "),
      community_notes: s.community_notes ?? "",
      language: s.language ?? "en",
    });
  }

  async function saveStrategy() {
    setBusy(true);
    setError(null);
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
      toast("Location content strategy saved");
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
      toast("Location draft generated");
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Generation failed");
    }
    setBusy(false);
  }

  return (
    <Page
      active="planner"
      title="Content Planner"
      subtitle="Per-location content strategy and the hyperlocal AI strategist"
    >
      <ErrorNote message={error} />
      {!loaded && !error && <Card><LoadingBlock rows={4} /></Card>}
      {loaded && pages.length === 0 && !error && (
        <Card>
          <EmptyState
            icon={<Icon.Facebook className="h-5 w-5" />}
            title="Connect a Facebook Page first"
            description="The planner works per page — authorize a page from Social Accounts, then come back."
            action={<Button onClick={() => (window.location.href = "/workspace/pages")}>Open Social Accounts</Button>}
          />
        </Card>
      )}
      {loaded && pages.length > 0 && (
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
          {/* Left: strategy */}
          <div className="space-y-5">
            <Card>
              <CardHeader title="Page & location" subtitle="Pick the page and the location profile to plan for" />
              <div className="grid grid-cols-1 gap-3.5 p-5 sm:grid-cols-2">
                <Field label="Page">
                  <Select value={pageId} onChange={(e) => setPageId(e.target.value)}>
                    {pages.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label="Location profile">
                  <Select value={profileId} onChange={(e) => setProfileId(e.target.value)}>
                    <option value="">General (no location)</option>
                    {profiles.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </Select>
                </Field>
              </div>
            </Card>

            <Card>
              <CardHeader title="Location strategy" subtitle="Topics and verified community notes steer the AI" />
              <div className="space-y-3.5 p-5">
                <Field label="Topics" hint="Comma-separated — e.g. produce prices, market days">
                  <Input placeholder="produce prices, market days" value={form.topics} onChange={(e) => setForm({ ...form, topics: e.target.value })} />
                </Field>
                <Field label="Community notes" hint="Verified facts only — never invented">
                  <Textarea rows={3} placeholder="e.g. Saturday market runs 6am–2pm on Main Street" value={form.community_notes} onChange={(e) => setForm({ ...form, community_notes: e.target.value })} />
                </Field>
                <div className="flex items-end justify-between gap-3">
                  <div className="w-40">
                    <Field label="Language">
                      <Select value={form.language} onChange={(e) => setForm({ ...form, language: e.target.value })}>
                        <option value="en">English</option>
                        <option value="sw">Kiswahili</option>
                      </Select>
                    </Field>
                  </div>
                  <Button disabled={busy} onClick={saveStrategy}>
                    {busy ? "Saving…" : "Save strategy"}
                  </Button>
                </div>
              </div>
            </Card>

            {strategies.length > 0 && (
              <Card>
                <CardHeader title="Saved strategies" subtitle="Click one to load it into the editor above" actions={<Badge tone="neutral">{strategies.length}</Badge>} />
                <ul className="divide-y divide-line">
                  {strategies.map((s) => (
                    <li key={s.id}>
                      <button onClick={() => selectStrategy(s)} className="w-full px-5 py-3 text-left transition-colors hover:bg-surface2">
                        <div className="flex items-center justify-between gap-2">
                          <p className="text-sm font-medium text-fg">
                            {profiles.find((p) => p.id === s.location_profile_id)?.name ?? "General"}
                          </p>
                          <Badge tone="info">{s.language === "sw" ? "Kiswahili" : "English"}</Badge>
                        </div>
                        <p className="mt-0.5 truncate text-xs text-muted">Topics: {s.topics.join(", ") || "—"}</p>
                        {s.community_notes && <p className="mt-0.5 truncate text-xs text-faint">{s.community_notes}</p>}
                      </button>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
          </div>

          {/* Right: AI strategist */}
          <div className="space-y-5">
            <Card>
              <CardHeader title="Hyperlocal AI strategist" subtitle="Drafts grounded in your brief and location profile" />
              <div className="p-5">
                <Field label="Topic" required>
                  <Input placeholder="e.g. weekend fresh produce offer" value={genTopic} onChange={(e) => setGenTopic(e.target.value)} />
                </Field>
                <Button
                  className="mt-3.5 w-full"
                  size="lg"
                  disabled={busy || !genTopic || !profileId}
                  title={!profileId ? "Select a location profile first" : undefined}
                  onClick={generate}
                >
                  <Icon.Sparkles className="h-4 w-4" />
                  {busy ? "Generating…" : "Generate location content"}
                </Button>
                <p className="mt-3 flex items-start gap-1.5 text-[11px] leading-relaxed text-faint">
                  <Icon.Alert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  The AI only uses facts from your brief and location profile. It never invents local events, statistics, businesses or prices.
                </p>
              </div>
            </Card>

            {variant && (
              <Card>
                <CardHeader
                  title="Generated draft"
                  actions={
                    variant.content_id ? (
                      <a href="/workspace/approvals" className="text-xs font-medium text-primary hover:underline">
                        Open approvals →
                      </a>
                    ) : undefined
                  }
                />
                <div className="p-5">
                  <p className="whitespace-pre-wrap text-sm leading-relaxed text-fg">{variant.caption}</p>
                  {variant.hashtags && variant.hashtags.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-1.5">
                      {variant.hashtags.map((t) => (
                        <Badge key={t} tone="neutral">{t}</Badge>
                      ))}
                    </div>
                  )}
                  {variant.qc?.ok === false && variant.qc.findings && (
                    <div className="mt-3 rounded-lg border border-warning/30 bg-warningsoft px-3 py-2.5 text-xs text-warning">
                      <span className="font-medium">QC:</span> {variant.qc.findings.join("; ")}
                    </div>
                  )}
                </div>
              </Card>
            )}
          </div>
        </div>
      )}
    </Page>
  );
}

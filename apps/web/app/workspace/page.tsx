"use client";

import { useEffect, useState } from "react";
import { api, ApiError, formatDateTime, getOrgId, setOrgId } from "../../lib/api";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorNote, Input, LoadingBlock, StatusPill } from "../../lib/ui";
import { Icon } from "../../lib/icons";
import { Page, orgSetupNeeded } from "../../lib/page";

type Org = { id: string; name: string; slug: string; role?: string };
type PageItem = { id: string; name: string; status: string; is_selected: boolean };
type Slot = {
  schedule_id: string;
  status: string;
  scheduled_at: string;
  content_preview: string | null;
  failure_reason: string | null;
};
type Overview = {
  location_profiles: number;
  page_service_areas: number;
  organic_campaigns_active: number;
  ad_campaigns_active: number;
  leads_by_status: Record<string, number>;
};

function greeting(): string {
  const h = new Date().getHours();
  if (h < 12) return "Good morning";
  if (h < 18) return "Good afternoon";
  return "Good evening";
}

function until(iso: string): string {
  const diff = new Date(iso).getTime() - Date.now();
  if (diff < 0) return "overdue";
  const mins = Math.floor(diff / 60000);
  if (mins < 60) return `in ${mins}m`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `in ${hours}h`;
  return `in ${Math.floor(hours / 24)}d`;
}

export default function DashboardPage() {
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [orgs, setOrgs] = useState<Org[] | null>(null);
  const [newOrgName, setNewOrgName] = useState("");
  const [pages, setPages] = useState<PageItem[]>([]);
  const [upcoming, setUpcoming] = useState<Slot[]>([]);
  const [recent, setRecent] = useState<Slot[]>([]);
  const [scheduledTotal, setScheduledTotal] = useState<number | null>(null);
  const [pending, setPending] = useState<number | null>(null);
  const [metaConfigured, setMetaConfigured] = useState<boolean | null>(null);
  const [overview, setOverview] = useState<Overview | null>(null);

  async function load() {
    try {
      setError(null);
      const orgList = await api<Org[]>("/organizations");
      setOrgs(orgList);
      const orgId = getOrgId();
      if (!orgId && orgList.length > 0) setOrgId(orgList[0].id);
      if (!orgList.length) {
        setLoading(false);
        return;
      }

      const [pageList, upcomingList, recentList, pendingList, metaStatus, hlOverview] = await Promise.all([
        api<PageItem[]>("/pages"),
        api<{ items: Slot[]; total: number }>("/publish/history?status=scheduled&limit=5"),
        api<{ items: Slot[] }>("/publish/history?limit=5"),
        api<{ total: number }>("/approvals/pending?limit=1"),
        api<{ configured: boolean }>("/integrations/meta/status"),
        api<Overview>("/hyperlocal/overview").catch(() => null),
      ]);
      setPages(pageList);
      setUpcoming(upcomingList.items);
      setScheduledTotal(upcomingList.total);
      setRecent(recentList.items);
      setPending(pendingList.total);
      setMetaConfigured(metaStatus.configured);
      setOverview(hlOverview);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function createOrg(e: React.FormEvent) {
    e.preventDefault();
    try {
      const org = await api<Org>("/organizations", { method: "POST", body: { name: newOrgName } });
      setOrgId(org.id);
      window.location.reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not create workspace");
    }
  }

  if (loading && orgs === null) {
    return (
      <Page active="dashboard" title="Dashboard">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Card><div className="p-4"><div className="sp-skeleton h-16" /></div></Card>
          <Card><div className="p-4"><div className="sp-skeleton h-16" /></div></Card>
          <Card><div className="p-4"><div className="sp-skeleton h-16" /></div></Card>
        </div>
        <div className="mt-6">
          <Card><LoadingBlock rows={3} /></Card>
        </div>
      </Page>
    );
  }

  return (
    <Page
      active="dashboard"
      title={`${greeting()}`}
      subtitle={new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })}
    >
      <ErrorNote message={error} />

      {orgs !== null && orgs.length === 0 && (
        <Card className="mx-auto max-w-lg">
          <EmptyState
            icon={<Icon.Layers className="h-5 w-5" />}
            title="Create your workspace"
            description="A workspace holds your connected Facebook Pages, content, approvals and inbox."
            action={
              <form onSubmit={createOrg} className="flex w-full max-w-sm gap-2">
                <Input
                  required
                  placeholder="Workspace name (e.g. Acme)"
                  value={newOrgName}
                  onChange={(e) => setNewOrgName(e.target.value)}
                />
                <Button type="submit">Create</Button>
              </form>
            }
          />
        </Card>
      )}

      {orgs !== null && orgs.length > 0 && (
        <div className="space-y-6">
          {/* Stat grid */}
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-3">
            <Card className="p-4">
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs font-medium text-muted">Connected pages</p>
                  <p className="mt-1 text-2xl font-semibold tracking-tight text-fg">{pages.length}</p>
                  <p className="mt-1 text-[11px] text-faint">{pages.filter((p) => p.is_selected).length} selected for publishing</p>
                </div>
                <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primarysoft text-primary">
                  <Icon.Facebook className="h-4 w-4" />
                </div>
              </div>
            </Card>
            <Card className="p-4">
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs font-medium text-muted">Pending approvals</p>
                  <p className="mt-1 text-2xl font-semibold tracking-tight text-fg">{pending ?? "—"}</p>
                  <p className="mt-1 text-[11px] text-faint">awaiting a human decision</p>
                </div>
                <div className={`flex h-9 w-9 items-center justify-center rounded-lg ${pending ? "bg-warningsoft text-warning" : "bg-surface2 text-muted"}`}>
                  <Icon.Check className="h-4 w-4" />
                </div>
              </div>
            </Card>
            <Card className="p-4">
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs font-medium text-muted">Scheduled posts</p>
                  <p className="mt-1 text-2xl font-semibold tracking-tight text-fg">{scheduledTotal ?? "—"}</p>
                  <p className="mt-1 text-[11px] text-faint">{upcoming.length > 0 ? `next: ${until(upcoming[0].scheduled_at)}` : "nothing queued"}</p>
                </div>
                <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primarysoft text-primary">
                  <Icon.Send className="h-4 w-4" />
                </div>
              </div>
            </Card>
            <Card className="p-4">
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs font-medium text-muted">Local leads</p>
                  <p className="mt-1 text-2xl font-semibold tracking-tight text-fg">
                    {overview ? Object.values(overview.leads_by_status).reduce((a, b) => a + b, 0) : "—"}
                  </p>
                  <p className="mt-1 text-[11px] text-faint">tracked enquiries per area</p>
                </div>
                <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-successsoft text-success">
                  <Icon.Users className="h-4 w-4" />
                </div>
              </div>
            </Card>
            <Card className="p-4">
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs font-medium text-muted">Active campaigns</p>
                  <p className="mt-1 text-2xl font-semibold tracking-tight text-fg">
                    {overview ? (overview.organic_campaigns_active ?? 0) + (overview.ad_campaigns_active ?? 0) : "—"}
                  </p>
                  <p className="mt-1 text-[11px] text-faint">{overview ? `${overview.organic_campaigns_active} organic · ${overview.ad_campaigns_active} paid` : "hyperlocal"}</p>
                </div>
                <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primarysoft text-primary">
                  <Icon.Megaphone className="h-4 w-4" />
                </div>
              </div>
            </Card>
            <Card className="p-4">
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs font-medium text-muted">Location profiles</p>
                  <p className="mt-1 text-2xl font-semibold tracking-tight text-fg">{overview?.location_profiles ?? "—"}</p>
                  <p className="mt-1 text-[11px] text-faint">{overview?.page_service_areas ?? 0} page target areas</p>
                </div>
                <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primarysoft text-primary">
                  <Icon.MapPin className="h-4 w-4" />
                </div>
              </div>
            </Card>
          </div>

          {/* Upcoming + activity */}
          <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
            <Card>
              <CardHeader
                title="Upcoming schedule"
                subtitle={scheduledTotal ? `${scheduledTotal} scheduled post${scheduledTotal === 1 ? "" : "s"} in queue` : "Nothing scheduled yet"}
                actions={<a href="/workspace/planner" className="text-xs font-medium text-primary hover:underline">Open planner</a>}
              />
              {upcoming.length === 0 ? (
                <EmptyState
                  icon={<Icon.Calendar className="h-5 w-5" />}
                  title="No posts scheduled"
                  description="Draft content in the studio, send it for approval, and schedule it from the planner."
                  action={<Button variant="secondary" onClick={() => (window.location.href = "/workspace/studio")}>Open AI studio</Button>}
                />
              ) : (
                <ul className="divide-y divide-line">
                  {upcoming.map((s) => (
                    <li key={s.schedule_id} className="flex items-start gap-3 px-5 py-3">
                      <div className="flex h-9 w-9 shrink-0 flex-col items-center justify-center rounded-lg bg-primarysoft text-primary">
                        <Icon.Clock className="h-4 w-4" />
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="line-clamp-2 text-sm text-fg">{s.content_preview || "Untitled post"}</p>
                        <p className="mt-0.5 text-[11px] text-faint">
                          {formatDateTime(s.scheduled_at)} · {until(s.scheduled_at)}
                        </p>
                      </div>
                      <StatusPill value={s.status} />
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card>
              <CardHeader
                title="Recent activity"
                subtitle="Latest publishing events across all pages"
                actions={<a href="/workspace/publishing" className="text-xs font-medium text-primary hover:underline">View all</a>}
              />
              {recent.length === 0 ? (
                <EmptyState icon={<Icon.Send className="h-5 w-5" />} title="Nothing published yet" description="Publishing events will appear here once your first post goes live." />
              ) : (
                <ul className="divide-y divide-line">
                  {recent.map((s) => (
                    <li key={s.schedule_id} className="flex items-start gap-3 px-5 py-3">
                      <div className="mt-0.5 shrink-0">
                        <StatusPill value={s.status} />
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="line-clamp-2 text-sm text-fg">{s.content_preview || "Untitled post"}</p>
                        {s.failure_reason && <p className="mt-0.5 text-[11px] text-danger">{s.failure_reason}</p>}
                        <p className="mt-0.5 text-[11px] text-faint">{formatDateTime(s.scheduled_at)}</p>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>

          {/* Hyperlocal strip */}
          <div className="flex flex-col gap-4 rounded-xl border border-line bg-gradient-to-r from-indigo-600 via-violet-600 to-purple-600 px-5 py-4 text-white shadow-card sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <p className="text-xs font-semibold uppercase tracking-widest text-white/80">Hyperlocal growth</p>
              <p className="mt-0.5 text-sm font-medium">
                Target the towns and neighbourhoods you serve — organic content plus geographically targeted ads, always human-approved.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {[
                ["Target Areas", "/workspace/areas"],
                ["Location Profiles", "/workspace/locations"],
                ["Meta Ads", "/workspace/ads"],
                ["Geo Performance", "/workspace/performance"],
              ].map(([label, href]) => (
                <a
                  key={href}
                  href={href}
                  className="rounded-full bg-white/15 px-3 py-1.5 text-xs font-medium text-white backdrop-blur transition-colors hover:bg-white/25"
                >
                  {label}
                </a>
              ))}
            </div>
          </div>

          {metaConfigured === false && (
            <Card>
              <div className="flex flex-col gap-2 p-5 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <p className="text-sm font-medium text-fg">Facebook connection not configured</p>
                  <p className="mt-0.5 text-xs text-muted">META_APP_ID and META_APP_SECRET are not set on the server — ask your administrator to add them.</p>
                </div>
                <Badge tone="warning">Awaiting credentials</Badge>
              </div>
            </Card>
          )}
        </div>
      )}
    </Page>
  );
}

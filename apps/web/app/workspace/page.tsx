"use client";

import { useEffect, useState } from "react";
import { api, ApiError, formatDateTime, getOrgId, setOrgId } from "../../lib/api";
import { Card, ErrorNote, StatusPill } from "../../lib/ui";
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

export default function DashboardPage() {
  const [error, setError] = useState<string | null>(null);
  const [orgs, setOrgs] = useState<Org[] | null>(null);
  const [newOrgName, setNewOrgName] = useState("");
  const [pages, setPages] = useState<PageItem[]>([]);
  const [slots, setSlots] = useState<Slot[]>([]);
  const [pending, setPending] = useState<number | null>(null);
  const [metaConfigured, setMetaConfigured] = useState<boolean | null>(null);

  async function load() {
    try {
      setError(null);
      const orgList = await api<Org[]>("/organizations");
      setOrgs(orgList);
      const orgId = getOrgId();
      if (!orgId && orgList.length > 0) setOrgId(orgList[0].id);
      if (!orgList.length) return;

      const [pageList, slotList, pendingList, metaStatus] = await Promise.all([
        api<PageItem[]>("/pages"),
        api<{ items: Slot[] }>("/publish/history?limit=5"),
        api<{ total: number }>("/approvals/pending?limit=1"),
        api<{ configured: boolean }>("/integrations/meta/status"),
      ]);
      setPages(pageList);
      setSlots(slotList.items);
      setPending(pendingList.total);
      setMetaConfigured(metaStatus.configured);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load dashboard");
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

  return (
    <Page active="dashboard" title="Dashboard">
      <ErrorNote message={error} />
      {!error && orgs === null && <Card>Loadingâ€¦</Card>}

      {orgs !== null && orgs.length === 0 && (
        <Card>
          <h2 className="font-semibold text-slate-900">Create your workspace</h2>
          <p className="mt-1 text-sm text-slate-600">
            A workspace holds your connected Facebook Pages, content, approvals and inbox.
          </p>
          <form onSubmit={createOrg} className="mt-4 flex gap-2">
            <input
              required
              placeholder="Workspace name (e.g. Acme)"
              value={newOrgName}
              onChange={(e) => setNewOrgName(e.target.value)}
              className="w-72 rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
            <button className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800">
              Create
            </button>
          </form>
        </Card>
      )}

      {orgs !== null && orgs.length > 0 && (
        <div className="space-y-6">
          <div className="grid grid-cols-3 gap-4">
            <Card>
              <p className="text-xs font-medium uppercase tracking-wide text-slate-400">Pages</p>
              <p className="mt-1 text-3xl font-bold text-slate-900">{pages.length}</p>
              <p className="mt-1 text-xs text-slate-500">
                {pages.filter((p) => p.is_selected).length} selected for publishing
              </p>
            </Card>
            <Card>
              <p className="text-xs font-medium uppercase tracking-wide text-slate-400">Pending approvals</p>
              <p className="mt-1 text-3xl font-bold text-slate-900">{pending ?? "â€”"}</p>
              <p className="mt-1 text-xs text-slate-500">awaiting a human decision</p>
            </Card>
            <Card>
              <p className="text-xs font-medium uppercase tracking-wide text-slate-400">Facebook</p>
              <p className="mt-1 text-lg font-semibold text-slate-900">
                {metaConfigured === null ? "â€¦" : metaConfigured ? "Ready to connect" : "Awaiting credentials"}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {metaConfigured === false
                  ? "META_APP_ID / META_APP_SECRET not set on the server"
                  : "Pages â†’ Connect to authorize"}
              </p>
            </Card>
          </div>

          <Card>
            <div className="flex items-center justify-between">
              <h2 className="font-semibold text-slate-900">Recent publishing</h2>
              <a href="/workspace/publishing" className="text-sm text-slate-600 underline">
                View all
              </a>
            </div>
            {slots.length === 0 ? (
              <p className="mt-2 text-sm text-slate-500">Nothing published yet.</p>
            ) : (
              <table className="mt-3 w-full text-sm">
                <thead>
                  <tr className="text-left text-xs uppercase tracking-wide text-slate-400">
                    <th className="py-2">Preview</th>
                    <th className="py-2">Status</th>
                    <th className="py-2">Scheduled</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {slots.map((s) => (
                    <tr key={s.schedule_id}>
                      <td className="py-2 pr-4 text-slate-700">
                        {s.content_preview ?? "â€”"}
                      </td>
                      <td className="py-2 pr-4">
                        <StatusPill value={s.status} />
                        {s.failure_reason && (
                          <span className="ml-2 text-xs text-red-600">{s.failure_reason}</span>
                        )}
                      </td>
                      <td className="py-2 text-slate-500">{formatDateTime(s.scheduled_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>
        </div>
      )}
    </Page>
  );
}

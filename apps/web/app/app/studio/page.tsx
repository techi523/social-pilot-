"use client";

import { useEffect, useState } from "react";
import { api, ApiError, formatDateTime } from "../../../lib/api";
import { Card, ErrorNote, Spinner, StatusPill } from "../../../lib/ui";
import { Page } from "../../../lib/page";

type Content = {
  id: string;
  kind: string;
  status: string;
  title: string | null;
  body: string | null;
  hashtags: string[];
  page_id: string | null;
  created_at: string;
  brief: Record<string, unknown> | null;
};
type PageItem = { id: string; name: string; is_selected: boolean };
type Quality = { findings: { severity: string; code: string; message: string }[]; passed?: boolean; score?: number };

export default function StudioPage() {
  const [items, setItems] = useState<Content[] | null>(null);
  const [pages, setPages] = useState<PageItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<Content | null>(null);
  const [detail, setDetail] = useState<Content | null>(null);
  const [quality, setQuality] = useState<Quality | null>(null);
  const [schedule, setSchedule] = useState<{ scheduled: boolean } | null>(null);

  // generate form
  const [topic, setTopic] = useState("");
  const [objective, setObjective] = useState("engagement");
  const [tone, setTone] = useState("");
  const [audience, setAudience] = useState("");
  const [pageId, setPageId] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  async function load() {
    try {
      setError(null);
      const q = statusFilter ? `?status=${statusFilter}` : "";
      const [list, pageList] = await Promise.all([
        api<{ items: Content[] }>(`/content${q}`),
        api<PageItem[]>("/pages"),
      ]);
      setItems(list.items);
      setPages(pageList);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load content");
      setItems([]);
    }
  }

  useEffect(() => {
    load();
  }, [statusFilter]);

  async function generate(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api("/content/generate", {
        method: "POST",
        body: {
          topic,
          objective,
          tone: tone || undefined,
          audience: audience || undefined,
          page_id: pageId || undefined,
          post_format: "text",
        },
      });
      setNotice("Draft generated.");
      setTopic("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Generation failed");
    }
    setBusy(false);
  }

  async function showDetail(c: Content) {
    setOpen(c);
    setDetail(c);
    setQuality(null);
    setSchedule(null);
    try {
      const [q, s] = await Promise.all([
        api<Quality>(`/content/${c.id}/quality`),
        api<{ scheduled: boolean }>(`/content/${c.id}/schedule`),
      ]);
      setQuality(q);
      setSchedule(s);
    } catch {
      /* non-fatal */
    }
  }

  async function patchBody(text: string, hashtags: string[]) {
    if (!detail) return;
    try {
      await api(`/content/${detail.id}`, { method: "PATCH", body: { body: text, hashtags } });
      await load();
      await showDetail({ ...detail, body: text, hashtags });
      setNotice("Saved — approval was reset because content changed.");
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Save failed");
    }
  }

  async function action(path: string, body?: unknown) {
    if (!detail) return;
    try {
      await api(path, { method: "POST", body: body ?? {} });
      await load();
      setNotice("Done.");
      setOpen(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Action failed");
    }
  }

  async function schedulePost(isoLocal: string) {
    if (!detail || !detail.page_id) {
      setError("Assign a page first (content was generated without a page).");
      return;
    }
    try {
      await api(`/content/${detail.id}/schedule`, {
        method: "POST",
        body: { page_id: detail.page_id, scheduled_at: new Date(isoLocal).toISOString(), timezone: Intl.DateTimeFormat().resolvedOptions().timeZone },
      });
      setNotice("Scheduled.");
      await load();
      setOpen(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Scheduling failed");
    }
  }

  const [editBody, setEditBody] = useState("");
  const [editHashtags, setEditHashtags] = useState("");
  const [when, setWhen] = useState("");

  return (
    <Page active="studio" title="Content Studio">
      <ErrorNote message={error} />
      {notice && (
        <div className="my-3 rounded-md border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          {notice}
        </div>
      )}

      <Card>
        <h2 className="font-semibold text-slate-900">Generate a post with AI</h2>
        <form onSubmit={generate} className="mt-3 grid grid-cols-2 gap-3">
          <input
            required
            placeholder="Topic — what should this post say?"
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            className="col-span-2 rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
          <select
            value={objective}
            onChange={(e) => setObjective(e.target.value)}
            className="rounded-md border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="engagement">Objective: engagement</option>
            <option value="visibility">Objective: visibility</option>
            <option value="audience_builder">Objective: audience builder</option>
            <option value="conversion">Objective: conversion</option>
          </select>
          <input
            placeholder="Tone (e.g. friendly, bold)"
            value={tone}
            onChange={(e) => setTone(e.target.value)}
            className="rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
          <input
            placeholder="Audience (optional)"
            value={audience}
            onChange={(e) => setAudience(e.target.value)}
            className="rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
          <select
            value={pageId}
            onChange={(e) => setPageId(e.target.value)}
            className="rounded-md border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">Page (optional)</option>
            {pages.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
          <button
            type="submit"
            disabled={busy}
            className="col-span-2 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {busy ? "Generating…" : "Generate draft"}
          </button>
        </form>
        <p className="mt-2 text-xs text-slate-500">
          AI generation requires configured AI credentials on the server (AI_PROVIDER / AI_API_KEY).
          Everything lands as a draft — nothing publishes without approval.
        </p>
      </Card>

      <div className="mt-6 flex items-center justify-between">
        <h2 className="font-semibold text-slate-900">Content</h2>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-md border border-slate-300 px-3 py-1.5 text-sm"
        >
          <option value="">All statuses</option>
          <option value="draft">Draft</option>
          <option value="pending_approval">Pending approval</option>
          <option value="changes_requested">Changes requested</option>
          <option value="approved">Approved</option>
          <option value="scheduled">Scheduled</option>
          <option value="queued">Queued</option>
          <option value="published">Published</option>
          <option value="rejected">Rejected</option>
        </select>
      </div>
      {!items && !error && <Spinner />}
      {items !== null && items.length === 0 && (
        <Card>
          <p className="text-sm text-slate-600">No content yet — generate the first draft above.</p>
        </Card>
      )}
      {items !== null && items.length > 0 && (
        <table className="mt-3 w-full rounded-lg border border-slate-200 bg-white text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-slate-400">
              <th className="px-4 py-3">Title</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Created</th>
              <th className="px-4 py-3"></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {items.map((c) => (
              <tr key={c.id}>
                <td className="px-4 py-3 text-slate-800">
                  {c.title || (c.body ? c.body.slice(0, 60) : "(no body)")}
                </td>
                <td className="px-4 py-3">
                  <StatusPill value={c.status} />
                </td>
                <td className="px-4 py-3 text-slate-500">{formatDateTime(c.created_at)}</td>
                <td className="px-4 py-3 text-right">
                  <button
                    onClick={() => showDetail(c)}
                    className="rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
                  >
                    Open
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {open && detail && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-6">
          <div className="max-h-[85vh] w-full max-w-3xl overflow-y-auto rounded-lg bg-white p-6">
            <div className="flex items-start justify-between">
              <div>
                <h2 className="text-lg font-semibold text-slate-900">{detail.title || "Draft"}</h2>
                <div className="mt-1 flex gap-2 text-xs text-slate-500">
                  <StatusPill value={detail.status} />
                  <span>{formatDateTime(detail.created_at)}</span>
                </div>
              </div>
              <button onClick={() => setOpen(null)} className="text-slate-500 hover:text-slate-800">
                ✕
              </button>
            </div>

            {quality && quality.findings?.length > 0 && (
              <div className="mt-4 rounded-md border border-amber-200 bg-amber-50 p-3 text-sm">
                <p className="font-medium text-amber-900">QC findings</p>
                <ul className="mt-1 list-disc pl-5 text-amber-800">
                  {quality.findings.map((f, i) => (
                    <li key={i}>
                      <b>{f.code}</b> — {f.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {quality && quality.findings?.length === 0 && (
              <p className="mt-3 text-sm text-emerald-700">QC passed with no findings.</p>
            )}

            <textarea
              value={editBody}
              onChange={(e) => setEditBody(e.target.value)}
              defaultValue={detail.body ?? ""}
              rows={6}
              className="mt-4 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              defaultValue={(detail.hashtags ?? []).join(" ")}
              onChange={(e) => setEditHashtags(e.target.value)}
              placeholder="#hashtags"
              className="mt-2 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              onClick={() => patchBody(editBody || detail.body || "", editHashtags.split(/\s+/).filter(Boolean))}
              className="mt-2 rounded-md border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
            >
              Save edits
            </button>

            <div className="mt-6 border-t border-slate-200 pt-4">
              <p className="text-xs font-medium uppercase tracking-wide text-slate-400">
                Approval workflow
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                <button
                  onClick={() => action(`/content/${detail.id}/submit`)}
                  className="rounded-md border border-slate-300 px-3 py-2 text-sm hover:bg-slate-100"
                >
                  Submit for approval
                </button>
                <button
                  onClick={() => action(`/content/${detail.id}/approve`)}
                  className="rounded-md bg-emerald-600 px-3 py-2 text-sm font-medium text-white hover:bg-emerald-500"
                >
                  Approve
                </button>
                <button
                  onClick={() => action(`/content/${detail.id}/request-changes`, { note: "Needs another pass" })}
                  className="rounded-md border border-orange-400 px-3 py-2 text-sm text-orange-700 hover:bg-orange-50"
                >
                  Request changes
                </button>
                <button
                  onClick={() => action(`/content/${detail.id}/reject`, { note: "Not suitable" })}
                  className="rounded-md border border-red-400 px-3 py-2 text-sm text-red-700 hover:bg-red-50"
                >
                  Reject
                </button>
              </div>
              <p className="mt-2 text-xs text-slate-500">
                Self-approval is blocked by the server. Approvals require another member with the
                approve permission.
              </p>
            </div>

            <div className="mt-4 border-t border-slate-200 pt-4">
              <p className="text-xs font-medium uppercase tracking-wide text-slate-400">Scheduling</p>
              {schedule?.scheduled ? (
                <p className="mt-2 text-sm text-slate-600">
                  Scheduled. Publish now / cancel from the Approvals or Publishing view.
                </p>
              ) : (
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <input
                    type="datetime-local"
                    value={when}
                    onChange={(e) => setWhen(e.target.value)}
                    className="rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                  <button
                    onClick={() => schedulePost(when)}
                    disabled={!when}
                    className="rounded-md bg-indigo-600 px-3 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-40"
                  >
                    Schedule
                  </button>
                  <button
                    onClick={() => action("/publish/now", { content_id: detail.id, page_id: detail.page_id })}
                    disabled={!detail.page_id}
                    className="rounded-md border border-slate-300 px-3 py-2 text-sm hover:bg-slate-100 disabled:opacity-40"
                  >
                    Publish now
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </Page>
  );
}

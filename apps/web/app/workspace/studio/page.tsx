"use client";

import { useEffect, useState } from "react";
import { api, ApiError, formatDateTime, formatRelative } from "../../../lib/api";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorNote, Field, Input, LoadingBlock, Modal, Select, SectionTitle, StatusPill, Table, Textarea, toast } from "../../../lib/ui";
import { Icon } from "../../../lib/icons";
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

const STATUS_OPTIONS = [
  ["", "All statuses"],
  ["draft", "Draft"],
  ["pending_approval", "Pending approval"],
  ["changes_requested", "Changes requested"],
  ["approved", "Approved"],
  ["scheduled", "Scheduled"],
  ["queued", "Queued"],
  ["published", "Published"],
  ["rejected", "Rejected"],
] as const;

export default function StudioPage() {
  const [items, setItems] = useState<Content[] | null>(null);
  const [pages, setPages] = useState<PageItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const detail = items?.find((c) => c.id === openId) ?? null;
  const [quality, setQuality] = useState<Quality | null>(null);
  const [schedule, setSchedule] = useState<{ scheduled: boolean } | null>(null);

  const [topic, setTopic] = useState("");
  const [objective, setObjective] = useState("engagement");
  const [tone, setTone] = useState("");
  const [audience, setAudience] = useState("");
  const [pageId, setPageId] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  const [editBody, setEditBody] = useState("");
  const [editHashtags, setEditHashtags] = useState("");
  const [when, setWhen] = useState("");
  const [saving, setSaving] = useState(false);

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
      toast("Draft generated — review and submit it for approval");
      setTopic("");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Generation failed");
    }
    setBusy(false);
  }

  async function showDetail(c: Content) {
    setOpenId(c.id);
    setQuality(null);
    setSchedule(null);
    setEditBody(c.body ?? "");
    setEditHashtags((c.hashtags ?? []).join(" "));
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

  async function patchBody() {
    if (!detail) return;
    setSaving(true);
    try {
      await api(`/content/${detail.id}`, {
        method: "PATCH",
        body: { body: editBody || detail.body || "", hashtags: editHashtags.split(/\s+/).filter(Boolean) },
      });
      toast("Saved — approval was reset because content changed");
      await load();
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : "Save failed", "error");
    }
    setSaving(false);
  }

  async function action(path: string, body?: unknown) {
    if (!detail) return;
    try {
      await api(path, { method: "POST", body: body ?? {} });
      toast("Done");
      await load();
      setOpenId(null);
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : "Action failed", "error");
    }
  }

  async function schedulePost() {
    if (!detail) return;
    if (!detail.page_id) {
      toast("Assign a page first — content was generated without a page", "error");
      return;
    }
    try {
      await api(`/content/${detail.id}/schedule`, {
        method: "POST",
        body: {
          page_id: detail.page_id,
          scheduled_at: new Date(when).toISOString(),
          timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        },
      });
      toast("Scheduled");
      await load();
      setOpenId(null);
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : "Scheduling failed", "error");
    }
  }

  return (
    <Page
      active="studio"
      title="AI Content Studio"
      subtitle="Generate on-brand posts, refine them, and move through the approval workflow"
    >
      <ErrorNote message={error} />

      <Card>
        <CardHeader
          title="Generate a post with AI"
          subtitle="Everything lands as a draft — nothing publishes without human approval"
        />
        <form onSubmit={generate} className="grid grid-cols-1 gap-3.5 p-5 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <Field label="Topic" required hint="What should this post say?">
              <Input required placeholder="e.g. Weekend sale — 20% off everything" value={topic} onChange={(e) => setTopic(e.target.value)} />
            </Field>
          </div>
          <Field label="Objective">
            <Select value={objective} onChange={(e) => setObjective(e.target.value)}>
              <option value="engagement">Engagement</option>
              <option value="visibility">Visibility</option>
              <option value="audience_builder">Audience builder</option>
              <option value="conversion">Conversion</option>
            </Select>
          </Field>
          <Field label="Tone" hint="Optional — e.g. friendly, bold">
            <Input placeholder="friendly, bold…" value={tone} onChange={(e) => setTone(e.target.value)} />
          </Field>
          <Field label="Audience" hint="Optional">
            <Input placeholder="e.g. local homeowners" value={audience} onChange={(e) => setAudience(e.target.value)} />
          </Field>
          <Field label="Page" hint="Optional">
            <Select value={pageId} onChange={(e) => setPageId(e.target.value)}>
              <option value="">No page selected</option>
              {pages.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          </Field>
          <div className="flex sm:col-span-2 sm:justify-end">
            <Button type="submit" size="lg" disabled={busy} className="w-full sm:w-auto">
              <Icon.Sparkles className="h-4 w-4" />
              {busy ? "Generating…" : "Generate draft"}
            </Button>
          </div>
        </form>
      </Card>

      <div className="mt-6 mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-fg">Drafts &amp; published content</h2>
        <div className="w-44">
          <Select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} aria-label="Filter by status">
            {STATUS_OPTIONS.map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </Select>
        </div>
      </div>

      {!items && !error && (
        <Card><LoadingBlock rows={5} /></Card>
      )}
      {items !== null && items.length === 0 && !error && (
        <Card>
          <EmptyState
            icon={<Icon.Sparkles className="h-5 w-5" />}
            title="No content yet"
            description="Generate the first draft above — AI generation requires AI_PROVIDER / AI_API_KEY configured on the server."
          />
        </Card>
      )}
      {items !== null && items.length > 0 && (
        <Card>
          <Table head={["Content", "Status", "Created", ""]}>
            {items.map((c) => (
              <tr key={c.id}>
                <td className="max-w-xs px-4 py-3">
                  <p className="truncate font-medium text-fg">{c.title || (c.body ? c.body.slice(0, 60) : "(no body)")}</p>
                  {c.hashtags.length > 0 && (
                    <p className="truncate text-[11px] text-faint">{c.hashtags.join(" ")}</p>
                  )}
                </td>
                <td className="px-4 py-3"><StatusPill value={c.status} /></td>
                <td className="px-4 py-3 text-xs text-muted">{formatRelative(c.created_at)}</td>
                <td className="px-4 py-3 text-right">
                  <Button variant="secondary" size="sm" onClick={() => showDetail(c)}>
                    Open
                  </Button>
                </td>
              </tr>
            ))}
          </Table>
        </Card>
      )}

      <Modal open={!!detail} onClose={() => setOpenId(null)} title={detail?.title || "Draft"} wide>
        {detail && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center gap-2">
              <StatusPill value={detail.status} />
              <span className="text-xs text-muted">Created {formatDateTime(detail.created_at)}</span>
            </div>

            {quality && quality.findings?.length > 0 && (
              <div className="rounded-lg border border-warning/30 bg-warningsoft p-3.5 text-sm">
                <p className="font-medium text-warning">QC findings</p>
                <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-warning">
                  {quality.findings.map((f, i) => (
                    <li key={i}>
                      <b>{f.code}</b> — {f.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {quality && quality.findings?.length === 0 && (
              <p className="flex items-center gap-1.5 text-sm text-success">
                <Icon.Check className="h-4 w-4" /> QC passed with no findings
                {typeof quality.score === "number" && <Badge tone="success" className="ml-1">{quality.score}</Badge>}
              </p>
            )}

            <div>
              <SectionTitle className="mb-2">Post body</SectionTitle>
              <Textarea rows={6} value={editBody} onChange={(e) => setEditBody(e.target.value)} />
              <div className="mt-2 flex flex-col gap-2 sm:flex-row sm:items-end">
                <div className="flex-1">
                  <Field label="Hashtags" hint="Space-separated">
                    <Input defaultValue={(detail.hashtags ?? []).join(" ")} onChange={(e) => setEditHashtags(e.target.value)} placeholder="#local #promo" />
                  </Field>
                </div>
                <Button variant="secondary" disabled={saving} onClick={patchBody} className="sm:mb-0.5">
                  {saving ? "Saving…" : "Save edits"}
                </Button>
              </div>
            </div>

            <div className="border-t border-line pt-4">
              <SectionTitle className="mb-2">Approval workflow</SectionTitle>
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" onClick={() => action(`/content/${detail.id}/submit`)}>
                  Submit for approval
                </Button>
                <Button variant="secondary" className="!border-success/40 !text-success hover:!bg-success/10" onClick={() => action(`/content/${detail.id}/approve`)}>
                  <Icon.Check className="h-4 w-4" />
                  Approve
                </Button>
                <Button variant="secondary" className="!border-warning/40 !text-warning hover:!bg-warning/10" onClick={() => action(`/content/${detail.id}/request-changes`, { note: "Needs another pass" })}>
                  Request changes
                </Button>
                <Button variant="danger" onClick={() => action(`/content/${detail.id}/reject`, { note: "Not suitable" })}>
                  Reject
                </Button>
              </div>
              <p className="mt-2 text-xs text-muted">
                Self-approval is blocked by the server — approvals require another member with the approve permission.
              </p>
            </div>

            <div className="border-t border-line pt-4">
              <SectionTitle className="mb-2">Scheduling</SectionTitle>
              {schedule?.scheduled ? (
                <p className="text-sm text-muted">
                  Scheduled — publish now or cancel from the <a href="/workspace/approvals" className="text-primary hover:underline">Approvals</a> or{" "}
                  <a href="/workspace/publishing" className="text-primary hover:underline">Publishing</a> view.
                </p>
              ) : (
                <div className="flex flex-wrap items-end gap-2">
                  <div className="w-56">
                    <Field label="Publish at">
                      <Input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} />
                    </Field>
                  </div>
                  <Button disabled={!when} onClick={schedulePost} className="mb-0.5">
                    Schedule
                  </Button>
                  <Button variant="secondary" disabled={!detail.page_id} onClick={() => action("/publish/now", { content_id: detail.id, page_id: detail.page_id })} className="mb-0.5" title={detail.page_id ? undefined : "Assign a page first"}>
                    <Icon.Send className="h-4 w-4" />
                    Publish now
                  </Button>
                </div>
              )}
            </div>
          </div>
        )}
      </Modal>
    </Page>
  );
}

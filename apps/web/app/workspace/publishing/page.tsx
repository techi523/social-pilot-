"use client";

import { useEffect, useState } from "react";
import { api, ApiError, formatDateTime } from "../../../lib/api";
import { Button, Card, EmptyState, ErrorNote, LoadingBlock, StatusPill, Table, toast } from "../../../lib/ui";
import { Icon } from "../../../lib/icons";
import { Page } from "../../../lib/page";

type Slot = {
  schedule_id: string;
  content_id: string;
  page_id: string;
  status: string;
  scheduled_at: string;
  published_external_post_id: string | null;
  published_at: string | null;
  failure_reason: string | null;
  content_preview: string | null;
};

export default function PublishingPage() {
  const [items, setItems] = useState<Slot[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [rescheduleId, setRescheduleId] = useState<Slot | null>(null);
  const [cancelId, setCancelId] = useState<Slot | null>(null);
  const [when, setWhen] = useState("");

  async function load() {
    try {
      setError(null);
      const res = await api<{ items: Slot[] }>("/publish/history?limit=100");
      setItems(res.items);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load publishing history");
      setItems([]);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function cancel(s: Slot) {
    setBusyId(s.schedule_id);
    try {
      await api(`/publish/${s.schedule_id}`, { method: "DELETE" });
      toast("Scheduled post cancelled");
      setCancelId(null);
      await load();
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : "Cancel failed", "error");
    }
    setBusyId(null);
  }

  async function reschedule() {
    if (!rescheduleId || !when) return;
    setBusyId(rescheduleId.schedule_id);
    try {
      await api(`/publish/${rescheduleId.schedule_id}`, {
        method: "PATCH",
        body: { scheduled_at: new Date(when).toISOString() },
      });
      toast("Rescheduled");
      setRescheduleId(null);
      await load();
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : "Reschedule failed", "error");
    }
    setBusyId(null);
  }

  const scheduled = items?.filter((s) => s.status === "scheduled").length ?? 0;
  const published = items?.filter((s) => s.status === "published").length ?? 0;
  const failed = items?.filter((s) => s.status === "failed").length ?? 0;

  return (
    <Page active="publishing" title="Publishing" subtitle="Every scheduled and published post, with worker verification status">
      <ErrorNote message={error} />

      {items && items.length > 0 && (
        <div className="mb-5 grid grid-cols-3 gap-4">
          <Card className="flex items-center gap-3 p-4">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primarysoft text-primary">
              <Icon.Clock className="h-4 w-4" />
            </div>
            <div>
              <p className="text-xs text-muted">Scheduled</p>
              <p className="text-lg font-semibold text-fg">{scheduled}</p>
            </div>
          </Card>
          <Card className="flex items-center gap-3 p-4">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-successsoft text-success">
              <Icon.Check className="h-4 w-4" />
            </div>
            <div>
              <p className="text-xs text-muted">Published</p>
              <p className="text-lg font-semibold text-fg">{published}</p>
            </div>
          </Card>
          <Card className="flex items-center gap-3 p-4">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-dangersoft text-danger">
              <Icon.Alert className="h-4 w-4" />
            </div>
            <div>
              <p className="text-xs text-muted">Failed</p>
              <p className="text-lg font-semibold text-fg">{failed}</p>
            </div>
          </Card>
        </div>
      )}

      {!items && !error && <Card><LoadingBlock rows={5} /></Card>}
      {items !== null && items.length === 0 && !error && (
        <Card>
          <EmptyState
            icon={<Icon.Send className="h-5 w-5" />}
            title="No publishing activity yet"
            description="Approve and schedule content from the studio — the worker publishes at the scheduled time."
            action={<Button variant="secondary" onClick={() => (window.location.href = "/workspace/studio")}>Open studio</Button>}
          />
        </Card>
      )}
      {items !== null && items.length > 0 && (
        <Card>
          <Table head={["Preview", "Status", "Scheduled for", "External post", ""]}>
            {items.map((s) => (
              <tr key={s.schedule_id}>
                <td className="max-w-xs px-4 py-3">
                  <p className="line-clamp-2 text-fg">{s.content_preview ?? "—"}</p>
                </td>
                <td className="px-4 py-3">
                  <StatusPill value={s.status} />
                  {s.failure_reason && <div className="mt-1 text-[11px] text-danger">{s.failure_reason}</div>}
                </td>
                <td className="whitespace-nowrap px-4 py-3 text-xs text-muted">{formatDateTime(s.scheduled_at)}</td>
                <td className="px-4 py-3">
                  {s.published_external_post_id ? (
                    <span className="font-mono text-[11px] text-muted">{s.published_external_post_id}</span>
                  ) : (
                    <span className="text-faint">—</span>
                  )}
                </td>
                <td className="px-4 py-3 text-right">
                  {s.status === "scheduled" && (
                    <div className="flex justify-end gap-1.5">
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => {
                          setRescheduleId(s);
                          setWhen(s.scheduled_at.slice(0, 16));
                        }}
                      >
                        Reschedule
                      </Button>
                      <Button variant="danger" size="sm" onClick={() => setCancelId(s)}>
                        Cancel
                      </Button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        </Card>
      )}

      {rescheduleId && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-fg/40 p-4">
          <div className="sp-dialog w-full max-w-md rounded-xl border border-line bg-surface shadow-card">
            <div className="border-b border-line px-5 py-3.5 text-sm font-semibold text-fg">Reschedule post</div>
            <div className="space-y-3.5 p-5">
              <p className="line-clamp-2 text-sm text-muted">{rescheduleId.content_preview}</p>
              <label className="block text-xs font-medium text-muted">
                New publish time
                <input
                  type="datetime-local"
                  value={when}
                  onChange={(e) => setWhen(e.target.value)}
                  className="mt-1.5 w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-fg"
                />
              </label>
              <div className="flex justify-end gap-2">
                <Button variant="secondary" onClick={() => setRescheduleId(null)}>Cancel</Button>
                <Button disabled={!when || busyId === rescheduleId.schedule_id} onClick={reschedule}>
                  {busyId === rescheduleId.schedule_id ? "Saving…" : "Save time"}
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}
      {cancelId && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-fg/40 p-4">
          <div className="sp-dialog w-full max-w-md rounded-xl border border-line bg-surface shadow-card">
            <div className="border-b border-line px-5 py-3.5 text-sm font-semibold text-fg">Cancel scheduled post</div>
            <div className="p-5">
              <p className="text-sm text-muted">This post will not be published. This cannot be undone.</p>
              <div className="mt-4 flex justify-end gap-2">
                <Button variant="secondary" onClick={() => setCancelId(null)}>Keep post</Button>
                <Button variant="danger" disabled={busyId === cancelId.schedule_id} onClick={() => cancel(cancelId)}>
                  {busyId === cancelId.schedule_id ? "Cancelling…" : "Cancel post"}
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </Page>
  );
}

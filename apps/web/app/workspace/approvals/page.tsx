"use client";

import { useEffect, useState } from "react";
import { api, ApiError, formatDateTime } from "../../../lib/api";
import { Badge, Button, Card, EmptyState, ErrorNote, LoadingBlock, StatusPill, toast } from "../../../lib/ui";
import { Icon } from "../../../lib/icons";
import { Page } from "../../../lib/page";

type Content = {
  id: string;
  title: string | null;
  body: string | null;
  status: string;
  created_at: string;
};
type HistoryEntry = {
  action: string;
  note: string | null;
  actor_user_id: string | null;
  created_at: string;
};

export default function ApprovalsPage() {
  const [items, setItems] = useState<Content[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [historyFor, setHistoryFor] = useState<string | null>(null);
  const [history, setHistory] = useState<HistoryEntry[] | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function load() {
    try {
      setError(null);
      const res = await api<{ items: Content[] }>("/approvals/pending?limit=100");
      setItems(res.items);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load approvals");
      setItems([]);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function decide(id: string, path: string) {
    setBusyId(id);
    try {
      await api(`/content/${id}/${path}`, { method: "POST", body: {} });
      toast("Decision recorded");
      setHistoryFor(null);
      setHistory(null);
      await load();
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : "Decision failed", "error");
    }
    setBusyId(null);
  }

  async function openHistory(id: string) {
    setHistoryFor(id);
    setHistory(null);
    try {
      const res = await api<{ items: HistoryEntry[] }>(`/approvals/history/${id}`);
      setHistory(res.items);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load history");
    }
  }

  return (
    <Page
      active="approvals"
      title="Approvals"
      subtitle="Human gate: content reaches publishing only after an approver signs off — authors cannot approve their own drafts"
      actions={<Badge tone="warning">{items?.length ?? 0} pending</Badge>}
    >
      <ErrorNote message={error} />
      {!items && !error && <Card><LoadingBlock rows={4} /></Card>}
      {items !== null && items.length === 0 && !error && (
        <Card>
          <EmptyState
            icon={<Icon.Check className="h-5 w-5" />}
            title="Nothing pending"
            description="Submit drafts from the AI Content Studio and they will queue here for review."
            action={<Button variant="secondary" onClick={() => (window.location.href = "/workspace/studio")}>Open studio</Button>}
          />
        </Card>
      )}
      {items !== null && items.length > 0 && (
        <div className="space-y-4">
          {items.map((c) => (
            <Card key={c.id}>
              <div className="flex flex-col gap-3 p-5 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <p className="truncate font-medium text-fg">{c.title || "(untitled)"}</p>
                    <StatusPill value={c.status} />
                  </div>
                  <p className="mt-1.5 whitespace-pre-wrap text-sm leading-relaxed text-muted">{c.body}</p>
                  <p className="mt-2 text-xs text-faint">submitted {formatDateTime(c.created_at)}</p>
                </div>
                <div className="flex shrink-0 flex-wrap gap-2">
                  <Button size="sm" disabled={busyId === c.id} onClick={() => decide(c.id, "approve")}>
                    <Icon.Check className="h-3.5 w-3.5" />
                    Approve
                  </Button>
                  <Button variant="secondary" size="sm" className="!border-warning/40 !text-warning hover:!bg-warning/10" disabled={busyId === c.id} onClick={() => decide(c.id, "request-changes")}>
                    Request changes
                  </Button>
                  <Button variant="danger" size="sm" disabled={busyId === c.id} onClick={() => decide(c.id, "reject")}>
                    Reject
                  </Button>
                  <Button variant="ghost" size="sm" onClick={() => (historyFor === c.id ? setHistoryFor(null) : openHistory(c.id))}>
                    History
                  </Button>
                </div>
              </div>
              {historyFor === c.id && (
                <div className="border-t border-line bg-surface2/50 px-5 py-3.5">
                  <p className="text-xs font-semibold uppercase tracking-wider text-faint">Approval history</p>
                  {!history && <p className="mt-2 text-xs text-muted">Loading…</p>}
                  {history && history.length === 0 && <p className="mt-2 text-xs text-muted">No decisions recorded yet.</p>}
                  {history &&
                    history.map((h, i) => (
                      <div key={i} className="mt-2 flex items-center gap-2 text-xs text-muted">
                        <StatusPill value={h.action} />
                        {h.note && <span className="truncate">{h.note}</span>}
                        <span className="ml-auto shrink-0 text-faint">{formatDateTime(h.created_at)}</span>
                      </div>
                    ))}
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
    </Page>
  );
}

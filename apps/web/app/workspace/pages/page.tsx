"use client";

import { useEffect, useState } from "react";
import { api, ApiError, formatRelative } from "../../../lib/api";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorNote, Field, Input, LoadingBlock, Select, StatusPill, Table, Textarea, toast } from "../../../lib/ui";
import { Icon } from "../../../lib/icons";
import { Page } from "../../../lib/page";

type PageItem = {
  id: string;
  name: string;
  category: string | null;
  username: string | null;
  status: string;
  is_selected: boolean;
  timezone: string | null;
  connected_at: string;
};

type Eligibility = {
  direct_api_creation_available: boolean;
  reason: string;
  meta_configured: boolean;
  manual_creation_url: string;
  supported_flow: string;
  auto_setup_after_connection: string[];
};

type CreationRequest = {
  id: string;
  page_name: string;
  category: string;
  description: string | null;
  status: string;
  manual_steps_completed: string[];
  manual_creation_url: string;
  api_attempt_error: { reason?: string; detail?: string } | null;
  connected_page_id: string | null;
};

const STEPS = [
  ["created_page_on_facebook", "Create the Page on Facebook"],
  ["added_profile_cover", "Add profile + cover images"],
  ["filled_about_contact", "Fill About + contact details"],
  ["reconnected_oauth", "Reconnect Facebook to grant us access"],
] as const;

export default function PagesPage() {
  const [pages, setPages] = useState<PageItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [metaConfigured, setMetaConfigured] = useState<boolean | null>(null);
  const [connecting, setConnecting] = useState(false);
  const [eligibility, setEligibility] = useState<Eligibility | null>(null);
  const [requests, setRequests] = useState<CreationRequest[] | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState({ page_name: "", category: "", description: "", website: "" });
  const [busy, setBusy] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function load() {
    try {
      setError(null);
      const [list, status, elig, reqs] = await Promise.all([
        api<PageItem[]>("/pages"),
        api<{ configured: boolean }>("/integrations/meta/status"),
        api<Eligibility>("/page-factory/eligibility").catch(() => null),
        api<CreationRequest[]>("/page-factory/requests").catch(() => null),
      ]);
      setPages(list);
      setMetaConfigured(status.configured);
      setEligibility(elig);
      setRequests(reqs);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load pages");
      setPages([]);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function toggleSelect(page: PageItem) {
    setBusyId(page.id);
    try {
      await api(`/pages/${page.id}/select`, {
        method: "PATCH",
        body: { is_selected: !page.is_selected },
      });
      toast(page.is_selected ? "Page deselected" : "Page selected for publishing");
      await load();
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : "Update failed", "error");
    }
    setBusyId(null);
  }

  async function disconnect(page: PageItem) {
    setBusyId(page.id);
    try {
      await api(`/pages/${page.id}/disconnect`, { method: "DELETE" });
      toast("Page disconnected");
      await load();
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : "Disconnect failed", "error");
    }
    setBusyId(null);
  }

  async function connect() {
    setConnecting(true);
    setError(null);
    try {
      const res = await api<{ authorization_url: string }>("/integrations/meta/connect");
      window.location.href = res.authorization_url;
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Connect failed");
      setConnecting(false);
    }
  }

  async function createRequest() {
    setBusy(true);
    setError(null);
    try {
      await api("/page-factory/requests", {
        method: "POST",
        body: {
          page_name: form.page_name,
          category: form.category,
          description: form.description || null,
          website: form.website || null,
        },
      });
      toast("Creation request saved");
      setForm({ page_name: "", category: "", description: "", website: "" });
      setShowCreate(false);
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Could not save the request");
    }
    setBusy(false);
  }

  async function completeStep(reqId: string, step: string) {
    try {
      await api(`/page-factory/requests/${reqId}/complete-manual-step`, {
        method: "POST",
        body: { step },
      });
      toast("Step marked complete");
      await load();
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : "Update failed", "error");
    }
  }

  async function linkPage(reqId: string) {
    const pageId = window.prompt("Paste the internal id of the connected Page to link:");
    if (!pageId) return;
    try {
      await api(`/page-factory/requests/${reqId}/link-page`, {
        method: "POST",
        body: { connected_page_id: pageId },
      });
      toast("Page linked");
      await load();
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : "Link failed", "error");
    }
  }

  return (
    <Page
      active="pages"
      title="Social Accounts"
      subtitle="Connect Facebook Pages for publishing, or start the assisted Page creation flow"
      actions={
        <>
          <Button variant="secondary" onClick={() => setShowCreate((s) => !s)}>
            <Icon.Plus className="h-4 w-4" />
            {showCreate ? "Close form" : "Create a Page"}
          </Button>
          <Button onClick={connect} disabled={connecting || metaConfigured === false}>
            <Icon.Facebook className="h-4 w-4" />
            {connecting ? "Redirecting…" : "Connect Facebook"}
          </Button>
        </>
      }
    >
      <ErrorNote message={error} />
      {metaConfigured === false && (
        <Card>
          <div className="flex flex-col gap-2 p-5 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="text-sm font-medium text-fg">Meta credentials not configured</p>
              <p className="mt-0.5 text-xs text-muted">Set META_APP_ID and META_APP_SECRET on the server to enable OAuth connection.</p>
            </div>
            <Badge tone="warning">Awaiting credentials</Badge>
          </div>
        </Card>
      )}

      {showCreate && (
        <div className="mt-5 space-y-4">
          {eligibility && (
            <Card className="border-primary/20 bg-primarysoft/40">
              <div className="p-5">
                <p className="flex items-start gap-2 text-sm text-primary">
                  <Icon.Alert className="mt-0.5 h-4 w-4 shrink-0" />
                  {eligibility.direct_api_creation_available
                    ? "Direct API creation may be available for this app."
                    : eligibility.reason}
                </p>
                <p className="mt-1.5 text-xs leading-relaxed text-primary/80">
                  Assisted flow: we keep your Page details and checklist, you create the Page at{" "}
                  <a href={eligibility.manual_creation_url} target="_blank" rel="noreferrer" className="underline">
                    facebook.com/pages/create
                  </a>
                  , then reconnect Facebook here and we link and set it up automatically (
                  {eligibility.auto_setup_after_connection.join(", ")}).
                </p>
              </div>
            </Card>
          )}
          <Card>
            <CardHeader title="Page details" subtitle="Saved locally and used to link the Page after you create it on Facebook" />
            <div className="grid grid-cols-1 gap-3.5 p-5 sm:grid-cols-2">
              <Field label="Page name" required>
                <Input placeholder="e.g. Nairobi Fresh Market" value={form.page_name} onChange={(e) => setForm({ ...form, page_name: e.target.value })} />
              </Field>
              <Field label="Business category" required>
                <Input placeholder="e.g. Grocery Store" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} />
              </Field>
              <Field label="Website" hint="Optional">
                <Input placeholder="https://…" value={form.website} onChange={(e) => setForm({ ...form, website: e.target.value })} />
              </Field>
              <Field label="Description" hint="Optional">
                <Textarea rows={2} placeholder="Short description" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
              </Field>
              <div className="flex sm:col-span-2 sm:justify-end">
                <Button disabled={busy || !form.page_name || !form.category} onClick={createRequest}>
                  {busy ? "Saving…" : "Save creation request"}
                </Button>
              </div>
            </div>
          </Card>
        </div>
      )}

      {requests !== null && requests.length > 0 && (
        <div className="mt-5 space-y-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-faint">Page creation requests</h2>
          {requests.map((r) => (
            <Card key={r.id}>
              <div className="flex flex-col gap-3 p-5 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="font-medium text-fg">{r.page_name}</p>
                    <Badge tone="neutral">{r.category}</Badge>
                    <StatusPill value={r.status} />
                  </div>
                  {r.description && <p className="mt-1 text-xs text-muted">{r.description}</p>}
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {STEPS.map(([key, label]) => {
                      const done = r.manual_steps_completed.includes(key);
                      return done ? (
                        <Badge key={key} tone="success">
                          <Icon.Check className="h-3 w-3" />
                          {label}
                        </Badge>
                      ) : (
                        <button
                          key={key}
                          onClick={() => completeStep(r.id, key)}
                          className="rounded-full border border-line px-2.5 py-0.5 text-[11px] font-medium text-muted transition-colors hover:border-primary/40 hover:text-primary"
                        >
                          ○ {label}
                        </button>
                      );
                    })}
                  </div>
                  {r.api_attempt_error?.reason && (
                    <p className="mt-2 text-xs text-warning">
                      Meta API attempt rejected: {r.api_attempt_error.detail ?? r.api_attempt_error.reason}
                    </p>
                  )}
                </div>
                {r.status !== "connected" && (
                  <Button variant="secondary" size="sm" onClick={() => linkPage(r.id)}>
                    Link connected Page
                  </Button>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}

      <div className="mt-5">
        {!pages && !error && <Card><LoadingBlock rows={4} /></Card>}
        {pages !== null && pages.length === 0 && !error && (
          <Card>
            <EmptyState
              icon={<Icon.Facebook className="h-5 w-5" />}
              title="No Facebook Pages connected yet"
              description="Use Connect Facebook to authorize your account (requires configured Meta credentials), or Create a Page to start the assisted creation flow."
            />
          </Card>
        )}
        {pages !== null && pages.length > 0 && (
          <Card>
            <Table head={["Page", "Status", "Publishing", "Connected", ""]}>
              {pages.map((p) => (
                <tr key={p.id}>
                  <td className="px-4 py-3">
                    <div className="font-medium text-fg">{p.name}</div>
                    <div className="text-xs text-muted">
                      {p.category ?? "—"}{p.username ? ` · @${p.username}` : ""}
                    </div>
                  </td>
                  <td className="px-4 py-3"><StatusPill value={p.status} /></td>
                  <td className="px-4 py-3">
                    <Badge tone={p.is_selected ? "success" : "neutral"}>
                      {p.is_selected ? "Selected" : "Not selected"}
                    </Badge>
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-xs text-muted">{formatRelative(p.connected_at)}</td>
                  <td className="px-4 py-3 text-right">
                    <div className="flex justify-end gap-1.5">
                      <Button variant="secondary" size="sm" disabled={busyId === p.id} onClick={() => toggleSelect(p)}>
                        {p.is_selected ? "Deselect" : "Select"}
                      </Button>
                      <Button variant="danger" size="sm" disabled={busyId === p.id} onClick={() => disconnect(p)}>
                        Disconnect
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </Table>
          </Card>
        )}
      </div>
    </Page>
  );
}

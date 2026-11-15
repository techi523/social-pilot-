"use client";

import { useCallback, useEffect, useState } from "react";
import { api, formatDateTime, getOrgId, setOrgId, type MeResponse } from "../../../lib/api";
import { Page } from "../../../lib/page";
import { Badge, Button, Card, CardHeader, ConfirmDialog, EmptyState, ErrorNote, Field, Input, LoadingBlock, Modal, Select, Tabs, toast } from "../../../lib/ui";
import { Icon } from "../../../lib/icons";

type Org = {
  id: string;
  name: string;
  slug: string;
  plan: string | null;
  subscription_status: string | null;
  member_count: number;
  role: string;
  created_at: string;
};

type Member = {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  joined_at: string;
};

type Invitation = {
  id: string;
  email: string;
  role: string;
  expires_at: string;
};

const ROLE_OPTIONS = ["admin", "content_creator", "viewer"];
const canManage = (role: string | undefined) => role === "owner" || role === "admin";

function GeneralTab({ org, user }: { org: Org; user: MeResponse }) {
  const [name, setName] = useState(org.name);
  const [saving, setSaving] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const editable = canManage(org.role);
  const dirty = name.trim() !== org.name && name.trim().length >= 1;

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader title="Workspace profile" subtitle="Displayed across the app and in email invitations" />
        <div className="space-y-4 p-5">
          <Field label="Organization name" hint={editable ? "Visible to all team members" : "Only owners and admins can rename the workspace"}>
            <div className="flex flex-col gap-2 sm:flex-row">
              <Input value={name} onChange={(e) => setName(e.target.value)} disabled={!editable} maxLength={200} />
              <Button
                disabled={!editable || !dirty || saving}
                className="sm:w-32"
                onClick={async () => {
                  setSaving(true);
                  try {
                    await api(`/organizations/${org.id}`, { method: "PATCH", body: { name: name.trim() } });
                    toast("Workspace renamed");
                  } catch (e) {
                    toast(e instanceof Error ? e.message : "Rename failed", "error");
                  } finally {
                    setSaving(false);
                  }
                }}
              >
                {saving ? "Saving…" : "Save"}
              </Button>
            </div>
          </Field>
          <div className="grid grid-cols-1 gap-4 border-t border-line pt-4 sm:grid-cols-3">
            <div>
              <p className="text-xs text-muted">Plan</p>
              <p className="mt-0.5 text-sm font-medium text-fg">{org.plan || "—"} </p>
            </div>
            <div>
              <p className="text-xs text-muted">Subscription</p>
              <p className="mt-0.5 text-sm font-medium capitalize text-fg">{org.subscription_status || "—"}</p>
            </div>
            <div>
              <p className="text-xs text-muted">Created</p>
              <p className="mt-0.5 text-sm font-medium text-fg">{formatDateTime(org.created_at)}</p>
            </div>
          </div>
        </div>
      </Card>

      <Card>
        <CardHeader title="New workspace" subtitle="Create an additional workspace; you become its owner" />
        <CreateWorkspace />
      </Card>

      {org.role === "owner" && (
        <Card>
          <CardHeader title="Danger zone" subtitle="Deleting removes the workspace for all members" />
          <div className="flex flex-col gap-3 p-5 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="text-sm font-medium text-fg">Delete this workspace</p>
              <p className="mt-0.5 text-xs text-muted">This action cannot be undone.</p>
            </div>
            <Button variant="danger" onClick={() => setDeleteOpen(true)}>
              Delete workspace
            </Button>
          </div>
          <ConfirmDialog
            open={deleteOpen}
            onClose={() => setDeleteOpen(false)}
            confirmLabel="Delete workspace"
            danger
            busy={deleteBusy}
            title="Delete workspace"
            message={`"${org.name}" will be deactivated for all ${org.member_count} member${org.member_count === 1 ? "" : "s"}. You will be returned to your other workspace.`}
            onConfirm={async () => {
              setDeleteBusy(true);
              try {
                await api(`/organizations/${org.id}`, { method: "DELETE" });
                toast("Workspace deleted");
                const remaining = (await api<Org[]>("/organizations")).filter((o) => o.id !== org.id);
                setOrgId(remaining[0]?.id ?? null);
                window.location.href = remaining[0] ? "/workspace/settings" : "/workspace";
                window.location.reload();
              } catch (e) {
                toast(e instanceof Error ? e.message : "Delete failed", "error");
                setDeleteBusy(false);
              }
            }}
          />
        </Card>
      )}
    </div>
  );
}

function CreateWorkspace() {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="flex flex-col gap-3 p-5 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <p className="text-sm font-medium text-fg">Add another workspace</p>
        <p className="mt-0.5 text-xs text-muted">Use the workspace switcher in the sidebar to move between them.</p>
      </div>
      <Button variant="secondary" onClick={() => setOpen(true)}>
        <Icon.Plus className="h-4 w-4" />
        New workspace
      </Button>
      {open && (
        <Modal open={open} onClose={() => setOpen(false)} title="Create workspace">
          <Field label="Organization name" required hint="1–200 characters">
            <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} placeholder="Acme Marketing" />
          </Field>
          {error && <ErrorNote message={error} />}
          <div className="mt-4 flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button
              disabled={busy || name.trim().length < 1}
              onClick={async () => {
                setBusy(true);
                setError(null);
                try {
                  const created = await api<{ id: string }>("/organizations", {
                    method: "POST",
                    body: { name: name.trim() },
                  });
                  setOrgId(created.id);
                  toast("Workspace created");
                  window.location.reload();
                } catch (e) {
                  setError(e instanceof Error ? e.message : "Creation failed");
                  setBusy(false);
                }
              }}
            >
              {busy ? "Creating…" : "Create"}
            </Button>
          </div>
        </Modal>
      )}
    </div>
  );
}

function TeamTab({ orgId, canEdit }: { orgId: string; canEdit: boolean }) {
  const [members, setMembers] = useState<Member[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [roleBusy, setRoleBusy] = useState<string | null>(null);
  const [removeId, setRemoveId] = useState<string | null>(null);
  const [removeBusy, setRemoveBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setError(null);
      setMembers(await api<Member[]>(`/organizations/${orgId}/members`));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load members");
    }
  }, [orgId]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <Card>
      <CardHeader
        title="Team members"
        subtitle={canEdit ? "Change roles or remove members" : "Owners and admins can manage members"}
        actions={<Badge tone="neutral">{members?.length ?? 0}</Badge>}
      />
      <ErrorNote message={error} />
      {!members && !error && <LoadingBlock rows={3} />}
      {members && members.length === 0 && (
        <EmptyState icon={<Icon.Users className="h-5 w-5" />} title="No members yet" description="Invite teammates from the Invitations tab." />
      )}
      {members && members.length > 0 && (
        <ul className="divide-y divide-line">
          {members.map((m) => (
            <li key={m.id} className="flex flex-wrap items-center gap-3 px-5 py-3.5">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-primarysoft text-xs font-semibold text-primary">
                {(m.full_name || m.email).slice(0, 2).toUpperCase()}
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-fg">{m.full_name || m.email}</p>
                <p className="truncate text-xs text-muted">{m.email}</p>
              </div>
              {canEdit ? (
                <div className="flex items-center gap-2">
                  <Select
                    aria-label={`Role for ${m.email}`}
                    className="w-36"
                    value={m.role}
                    disabled={roleBusy === m.id}
                    onChange={async (e) => {
                      const newRole = e.target.value;
                      setRoleBusy(m.id);
                      try {
                        await api(`/organizations/${orgId}/members/${m.id}`, {
                          method: "PATCH",
                          body: { role: newRole },
                        });
                        toast(`Role updated to ${newRole}`);
                        load();
                      } catch (err) {
                        toast(err instanceof Error ? err.message : "Role change failed", "error");
                      } finally {
                        setRoleBusy(null);
                      }
                    }}
                  >
                    {[m.role, ...ROLE_OPTIONS.filter((r) => r !== m.role)].map((r) => (
                      <option key={r} value={r}>
                        {r.replace(/_/g, " ")}
                      </option>
                    ))}
                  </Select>
                  <Button variant="danger" size="sm" onClick={() => setRemoveId(m.id)}>
                    Remove
                  </Button>
                </div>
              ) : (
                <Badge tone="info">{m.role.replace(/_/g, " ")}</Badge>
              )}
              <span className="hidden w-24 shrink-0 text-right text-[11px] text-faint lg:block">
                {formatDateTime(m.joined_at)}
              </span>
            </li>
          ))}
        </ul>
      )}
      <ConfirmDialog
        open={removeId !== null}
        onClose={() => setRemoveId(null)}
        confirmLabel="Remove member"
        danger
        busy={removeBusy}
        title="Remove member"
        message="The member will lose access to this workspace immediately."
        onConfirm={async () => {
          if (!removeId) return;
          setRemoveBusy(true);
          try {
            await api(`/organizations/${orgId}/members/${removeId}`, { method: "DELETE" });
            toast("Member removed");
            setRemoveId(null);
            load();
          } catch (e) {
            toast(e instanceof Error ? e.message : "Remove failed", "error");
          } finally {
            setRemoveBusy(false);
          }
        }}
      />
    </Card>
  );
}

function InvitationsTab({ orgId, canEdit }: { orgId: string; canEdit: boolean }) {
  const [invites, setInvites] = useState<Invitation[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("content_creator");
  const [sending, setSending] = useState(false);
  const [revokeId, setRevokeId] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!canEdit) return;
    try {
      setError(null);
      setInvites(await api<Invitation[]>(`/organizations/${orgId}/invitations`));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load invitations");
    }
  }, [orgId, canEdit]);

  useEffect(() => {
    load();
  }, [load]);

  if (!canEdit) {
    return (
      <Card>
        <EmptyState
          icon={<Icon.User className="h-5 w-5" />}
          title="Owner or admin required"
          description="Only workspace owners and admins can invite teammates."
        />
      </Card>
    );
  }

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader title="Invite a teammate" subtitle="They receive an email with a secure acceptance link" />
        <div className="grid grid-cols-1 gap-3 p-5 sm:grid-cols-[1fr_11rem_auto]">
          <Field label="Email">
            <Input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="teammate@company.com"
            />
          </Field>
          <Field label="Role">
            <Select value={role} onChange={(e) => setRole(e.target.value)}>
              {ROLE_OPTIONS.map((r) => (
                <option key={r} value={r}>
                  {r.replace(/_/g, " ")}
                </option>
              ))}
            </Select>
          </Field>
          <div className="flex items-end">
            <Button
              className="w-full sm:w-auto"
              disabled={sending || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)}
              onClick={async () => {
                setSending(true);
                try {
                  await api(`/organizations/${orgId}/invitations`, {
                    method: "POST",
                    body: { email: email.trim().toLowerCase(), role },
                  });
                  toast(`Invitation sent to ${email.trim()}`);
                  setEmail("");
                  load();
                } catch (e) {
                  toast(e instanceof Error ? e.message : "Invite failed", "error");
                } finally {
                  setSending(false);
                }
              }}
            >
              {sending ? "Sending…" : "Send invite"}
            </Button>
          </div>
        </div>
      </Card>

      <Card>
        <CardHeader title="Pending invitations" actions={<Badge tone="neutral">{invites?.length ?? 0}</Badge>} />
        <ErrorNote message={error} />
        {!invites && !error && <LoadingBlock rows={2} />}
        {invites && invites.length === 0 && (
          <EmptyState icon={<Icon.Send className="h-5 w-5" />} title="No pending invitations" />
        )}
        {invites && invites.length > 0 && (
          <ul className="divide-y divide-line">
            {invites.map((inv) => (
              <li key={inv.id} className="flex flex-wrap items-center gap-3 px-5 py-3.5">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-fg">{inv.email}</p>
                  <p className="text-xs text-muted">Expires {formatDateTime(inv.expires_at)}</p>
                </div>
                <Badge tone="info">{inv.role.replace(/_/g, " ")}</Badge>
                <Button variant="danger" size="sm" onClick={() => setRevokeId(inv.id)}>
                  Revoke
                </Button>
              </li>
            ))}
          </ul>
        )}
        <ConfirmDialog
          open={revokeId !== null}
          onClose={() => setRevokeId(null)}
          confirmLabel="Revoke invitation"
          danger
          title="Revoke invitation"
          message="The invitation link will stop working."
          onConfirm={async () => {
            if (!revokeId) return;
            try {
              await api(`/organizations/${orgId}/invitations/${revokeId}`, { method: "DELETE" });
              toast("Invitation revoked");
              setRevokeId(null);
              load();
            } catch (e) {
              toast(e instanceof Error ? e.message : "Revoke failed", "error");
            }
          }}
        />
      </Card>
    </div>
  );
}

function SettingsBody({ user }: { user: MeResponse }) {
  const orgId = getOrgId();
  const [org, setOrg] = useState<Org | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState("general");

  useEffect(() => {
    (async () => {
      if (!orgId) return;
      try {
        setOrg(await api<Org>(`/organizations/${orgId}`));
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load workspace");
      }
    })();
  }, [orgId]);

  if (!orgId) {
    return (
      <Card>
        <EmptyState
          icon={<Icon.Settings className="h-5 w-5" />}
          title="No workspace selected"
          description="Create a workspace to get started."
        />
      </Card>
    );
  }
  if (error) {
    return <Card><ErrorNote message={error} /></Card>;
  }
  if (!org) {
    return <Card><LoadingBlock rows={4} /></Card>;
  }

  return (
    <div className="space-y-5">
      <Tabs
        tabs={[
          { key: "general", label: "General" },
          { key: "team", label: "Team" },
          { key: "invitations", label: "Invitations" },
        ]}
        active={tab}
        onChange={setTab}
      />
      {tab === "general" && <GeneralTab org={org} user={user} />}
      {tab === "team" && <TeamTab orgId={org.id} canEdit={canManage(org.role)} />}
      {tab === "invitations" && <InvitationsTab orgId={org.id} canEdit={canManage(org.role)} />}
    </div>
  );
}

export default function SettingsPage() {
  const [user, setUser] = useState<MeResponse | null>(null);
  useEffect(() => {
    api<MeResponse>("/auth/me").then(setUser).catch(() => setUser(null));
  }, []);
  return (
    <Page active="settings" title="Settings" subtitle="Workspace profile, team access and invitations">
      {user ? <SettingsBody user={user} /> : <Card><LoadingBlock rows={4} /></Card>}
    </Page>
  );
}

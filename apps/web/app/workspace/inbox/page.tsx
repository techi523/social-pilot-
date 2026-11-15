"use client";

import { useEffect, useState } from "react";
import { api, ApiError, formatRelative } from "../../../lib/api";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorNote, LoadingBlock, StatusPill, Textarea, toast } from "../../../lib/ui";
import { Icon } from "../../../lib/icons";
import { Page } from "../../../lib/page";

type Conv = {
  id: string;
  page_id: string;
  status: string;
  subject_customer: string | null;
  last_message_at: string | null;
};
type Msg = {
  id: string;
  direction: string;
  message_text: string;
  needs_attention: boolean;
  classification: Record<string, unknown> | null;
  created_at: string;
};

export default function InboxPage() {
  const [convs, setConvs] = useState<Conv[] | null>(null);
  const [open, setOpen] = useState<Conv | null>(null);
  const [messages, setMessages] = useState<Msg[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [replyText, setReplyText] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      setError(null);
      const res = await api<{ items: Conv[] }>("/inbox/conversations?limit=100");
      setConvs(res.items);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load inbox");
      setConvs([]);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function openConv(c: Conv) {
    setOpen(c);
    setMessages(null);
    setReplyText("");
    try {
      const res = await api<{ messages: Msg[] }>(`/inbox/conversations/${c.id}`);
      setMessages(res.messages);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Failed to load conversation");
    }
  }

  async function suggest(messageId: string) {
    setBusy(true);
    try {
      await api(`/inbox/messages/${messageId}/suggest-reply`, { method: "POST", body: {} });
      toast("Suggested reply created as pending-approval content (AI review required)");
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : "Suggestion failed", "error");
    }
    setBusy(false);
  }

  async function sendReply(messageId: string) {
    if (!replyText.trim()) return;
    setBusy(true);
    try {
      await api(`/inbox/messages/${messageId}/reply`, {
        method: "POST",
        body: { message_text: replyText.trim() },
      });
      toast("Reply sent");
      setReplyText("");
      if (open) await openConv(open);
    } catch (e) {
      toast(e instanceof ApiError ? e.detail : "Reply failed", "error");
    }
    setBusy(false);
  }

  const lastIncoming = messages?.find((m) => m.direction !== "outgoing");

  return (
    <Page active="inbox" title="Inbox" subtitle="Facebook Page conversations with AI-classified, attention-flagged messages">
      <ErrorNote message={error} />
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[19rem_1fr]">
        {/* Conversation list */}
        <Card className="h-fit">
          <CardHeader title="Conversations" actions={<Badge tone="neutral">{convs?.length ?? 0}</Badge>} />
          {!convs && !error && <LoadingBlock rows={3} />}
          {convs !== null && convs.length === 0 && (
            <EmptyState
              icon={<Icon.Inbox className="h-5 w-5" />}
              title="No conversations yet"
              description="They appear once Facebook webhook events arrive (requires connected pages and configured Meta credentials)."
            />
          )}
          {convs !== null && convs.length > 0 && (
            <ul className="max-h-[28rem] divide-y divide-line overflow-y-auto">
              {convs.map((c) => (
                <li key={c.id}>
                  <button
                    onClick={() => openConv(c)}
                    className={`w-full px-4 py-3 text-left text-sm transition-colors ${
                      open?.id === c.id ? "bg-primarysoft/60" : "hover:bg-surface2"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate font-medium text-fg">
                        {c.subject_customer ?? "Conversation"}
                      </span>
                      <StatusPill value={c.status} />
                    </div>
                    <p className="mt-0.5 text-[11px] text-faint">{formatRelative(c.last_message_at)}</p>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        {/* Thread */}
        <Card className="h-fit">
          {!open ? (
            <EmptyState icon={<Icon.Inbox className="h-5 w-5" />} title="Select a conversation" description="Pick a conversation on the left to view the full thread." />
          ) : (
            <>
              <CardHeader
                title={open.subject_customer ?? "Conversation"}
                actions={<StatusPill value={open.status} />}
              />
              {!messages && <LoadingBlock rows={3} />}
              {messages !== null && messages.length === 0 && (
                <EmptyState icon={<Icon.Inbox className="h-5 w-5" />} title="No messages" />
              )}
              {messages && messages.length > 0 && (
                <div className="space-y-3 p-5">
                  {messages.map((m) => {
                    const category = (m.classification as Record<string, unknown> | null)?.category;
                    return (
                      <div
                        key={m.id}
                        className={`rounded-lg border p-3.5 text-sm ${
                          m.direction === "outgoing"
                            ? "border-success/25 bg-successsoft/60"
                            : m.needs_attention
                            ? "border-warning/25 bg-warningsoft/60"
                            : "border-line bg-surface"
                        }`}
                      >
                        <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted">
                          <span className={`font-semibold ${m.direction === "outgoing" ? "text-success" : "text-fg"}`}>
                            {m.direction === "outgoing" ? "Us" : (category ? String(category) : "Customer")}
                          </span>
                          {m.needs_attention && <Badge tone="warning">needs attention</Badge>}
                          <span className="ml-auto text-faint">{formatRelative(m.created_at)}</span>
                        </div>
                        <p className="mt-1.5 whitespace-pre-wrap leading-relaxed text-fg">{m.message_text}</p>
                        {m.classification && (
                          <p className="mt-1 truncate font-mono text-[10px] text-faint">
                            {JSON.stringify(m.classification)}
                          </p>
                        )}
                        {m.direction !== "outgoing" && (
                          <div className="mt-2.5 flex flex-wrap gap-1.5">
                            <Button variant="secondary" size="sm" disabled={busy} onClick={() => suggest(m.id)}>
                              <Icon.Sparkles className="h-3.5 w-3.5" />
                              Suggest AI reply
                            </Button>
                            <Button size="sm" disabled={busy || !replyText.trim()} onClick={() => sendReply(m.id)}>
                              <Icon.Send className="h-3.5 w-3.5" />
                              Reply
                            </Button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                  {lastIncoming && (
                    <div className="flex items-end gap-2 border-t border-line pt-3.5">
                      <Textarea
                        rows={2}
                        placeholder="Write a reply (sent via the Facebook Page API)…"
                        value={replyText}
                        onChange={(e) => setReplyText(e.target.value)}
                        className="flex-1"
                      />
                      <Button
                        size="sm"
                        disabled={busy || !replyText.trim() || !lastIncoming}
                        onClick={() => sendReply(lastIncoming.id)}
                      >
                        <Icon.Send className="h-3.5 w-3.5" />
                        Send
                      </Button>
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </Card>
      </div>
    </Page>
  );
}

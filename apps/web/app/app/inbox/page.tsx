"use client";

import { useEffect, useState } from "react";
import { api, ApiError, formatDateTime } from "../../../lib/api";
import { Card, ErrorNote, Spinner, StatusPill } from "../../../lib/ui";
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
  const [notice, setNotice] = useState<string | null>(null);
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
    setNotice(null);
    try {
      await api(`/inbox/messages/${messageId}/suggest-reply`, { method: "POST", body: {} });
      setNotice("Suggested reply created as pending-approval content (AI review required).");
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Suggestion failed");
    }
    setBusy(false);
  }

  async function sendReply(messageId: string) {
    if (!replyText.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await api(`/inbox/messages/${messageId}/reply`, {
        method: "POST",
        body: { message_text: replyText.trim() },
      });
      setNotice("Reply sent.");
      setReplyText("");
      if (open) await openConv(open);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Reply failed");
    }
    setBusy(false);
  }

  const lastIncoming = messages?.find((m) => m.direction !== "outgoing");

  return (
    <Page active="inbox" title="Inbox">
      <ErrorNote message={error} />
      {notice && (
        <div className="mb-3 rounded-md border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          {notice}
        </div>
      )}
      <div className="grid grid-cols-3 gap-6">
        <div className="col-span-1">
          <h2 className="mb-2 font-semibold text-slate-900">Conversations</h2>
          {!convs && !error && <Spinner />}
          {convs !== null && convs.length === 0 && (
            <Card>
              <p className="text-sm text-slate-600">
                No conversations yet. They appear once Facebook webhook events arrive (requires
                connected pages and configured Meta credentials).
              </p>
            </Card>
          )}
          <div className="space-y-2">
            {convs?.map((c) => (
              <button
                key={c.id}
                onClick={() => openConv(c)}
                className={`w-full rounded-lg border p-3 text-left text-sm ${
                  open?.id === c.id
                    ? "border-slate-900 bg-white"
                    : "border-slate-200 bg-white hover:bg-slate-50"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-medium text-slate-900">
                    {c.subject_customer ?? "Conversation"}
                  </span>
                  <StatusPill value={c.status} />
                </div>
                <p className="mt-1 text-xs text-slate-500">{formatDateTime(c.last_message_at)}</p>
              </button>
            ))}
          </div>
        </div>

        <div className="col-span-2">
          {!open && <Card>Select a conversation to view messages.</Card>}
          {open && (
            <Card>
              <h2 className="font-semibold text-slate-900">
                {open.subject_customer ?? "Conversation"}
              </h2>
              {!messages && <Spinner />}
              {messages !== null && messages.length === 0 && (
                <p className="mt-2 text-sm text-slate-500">No messages.</p>
              )}
              <div className="mt-3 space-y-3">
                {messages?.map((m) => (
                  <div
                    key={m.id}
                    className={`rounded-lg border p-3 text-sm ${
                      m.direction === "outgoing"
                        ? "border-emerald-200 bg-emerald-50"
                        : m.needs_attention
                        ? "border-amber-200 bg-amber-50"
                        : "border-slate-200 bg-white"
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs text-slate-500">
                      <span>{m.direction === "outgoing" ? "Us" : String((m.classification as Record<string, unknown> | null)?.category ?? "Customer")}</span>
                      <span>{formatDateTime(m.created_at)}</span>
                    </div>
                    <p className="mt-1 whitespace-pre-wrap text-slate-800">{m.message_text}</p>
                    {m.classification && (
                      <p className="mt-1 text-xs text-slate-500">
                        classification: {JSON.stringify(m.classification)}
                      </p>
                    )}
                    {m.direction !== "outgoing" && (                      <div className="mt-2 flex gap-2">
                        <button
                          onClick={() => suggest(m.id)}
                          disabled={busy}
                          className="rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-40"
                        >
                          Suggest AI reply
                        </button>
                        <button
                          onClick={() => sendReply(m.id)}
                          disabled={busy || !replyText.trim()}
                          className="rounded-md bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-40"
                        >
                          Reply
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
              {lastIncoming && (
                <div className="mt-4">
                  <textarea
                    rows={3}
                    placeholder="Write a reply (sent via the Facebook Page API)…"
                    value={replyText}
                    onChange={(e) => setReplyText(e.target.value)}
                    className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              )}
            </Card>
          )}
        </div>
      </div>
    </Page>
  );
}

"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, apiBase, apiUpload, formatRelative, getTokens, type ApiError as ApiErrType } from "../../../lib/api";
import { Page } from "../../../lib/page";
import { Button, Card, EmptyState, ErrorNote, Field, LoadingBlock, Modal, Select, StatusPill, Textarea, toast } from "../../../lib/ui";
import { Icon } from "../../../lib/icons";

type MediaAsset = {
  id: string;
  page_id: string | null;
  kind: string;
  status: string;
  provider: string;
  prompt: string | null;
  storage_key: string | null;
  url: string | null;
  content_type: string;
  size_bytes: number | null;
  width: number | null;
  height: number | null;
  error_message: string | null;
  created_at: string;
};

type MediaList = { total: number; limit: number; offset: number; items: MediaAsset[] };

function formatSize(bytes: number | null): string {
  if (!bytes) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** Authed <img> — media files require a Bearer token, so fetch to a blob URL. */
function MediaThumb({ asset }: { asset: MediaAsset }) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!asset.url || asset.status !== "ready") {
      setFailed(true);
      return;
    }
    const tokens = getTokens();
    if (!tokens) {
      setFailed(true);
      return;
    }
    let cancelled = false;
    let objectUrl: string | null = null;
    (async () => {
      try {
        const res = await fetch(`${apiBase()}/${asset.url}`, {
          headers: { Authorization: `Bearer ${tokens.access_token}` },
        });
        if (!res.ok) throw new Error(String(res.status));
        const blob = await res.blob();
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setSrc(objectUrl);
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [asset.url, asset.status]);

  const isImage = asset.content_type.startsWith("image/");
  return (
    <div className="relative aspect-video overflow-hidden rounded-lg bg-surface2">
      {src && isImage ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt={asset.prompt || "Media asset"} className="h-full w-full object-cover" loading="lazy" />
      ) : src && !isImage ? (
        <video src={src} controls preload="metadata" className="h-full w-full object-contain" />
      ) : failed ? (
        <div className="flex h-full items-center justify-center text-faint">
          {asset.status === "ready" ? <Icon.File className="h-8 w-8" /> : <Icon.Alert className="h-8 w-8" />}
        </div>
      ) : (
        <div className="sp-skeleton h-full w-full" />
      )}
      <div className="absolute right-2 top-2">
        <StatusPill value={asset.status} />
      </div>
    </div>
  );
}

function MediaCard({ asset }: { asset: MediaAsset }) {
  return (
    <Card className="overflow-hidden">
      <MediaThumb asset={asset} />
      <div className="p-3.5">
        <div className="flex items-center gap-2">
          <span className="rounded-md bg-surface2 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-muted">
            {asset.kind}
          </span>
          <span className="text-[11px] text-faint">{formatSize(asset.size_bytes)}</span>
        </div>
        {asset.prompt && (
          <p className="mt-2 line-clamp-2 min-h-[2rem] text-xs leading-relaxed text-muted" title={asset.prompt}>
            {asset.prompt}
          </p>
        )}
        {asset.error_message && <p className="mt-2 text-xs text-danger">{asset.error_message}</p>}
        <p className="mt-1.5 text-[11px] text-faint">
          {asset.width ? `${asset.width}×${asset.height} · ` : ""}
          {formatRelative(asset.created_at)}
        </p>
      </div>
    </Card>
  );
}

function GenerateModal({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: () => void }) {
  const [prompt, setPrompt] = useState("");
  const [n, setN] = useState("1");
  const [size, setSize] = useState("1024x1024");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!open) return null;
  return (
    <Modal open={open} onClose={onClose} title="Generate image with AI">
      <div className="space-y-3.5">
        <Field label="Prompt" required hint="Describe the image you want (3–1000 characters)">
          <Textarea rows={3} value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="A cozy coffee shop interior, warm light, photorealistic" />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Size">
            <Select value={size} onChange={(e) => setSize(e.target.value)}>
              <option value="1024x1024">Square (1024×1024)</option>
              <option value="1024x1536">Portrait (1024×1536)</option>
              <option value="1536x1024">Landscape (1536×1024)</option>
            </Select>
          </Field>
          <Field label="Count">
            <Select value={n} onChange={(e) => setN(e.target.value)}>
              <option value="1">1 image</option>
              <option value="2">2 images</option>
              <option value="3">3 images</option>
              <option value="4">4 images</option>
            </Select>
          </Field>
        </div>
        {error && <ErrorNote message={error} />}
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            disabled={busy || prompt.trim().length < 3}
            onClick={async () => {
              setBusy(true);
              setError(null);
              try {
                await api("/media/generate", {
                  method: "POST",
                  body: { prompt: prompt.trim(), size, n: Number(n) },
                });
                toast("Image generated");
                onClose();
                onCreated();
              } catch (e) {
                const err = e as ApiErrType;
                setError(err.detail || "Generation failed");
              } finally {
                setBusy(false);
              }
            }}
          >
            {busy ? "Generating…" : "Generate"}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function MediaLibrary() {
  const [data, setData] = useState<MediaList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [genOpen, setGenOpen] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);

  const load = useCallback(async () => {
    try {
      setError(null);
      const res = await api<MediaList>("/media?limit=60");
      setData(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load media");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const onUpload = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    setUploading(true);
    let ok = 0;
    let fail = 0;
    for (const file of Array.from(files)) {
      try {
        await apiUpload("/media/upload", file);
        ok++;
      } catch {
        fail++;
      }
    }
    setUploading(false);
    if (fileRef.current) fileRef.current.value = "";
    if (ok) toast(`Uploaded ${ok} file${ok > 1 ? "s" : ""}`);
    if (fail) toast(`${fail} upload${fail > 1 ? "s" : ""} failed`, "error");
    load();
  };

  return (
    <Page
      active="media"
      title="Media Library"
      subtitle="Generated and uploaded assets, ready to attach to posts"
      actions={
        <>
          <input ref={fileRef} type="file" accept="image/*,video/*" multiple hidden onChange={(e) => onUpload(e.target.files)} />
          <Button variant="secondary" disabled={uploading} onClick={() => fileRef.current?.click()}>
            <Icon.Plus className="h-4 w-4" />
            {uploading ? "Uploading…" : "Upload"}
          </Button>
          <Button onClick={() => setGenOpen(true)}>
            <Icon.Sparkles className="h-4 w-4" />
            Generate with AI
          </Button>
        </>
      }
    >
      <ErrorNote message={error} />
      {!data && !error && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Card>
            <div className="p-3.5">
              <div className="sp-skeleton mb-3 aspect-video rounded-lg" />
              <div className="sp-skeleton h-4 w-3/4" />
            </div>
          </Card>
          <Card>
            <div className="p-3.5">
              <div className="sp-skeleton mb-3 aspect-video rounded-lg" />
              <div className="sp-skeleton h-4 w-2/3" />
            </div>
          </Card>
        </div>
      )}
      {data && data.items.length === 0 && !error && (
        <Card>
          <EmptyState
            icon={<Icon.Image className="h-5 w-5" />}
            title="No media yet"
            description="Upload images or videos, or generate on-brand visuals from a text prompt."
            action={<Button onClick={() => setGenOpen(true)}>Generate your first image</Button>}
          />
        </Card>
      )}
      {data && data.items.length > 0 && (
        <>
          <p className="mb-3 text-xs text-faint">
            {data.total} asset{data.total === 1 ? "" : "s"} in library
          </p>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {data.items.map((asset) => (
              <MediaCard key={asset.id} asset={asset} />
            ))}
          </div>
        </>
      )}
      <GenerateModal open={genOpen} onClose={() => setGenOpen(false)} onCreated={load} />
    </Page>
  );
}

export default function MediaLibraryPage() {
  return <MediaLibrary />;
}

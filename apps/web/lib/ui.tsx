"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type React from "react";
import { api, ApiError, getOrgId, isLoggedIn, logout, me, setOrgId, type MeResponse } from "./api";
import { Icon } from "./icons";

/* ============================================================
   Theme
   ============================================================ */

export type Theme = "light" | "dark";
const THEME_KEY = "sp_theme";

export function applyTheme(theme: Theme) {
  document.documentElement.classList.toggle("dark", theme === "dark");
  try {
    localStorage.setItem(THEME_KEY, theme);
  } catch {
    /* ignore */
  }
}

export function initTheme(): Theme {
  try {
    const saved = localStorage.getItem(THEME_KEY) as Theme | null;
    if (saved === "dark" || saved === "light") {
      document.documentElement.classList.toggle("dark", saved === "dark");
      return saved;
    }
  } catch {
    /* ignore */
  }
  return "light";
}

export function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>("light");
  useEffect(() => {
    setTheme(initTheme());
  }, []);
  return (
    <button
      type="button"
      aria-label="Toggle dark mode"
      title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
      onClick={() => {
        const next: Theme = theme === "dark" ? "light" : "dark";
        applyTheme(next);
        setTheme(next);
      }}
      className="flex h-9 w-9 items-center justify-center rounded-md border border-line text-muted transition-colors hover:bg-surface2 hover:text-fg"
    >
      {theme === "dark" ? <Icon.Sun className="h-4 w-4" /> : <Icon.Moon className="h-4 w-4" />}
    </button>
  );
}

/* ============================================================
   Primitives
   ============================================================ */

type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";

export function Button({
  children,
  variant = "primary",
  size = "md",
  className = "",
  disabled,
  type = "button",
  onClick,
  title,
}: {
  children: React.ReactNode;
  variant?: ButtonVariant;
  size?: "sm" | "md" | "lg";
  className?: string;
  disabled?: boolean;
  type?: "button" | "submit";
  onClick?: () => void;
  title?: string;
}) {
  const base =
    "inline-flex items-center justify-center gap-1.5 rounded-md font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50";
  const sizes = { sm: "px-2.5 py-1.5 text-xs", md: "px-3.5 py-2 text-sm", lg: "px-5 py-2.5 text-sm" };
  const variants: Record<ButtonVariant, string> = {
    primary: "bg-primary text-primaryfg hover:bg-primary-strong shadow-subtle",
    secondary: "border border-line bg-surface text-fg hover:bg-surface2",
    ghost: "text-muted hover:bg-surface2 hover:text-fg",
    danger: "border border-danger/30 bg-dangersoft text-danger hover:bg-danger/10",
  };
  return (
    <button type={type} disabled={disabled} onClick={onClick} title={title} className={`${base} ${sizes[size]} ${variants[variant]} ${className}`}>
      {children}
    </button>
  );
}

export function Badge({
  children,
  tone = "neutral",
  className = "",
}: {
  children: React.ReactNode;
  tone?: "neutral" | "success" | "warning" | "danger" | "info" | "primary";
  className?: string;
}) {
  const tones = {
    neutral: "bg-surface2 text-muted",
    success: "bg-successsoft text-success",
    warning: "bg-warningsoft text-warning",
    danger: "bg-dangersoft text-danger",
    info: "bg-primarysoft text-primary",
    primary: "bg-primary text-primaryfg",
  };
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${tones[tone]} ${className}`}>
      {children}
    </span>
  );
}

export const Input = ({ className = "", ...rest }: React.InputHTMLAttributes<HTMLInputElement>) => (
  <input
    {...rest}
    className={`w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-fg placeholder:text-faint transition-colors focus:border-primary focus:outline-none focus:ring-2 focus:ring-ringc/20 disabled:opacity-60 ${className}`}
  />
);

export const Textarea = ({ className = "", ...rest }: React.TextareaHTMLAttributes<HTMLTextAreaElement>) => (
  <textarea
    {...rest}
    className={`w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-fg placeholder:text-faint transition-colors focus:border-primary focus:outline-none focus:ring-2 focus:ring-ringc/20 ${className}`}
  />
);

export const Select = ({ className = "", children, ...rest }: React.SelectHTMLAttributes<HTMLSelectElement>) => (
  <select
    {...rest}
    className={`w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-fg transition-colors focus:border-primary focus:outline-none focus:ring-2 focus:ring-ringc/20 disabled:opacity-60 ${className}`}
  >
    {children}
  </select>
);

export function Field({
  label,
  hint,
  error,
  required,
  children,
}: {
  label: string;
  hint?: string;
  error?: string | null;
  required?: boolean;
  children: React.ReactNode;
}) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-xs font-medium text-muted">
        {label}
        {required && <span className="ml-0.5 text-danger">*</span>}
      </span>
      {children}
      {hint && !error && <span className="mt-1 block text-[11px] text-faint">{hint}</span>}
      {error && <span className="mt-1 block text-[11px] text-danger">{error}</span>}
    </label>
  );
}

export function Card({
  children,
  className = "",
  as: _as,
}: {
  children: React.ReactNode;
  className?: string;
  as?: string;
}) {
  return (
    <div className={`rounded-xl border border-line bg-surface shadow-card ${className}`}>
      {children}
    </div>
  );
}

export function CardHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: React.ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-3 border-b border-line px-5 py-3.5">
      <div>
        <h2 className="text-sm font-semibold text-fg">{title}</h2>
        {subtitle && <p className="mt-0.5 text-xs text-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}

export function SectionTitle({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return (
    <h3 className={`text-xs font-semibold uppercase tracking-wider text-faint ${className}`}>{children}</h3>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: React.ReactNode;
  title: string;
  description?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      {icon && <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-surface2 text-muted">{icon}</div>}
      <p className="text-sm font-semibold text-fg">{title}</p>
      {description && <p className="mt-1 max-w-sm text-xs leading-relaxed text-muted">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Skeleton({ className = "h-4 w-full" }: { className?: string }) {
  return <div className={`sp-skeleton rounded-md ${className}`} />;
}

export function LoadingBlock({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-2.5 p-5">
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className={i === rows - 1 ? "h-4 w-2/3" : "h-4 w-full"} />
      ))}
    </div>
  );
}

/* ============================================================
   Modal
   ============================================================ */

export function Modal({
  open,
  onClose,
  title,
  children,
  wide,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    ref.current?.focus();
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="sp-backdrop fixed inset-0 z-50 flex items-center justify-center bg-fg/40 p-4" role="dialog" aria-modal="true" aria-label={title} onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} tabIndex={-1} className={`sp-dialog max-h-[90vh] w-full overflow-y-auto rounded-xl border border-line bg-surface shadow-card ${wide ? "max-w-2xl" : "max-w-md"}`}>
        <div className="flex items-center justify-between border-b border-line px-5 py-3.5">
          <h2 className="text-sm font-semibold text-fg">{title}</h2>
          <button onClick={onClose} aria-label="Close dialog" className="rounded-md p-1 text-muted hover:bg-surface2 hover:text-fg">
            <Icon.Close className="h-4 w-4" />
          </button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

export function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  title,
  message,
  confirmLabel = "Confirm",
  danger,
  busy,
}: {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  title: string;
  message: string;
  confirmLabel?: string;
  danger?: boolean;
  busy?: boolean;
}) {
  return (
    <Modal open={open} onClose={onClose} title={title}>
      <p className="text-sm leading-relaxed text-muted">{message}</p>
      <div className="mt-5 flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>
          Cancel
        </Button>
        <Button
          variant={danger ? "danger" : "primary"}
          disabled={busy}
          onClick={() => {
            onConfirm();
          }}
        >
          {busy ? "Working…" : confirmLabel}
        </Button>
      </div>
    </Modal>
  );
}

/* ============================================================
   Toasts (global, via window events — no provider needed)
   ============================================================ */

export type ToastKind = "success" | "error" | "info";
export function toast(message: string, kind: ToastKind = "success") {
  try {
    window.dispatchEvent(new CustomEvent("sp:toast", { detail: { message, kind } }));
  } catch {
    /* ignore */
  }
}

export function ToastStack() {
  const [items, setItems] = useState<{ id: number; message: string; kind: ToastKind }[]>([]);
  useEffect(() => {
    const onToast = (e: Event) => {
      const { message, kind } = (e as CustomEvent).detail as { message: string; kind: ToastKind };
      const id = Date.now() + Math.random();
      setItems((prev) => [...prev, { id, message, kind }]);
      window.setTimeout(() => setItems((prev) => prev.filter((t) => t.id !== id)), 4200);
    };
    window.addEventListener("sp:toast", onToast);
    return () => window.removeEventListener("sp:toast", onToast);
  }, []);
  return (
    <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex flex-col gap-2">
      {items.map((t) => (
        <div
          key={t.id}
          role="status"
          className={`sp-toast pointer-events-auto flex items-center gap-2.5 rounded-lg border px-4 py-2.5 text-sm shadow-card ${
            t.kind === "error"
              ? "border-danger/30 bg-dangersoft text-danger"
              : t.kind === "info"
              ? "border-line bg-surface text-fg"
              : "border-success/30 bg-successsoft text-success"
          }`}
        >
          {t.kind === "success" && <Icon.Check className="h-4 w-4" />}
          {t.kind === "error" && <Icon.Alert className="h-4 w-4" />}
          {t.kind === "info" && <Icon.Sparkles className="h-4 w-4" />}
          <span className="max-w-xs">{t.message}</span>
        </div>
      ))}
    </div>
  );
}

/* ============================================================
   Status + feedback
   ============================================================ */

const STATUS_TONES: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = {
  published: "success",
  approved: "info",
  active: "success",
  connected: "success",
  ready: "success",
  won: "success",
  approved_launched: "success",
  scheduled: "info",
  queued: "info",
  pending_approval: "warning",
  awaiting_manual_creation: "warning",
  changes_requested: "warning",
  contacted: "warning",
  paused: "warning",
  failed: "danger",
  rejected: "danger",
  expired: "danger",
  lost: "neutral",
  draft: "neutral",
};

export function StatusPill({ value }: { value: string }) {
  const tone = STATUS_TONES[value] ?? "neutral";
  return (
    <Badge tone={tone}>
      <span className="font-medium">{value.replace(/_/g, " ")}</span>
    </Badge>
  );
}

export function ErrorNote({ message }: { message: string | null }) {
  if (!message) return null;
  const isWarn = /not configured|awaiting credentials|not set on the server|unavailable/i.test(message);
  return (
    <div
      role="alert"
      className={`my-3 flex items-start gap-2.5 rounded-lg border px-4 py-3 text-sm ${
        isWarn ? "border-warning/30 bg-warningsoft text-warning" : "border-danger/30 bg-dangersoft text-danger"
      }`}
    >
      <Icon.Alert className="mt-0.5 h-4 w-4 shrink-0" />
      <span className="leading-relaxed">{message}</span>
    </div>
  );
}

export function Spinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="my-6 flex items-center gap-2.5 text-sm text-muted">
      <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-line border-t-primary" />
      {label}
    </div>
  );
}

/* ============================================================
   Data display
   ============================================================ */

export function StatCard({
  label,
  value,
  sub,
  icon,
  accent = "primary",
  href,
}: {
  label: string;
  value: React.ReactNode;
  sub?: string;
  icon?: React.ReactNode;
  accent?: "primary" | "success" | "warning" | "danger" | "neutral";
  href?: string;
}) {
  const accents = {
    primary: "bg-primarysoft text-primary",
    success: "bg-successsoft text-success",
    warning: "bg-warningsoft text-warning",
    danger: "bg-dangersoft text-danger",
    neutral: "bg-surface2 text-muted",
  };
  const inner = (
    <div className="flex items-start justify-between">
      <div className="min-w-0">
        <p className="truncate text-xs font-medium text-muted">{label}</p>
        <p className="mt-1 text-2xl font-semibold tracking-tight text-fg">{value}</p>
        {sub && <p className="mt-1 truncate text-[11px] text-faint">{sub}</p>}
      </div>
      {icon && <div className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${accents[accent]}`}>{icon}</div>}
    </div>
  );
  if (href) {
    return (
      <a href={href} className="block rounded-xl border border-line bg-surface p-4 shadow-card transition-colors hover:border-primary/40">
        {inner}
      </a>
    );
  }
  return <Card className="p-4">{inner}</Card>;
}

/** Lightweight SVG line/area chart for trends (real data in, no chart lib). */
export function TrendChart({
  data,
  height = 140,
  format,
  area = true,
}: {
  data: { label: string; value: number }[];
  height?: number;
  format?: (v: number) => string;
  area?: boolean;
}) {
  if (data.length === 0) {
    return (
      <div className="flex h-36 items-center justify-center text-xs text-faint">No data points yet</div>
    );
  }
  const w = 100;
  const max = Math.max(...data.map((d) => d.value), 1);
  const min = Math.min(...data.map((d) => d.value), 0);
  const span = max - min || 1;
  const pts = data.map((d, i) => {
    const x = data.length === 1 ? w / 2 : (i / (data.length - 1)) * w;
    const y = 100 - ((d.value - min) / span) * 88 - 6;
    return { x, y, ...d };
  });
  const path = pts.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(2)},${p.y.toFixed(2)}`).join(" ");
  const areaPath = area ? `${path} L${pts[pts.length - 1].x.toFixed(2)},100 L${pts[0].x.toFixed(2)},100 Z` : null;
  return (
    <div>
      <svg viewBox={`0 0 ${w} 100`} preserveAspectRatio="none" style={{ height }} className="w-full">
        {areaPath && <path d={areaPath} fill="rgb(var(--sp-primary) / 0.10)" />}
        <path d={path} fill="none" stroke="rgb(var(--sp-primary))" strokeWidth="1.6" vectorEffect="non-scaling-stroke" />
        {pts.length <= 40 &&
          pts.map((p, i) => (
            <circle key={i} cx={p.x} cy={p.y} r="1.4" fill="rgb(var(--sp-primary))" vectorEffect="non-scaling-stroke">
              <title>{`${p.label}: ${format ? format(p.value) : p.value}`}</title>
            </circle>
          ))}
      </svg>
      <div className="mt-1 flex justify-between text-[10px] text-faint">
        <span>{pts[0]?.label}</span>
        <span>{pts[pts.length - 1]?.label}</span>
      </div>
    </div>
  );
}

/** Simple horizontal bar list (e.g., top posts, per-area comparison). */
export function BarList({
  items,
  format,
}: {
  items: { label: string; value: number; hint?: string }[];
  format?: (v: number) => string;
}) {
  const max = Math.max(...items.map((i) => i.value), 1);
  return (
    <div className="space-y-2.5">
      {items.map((item) => (
        <div key={item.label}>
          <div className="mb-1 flex items-baseline justify-between gap-2">
            <span className="truncate text-xs font-medium text-fg">{item.label}</span>
            <span className="shrink-0 text-xs text-muted">
              {format ? format(item.value) : item.value}
              {item.hint && <span className="ml-1.5 text-faint">{item.hint}</span>}
            </span>
          </div>
          <div className="h-1.5 overflow-hidden rounded-full bg-surface2">
            <div className="h-full rounded-full bg-primary/70" style={{ width: `${(item.value / max) * 100}%` }} />
          </div>
        </div>
      ))}
    </div>
  );
}

export function Tabs({
  tabs,
  active,
  onChange,
}: {
  tabs: { key: string; label: string }[];
  active: string;
  onChange: (key: string) => void;
}) {
  return (
    <div className="flex gap-1 overflow-x-auto rounded-lg border border-line bg-surface p-1" role="tablist">
      {tabs.map((t) => (
        <button
          key={t.key}
          role="tab"
          aria-selected={active === t.key}
          onClick={() => onChange(t.key)}
          className={`whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
            active === t.key ? "bg-surface2 text-fg shadow-subtle" : "text-muted hover:text-fg"
          }`}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function Table({ head, children, className = "" }: { head: string[]; children: React.ReactNode; className?: string }) {
  return (
    <div className={`overflow-x-auto ${className}`}>
      <table className="w-full min-w-[480px] text-left text-sm">
        <thead>
          <tr className="border-b border-line">
            {head.map((h) => (
              <th key={h} className="px-4 py-2.5 text-xs font-medium uppercase tracking-wide text-faint">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">{children}</tbody>
      </table>
    </div>
  );
}

export function Tooltip({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <span className="group relative inline-flex">
      {children}
      <span className="pointer-events-none absolute bottom-full left-1/2 z-20 mb-1.5 hidden -translate-x-1/2 whitespace-nowrap rounded-md border border-line bg-surface px-2.5 py-1.5 text-[11px] font-medium text-fg shadow-card group-hover:block">
        {label}
      </span>
    </span>
  );
}

/* ============================================================
   Auth guard
   ============================================================ */

export function useAuthGuard(): MeResponse | null {
  const [user, setUser] = useState<MeResponse | null>(null);
  const [done, setDone] = useState(false);
  useEffect(() => {
    (async () => {
      if (!isLoggedIn()) {
        window.location.href = "/login";
        return;
      }
      try {
        const profile = await me();
        if (!getOrgId()) {
          const active = profile.memberships.find((m) => m.is_active);
          if (active) setOrgId(active.organization_id);
        }
        setUser(profile);
        setDone(true);
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          window.location.href = "/login";
          return;
        }
        setUser(null);
        setDone(true);
      }
    })();
  }, []);
  if (!done) return null;
  return user;
}

/* ============================================================
   Navigation definition (only modules with real backend support)
   ============================================================ */

export type NavItem = {
  label: string;
  href: string;
  key: string;
  icon: React.ComponentType<{ className?: string }>;
};
export type NavGroup = { section: string; items: NavItem[] };

export const NAV_GROUPS: NavGroup[] = [
  {
    section: "Overview",
    items: [{ label: "Dashboard", href: "/workspace", key: "dashboard", icon: Icon.Dashboard }],
  },
  {
    section: "Content",
    items: [
      { label: "Content Planner", href: "/workspace/planner", key: "planner", icon: Icon.Calendar },
      { label: "AI Content Studio", href: "/workspace/studio", key: "studio", icon: Icon.Sparkles },
      { label: "Approvals", href: "/workspace/approvals", key: "approvals", icon: Icon.Check },
      { label: "Publishing", href: "/workspace/publishing", key: "publishing", icon: Icon.Send },
      { label: "Media Library", href: "/workspace/media", key: "media", icon: Icon.Image },
    ],
  },
  {
    section: "Accounts",
    items: [
      { label: "Social Accounts", href: "/workspace/pages", key: "pages", icon: Icon.Accounts },
    ],
  },
  {
    section: "Engagement",
    items: [
      { label: "Inbox", href: "/workspace/inbox", key: "inbox", icon: Icon.Inbox },
      { label: "Local Leads", href: "/workspace/leads", key: "leads", icon: Icon.Users },
    ],
  },
  {
    section: "Hyperlocal",
    items: [
      { label: "Target Areas", href: "/workspace/areas", key: "areas", icon: Icon.MapPin },
      { label: "Location Profiles", href: "/workspace/locations", key: "locations", icon: Icon.MapPin },
      { label: "Hyperlocal Campaigns", href: "/workspace/campaigns", key: "campaigns", icon: Icon.Layers },
      { label: "Meta Ads", href: "/workspace/ads", key: "ads", icon: Icon.Megaphone },
      { label: "Geo Performance", href: "/workspace/performance", key: "performance", icon: Icon.Chart },
      { label: "Recommendations", href: "/workspace/recommendations", key: "recommendations", icon: Icon.Sparkles },
    ],
  },
  {
    section: "Analytics",
    items: [{ label: "Analytics", href: "/workspace/analytics", key: "analytics", icon: Icon.Chart }],
  },
  {
    section: "Workspace",
    items: [{ label: "Settings", href: "/workspace/settings", key: "settings", icon: Icon.Settings }],
  },
];

/* ============================================================
   App shell
   ============================================================ */

const SIDEBAR_KEY = "sp_sidebar_collapsed";

export function AppShell({
  active,
  user,
  children,
}: {
  active: string;
  user: MeResponse | null;
  children: React.ReactNode;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [currentOrgId, setCurrentOrgId] = useState<string | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const memberships = user?.memberships.filter((m) => m.is_active) ?? [];

  useEffect(() => {
    setCollapsed(localStorage.getItem(SIDEBAR_KEY) === "1");
    setCurrentOrgId(getOrgId());
  }, []);

  useEffect(() => {
    localStorage.setItem(SIDEBAR_KEY, collapsed ? "1" : "0");
  }, [collapsed]);

  const toggleCollapsed = useCallback(() => setCollapsed((c) => !c), []);

  const sidebar = (
    <div className="flex h-full flex-col">
      <div className={`flex items-center gap-2.5 border-b border-line px-4 py-4 ${collapsed ? "justify-center px-2" : ""}`}>
        <a href="/workspace" className="flex items-center gap-2.5 overflow-hidden" title="SocialPilot AI">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 text-sm font-bold text-white">
            SP
          </span>
          {!collapsed && <span className="whitespace-nowrap text-[15px] font-semibold tracking-tight text-fg">SocialPilot AI</span>}
        </a>
      </div>

      {!collapsed && memberships.length > 0 && (
        <div className="border-b border-line px-3 py-3">
          <label className="mb-1 block px-1 text-[10px] font-semibold uppercase tracking-widest text-faint">
            Workspace
          </label>
          <select
            aria-label="Switch workspace"
            className="w-full rounded-md border border-line bg-surface px-2 py-1.5 text-sm text-fg"
            value={currentOrgId ?? ""}
            onChange={(e) => {
              setOrgId(e.target.value || null);
              setCurrentOrgId(e.target.value || null);
              window.location.reload();
            }}
          >
            {memberships.map((m) => (
              <option key={m.organization_id} value={m.organization_id}>
                {m.organization_name}
              </option>
            ))}
          </select>
        </div>
      )}

      <nav className="flex-1 overflow-y-auto px-2 pb-4 pt-2" aria-label="Main navigation">
        {NAV_GROUPS.map((group) => (
          <div key={group.section} className="mb-1.5">
            {!collapsed && (
              <p className="px-3 pb-1 pt-2.5 text-[10px] font-semibold uppercase tracking-widest text-faint">
                {group.section}
              </p>
            )}
            {collapsed && <div className="mx-3 my-2 border-t border-line" />}
            {group.items.map((item) => {
              const isActive = active === item.key;
              return (
                <a
                  key={item.key}
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                  title={collapsed ? item.label : undefined}
                  className={`mb-0.5 flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors ${
                    isActive
                      ? "bg-primarysoft font-medium text-primary"
                      : "text-muted hover:bg-surface2 hover:text-fg"
                  } ${collapsed ? "justify-center px-2" : ""}`}
                >
                  <item.icon className={`h-4 w-4 shrink-0 ${isActive ? "text-primary" : ""}`} />
                  {!collapsed && <span className="truncate">{item.label}</span>}
                </a>
              );
            })}
          </div>
        ))}
      </nav>

      <div className={`border-t border-line ${collapsed ? "px-2 py-3" : "px-3 py-3"}`}>
        {collapsed ? (
          <div className="flex flex-col items-center gap-2">
            <ThemeToggle />
            <button
              aria-label="Log out"
              title="Log out"
              onClick={async () => {
                await logout();
                window.location.href = "/login";
              }}
              className="flex h-9 w-9 items-center justify-center rounded-md border border-line text-muted hover:bg-surface2 hover:text-fg"
            >
              <Icon.LogOut className="h-4 w-4" />
            </button>
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between px-1">
              <span className="truncate text-xs text-muted">{user?.user.email}</span>
              <ThemeToggle />
            </div>
            <button
              onClick={async () => {
                await logout();
                window.location.href = "/login";
              }}
              className="mt-2.5 flex w-full items-center gap-2 rounded-md border border-line px-3 py-1.5 text-xs font-medium text-muted transition-colors hover:bg-surface2 hover:text-fg"
            >
              <Icon.LogOut className="h-3.5 w-3.5" />
              Log out
            </button>
          </>
        )}
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-bg">
      {/* Desktop sidebar */}
      <aside
        className={`sticky top-0 hidden h-screen shrink-0 border-r border-line bg-surface transition-all duration-200 lg:block ${
          collapsed ? "w-16" : "w-60"
        }`}
      >
        {sidebar}
        <button
          onClick={toggleCollapsed}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className="absolute -right-3 top-20 z-10 flex h-6 w-6 items-center justify-center rounded-full border border-line bg-surface text-muted shadow-subtle hover:text-fg"
        >
          <Icon.ChevronRight className={`h-3.5 w-3.5 transition-transform ${collapsed ? "rotate-180" : ""}`} />
        </button>
      </aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div className="sp-backdrop absolute inset-0 bg-fg/40" onClick={() => setMobileOpen(false)} />
          <aside className="absolute left-0 top-0 h-full w-64 border-r border-line bg-surface shadow-card">
            {sidebar}
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Topbar */}
        <header className="sticky top-0 z-40 flex h-14 items-center gap-3 border-b border-line bg-surface/80 px-4 backdrop-blur lg:hidden">
          <button
            onClick={() => setMobileOpen(true)}
            aria-label="Open navigation"
            className="flex h-9 w-9 items-center justify-center rounded-md border border-line text-muted hover:bg-surface2 hover:text-fg"
          >
            <Icon.Menu className="h-5 w-5" />
          </button>
          <a href="/workspace" className="flex items-center gap-2">
            <span className="flex h-7 w-7 items-center justify-center rounded-md bg-gradient-to-br from-indigo-500 to-violet-600 text-xs font-bold text-white">
              SP
            </span>
            <span className="text-sm font-semibold text-fg">SocialPilot AI</span>
          </a>
          <div className="ml-auto flex items-center gap-2">
            <ThemeToggle />
            <div className="relative">
              <button
                onClick={() => setMenuOpen((o) => !o)}
                aria-label="Account menu"
                className="flex h-9 w-9 items-center justify-center rounded-full bg-primarysoft text-xs font-semibold text-primary"
              >
                {(user?.user.email ?? "?").slice(0, 2).toUpperCase()}
              </button>
              {menuOpen && (
                <div className="absolute right-0 top-11 w-48 rounded-lg border border-line bg-surface py-1.5 shadow-card">
                  <p className="truncate px-3 pb-1.5 text-xs text-muted">{user?.user.email}</p>
                  <button
                    onClick={async () => {
                      await logout();
                      window.location.href = "/login";
                    }}
                    className="flex w-full items-center gap-2 px-3 py-2 text-sm text-fg hover:bg-surface2"
                  >
                    <Icon.LogOut className="h-4 w-4" />
                    Log out
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="min-w-0 flex-1 px-4 py-5 sm:px-6 lg:px-8 lg:py-7">{children}</main>
      </div>
      <ToastStack />
    </div>
  );
}

export function PageHeader({ title, children, subtitle }: { title: string; children?: React.ReactNode; subtitle?: string }) {
  return (
    <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-fg sm:text-2xl">{title}</h1>
        {subtitle && <p className="mt-0.5 text-sm text-muted">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap gap-2">{children}</div>
    </div>
  );
}

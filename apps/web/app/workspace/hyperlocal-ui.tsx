"use client";

export function StatCard({
  label,
  value,
  accent = "slate",
  sub,
}: {
  label: string;
  value: string | number;
  accent?: "slate" | "blue" | "emerald" | "amber" | "violet";
  sub?: string | null;
}) {
  const accents: Record<string, string> = {
    slate: "from-slate-50 to-white border-slate-200",
    blue: "from-blue-50 to-white border-blue-200",
    emerald: "from-emerald-50 to-white border-emerald-200",
    amber: "from-amber-50 to-white border-amber-200",
    violet: "from-violet-50 to-white border-violet-200",
  };
  return (
    <div className={`rounded-xl border bg-gradient-to-b p-4 shadow-sm ${accents[accent]}`}>
      <p className="text-[11px] font-semibold uppercase tracking-widest text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-bold text-slate-900">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-slate-500">{sub}</p>}
    </div>
  );
}

export function SourceBadge({ source }: { source: string }) {
  const map: Record<string, string> = {
    verified: "bg-emerald-100 text-emerald-800",
    aggregated: "bg-sky-100 text-sky-800",
    estimate: "bg-amber-100 text-amber-800",
    user_entered: "bg-slate-100 text-slate-700",
    unavailable: "bg-slate-100 text-slate-500",
  };
  return (
    <span className={`inline-block rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${map[source] ?? map.unavailable}`}>
      {source.replace(/_/g, " ")}
    </span>
  );
}

export function Money({ minor, currency }: { minor: number | null; currency: string | null }) {
  if (minor === null || minor === undefined) return <span>—</span>;
  return <span>{`$${(minor / 100).toLocaleString(undefined, { maximumFractionDigits: 2 })} ${currency ?? ""}`.trim()}</span>;
}

export function AreaMap({
  profiles,
  onPick,
  selectedId,
}: {
  profiles: { id: string; name: string; label?: string; radius_km?: number | null; is_default?: boolean }[];
  onPick?: (id: string) => void;
  selectedId?: string | null;
}) {
  // Schematic radial coverage map (no real tiles; honest schematic of
  // operator-entered areas, sized by target radius).
  const colors = ["#2563eb", "#7c3aed", "#059669", "#d97706", "#dc2626", "#0891b2"];
  const cx = 160;
  const cy = 130;
  return (
    <div className="rounded-xl border border-slate-200 bg-gradient-to-b from-blue-50 to-white p-4">
      <p className="mb-1 text-[11px] font-semibold uppercase tracking-widest text-slate-500">
        Service area map (schematic)
      </p>
      <svg viewBox="0 0 340 260" className="h-56 w-full">
        <defs>
          <pattern id="grid" width="20" height="20" patternUnits="userSpaceOnUse">
            <path d="M 20 0 L 0 0 0 20" fill="none" stroke="#e2e8f0" strokeWidth="1" />
          </pattern>
        </defs>
        <rect width="340" height="260" fill="url(#grid)" />
        {profiles.slice(0, 6).map((p, i) => {
          const r = 20 + (p.radius_km ?? 10) * 3;
          const ox = (i % 3 - 1) * 60;
          const oy = Math.floor(i / 3) * 40;
          const color = colors[i % colors.length];
          const selected = selectedId === p.id;
          return (
            <g key={p.id} onClick={() => onPick?.(p.id)} className={onPick ? "cursor-pointer" : ""}>
              <circle
                cx={cx + ox}
                cy={cy + oy}
                r={r}
                fill={color}
                fillOpacity={selected ? 0.28 : 0.14}
                stroke={color}
                strokeOpacity={selected ? 1 : 0.55}
                strokeWidth={selected ? 2.5 : 1.5}
              />
              <circle cx={cx + ox} cy={cy + oy} r={4} fill={color} />
              <text x={cx + ox} y={cy + oy - r - 6} textAnchor="middle" fontSize="10" fontWeight="600" fill="#334155">
                {p.name.length > 16 ? p.name.slice(0, 15) + "…" : p.name}
              </text>
              {p.is_default && (
                <text x={cx + ox} y={cy + oy - r - 17} textAnchor="middle" fontSize="8" fill={color}>
                  default
                </text>
              )}
            </g>
          );
        })}
        {profiles.length === 0 && (
          <text x="170" y="130" textAnchor="middle" fontSize="12" fill="#94a3b8">
            No locations yet — add a location profile to see coverage
          </text>
        )}
      </svg>
      <p className="mt-1 text-[11px] text-slate-400">
        Circle size reflects the target radius you configured per location. This is a schematic of your own
        service areas — no personal location data is used.
      </p>
    </div>
  );
}

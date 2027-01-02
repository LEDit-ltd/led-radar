import { useMemo, useState } from "react";
import { motion } from "motion/react";
import { deadlineInfo } from "@/lib/deadline";
import { cn, moneyShort, titleCase } from "@/lib/format";
import type { TenderRow } from "@/data/queries";
import { useUi } from "@/store/ui";

/**
 * Deadline radar: every open tender is a blip. Distance from the centre = time left (centre = now),
 * left half = LED displays, right half = timing systems, blip size = budget.
 * Rings at 3 / 10 / 30 days are the same thresholds the urgency badges use.
 */
const SIZE = 440;
const C = SIZE / 2;
const R = 176;
const HORIZON = 45; // days on the outer ring
const rOf = (days: number) => R * Math.sqrt(Math.max(0, Math.min(days, HORIZON)) / HORIZON);
const RINGS = [3, 10, 30, HORIZON];

export function DeadlineRadar({ rows, onOpen, className }: { rows: TenderRow[]; onOpen: (r: TenderRow) => void; className?: string }) {
  const [hover, setHover] = useState<string | null>(null);
  const reduced = useUi((s) => s.reducedMotion);
  const blips = useMemo(() => {
    const place = (list: TenderRow[], side: "led" | "timing") => {
      const sorted = [...list].sort((a, b) => (a.deadline ?? "").localeCompare(b.deadline ?? ""));
      // spread each half between 200°..340° (LED, left) or 20°..160° (timing, right); 0° = up, clockwise
      const [a0, a1] = side === "led" ? [205, 335] : [25, 155];
      return sorted.map((r, i) => {
        const d = deadlineInfo(r.deadline);
        const ang = sorted.length === 1 ? (a0 + a1) / 2 : a0 + ((a1 - a0) * i) / (sorted.length - 1);
        const rad = ((ang - 90) * Math.PI) / 180;
        const dist = rOf(d.days ?? HORIZON);
        const size = 5 + Math.min(9, Math.sqrt((r.budget ?? 0) / 4000));
        return { r, d, x: C + dist * Math.cos(rad), y: C + dist * Math.sin(rad), size, side, beyond: (d.days ?? 0) > HORIZON };
      });
    };
    return [...place(rows.filter((r) => r.cat === "led"), "led"), ...place(rows.filter((r) => r.cat === "timing"), "timing")];
  }, [rows]);

  const tone = (u: string) => (u === "urgent" ? "var(--danger)" : u === "soon" ? "var(--warning)" : "var(--accent-2)");

  return (
    <div className={cn("relative", className)}>
      <svg viewBox={`-70 0 ${SIZE + 140} ${SIZE}`} className="h-full w-full overflow-visible" role="img" aria-label={`Ραντάρ προθεσμιών: ${rows.length} ανοιχτοί διαγωνισμοί. Η απόσταση από το κέντρο δείχνει τις ημέρες μέχρι τη λήξη.`}>
        <defs>
          <radialGradient id="rad-bg">
            <stop offset="0" stopColor="var(--accent)" stopOpacity="0.14" />
            <stop offset="1" stopColor="var(--accent)" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="rad-sweep" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="var(--accent-2)" stopOpacity="0" />
            <stop offset="1" stopColor="var(--accent-2)" stopOpacity="0.22" />
          </linearGradient>
        </defs>

        <circle cx={C} cy={C} r={R} fill="url(#rad-bg)" />
        {/* urgency zones */}
        <circle cx={C} cy={C} r={rOf(10)} fill="var(--warning)" opacity="0.05" />
        <circle cx={C} cy={C} r={rOf(3)} fill="var(--danger)" opacity="0.1" />
        {RINGS.map((d) => (
          <g key={d}>
            <circle cx={C} cy={C} r={rOf(d)} fill="none" stroke="var(--glass-border-strong)" strokeDasharray={d === HORIZON ? undefined : "2 4"} />
            <text x={C + 4} y={C - rOf(d) + 12} className="num" fontSize="10.5" fill="var(--text-3)">
              {d === HORIZON ? `${HORIZON}+ ημ.` : `${d} ημ.`}
            </text>
          </g>
        ))}
        <line x1={C} y1={C - R - 6} x2={C} y2={C + R + 6} stroke="var(--glass-border-strong)" />
        <text x={C - 12} y={18} textAnchor="end" fontSize="12" fontWeight="600" fill="var(--text-2)">Οθόνες LED</text>
        <text x={C + 12} y={18} fontSize="12" fontWeight="600" fill="var(--text-2)">Χρονομέτρηση</text>

        {/* one sweep on load: the only ambient motion on the page */}
        {!reduced && <motion.g
          style={{ originX: `${C}px`, originY: `${C}px` }}
          initial={{ rotate: -90, opacity: 1 }}
          animate={{ rotate: 270, opacity: 0 }}
          transition={{ duration: 2.2, ease: [0.4, 0, 0.2, 1], opacity: { delay: 1.6, duration: 0.6 } }}
        >
          <path d={`M${C},${C} L${C + R},${C} A${R},${R} 0 0,0 ${C + R * Math.cos(-0.6)},${C + R * Math.sin(-0.6)} Z`} fill="url(#rad-sweep)" />
        </motion.g>}

        <circle cx={C} cy={C} r="3.5" fill="var(--text-1)" />
        <text x={C} y={C + 18} textAnchor="middle" fontSize="10.5" fill="var(--text-3)">σήμερα</text>

        {blips.map((b, i) => {
          const on = hover === b.r.id;
          const labelRight = b.side === "timing";
          const name = titleCase(b.r.authority).replace(/^Δήμος\s+/i, "Δ. ");
          return (
            <motion.g
              key={b.r.id}
              initial={reduced ? false : { opacity: 0, scale: 0.4 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ delay: 0.5 + i * 0.12, duration: 0.35 }}
              style={{ originX: `${b.x}px`, originY: `${b.y}px` }}
              className="cursor-pointer"
              onMouseEnter={() => setHover(b.r.id)}
              onMouseLeave={() => setHover(null)}
              onClick={() => onOpen(b.r)}
              onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onOpen(b.r))}
              tabIndex={0}
              role="button"
              aria-label={`${titleCase(b.r.title)}, ${titleCase(b.r.authority)}, λήγει σε ${b.d.label}, ${moneyShort(b.r.budget)}`}
            >
              <circle cx={b.x} cy={b.y} r={b.size + 7} fill={tone(b.d.urgency)} opacity={on ? 0.22 : 0.1} />
              <circle cx={b.x} cy={b.y} r={b.size} fill={tone(b.d.urgency)} stroke="var(--bg-0)" strokeWidth="2" />
              <text x={b.x + (labelRight ? b.size + 9 : -b.size - 9)} y={b.y - 2} textAnchor={labelRight ? "start" : "end"} fontSize="11.5" fontWeight="600" fill="var(--text-1)">
                {name.length > 22 ? name.slice(0, 21) + "…" : name}
              </text>
              <text x={b.x + (labelRight ? b.size + 9 : -b.size - 9)} y={b.y + 12} textAnchor={labelRight ? "start" : "end"} fontSize="10.5" className="num" fill="var(--text-3)">
                {b.d.label} · {moneyShort(b.r.budget)}
              </text>
            </motion.g>
          );
        })}
      </svg>
    </div>
  );
}

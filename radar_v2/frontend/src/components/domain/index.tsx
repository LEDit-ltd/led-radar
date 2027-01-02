import { useMemo, useState, type ReactNode } from "react";
import {
  AlarmClock, CalendarCheck2, Copy, Download, ExternalLink, Eye, Landmark, MonitorPlay, Star, Timer, CircleCheck, CircleDashed, Hourglass, CircleOff,
  type LucideIcon,
} from "lucide-react";
import { GlassBadge, GlassButton, GlassTooltip, ICON, Meter } from "@/components/glass";
import { GlassDrawer, copy, notify } from "@/components/glass/overlays";
import { t } from "@/i18n";
import { cn, date, dateTime, money, moneyShort, titleCase, sentenceCase, companyName } from "@/lib/format";
import { deadlineInfo, URGENCY_TEXT, type Urgency } from "@/lib/deadline";
import { regionLabel } from "@/lib/regions";
import { fold } from "@/lib/text";
import { href } from "@/store/router";
import { useUi } from "@/store/ui";
import { useCompetitors, useMeta, useMunicipalities, useTenders, type TenderRow } from "@/data/queries";

/* ------------------------------------------------------------------ badges */

export function CategoryBadge({ cat, compact }: { cat: "led" | "timing"; compact?: boolean }) {
  const Icon = cat === "timing" ? Timer : MonitorPlay;
  return (
    <GlassBadge tone={cat === "timing" ? "cyan" : "accent"} icon={Icon}>
      {compact ? (cat === "timing" ? "Χρονομ." : "LED") : t(cat === "timing" ? "category.timing" : "category.led")}
    </GlassBadge>
  );
}

const URG_ICON: Record<Urgency, LucideIcon> = { urgent: AlarmClock, soon: Hourglass, ok: CalendarCheck2, closed: CircleOff, unknown: CircleDashed };
const URG_TONE = { urgent: "danger", soon: "warning", ok: "success", closed: "neutral", unknown: "neutral" } as const;

/** Countdown that never relies on colour alone: icon + words + colour. */
export function Countdown({ deadline, withLabel }: { deadline: string | null; withLabel?: boolean }) {
  const d = deadlineInfo(deadline);
  const Icon = URG_ICON[d.urgency];
  return (
    <span className={cn("num inline-flex items-center gap-1.5 whitespace-nowrap", { urgent: "text-danger", soon: "text-warning", ok: "text-text-2", closed: "text-text-3", unknown: "text-text-3" }[d.urgency])}>
      <Icon size={13} strokeWidth={2} aria-hidden />
      <span>{d.urgency === "closed" ? "Έληξε" : d.label}</span>
      {withLabel && d.urgency !== "closed" && d.urgency !== "unknown" && <span className="text-[11.5px] opacity-80">· {URGENCY_TEXT[d.urgency]}</span>}
      <span className="sr-only">{URGENCY_TEXT[d.urgency]}</span>
    </span>
  );
}

export function UrgencyBadge({ deadline }: { deadline: string | null }) {
  const d = deadlineInfo(deadline);
  return <GlassBadge tone={URG_TONE[d.urgency]} icon={URG_ICON[d.urgency]}>{URGENCY_TEXT[d.urgency]}</GlassBadge>;
}

export function StatusDot({ row }: { row: TenderRow }) {
  if (row.status === "closed") return <GlassBadge tone="neutral">Έληξε</GlassBadge>;
  if (row.isNew) return <GlassBadge tone="accent" dot>Νέος</GlassBadge>;
  if (row.unread) return <GlassBadge tone="info" dot>Μη αναγν.</GlassBadge>;
  return <GlassBadge tone="neutral" icon={Eye}>Αναγνωσμένος</GlassBadge>;
}

/* ------------------------------------------------------------------ company logo (existing assets, monogram otherwise) */

const LOGO_PX = [18, 22, 28, 34, 42, 52, 64];
export function CompanyLogo({ afm, name, size = 28, className }: { afm: string | null; name: string; size?: number; className?: string }) {
  const meta = useMeta();
  const has = !!afm && !!meta.data?.logos?.includes(afm);
  const [broken, setBroken] = useState(false);
  const px = LOGO_PX.find((p) => p >= size * Math.min(2, window.devicePixelRatio || 1)) ?? 64;
  const initials = titleCase(name).replace(/[«»"]/g, "").split(/\s+/).filter((w) => w.length > 1).slice(0, 2).map((w) => w[0]).join("");
  return (
    <span
      className={cn("grid shrink-0 place-items-center overflow-hidden rounded-md border border-line bg-white/95 text-[10px] font-semibold", className)}
      style={{ width: size, height: size }}
      aria-hidden
    >
      {has && !broken ? (
        <img src={`/radar-assets/logos/${afm}_${px}.png`} alt="" width={size - 4} height={size - 4} className="object-contain" onError={() => setBroken(true)} />
      ) : (
        <span className="grid size-full place-items-center bg-[var(--bg-3)] text-text-2" style={{ fontSize: Math.max(9, size * 0.36) }}>{initials}</span>
      )}
    </span>
  );
}

/* ------------------------------------------------------------------ sparkline (only fed with real history) */

export function Sparkline({ values, className, label, tone = "var(--accent-2)" }: { values: number[]; className?: string; label: string; tone?: string }) {
  if (values.length < 2) return null;
  const w = 120, h = 34, max = Math.max(...values, 1);
  const pts = values.map((v, i) => [(i / (values.length - 1)) * w, h - 3 - (v / max) * (h - 8)] as const);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("");
  const id = `sp-${label.length}-${values.length}`;
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className={className} role="img" aria-label={label} preserveAspectRatio="none">
      <defs>
        <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor={tone} stopOpacity="0.28" />
          <stop offset="1" stopColor={tone} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={`${line}L${w},${h}L0,${h}Z`} fill={`url(#${id})`} />
      <path d={line} fill="none" stroke={tone} strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
      <circle cx={pts.at(-1)![0]} cy={pts.at(-1)![1]} r="2.4" fill={tone} />
    </svg>
  );
}

/* ------------------------------------------------------------------ section heading inside cards */

export function Fact({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return (
    <div className={cn("min-w-0", className)}>
      <dt className="text-[11.5px] text-text-3">{label}</dt>
      <dd className="mt-0.5 text-[13px] text-text-1">{children}</dd>
    </div>
  );
}

/* ------------------------------------------------------------------ tender drawer */

function useRelated(row: TenderRow | null) {
  const tenders = useTenders();
  const comps = useCompetitors();
  const munis = useMunicipalities();
  return useMemo(() => {
    if (!row) return { same: [] as TenderRow[], awards: [] as NonNullable<typeof comps.model>["awards"], muni: null as null | { id: number; name: string } };
    const a = fold(row.authority);
    const same = tenders.rows.filter((r) => r.id !== row.id && fold(r.authority) === a).slice(0, 4);
    const awards = (comps.model?.awards ?? []).filter((w) => fold(w.org) === a).sort((x, y) => (y.date ?? "").localeCompare(x.date ?? "")).slice(0, 5);
    const m = munis.model?.rows.find((r) => fold(r.name_el) === a);
    return { same, awards, muni: m ? { id: m.id, name: m.name_el } : null };
  }, [row, tenders.rows, comps.model, munis.model]);
}

export function TenderTitle({ row }: { row: TenderRow }) {
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        <CategoryBadge cat={row.cat} />
        <StatusDot row={row} />
        {row.status === "open" && <UrgencyBadge deadline={row.deadline} />}
        {row.favourite && <GlassBadge tone="warning" icon={Star}>Αγαπημένο</GlassBadge>}
      </div>
      <h2 className="text-[17px] leading-snug font-semibold tracking-[-0.01em] text-text-1">{sentenceCase(row.title)}</h2>
      <p className="mt-1 text-[13px] text-text-2">{titleCase(row.authority)}</p>
    </div>
  );
}

export const openOriginal = (row: TenderRow) => window.open(row.url, "_blank", "noopener,noreferrer");

export function TenderActions({ row, compact }: { row: TenderRow; compact?: boolean }) {
  const toggleFav = useUi((s) => s.toggleFavourite);
  const markRead = useUi((s) => s.markRead);
  return (
    <>
      <GlassButton variant="primary" size={compact ? "sm" : "md"} icon={ExternalLink} onClick={() => openOriginal(row)}>Άνοιγμα πρωτοτύπου</GlassButton>
      <GlassTooltip label="Στο Stage B: λήψη στο Έγγραφα\LEDit Radar\Διακηρύξεις, όπως κάνει σήμερα η εφαρμογή">
        <span><GlassButton size={compact ? "sm" : "md"} icon={Download} disabled>Λήψη PDF</GlassButton></span>
      </GlassTooltip>
      <GlassButton size={compact ? "sm" : "md"} icon={Copy} onClick={() => copy(row.url, "Ο σύνδεσμος αντιγράφηκε")}>{compact ? "Σύνδεσμος" : "Αντιγραφή συνδέσμου"}</GlassButton>
      <span className="flex-1" />
      {row.unread && (
        <GlassButton variant="ghost" size={compact ? "sm" : "md"} icon={CircleCheck} onClick={() => { markRead([row.id]); notify({ tone: "success", title: "Σημειώθηκε ως αναγνωσμένος", body: "Αποθηκεύεται τοπικά σε αυτό το πρωτότυπο." }); }}>
          Αναγνωσμένος
        </GlassButton>
      )}
      <GlassButton variant="ghost" size={compact ? "sm" : "md"} icon={Star} onClick={() => toggleFav(row.id)} aria-pressed={row.favourite}>
        {row.favourite ? "Αφαίρεση" : "Αγαπημένο"}
      </GlassButton>
    </>
  );
}

export function TenderBody({ row }: { row: TenderRow }) {
  const related = useRelated(row);
  const d = deadlineInfo(row.deadline);
  return (
    <div className="space-y-5">
      <section className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-[var(--hairline)]">
        <div className="bg-[var(--glass-dense)] p-3.5">
          <div className="text-[11.5px] text-text-3">Προϋπολογισμός</div>
          <div className="num mt-1 text-[22px] font-semibold tracking-[-0.02em]">{money(row.budget)}</div>
          <div className="text-[11.5px] text-text-3">όπως δηλώνεται στην πηγή</div>
        </div>
        <div className="bg-[var(--glass-dense)] p-3.5">
          <div className="text-[11.5px] text-text-3">{row.status === "closed" ? "Έληξε" : "Απομένουν"}</div>
          <div className={cn("num mt-1 text-[22px] font-semibold tracking-[-0.02em]", row.status === "open" && d.urgency === "urgent" ? "text-danger" : row.status === "open" && d.urgency === "soon" ? "text-warning" : "")}>
            {row.status === "closed" ? date(row.deadline) : d.label}
          </div>
          <div className="num text-[11.5px] text-text-3">Προθεσμία {dateTime(row.deadline)}</div>
        </div>
      </section>

      <dl className="grid grid-cols-2 gap-x-6 gap-y-3.5">
        <Fact label={row.source === "ΚΗΜΔΗΣ" ? "ΑΔΑΜ" : "Αρ. προκήρυξης"}>
          <button className="num group inline-flex items-center gap-1.5 hover:text-accent-strong" onClick={() => copy(row.ref, "Ο κωδικός αντιγράφηκε")}>
            {row.ref} <Copy size={12} className="opacity-50 group-hover:opacity-100" aria-label="Αντιγραφή" />
          </button>
        </Fact>
        <Fact label="Πηγή">{row.source}</Fact>
        {row.republished?.length ? (
          <Fact label="Ίδιος διαγωνισμός, παλαιότερη δημοσίευση" className="col-span-2">
            {row.republished.map((r) => (
              <a key={r.id} href={r.url} target="_blank" rel="noopener noreferrer" className="num mr-3 inline-flex min-h-7 items-center gap-1 hover:text-accent-strong">
                {r.ref}<span className="text-text-3">· {date(r.published)}</span><ExternalLink size={12} aria-hidden />
              </a>
            ))}
            <span className="block text-[11.5px] text-text-3">Ίδια αρχή, τίτλος, προϋπολογισμός και προθεσμία· μετράται μία φορά.</span>
          </Fact>
        ) : null}
        <Fact label="Διαδικασία">{row.procedure ?? "—"}</Fact>
        <Fact label="Δημοσίευση"><span className="num">{date(row.published)}</span></Fact>
        <Fact label="Περιοχή (πηγή)">{titleCase(row.region) || "—"}</Fact>
        <Fact label="Περιφέρεια">
          {row.admin_region ? regionLabel(row.admin_region) : "—"}
          {row.admin_region && <span className="block text-[11.5px] text-text-3">από {row.admin_region_method === "municipality_name" ? "όνομα δήμου" : "περιφερειακή ενότητα"}</span>}
        </Fact>
        <Fact label="Πρώτη εμφάνιση στο Radar"><span className="num">{dateTime(row.first_seen)}</span></Fact>
        <Fact label="Φορέας στη βάση δήμων">
          {related.muni ? (
            <a className="inline-flex items-center gap-1 text-accent-strong hover:underline" href={href("municipality", String(related.muni.id))}>
              <Landmark size={13} aria-hidden /> Προφίλ δήμου
            </a>
          ) : (
            <span className="text-text-3">Δεν είναι δήμος της βάσης</span>
          )}
        </Fact>
      </dl>

      <section>
        <h3 className="mb-2 flex items-center justify-between text-[13px] font-semibold">
          Γιατί εμφανίστηκε
          <span className="num text-[12px] font-normal text-text-3">Συνάφεια {row.score}/100</span>
        </h3>
        <Meter value={row.score / 100} label={`Συνάφεια ${row.score} στα 100`} />
        <div className="mt-2.5 flex flex-wrap gap-1.5">
          {row.reasons.map((r) => <GlassBadge key={r} tone="neutral">{r}</GlassBadge>)}
        </div>
      </section>

      {related.awards.length > 0 && (
        <section>
          <h3 className="mb-1 text-[13px] font-semibold">Προηγούμενες αναθέσεις του φορέα</h3>
          <p className="mb-2 text-[12px] text-text-3">Από τη Διαύγεια, μόνο σχετικές με οθόνες και χρονομέτρηση</p>
          <ul className="divide-y divide-[var(--hairline)] rounded-lg border border-line">
            {related.awards.map((a) => (
              <li key={a.ada + a.company} className="flex items-center gap-3 px-3 py-2">
                <CompanyLogo afm={a.afm} name={a.company} size={24} />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[12.5px] text-text-1">{companyName(a.company)}</div>
                  <div className="truncate text-[11.5px] text-text-3">{sentenceCase(a.subject)}</div>
                </div>
                <div className="text-right">
                  <div className="num text-[12.5px]">{moneyShort(a.amount)}</div>
                  <div className="num text-[11px] text-text-3">{date(a.date)}</div>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {related.same.length > 0 && (
        <section>
          <h3 className="mb-2 text-[13px] font-semibold">Άλλοι διαγωνισμοί του ίδιου φορέα</h3>
          <ul className="space-y-1">
            {related.same.map((r) => (
              <li key={r.id}>
                <a href={href("tenders", undefined, { drawer: r.id, tab: r.status === "closed" ? "closed" : undefined })} className="flex items-center gap-2 rounded-md px-2 py-1.5 text-[12.5px] transition-ui hover:bg-[var(--row-hover)]">
                  <CategoryBadge cat={r.cat} compact />
                  <span className="min-w-0 flex-1 truncate">{sentenceCase(r.title)}</span>
                  <span className="num text-text-3">{r.ref}</span>
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

export function TenderDrawer({ row, onClose }: { row: TenderRow | null; onClose: () => void }) {
  return (
    <GlassDrawer open={!!row} onClose={onClose} width={560} title={row && <TenderTitle row={row} />} footer={row && <TenderActions row={row} />}>
      {row && <TenderBody row={row} />}
    </GlassDrawer>
  );
}

/* ------------------------------------------------------------------ page wrapper */

export function PageBody({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("scroll-area -mx-5 min-h-0 flex-1 px-5 pt-4 pb-2", className)}>{children}</div>;
}

export { ICON };

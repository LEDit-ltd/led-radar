import { useCallback, useMemo, useState, type ReactNode } from "react";
import { ArrowRight, BadgeCheck, CalendarClock, Coins, Landmark, ScanSearch, Sparkles, Map as MapIcon } from "lucide-react";
import { GlassHeader } from "@/components/shell/Header";
import { GlassBadge, GlassCard, GlassTabs, Meter } from "@/components/glass";
import { AnimatedNumber } from "@/components/glass/overlays";
import { EChart, tooltipBase, type ChartTokens } from "@/components/charts/EChart";
import { CategoryBadge, CompanyLogo, Countdown, PageBody, Sparkline, TenderDrawer } from "@/components/domain";
import { DeadlineRadar } from "@/components/domain/DeadlineRadar";
import { cn, date, dateTime, moneyShort, number, parseDate, percent, relative, titleCase, sentenceCase, companyName } from "@/lib/format";
import { deadlineInfo, SOON_DAYS } from "@/lib/deadline";
import { GEO_TO_REGION, regionLabel } from "@/lib/regions";
import { href, useRouter } from "@/store/router";
import { useCompetitors, useMeta, useMunicipalities, useTenders, type TenderRow } from "@/data/queries";
import { useIntel } from "@/data/intel";

const WEEK = 7 * 86_400_000;

function weekly(dates: (string | null | undefined)[], weeks = 12) {
  const now = Date.now();
  const out = new Array(weeks).fill(0);
  for (const s of dates) {
    const d = parseDate(s);
    if (!d) continue;
    const w = Math.floor((now - d.getTime()) / WEEK);
    if (w >= 0 && w < weeks) out[weeks - 1 - w] += 1;
  }
  return out;
}

export function Dashboard() {
  const tenders = useTenders();
  const { route, setParam } = useRouter();
  const open = useMemo(() => tenders.rows.filter((r) => r.status === "open"), [tenders.rows]);
  const drawerRow = tenders.rows.find((r) => r.id === route.params.get("drawer")) ?? null;

  const m = useMemo(() => {
    const led = open.filter((r) => r.cat === "led").length;
    const budget = open.reduce((s, r) => s + (r.budget ?? 0), 0);
    const soon = open.filter((r) => (deadlineInfo(r.deadline).days ?? 99) < SOON_DAYS).length;
    const pubs = weekly(tenders.rows.map((r) => r.published));
    return { led, timing: open.length - led, budget, soon, isNew: open.filter((r) => r.isNew).length, unread: open.filter((r) => r.unread).length, pubs };
  }, [open, tenders.rows]);
  const intel = useIntel();
  const cov = intel.data?.data.coverage;

  return (
    <>
      <GlassHeader title="Πίνακας ελέγχου" />
      <PageBody>
        <p className="-mt-2 mb-4 text-[13px] text-text-2">
          {open.length} ανοιχτοί διαγωνισμοί για οθόνες LED και χρονομέτρηση · τελευταίος έλεγχος feed {relative(tenders.updated)}
        </p>

        {/* metrics */}
        <section aria-label="Βασικά μεγέθη" className="grid grid-cols-3 gap-3 min-[1800px]:grid-cols-6">
          <Metric icon={ScanSearch} label="Ενεργοί διαγωνισμοί" value={open.length} format={number} href={href("tenders")}
            foot={<span className="flex gap-1.5"><CategoryBadge cat="led" compact /><span className="num text-text-2">{m.led}</span><span className="mx-0.5 text-text-3">·</span><CategoryBadge cat="timing" compact /><span className="num text-text-2">{m.timing}</span></span>}
            spark={<Sparkline values={m.pubs} label="Δημοσιεύσεις ανά εβδομάδα, τελευταίες 12 εβδομάδες" className="h-8 w-24" />}
            sparkNote="δημοσιεύσεις / εβδ."
          />
          <Metric icon={Sparkles} label="Νέες ευκαιρίες" value={m.isNew} format={number} href={href("tenders", undefined, { tab: "new" })}
            foot={<span className="text-text-2">εμφανίστηκαν τις τελευταίες 48 ώρες{m.unread ? ` · ${m.unread} ανοιχτοί δεν έχουν ανοιχτεί` : ""}</span>} />
          <Metric icon={Coins} label="Συνολικός προϋπολογισμός" value={m.budget} format={moneyShort} href={href("tenders")}
            foot={<span className="text-text-2">ανοιχτών διαγωνισμών, χωρίς ΦΠΑ</span>} />
          <Metric icon={CalendarClock} label="Λήγουν σε 10 ημέρες" value={m.soon} format={number} tone={m.soon ? "warning" : undefined} href={href("tenders")}
            foot={<span className="text-text-2">{m.soon ? "χρειάζονται απόφαση συμμετοχής" : "καμία προθεσμία δεν πιέζει"}</span>} />
          <Metric icon={Landmark} label="Δήμοι στο μητρώο" value={cov?.registered ?? 0} format={number} href={href("municipalities")}
            foot={<span className="text-text-2">{cov ? `αναζήτηση επαφών: ${cov.searched} από ${cov.registered} (πιλοτικό)` : "η βάση δεν βρέθηκε"}</span>} />
          <Metric icon={BadgeCheck} label="Προτεινόμενες επαφές LEDit" value={cov?.recommended ?? 0} format={number} href={href("contacts", undefined, { f: "recommended" })}
            foot={<span className="text-text-2">{cov ? `Προμήθειες ${cov.roles.PROCUREMENT}/${cov.searched} · Πρωτόκολλο ${cov.roles.PROTOCOL}/${cov.searched} δήμοι` : "—"}</span>} />
        </section>

        {/* radar + opportunities */}
        <section className="mt-3 grid grid-cols-12 gap-3">
          <GlassCard className="col-span-12 xl:col-span-5" title="Ραντάρ προθεσμιών" actions={<span className="text-[12px] text-text-3">απόσταση = ημέρες ως τη λήξη</span>} bodyClass="px-2 pb-3">
            {open.length ? (
              <DeadlineRadar rows={open} onOpen={(r) => setParam("drawer", r.id)} className="mx-auto aspect-[580/440] max-h-[440px] w-full" />
            ) : null}
            {open.length ? (
              <div className="flex justify-center pt-1"><RadarLegend /></div>
            ) : (
              <p className="px-4 py-16 text-center text-[13px] text-text-3">Δεν υπάρχουν ανοιχτοί διαγωνισμοί αυτή τη στιγμή.</p>
            )}
          </GlassCard>
          <GlassCard className="col-span-12 xl:col-span-7" title="Πρόσφατες ευκαιρίες" actions={<CardLink to={href("tenders")}>Όλοι οι διαγωνισμοί</CardLink>} bodyClass="px-2 pb-2">
            <Opportunities rows={tenders.rows} onOpen={(r) => setParam("drawer", r.id)} />
          </GlassCard>
        </section>

        {/* map, market, discovery */}
        <section className="mt-3 grid grid-cols-12 gap-3">
          <RegionMap className="col-span-12 lg:col-span-6 2xl:col-span-4" />
          <MarketShare className="col-span-12 lg:col-span-6 2xl:col-span-5" />
          <Discovery className="col-span-12 2xl:col-span-3" />
        </section>

        <section className="mt-3 grid grid-cols-12 gap-3">
          <AwardsTimeline className="col-span-12 xl:col-span-7" />
          <Activity className="col-span-12 xl:col-span-5" />
        </section>
        <p className="py-4 text-center text-[11.5px] text-text-3">
          Όρια περιφερειών: geoBoundaries (CC BY 4.0), δεδομένα EuroGeographics. Διαγωνισμοί: ΚΗΜΔΗΣ, TED. Αναθέσεις: Διαύγεια.
        </p>
      </PageBody>
      <TenderDrawer row={drawerRow} onClose={() => setParam("drawer", undefined)} />
    </>
  );
}

/* ------------------------------------------------------------------ pieces */

function Metric({ icon: Icon, label, value, format, foot, spark, sparkNote, href: to, tone }: {
  icon: typeof ScanSearch; label: string; value: number; format: (v: number) => string; foot?: ReactNode; spark?: ReactNode; sparkNote?: string; href?: string; tone?: "warning";
}) {
  return (
    <a href={to} className="glass group relative flex min-h-[124px] flex-col rounded-lg p-4 transition-ui hover:border-[var(--glass-border-strong)]">
      <div className="flex items-center gap-2 text-[12.5px] text-text-2">
        <Icon size={15} strokeWidth={1.75} className={tone === "warning" ? "text-warning" : "text-accent-strong"} aria-hidden />
        <span className="truncate">{label}</span>
      </div>
      <div className="mt-2 flex items-end justify-between gap-2">
        <AnimatedNumber value={value} format={format} className={cn("text-[length:var(--fs-value)] leading-none font-semibold tracking-[-0.025em]", tone === "warning" && value ? "text-warning" : "text-text-1")} />
        {spark && (
          <span className="flex flex-col items-end">
            {spark}
            <span className="text-[10.5px] text-text-3">{sparkNote}</span>
          </span>
        )}
      </div>
      <div className="mt-auto pt-2.5 text-[12px]">{foot}</div>
    </a>
  );
}

function CardLink({ to, children }: { to: string; children: ReactNode }) {
  return (
    <a href={to} className="-mr-2 flex min-h-8 items-center gap-1 rounded-md px-2 text-[12.5px] text-text-2 transition-ui hover:bg-[var(--row-hover)] hover:text-accent-strong">
      {children} <ArrowRight size={13} aria-hidden />
    </a>
  );
}

function RadarLegend() {
  const item = (c: string, t: string) => (
    <span className="flex items-center gap-1.5"><span className="size-2 rounded-full" style={{ background: c }} />{t}</span>
  );
  return (
    <div className="flex items-center gap-3 text-[11.5px] text-text-3">
      {item("var(--danger)", "< 3 ημ.")}
      {item("var(--warning)", "< 10 ημ.")}
      {item("var(--accent-2)", "αργότερα")}
      <span>μέγεθος = προϋπολογισμός</span>
    </div>
  );
}

function Opportunities({ rows, onOpen }: { rows: TenderRow[]; onOpen: (r: TenderRow) => void }) {
  const list = useMemo(
    () => [...rows].sort((a, b) => (a.status === b.status ? (b.published ?? "").localeCompare(a.published ?? "") : a.status === "open" ? -1 : 1)).slice(0, 8),
    [rows],
  );
  return (
    <ul className="divide-y divide-[var(--hairline)]">
      {list.map((r) => (
        <li key={r.id}>
          <button onClick={() => onOpen(r)} className="flex w-full items-center gap-3 rounded-md px-2.5 py-2.5 text-left transition-ui hover:bg-[var(--row-hover)]">
            <span className="w-2 shrink-0">{r.unread && <span className="block size-2 rounded-full bg-accent" aria-label="Μη αναγνωσμένος" />}</span>
            <CategoryBadge cat={r.cat} compact />
            <span className="min-w-0 flex-1">
              <span className={cn("block truncate text-[13px]", r.status === "open" ? "text-text-1" : "text-text-2")}>{sentenceCase(r.title)}</span>
              <span className="block truncate text-[12px] text-text-3">{titleCase(r.authority)} · {r.source} {r.ref}</span>
            </span>
            <span className="num w-24 shrink-0 text-right text-[13px] text-text-1">{moneyShort(r.budget)}</span>
            <span className="w-32 shrink-0 text-right text-[12.5px]">
              {r.status === "open" ? <Countdown deadline={r.deadline} /> : <span className="num text-text-3">έληξε {date(r.deadline)}</span>}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

/* Greece map: regions coloured by a real metric; nothing invented for regions without data. */
type MapMetric = "munis" | "coverage" | "tenders";

function RegionMap({ className }: { className?: string }) {
  const munis = useMunicipalities();
  const tenders = useTenders();
  const [metric, setMetric] = useState<MapMetric>("tenders");
  const values = useMemo(() => {
    const by = new Map<string, number>();
    if (metric === "tenders") tenders.rows.forEach((r) => r.admin_region && by.set(r.admin_region, (by.get(r.admin_region) ?? 0) + 1));
    else {
      const total = new Map<string, number>();
      const covered = new Map<string, number>();
      munis.model?.rows.forEach((m) => {
        if (!m.region) return;
        total.set(m.region, (total.get(m.region) ?? 0) + 1);
        if (m.contactCount) covered.set(m.region, (covered.get(m.region) ?? 0) + 1);
      });
      total.forEach((n, r) => by.set(r, metric === "munis" ? n : (covered.get(r) ?? 0) / n));
    }
    return by;
  }, [metric, munis.model, tenders.rows]);
  const unmatched = metric === "tenders" ? tenders.rows.filter((r) => !r.admin_region).length : 0;

  const option = useCallback(
    (t: ChartTokens) => {
      const data = Object.keys(GEO_TO_REGION).map((g) => ({ name: g, value: values.get(GEO_TO_REGION[g]) ?? null }));
      const max = Math.max(...[...values.values()], metric === "coverage" ? 0.05 : 1);
      const fmt = (v: number | null) => (v == null || Number.isNaN(v) ? "χωρίς δεδομένα" : metric === "coverage" ? percent(v) : number(v));
      return {
        tooltip: { ...tooltipBase(t), trigger: "item", formatter: (p: any) => `<b>${regionLabel(GEO_TO_REGION[p.name])}</b><br/>${{ munis: "Δήμοι", coverage: "Δήμοι με επαφές", tenders: "Διαγωνισμοί (ανοιχτοί + 90 ημ.)" }[metric]}: ${fmt(p.value)}` },
        visualMap: {
          min: 0, max, calculable: false, orient: "horizontal", left: 8, bottom: 4, itemWidth: 10, itemHeight: 90,
          text: [metric === "coverage" ? percent(max) : number(max), "0"], textStyle: { color: t.text3, fontSize: 11 },
          inRange: { color: [t.mapLow, t.mapHigh] }, outOfRange: { color: t.mapEmpty },
        },
        series: [{
          type: "map", map: "greece", nameProperty: "shapeName", roam: false, aspectScale: 0.92, layoutCenter: ["52%", "48%"], layoutSize: "96%",
          selectedMode: false, data,
          itemStyle: { areaColor: t.mapEmpty, borderColor: t.bg2, borderWidth: 1 },
          emphasis: { itemStyle: { areaColor: t.accent2 }, label: { show: false } },
          label: { show: false },
        }],
      };
    },
    [values, metric],
  );
  return (
    <GlassCard
      className={className}
      title={<span className="flex items-center gap-2"><MapIcon size={15} className="text-text-3" aria-hidden />Γεωγραφική εικόνα</span>}
      actions={
        <GlassTabs size="sm" value={metric} onChange={setMetric} tabs={[{ id: "tenders", label: "Διαγωνισμοί" }, { id: "munis", label: "Δήμοι" }, { id: "coverage", label: "Κάλυψη" }]} />
      }
    >
      <EChart needsMap option={option} ariaLabel="Χάρτης περιφερειών της Ελλάδας" className="h-[330px] w-full" />
      <p className="px-4 pb-3 text-[11.5px] text-text-3">
        {metric === "tenders" && `Περιφέρεια από την περιοχή της πηγής${unmatched ? ` · ${unmatched} χωρίς αντιστοίχιση` : ""}. `}
        {metric === "coverage" && "Μόνο οι πιλοτικοί δήμοι έχουν επαφές μέχρι σήμερα. "}
        Περισσότερες λεπτομέρειες στη λίστα δήμων.
      </p>
    </GlassCard>
  );
}

function MarketShare({ className }: { className?: string }) {
  const comps = useCompetitors();
  const top = comps.model?.companies.slice(0, 7) ?? [];
  const rest = comps.model ? comps.model.companies.slice(7) : [];
  const restValue = rest.reduce((s, c) => s + (c.total ?? 0), 0);
  return (
    <GlassCard className={className} title="Μερίδιο αγοράς ανταγωνιστών" actions={<CardLink to={href("competitors")}>Ανάλυση</CardLink>} bodyClass="px-4 pb-4">
      <p className="-mt-1 mb-3 text-[12px] text-text-3">
        Αξία αναθέσεων από {date(comps.model?.since)} · {number(comps.model?.decisions)} αποφάσεις · {moneyShort(comps.model?.totalValue)}
      </p>
      <ul className="space-y-2.5">
        {top.map((c) => (
          <li key={c.key}>
            <a href={href("competitors", undefined, { company: c.key })} className="group flex items-center gap-3">
              <CompanyLogo afm={c.afm} name={c.name} size={26} />
              <span className="min-w-0 flex-1">
                <span className="flex items-baseline justify-between gap-2">
                  <span className="truncate text-[12.5px] text-text-1 group-hover:text-accent-strong">{companyName(c.name)}</span>
                  <span className="num shrink-0 text-[12px] text-text-2">{moneyShort(c.total)} <span className="text-text-3">· {percent(c.share)}</span></span>
                </span>
                <span className="mt-1 block h-1.5 overflow-hidden rounded-full bg-[var(--row-hover)]">
                  <span className="block h-full rounded-full bg-accent" style={{ width: `${(c.share / (top[0]?.share || 1)) * 100}%` }} />
                </span>
              </span>
            </a>
          </li>
        ))}
        {rest.length > 0 && (
          <li className="flex items-center justify-between pt-1 text-[12px] text-text-3">
            <span>Λοιπές {rest.length} εταιρείες</span>
            <span className="num">{moneyShort(restValue)} · {percent(comps.model!.totalValue ? restValue / comps.model!.totalValue : 0)}</span>
          </li>
        )}
      </ul>
    </GlassCard>
  );
}

const RUN_TONE: Record<string, "success" | "warning" | "danger" | "info" | "neutral"> = { COMPLETED: "success", PARTIAL: "warning", FAILED: "danger", RUNNING: "info", QUEUED: "neutral", INTERRUPTED: "warning" };
export const RUN_TEXT: Record<string, string> = { COMPLETED: "Ολοκληρώθηκε", PARTIAL: "Μερικώς", FAILED: "Απέτυχε", RUNNING: "Σε εξέλιξη", QUEUED: "Σε αναμονή", INTERRUPTED: "Διακόπηκε", NOT_STARTED: "Δεν ξεκίνησε" };
export { RUN_TONE };

function Discovery({ className }: { className?: string }) {
  const intel = useIntel();
  const cov = intel.data?.data.coverage;
  const pilot = (intel.data?.data.municipalities ?? []).filter((r) => r.searched).sort((a, b) => b.covered_roles.length - a.covered_roles.length || b.contact_count - a.contact_count);
  return (
    <GlassCard className={className} title="Κάλυψη επαφών δήμων" actions={<CardLink to={href("municipalities", undefined, { cov: "searched" })}>Λεπτομέρειες</CardLink>} bodyClass="px-4 pb-4">
      {!cov ? (
        <p className="py-8 text-center text-[13px] text-text-3">Η βάση δήμων δεν βρέθηκε σε αυτόν τον υπολογιστή.</p>
      ) : (
        <>
          <div className="flex items-end justify-between">
            <span className="num text-[22px] font-semibold tracking-[-0.02em]">{cov.searched}<span className="text-[14px] font-normal text-text-3"> / {cov.registered} αναζητήθηκαν</span></span>
            <GlassBadge tone="info">Πιλοτικό</GlassBadge>
          </div>
          <Meter className="mt-2" value={cov.searched / cov.registered} label={`${cov.searched} από ${cov.registered} δήμους αναζητήθηκαν`} />
          <p className="mt-2 text-[12px] text-text-3">Κύρια τμήματα με προτεινόμενη επαφή, ανά πιλοτικό δήμο. Η πανελλαδική αναζήτηση ξεκινά μόνο μετά από έγκριση.</p>
          <ul className="mt-2.5 space-y-0.5">
            {pilot.slice(0, 10).map((r) => (
              <li key={r.id}>
                <a href={href("municipality", String(r.id), { tab: "recommended" })} className="flex min-h-7 items-center gap-2 rounded-md px-1 text-[12.5px] hover:bg-[var(--row-hover)]">
                  <span className="min-w-0 flex-1 truncate text-text-1">{titleCase(r.name_el).replace(/^Δήμος /, "")}</span>
                  <span className="w-14"><Meter value={r.covered_roles.length / 6} label={`${r.covered_roles.length} από 6 τμήματα`} tone={r.missing_roles.length ? "accent" : "success"} /></span>
                  <span className="num w-7 text-right text-text-2">{r.covered_roles.length}/6</span>
                </a>
              </li>
            ))}
          </ul>
        </>
      )}
    </GlassCard>
  );
}

function AwardsTimeline({ className }: { className?: string }) {
  const comps = useCompetitors();
  const series = useMemo(() => {
    const by = new Map<string, { v: number; n: number }>();
    for (const a of comps.model?.awards ?? []) {
      if (!a.date) continue;
      const k = a.date.slice(0, 7);
      const e = by.get(k) ?? { v: 0, n: 0 };
      e.v += a.amount ?? 0;
      e.n += 1;
      by.set(k, e);
    }
    // continuous months from the first award to now, so empty months show as gaps (not hidden)
    const keys = [...by.keys()].sort();
    if (!keys.length) return [];
    const out: { k: string; v: number; n: number }[] = [];
    const d = new Date(`${keys[0]}-01T00:00:00`);
    const end = new Date();
    while (d <= end) {
      const k = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
      out.push({ k, ...(by.get(k) ?? { v: 0, n: 0 }) });
      d.setMonth(d.getMonth() + 1);
    }
    return out;
  }, [comps.model]);
  const option = useCallback(
    (t: ChartTokens) => ({
      grid: { left: 8, right: 12, top: 16, bottom: 4, containLabel: true },
      tooltip: { ...tooltipBase(t), trigger: "axis", axisPointer: { type: "shadow", shadowStyle: { color: "rgba(120,150,200,0.08)" } },
        formatter: (p: any) => { const s = series[p[0].dataIndex]; return `<b>${monthLabel(s.k)}</b><br/>${number(s.n)} αναθέσεις · ${moneyShort(s.v)}`; } },
      xAxis: { type: "category", data: series.map((s) => s.k), axisLine: { lineStyle: { color: t.grid } }, axisTick: { show: false },
        axisLabel: { color: t.text3, fontSize: 11, interval: (i: number) => series[i]?.k.endsWith("-01") || i === series.length - 1, formatter: (k: string) => monthLabel(k, true) } },
      yAxis: { type: "value", splitLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.text3, fontSize: 11, formatter: (v: number) => moneyShort(v).replace(" €", "") } },
      series: [{ type: "bar", data: series.map((s) => s.v), barMaxWidth: 14, itemStyle: { color: t.c1, borderRadius: [3, 3, 0, 0] }, emphasis: { itemStyle: { color: t.accent2 } } }],
    }),
    [series],
  );
  return (
    <GlassCard className={className} title="Αναθέσεις ανά μήνα" actions={<span className="text-[12px] text-text-3">Διαύγεια · αξία χωρίς ΦΠΑ</span>} bodyClass="px-2 pb-2">
      <EChart option={option} ariaLabel="Αξία αναθέσεων ανά μήνα" className="h-[240px] w-full" />
    </GlassCard>
  );
}

const MONTHS = ["Ιαν", "Φεβ", "Μαρ", "Απρ", "Μάι", "Ιουν", "Ιουλ", "Αυγ", "Σεπ", "Οκτ", "Νοε", "Δεκ"];
const monthLabel = (k: string, short = false) => {
  const [y, m] = k.split("-");
  return short ? (m === "01" ? y : `${MONTHS[+m - 1]}`) : `${MONTHS[+m - 1]} ${y}`;
};

function Activity({ className }: { className?: string }) {
  const tenders = useTenders();
  const munis = useMunicipalities();
  const comps = useCompetitors();
  const meta = useMeta();
  const events = useMemo(() => {
    const e: { at: string; text: ReactNode; kind: string }[] = [];
    if (tenders.updated) e.push({ at: tenders.updated, kind: "Feed", text: `Έλεγχος διαγωνισμών: ${tenders.rows.filter((r) => r.status === "open").length} ανοιχτοί` });
    if (meta.data) e.push({ at: meta.data.exported_at, kind: "Snapshot", text: "Τοπικό αντίγραφο δεδομένων για το πρωτότυπο" });
    tenders.rows.filter((r) => r.first_seen).forEach((r) => e.push({ at: r.first_seen!, kind: "Διαγωνισμός", text: <>Νέος: {titleCase(r.authority)} · <span className="num">{moneyShort(r.budget)}</span></> }));
    munis.model?.raw.discovery_runs.forEach((r) => e.push({ at: r.completed_at ?? r.started_at, kind: "Βάση δήμων", text: `${titleCase(r.name_el)}: ${RUN_TEXT[r.status] ?? r.status}, ${r.contacts_found} επαφές` }));
    (comps.model?.awards ?? []).slice(0, 40).forEach((a) => a.date && e.push({ at: a.date, kind: "Ανάθεση", text: `${companyName(a.company)} → ${titleCase(a.org)}` }));
    return e.sort((a, b) => (parseDate(b.at)?.getTime() ?? 0) - (parseDate(a.at)?.getTime() ?? 0)).slice(0, 8);
  }, [tenders.rows, tenders.updated, munis.model, comps.model, meta.data]);
  return (
    <GlassCard className={className} title="Πρόσφατη δραστηριότητα" bodyClass="px-4 pb-3">
      <ol className="relative space-y-3 before:absolute before:top-1 before:bottom-1 before:left-[3px] before:w-px before:bg-[var(--hairline)]">
        {events.map((ev, i) => (
          <li key={i} className="relative flex gap-3 pl-5 text-[12.5px]">
            <span className="absolute top-1.5 left-0 size-[7px] rounded-full border border-[var(--accent-line)] bg-[var(--bg-1)]" aria-hidden />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-text-1">{ev.text}</span>
              <span className="num block text-[11.5px] text-text-3">{ev.kind} · {ev.at.length > 10 ? dateTime(ev.at) : date(ev.at)}</span>
            </span>
          </li>
        ))}
      </ol>
    </GlassCard>
  );
}

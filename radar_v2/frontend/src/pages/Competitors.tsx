import { useCallback, useMemo, useState } from "react";
import { ExternalLink, Info, Search, X, Trophy } from "lucide-react";
import { GlassHeader } from "@/components/shell/Header";
import { EmptyState, GlassBadge, GlassCard, GlassInput, GlassTabs } from "@/components/glass";
import { copy } from "@/components/glass/overlays";
import { DataTable, type Col } from "@/components/table/DataTable";
import { EChart, tooltipBase, type ChartTokens } from "@/components/charts/EChart";
import { CompanyLogo, Fact, PageBody } from "@/components/domain";
import { date, money, moneyShort, number, percent, titleCase, sentenceCase, companyName } from "@/lib/format";
import { regionLabel } from "@/lib/regions";
import { fold, matches } from "@/lib/text";
import { useRouter } from "@/store/router";
import { useCompetitors, useMunicipalities, type CompanyRow } from "@/data/queries";
import type { Award } from "@/data/types";

const MONTHS = ["Ιαν", "Φεβ", "Μαρ", "Απρ", "Μάι", "Ιουν", "Ιουλ", "Αυγ", "Σεπ", "Οκτ", "Νοε", "Δεκ"];

export function Competitors() {
  const comps = useCompetitors();
  const { route, setParam } = useRouter();
  const [q, setQ] = useState("");
  const model = comps.model;
  const selectedKey = route.params.get("company") ?? model?.companies[0]?.key ?? null;
  const company = model?.companies.find((c) => c.key === selectedKey) ?? null;
  const rows = useMemo(() => (model?.companies ?? []).filter((c) => !q || matches(`${c.name} ${c.afm ?? ""}`, q)), [model, q]);
  const rank = useMemo(() => new Map((model?.companies ?? []).map((c, i) => [c.key, i + 1])), [model]);

  const columns = useMemo<Col<CompanyRow>[]>(() => [
    { id: "rank", header: "#", size: 52, accessorFn: (c) => rank.get(c.key), meta: { align: "right" }, cell: ({ getValue }) => <span className="num text-text-3">{getValue() as number}</span> },
    {
      id: "name", header: "Εταιρεία", minSize: 240, accessorKey: "name",
      cell: ({ row: { original: c } }) => (
        <span className="flex min-w-0 items-center gap-2.5">
          <CompanyLogo afm={c.afm} name={c.name} size={26} />
          <span className="min-w-0"><span className="block truncate text-text-1">{companyName(c.name)}</span><span className="num block text-[11.5px] text-text-3">ΑΦΜ {c.afm ?? "—"}</span></span>
        </span>
      ),
    },
    { id: "jobs", header: "Αναθέσεις", size: 96, accessorKey: "jobs", meta: { align: "right" }, cell: ({ getValue }) => <span className="num">{getValue() as number}</span> },
    { id: "total", header: "Αξία", size: 130, accessorFn: (c) => c.total ?? 0, meta: { align: "right", text: (c) => c.total }, cell: ({ row }) => <span className="num text-text-1">{money(row.original.total)}</span> },
    {
      id: "share", header: "Μερίδιο", size: 130, accessorKey: "share", meta: { text: (c) => Math.round(c.share * 1000) / 10 },
      cell: ({ row }) => (
        <span className="flex w-full items-center gap-2">
          <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-[var(--row-hover)]" aria-hidden><span className="block h-full rounded-full bg-accent" style={{ width: `${(row.original.share / (model?.companies[0]?.share || 1)) * 100}%` }} /></span>
          <span className="num w-11 text-right text-[12px] text-text-2">{percent(row.original.share)}</span>
        </span>
      ),
    },
    { id: "avg", header: "Μέση αξία", size: 110, accessorFn: (c) => c.avg ?? 0, meta: { align: "right", text: (c) => c.avg }, cell: ({ row }) => <span className="num text-text-2">{moneyShort(row.original.avg)}</span> },
    { id: "buyers", header: "Φορείς", size: 80, accessorKey: "buyers", meta: { align: "right" }, cell: ({ getValue }) => <span className="num text-text-2">{getValue() as number}</span> },
    { id: "last", header: "Τελευταία", size: 110, accessorFn: (c) => c.last ?? "", meta: { text: (c) => date(c.last) }, cell: ({ row }) => <span className="num text-text-3">{date(row.original.last)}</span> },
  ], [rank, model]);

  if (!model) return <><GlassHeader title="Ανταγωνιστές" /><PageBody>{comps.isError && <EmptyState icon={Trophy} title="Δεν βρέθηκαν δεδομένα ανταγωνιστών" />}</PageBody></>;

  return (
    <>
      <GlassHeader title="Ανταγωνιστές" />
      <PageBody className="flex flex-col gap-3">
        <section className="grid grid-cols-3 gap-3 2xl:grid-cols-5" aria-label="Σύνοψη αγοράς">
          <Kpi label="Αξία παρακολουθούμενης αγοράς" value={moneyShort(model.totalValue)} note={`αναθέσεις από ${date(model.since)}`} />
          <Kpi label="Αποφάσεις ανάθεσης" value={number(model.decisions)} note={`${number(model.awards.length)} γραμμές ανά εταιρεία`} />
          <Kpi label="Εταιρείες" value={number(model.companies.length)} note={`${model.companies.filter((c) => c.jobs >= 3).length} με 3+ αναθέσεις`} />
          <Kpi label="Συγκέντρωση (top 5)" value={percent(model.companies.slice(0, 5).reduce((s, c) => s + c.share, 0))} note="μερίδιο των 5 πρώτων" />
          <Kpi label="Φορείς που αγόρασαν" value={number(model.authorities.length)} note="δήμοι, περιφέρειες, οργανισμοί" />
        </section>
        <p className="flex items-center gap-1.5 text-[12px] text-text-3">
          <Info size={13} aria-hidden /> Σε κοινοπραξίες το ποσό μοιράζεται ήδη ανάμεσα στα μέλη, οπότε τα αθροίσματα δεν διπλομετρούν. Πηγή: Διαύγεια, ενημέρωση {date(model.updated)}.
        </p>

        <div className="grid min-h-[520px] grid-cols-12 gap-3">
          <GlassCard className="col-span-12 xl:col-span-7">
            <DataTable
              id="competitors"
              ariaLabel="Κατάταξη ανταγωνιστών"
              className="h-full max-h-[620px]"
              data={rows}
              columns={columns}
              getRowId={(c) => c.key}
              selectedId={selectedKey}
              onSelect={(c) => setParam("company", c.key)}
              initialSort={[{ id: "total", desc: true }]}
              exportName="ledit-radar-antagonistes"
              rowActions={[{ id: "afm", label: "Αντιγραφή ΑΦΜ", run: (c) => c.afm && copy(c.afm) }]}
              toolbar={<GlassInput icon={Search} label="Αναζήτηση εταιρείας" placeholder="Επωνυμία ή ΑΦΜ" value={q} onChange={(e) => setQ(e.target.value)} className="w-[240px]"
                trailing={q && <button aria-label="Καθαρισμός" onClick={() => setQ("")} className="mr-1.5 text-text-3 hover:text-text-1"><X size={14} /></button>} />}
            />
          </GlassCard>
          <div className="col-span-12 xl:col-span-5">{company && <CompanyDetail c={company} rank={rank.get(company.key)!} since={model.since} />}</div>
        </div>

        <div className="grid grid-cols-12 gap-3">
          <Comparison className="col-span-12 xl:col-span-7" companies={model.companies.slice(0, 5)} since={model.since} />
          <Authorities className="col-span-12 xl:col-span-5" />
        </div>
        <Regions />
      </PageBody>
    </>
  );
}

function Kpi({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    <div className="glass rounded-lg p-4">
      <div className="text-[12.5px] text-text-2">{label}</div>
      <div className="num mt-1.5 text-[24px] leading-none font-semibold tracking-[-0.02em]">{value}</div>
      <div className="mt-2 text-[12px] text-text-3">{note}</div>
    </div>
  );
}

function monthSeries(awards: Award[], since: string) {
  const out: { k: string; v: number; n: number }[] = [];
  const d = new Date(`${since.slice(0, 7)}-01T00:00:00`);
  const by = new Map<string, { v: number; n: number }>();
  awards.forEach((a) => { if (!a.date) return; const k = a.date.slice(0, 7); const e = by.get(k) ?? { v: 0, n: 0 }; e.v += a.amount ?? 0; e.n += 1; by.set(k, e); });
  const end = new Date();
  while (d <= end) {
    const k = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    out.push({ k, ...(by.get(k) ?? { v: 0, n: 0 }) });
    d.setMonth(d.getMonth() + 1);
  }
  return out;
}
const mLabel = (k: string) => { const [y, m] = k.split("-"); return m === "01" ? y : MONTHS[+m - 1]; };

function CompanyDetail({ c, rank, since }: { c: CompanyRow; rank: number; since: string }) {
  const [view, setView] = useState<"timeline" | "awards">("timeline");
  const series = useMemo(() => monthSeries(c.awards, since), [c, since]);
  const orgs = useMemo(() => {
    const m = new Map<string, { v: number; n: number }>();
    c.awards.forEach((a) => { const e = m.get(a.org) ?? { v: 0, n: 0 }; e.v += a.amount ?? 0; e.n += 1; m.set(a.org, e); });
    return [...m.entries()].sort((a, b) => b[1].v - a[1].v).slice(0, 5);
  }, [c]);
  const option = useCallback((t: ChartTokens) => ({
    grid: { left: 4, right: 8, top: 10, bottom: 2, containLabel: true },
    tooltip: { ...tooltipBase(t), trigger: "axis", formatter: (p: any) => { const s = series[p[0].dataIndex]; return `<b>${MONTHS[+s.k.slice(5) - 1]} ${s.k.slice(0, 4)}</b><br/>${s.n} αναθέσεις · ${moneyShort(s.v)}`; } },
    xAxis: { type: "category", data: series.map((s) => s.k), axisTick: { show: false }, axisLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.text3, fontSize: 10.5, interval: (i: number) => series[i]?.k.endsWith("-01"), formatter: mLabel } },
    yAxis: { type: "value", splitLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.text3, fontSize: 10.5, formatter: (v: number) => moneyShort(v).replace(" €", "") } },
    series: [{ type: "bar", data: series.map((s) => s.v), barMaxWidth: 10, itemStyle: { color: t.c1, borderRadius: [2, 2, 0, 0] } }],
  }), [series]);
  return (
    <GlassCard className="h-full">
      <div className="flex items-start gap-3.5 px-4 pt-4">
        <CompanyLogo afm={c.afm} name={c.name} size={52} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2"><GlassBadge tone="accent">#{rank}</GlassBadge><span className="num text-[12px] text-text-3">ΑΦΜ {c.afm ?? "—"}</span></div>
          <h2 className="mt-1 text-[16px] leading-snug font-semibold">{companyName(c.name)}</h2>
        </div>
      </div>
      <dl className="mt-3 grid grid-cols-4 gap-3 px-4">
        <Fact label="Αξία"><span className="num font-semibold">{moneyShort(c.total)}</span></Fact>
        <Fact label="Μερίδιο"><span className="num">{percent(c.share)}</span></Fact>
        <Fact label="Αναθέσεις"><span className="num">{c.jobs}</span></Fact>
        <Fact label="Φορείς"><span className="num">{c.buyers}</span></Fact>
      </dl>
      <div className="mt-3 px-4"><GlassTabs size="sm" value={view} onChange={setView} tabs={[{ id: "timeline", label: "Χρονοσειρά" }, { id: "awards", label: "Αναθέσεις", count: c.awards.length }]} /></div>
      {view === "timeline" ? (
        <>
          <EChart option={option} ariaLabel={`Αναθέσεις της ${c.name} ανά μήνα`} className="mt-1 h-[170px] w-full px-2" />
          <div className="px-4 pb-4">
            <h3 className="mb-1.5 text-[12.5px] font-semibold">Κύριοι πελάτες</h3>
            <ul className="space-y-1.5">
              {orgs.map(([o, e]) => (
                <li key={o} className="flex items-center gap-2 text-[12.5px]">
                  <span className="min-w-0 flex-1 truncate text-text-2">{titleCase(o)}</span>
                  <span className="num text-text-3">{e.n}×</span>
                  <span className="num w-20 text-right text-text-1">{moneyShort(e.v)}</span>
                </li>
              ))}
            </ul>
          </div>
        </>
      ) : (
        <ul className="scroll-area mt-2 max-h-[330px] divide-y divide-[var(--hairline)] px-2 pb-2">
          {[...c.awards].sort((a, b) => (b.date ?? "").localeCompare(a.date ?? "")).map((a) => (
            <li key={a.ada + a.org} className="flex items-center gap-3 px-2 py-2">
              <div className="min-w-0 flex-1"><div className="truncate text-[12.5px] text-text-1">{sentenceCase(a.subject)}</div><div className="truncate text-[11.5px] text-text-3">{titleCase(a.org)} · {a.type}</div></div>
              <div className="text-right"><div className="num text-[12.5px]">{moneyShort(a.amount)}</div><div className="num text-[11px] text-text-3">{date(a.date)}</div></div>
              <a href={a.url} target="_blank" rel="noopener noreferrer" aria-label={`ΑΔΑ ${a.ada} στη Διαύγεια`} className="text-text-3 hover:text-accent-strong"><ExternalLink size={13} /></a>
            </li>
          ))}
        </ul>
      )}
    </GlassCard>
  );
}

/* Comparison: cumulative awarded value of the top five, one axis, fixed colour order. */
function Comparison({ companies, since, className }: { companies: CompanyRow[]; since: string; className?: string }) {
  const data = useMemo(() => companies.map((c) => {
    let acc = 0;
    return { c, s: monthSeries(c.awards, since).map((m) => (acc += m.v)) };
  }), [companies, since]);
  const keys = useMemo(() => monthSeries([], since).map((m) => m.k), [since]);
  const option = useCallback((t: ChartTokens) => {
    const colors = [t.c1, t.c2, t.c3, t.c4, t.c5];
    return {
      color: colors,
      grid: { left: 8, right: 16, top: 40, bottom: 4, containLabel: true },
      legend: { top: 4, left: 4, icon: "roundRect", itemWidth: 10, itemHeight: 4, textStyle: { color: t.text2, fontSize: 11.5 }, formatter: (n: string) => (n.length > 22 ? n.slice(0, 21) + "…" : n) },
      tooltip: { ...tooltipBase(t), trigger: "axis", valueFormatter: (v: number) => moneyShort(v) },
      xAxis: { type: "category", data: keys, boundaryGap: false, axisTick: { show: false }, axisLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.text3, fontSize: 11, interval: (i: number) => keys[i]?.endsWith("-01"), formatter: mLabel } },
      yAxis: { type: "value", splitLine: { lineStyle: { color: t.grid } }, axisLabel: { color: t.text3, fontSize: 11, formatter: (v: number) => moneyShort(v).replace(" €", "") } },
      series: data.map((d) => ({ type: "line", name: companyName(d.c.name), data: d.s, step: "end", symbol: "none", lineStyle: { width: 2 }, emphasis: { focus: "series" } })),
    };
  }, [data, keys]);
  return (
    <GlassCard className={className} title="Σύγκριση: σωρευτική αξία των 5 πρώτων" bodyClass="px-2 pb-2">
      <EChart option={option} ariaLabel="Σωρευτική αξία αναθέσεων των πέντε πρώτων εταιρειών" className="h-[300px] w-full" />
    </GlassCard>
  );
}

function Authorities({ className }: { className?: string }) {
  const comps = useCompetitors();
  const list = comps.model?.authorities.slice(0, 8) ?? [];
  const max = list[0]?.value || 1;
  return (
    <GlassCard className={className} title="Φορείς με τη μεγαλύτερη δαπάνη" bodyClass="px-4 pb-4">
      <ul className="space-y-2.5">
        {list.map((o) => (
          <li key={o.org}>
            <div className="flex items-baseline justify-between gap-2 text-[12.5px]">
              <span className="truncate text-text-1">{titleCase(o.org)}</span>
              <span className="num shrink-0 text-text-2">{moneyShort(o.value)} <span className="text-text-3">· {o.jobs} αναθ. · {o.companies.size} εταιρ.</span></span>
            </div>
            <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-[var(--row-hover)]"><div className="h-full rounded-full bg-accent-2" style={{ width: `${(o.value / max) * 100}%` }} /></div>
          </li>
        ))}
      </ul>
    </GlassCard>
  );
}

/* Regional distribution: only where the buyer is a municipality in the registry (its region is official). */
function Regions() {
  const comps = useCompetitors();
  const munis = useMunicipalities();
  const agg = useMemo(() => {
    const region = new Map((munis.model?.rows ?? []).map((m) => [fold(m.name_el), m.region]));
    const by = new Map<string, number>();
    let matched = 0, total = 0;
    for (const a of comps.model?.awards ?? []) {
      total += a.amount ?? 0;
      const r = region.get(fold(a.org));
      if (!r) continue;
      matched += a.amount ?? 0;
      by.set(r, (by.get(r) ?? 0) + (a.amount ?? 0));
    }
    return { list: [...by.entries()].sort((a, b) => b[1] - a[1]), matched, total };
  }, [comps.model, munis.model]);
  if (!munis.model) return null;
  const max = agg.list[0]?.[1] || 1;
  return (
    <GlassCard title="Περιφερειακή κατανομή αναθέσεων δήμων" actions={<span className="text-[12px] text-text-3">καλύπτει {percent(agg.total ? agg.matched / agg.total : 0)} της αξίας · οι υπόλοιποι φορείς δεν είναι δήμοι</span>} bodyClass="px-4 pb-4">
      <ul className="grid grid-cols-1 gap-x-8 gap-y-2.5 md:grid-cols-2 2xl:grid-cols-3">
        {agg.list.map(([r, v]) => (
          <li key={r} className="flex items-center gap-3 text-[12.5px]">
            <span className="w-40 shrink-0 truncate text-text-1">{regionLabel(r)}</span>
            <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-[var(--row-hover)]"><span className="block h-full rounded-full bg-accent" style={{ width: `${(v / max) * 100}%` }} /></span>
            <span className="num w-20 text-right text-text-2">{moneyShort(v)}</span>
          </li>
        ))}
      </ul>
    </GlassCard>
  );
}

import { useCallback, useMemo, useState } from "react";
import { Check, DatabaseZap, Globe, Map as MapIcon, Minus, Search, ShieldAlert, Table2, X, SearchX, Lock } from "lucide-react";
import { GlassHeader } from "@/components/shell/Header";
import { EmptyState, GlassBadge, GlassButton, GlassCard, GlassInput, GlassSelect, GlassTabs, GlassTooltip, Meter } from "@/components/glass";
import { GlassDrawer } from "@/components/glass/overlays";
import { DataTable, type Col } from "@/components/table/DataTable";
import { EChart, tooltipBase, type ChartTokens } from "@/components/charts/EChart";
import { PageBody } from "@/components/domain";
import { cn, dateTime, number, parseDate, percent, relative, titleCase } from "@/lib/format";
import { discovery, DISCOVERY } from "@/lib/labels";
import { GEO_TO_REGION, regionLabel, REGION_LABEL } from "@/lib/regions";
import { matches } from "@/lib/text";
import { href, useRouter } from "@/store/router";
import { useMunicipalities, type MunicipalityRow } from "@/data/queries";
import { COMMERCIAL, PRIMARY_ROLES, ROLE_LABEL, ROLE_SHORT, useIntel, type IMunicipality, type RoleKey } from "@/data/intel";
import { ReadOnlyNotice } from "@/components/domain/contacts";

type Cov = "all" | "searched" | "complete" | "review" | `role:${RoleKey}` | `miss:${RoleKey}`;
const COVER_ROLES: RoleKey[] = ["PROTOCOL", "PROCUREMENT", "SPORTS", "TECHNICAL_SERVICES"];

export function Municipalities() {
  const munis = useMunicipalities();
  const intel = useIntel();
  const { route, setParam, go } = useRouter();
  const view = route.params.get("view") === "map" ? "map" : "table";
  const panel = route.params.get("panel") === "discovery";
  const cov = (route.params.get("cov") as Cov) || "all";
  const [q, setQ] = useState("");
  const [region, setRegion] = useState("all");
  const [status, setStatus] = useState("all");
  const [selected, setSelected] = useState<string | null>(null);
  const I = intel.data;
  const c = I?.data.coverage;

  const all = I?.data.municipalities ?? [];
  const rows = useMemo(() => all.filter((m) =>
    (region === "all" || m.region === region) &&
    (status === "all" || (status === "pilot" ? m.searched : m.discovery_status === status)) &&
    (cov === "all" || (cov === "searched" ? m.searched : cov === "complete" ? m.searched && m.missing_roles.length === 0 : cov === "review" ? m.review_needed > 0
      : cov.startsWith("role:") ? m.covered_roles.includes(cov.slice(5) as RoleKey) : m.searched && m.missing_roles.includes(cov.slice(5) as RoleKey))) &&
    (!q || matches(`${m.name_el} ${m.name_en ?? ""} ${m.afm ?? ""} ${m.regional_unit ?? ""} ${m.official_code ?? ""}`, q)),
  ), [all, region, status, cov, q]);
  const active = [region !== "all", status !== "all", cov !== "all", !!q].filter(Boolean).length;
  const reset = () => { setQ(""); setRegion("all"); setStatus("all"); setParam("cov", undefined); };
  const setCov = (v: Cov) => setParam("cov", v === "all" || v === cov ? undefined : v);

  const roleCell = (role: RoleKey) => ({
    id: `r_${role}`, header: ROLE_SHORT[role], size: 116, meta: { align: "center" as const, label: ROLE_LABEL[role], text: (r: IMunicipality) => (r.covered_roles.includes(role) ? "Ναι" : r.searched ? "Όχι" : "—") },
    accessorFn: (r: IMunicipality) => (r.covered_roles.includes(role) ? 2 : r.searched ? 1 : 0),
    cell: ({ row }: any) => (row.original.searched ? <YesNo on={row.original.covered_roles.includes(role)} label={ROLE_LABEL[role]} /> : <span className="text-text-3">—</span>),
  });
  const columns = useMemo<Col<IMunicipality>[]>(() => [
    {
      id: "name", header: "Δήμος", size: 230, accessorKey: "name_el", meta: { hideable: false },
      cell: ({ row }) => (
        <span className="min-w-0">
          <span className="block truncate font-medium text-text-1">{titleCase(row.original.name_el)}</span>
          <span className="num block truncate text-[11.5px] text-text-3">ΑΦΜ {row.original.afm ?? "—"} · κωδ. {row.original.official_code ?? "—"}</span>
        </span>
      ),
    },
    { id: "region", header: "Περιφέρεια", size: 138, accessorFn: (r) => regionLabel(r.region), cell: ({ getValue }) => <span className="truncate text-text-2">{getValue() as string}</span> },
    { id: "unit", header: "Π.Ε.", size: 150, meta: { label: "Περιφερειακή ενότητα" }, accessorFn: (r) => titleCase(r.regional_unit), cell: ({ getValue }) => <span className="truncate text-text-2">{getValue() as string}</span> },
    { id: "contacts", header: "Επαφές", size: 82, accessorKey: "contact_count", meta: { align: "right" }, cell: ({ row }) => <span className={cn("num", row.original.contact_count ? "text-text-1" : "text-text-3")}>{row.original.contact_count || "—"}</span> },
    { id: "emails", header: "Email", size: 72, accessorKey: "unique_emails", meta: { align: "right", label: "Μοναδικά email" }, cell: ({ row }) => <span className="num text-text-2">{row.original.unique_emails || "—"}</span> },
    {
      id: "rec", header: "Προτεινόμ.", size: 110, accessorFn: (r) => r.covered_roles.length, meta: { label: "Κύρια τμήματα με προτεινόμενη επαφή", text: (r: IMunicipality) => `${r.covered_roles.length}/${PRIMARY_ROLES.length}` },
      cell: ({ row: { original: r } }) => r.searched ? (
        <GlassTooltip label={r.missing_roles.length ? <>Λείπουν: {r.missing_roles.map((x) => ROLE_SHORT[x]).join(", ")}</> : "Όλα τα κύρια τμήματα έχουν προτεινόμενη επαφή"}>
          <span className="flex w-[86px] items-center gap-2" tabIndex={0}>
            <Meter value={r.covered_roles.length / PRIMARY_ROLES.length} label={`${r.covered_roles.length} από ${PRIMARY_ROLES.length}`} tone={r.missing_roles.length ? "accent" : "success"} />
            <span className="num text-[12px] text-text-2">{r.covered_roles.length}/{PRIMARY_ROLES.length}</span>
          </span>
        </GlassTooltip>
      ) : <span className="text-text-3">—</span>,
    },
    ...COVER_ROLES.map(roleCell),
    {
      id: "review", header: "Έλεγχος", size: 88, accessorKey: "review_needed", meta: { align: "right", label: "Επαφές προς έλεγχο" },
      cell: ({ row }) => (row.original.review_needed ? <GlassBadge tone="warning" icon={ShieldAlert}>{row.original.review_needed}</GlassBadge> : <span className="text-text-3">—</span>),
    },
    { id: "status", header: "Αναζήτηση", size: 128, meta: { label: "Κατάσταση αναζήτησης" }, accessorFn: (r) => discovery(r.discovery_status).label, cell: ({ row }) => <GlassBadge tone={discovery(row.original.discovery_status).tone}>{discovery(row.original.discovery_status).label}</GlassBadge> },
    { id: "commercial", header: "Εμπορικά", size: 140, meta: { label: "Εμπορική κατάσταση" }, accessorFn: (r) => COMMERCIAL[r.commercial_status], cell: ({ getValue }) => <span className="truncate text-text-2">{getValue() as string}</span> },
    {
      id: "web", header: "Ιστότοπος", size: 180, accessorKey: "website",
      cell: ({ row }) => row.original.website ? <span className="flex min-w-0 items-center gap-1.5 text-text-2"><Globe size={13} className="shrink-0 text-text-3" aria-hidden /><span className="truncate">{row.original.website.replace(/^https?:\/\/(www\.)?/, "")}</span></span> : <span className="text-text-3">—</span>,
    },
    { id: "checked", header: "Έλεγχος βάσης", size: 140, meta: { label: "Τελευταίος έλεγχος", text: (r: IMunicipality) => dateTime(r.last_checked_at, true) }, accessorFn: (r) => r.last_checked_at ?? "", cell: ({ row }) => <span className="num text-text-3">{row.original.last_checked_at ? relative(row.original.last_checked_at, true) : "—"}</span> },
  ], []);

  const regions = useMemo(() => [...new Set(all.map((m) => m.region).filter(Boolean) as string[])].sort((a, b) => regionLabel(a).localeCompare(regionLabel(b), "el")), [all]);

  if (!intel.isLoading && !I)
    return (
      <>
        <GlassHeader title="Δήμοι" />
        <div className="grid flex-1 place-items-center">
          <EmptyState icon={DatabaseZap} title="Η βάση δήμων δεν βρέθηκε">
            Αναμένεται στο %APPDATA%\LEDitRadar\municipalities\municipalities.sqlite. Δημιουργείται από το module δήμων.
          </EmptyState>
        </div>
      </>
    );

  const of = (n?: number) => (c ? `${number(n)} από ${number(c.searched)}` : "—");
  return (
    <>
      <GlassHeader
        title="Δήμοι"
        actions={<GlassButton variant="primary" icon={DatabaseZap} onClick={() => setParam("panel", "discovery")}>Ενημέρωση βάσης</GlassButton>}
      />
      <PageBody className="flex flex-col gap-3">
        {I && !I.writable && <ReadOnlyNotice />}
        <section aria-label="Κάλυψη" className="grid gap-2 [grid-template-columns:repeat(auto-fit,minmax(124px,1fr))]">
          <Summary label="Μητρώο" value={number(c?.registered)} note="εγγεγραμμένοι δήμοι" on={cov === "all"} onClick={() => setCov("all")} />
          <Summary label="Αναζήτηση" value={c ? `${c.searched} / ${c.registered}` : "—"} note="πιλοτικό, αναζητήθηκαν" meter={c ? c.searched / c.registered : undefined} on={cov === "searched"} onClick={() => setCov("searched")} />
          {COVER_ROLES.map((r) => (
            <Summary key={r} label={ROLE_SHORT[r]} value={of(c?.roles[r])} note={c ? `${c.searched - c.roles[r]} χωρίς επαφή` : ""} meter={c ? c.roles[r] / Math.max(1, c.searched) : undefined}
              on={cov === `role:${r}` || cov === `miss:${r}`} onClick={() => setCov(cov === `role:${r}` ? `miss:${r}` : `role:${r}`)} hint={cov === `role:${r}` ? "Ξανά κλικ: όσοι δεν έχουν" : undefined} />
          ))}
          <Summary label="Πλήρεις" value={of(c?.all_primary)} note="και τα 6 κύρια τμήματα" on={cov === "complete"} onClick={() => setCov("complete")} />
          <Summary label="Προς έλεγχο" value={number(c?.review_needed)} note={c ? `επαφές · ${number(c.confirmed)} επιβεβ.` : ""} tone={c?.review_needed ? "warning" : undefined} on={cov === "review"} onClick={() => setCov("review")} />
        </section>
        <p className="-mt-1 text-[11.5px] text-text-3">
          Οι μετρήσεις τμημάτων αφορούν μόνο τους {c?.searched ?? "—"} δήμους που έχουν αναζητηθεί, όχι όλη τη χώρα. Υπολογίζονται από τη βάση ({dateTime(I?.data.database_modified)}) και τις ολοκληρωμένες εκτελέσεις.
          {cov !== "all" && <> <button className="font-medium text-accent-strong hover:underline" onClick={() => setCov("all")}>Εμφάνιση όλων</button></>}
        </p>

        <div className="flex items-center gap-3">
          <GlassTabs
            value={view}
            onChange={(v) => setParam("view", v === "table" ? undefined : v)}
            tabs={[{ id: "table", label: "Κατάλογος", icon: Table2 }, { id: "map", label: "Χάρτης", icon: MapIcon }]}
          />
          <span className="ml-auto hidden items-center gap-1.5 text-[12px] text-text-3 xl:flex"><Lock size={13} aria-hidden />Οι ελεγμένες τιμές δεν αλλάζουν από αυτόματες ενημερώσεις</span>
        </div>

        {view === "table" ? (
          <GlassCard className="min-h-[440px] flex-1">
            <DataTable
              id="municipalities-v2"
              ariaLabel="Κατάλογος δήμων"
              className="h-full"
              data={rows}
              columns={columns}
              getRowId={(r) => String(r.id)}
              loading={intel.isLoading}
              selectedId={selected}
              onSelect={(r) => setSelected(String(r.id))}
              onRowClick={(r) => go("municipality", String(r.id))}
              onOpen={(r) => go("municipality", String(r.id))}
              initialSort={[{ id: "contacts", desc: true }]}
              exportName="ledit-radar-dimoi"
              stickyFirst
              defaultHidden={["unit", "checked", "web", "commercial", "emails"]}
              toolbar={
                <>
                  <GlassInput icon={Search} label="Αναζήτηση δήμου" placeholder="Δήμος, ΑΦΜ, Π.Ε., κωδικός…" value={q} onChange={(e) => setQ(e.target.value)} className="w-[240px]"
                    trailing={q && <button aria-label="Καθαρισμός" onClick={() => setQ("")} className="mr-1 grid size-6 place-items-center text-text-3 hover:text-text-1"><X size={14} /></button>} />
                  <GlassSelect label="Περιφέρεια" value={region} onChange={setRegion} width={230} options={[{ id: "all", label: "Όλες οι περιφέρειες" }, ...regions.map((r) => ({ id: r, label: REGION_LABEL[r] ?? r }))]} />
                  <GlassSelect label="Αναζήτηση" value={status} onChange={setStatus} width={200}
                    options={[{ id: "all", label: "Κάθε κατάσταση" }, { id: "pilot", label: "Πιλοτικοί δήμοι" }, ...Object.entries(DISCOVERY).map(([id, d]) => ({ id, label: d.label }))]} />
                  {active > 0 && <GlassButton variant="ghost" size="sm" icon={X} onClick={reset}>Καθαρισμός ({active})</GlassButton>}
                </>
              }
              empty={<EmptyState icon={SearchX} title="Κανένας δήμος με αυτά τα φίλτρα"><button className="text-accent-strong hover:underline" onClick={reset}>Καθαρισμός φίλτρων</button></EmptyState>}
            />
          </GlassCard>
        ) : (
          <MapView rows={munis.model?.rows ?? []} onRegion={(r) => { setRegion(r); setParam("view", undefined); }} />
        )}
      </PageBody>
      <DiscoveryDrawer open={panel} onClose={() => setParam("panel", undefined)} />
    </>
  );
}

function YesNo({ on, label }: { on: boolean; label: string }) {
  return on ? (
    <span className="inline-flex items-center gap-1 text-success"><Check size={14} strokeWidth={2.2} aria-hidden /><span className="sr-only">{label}: ναι</span><span aria-hidden className="text-[12px]">Ναι</span></span>
  ) : (
    <span className="inline-flex items-center gap-1 text-text-3"><Minus size={14} aria-hidden /><span className="sr-only">{label}: όχι</span><span aria-hidden className="text-[12px]">Όχι</span></span>
  );
}

function Summary({ label, value, note, tone, meter, on, onClick, hint }: { label: string; value: string; note?: string; tone?: "warning"; meter?: number; on?: boolean; onClick?: () => void; hint?: string }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={on} title={hint}
      className={cn("glass flex min-h-[92px] min-w-0 flex-col rounded-lg p-3 text-left transition-ui hover:border-line-strong focus-visible:outline-2 focus-visible:outline-[var(--accent-line)]",
        on && "shadow-[inset_0_0_0_1.5px_var(--accent-line)]")}>
      <span className="flex w-full items-center gap-1.5 truncate text-[12.5px] text-text-2">{label}{on && <Check size={13} className="ml-auto text-accent-strong" aria-hidden />}</span>
      <span className={cn("num mt-1 truncate text-[19px] leading-none font-semibold tracking-[-0.02em]", tone === "warning" && "text-warning")}>{value}</span>
      {meter != null && <Meter className="mt-2" value={meter} label={`${label}: ${percent(meter)}`} />}
      {note && <span className="mt-auto pt-1.5 text-[11.5px] leading-snug text-text-3">{note}</span>}
    </button>
  );
}

/* Map view: regional aggregates on official boundaries; there are no per-municipality coordinates, so none are drawn. */
function MapView({ rows, onRegion }: { rows: MunicipalityRow[]; onRegion: (r: string) => void }) {
  const [metric, setMetric] = useState<"munis" | "contacts" | "coverage">("munis");
  const agg = useMemo(() => {
    const m = new Map<string, { n: number; contacts: number; covered: number; pilot: number }>();
    rows.forEach((r) => {
      if (!r.region) return;
      const e = m.get(r.region) ?? { n: 0, contacts: 0, covered: 0, pilot: 0 };
      e.n += 1;
      e.contacts += r.contactCount;
      e.covered += r.contactCount ? 1 : 0;
      e.pilot += r.discovery_status !== "NOT_STARTED" ? 1 : 0;
      m.set(r.region, e);
    });
    return m;
  }, [rows]);
  const val = (e?: { n: number; contacts: number; covered: number }) => (!e ? null : metric === "munis" ? e.n : metric === "contacts" ? e.contacts : e.covered / e.n);
  const list = [...agg.entries()].sort((a, b) => (val(b[1]) ?? 0) - (val(a[1]) ?? 0));
  const option = useCallback((t: ChartTokens) => {
    const data = Object.keys(GEO_TO_REGION).map((g) => ({ name: g, value: val(agg.get(GEO_TO_REGION[g])) }));
    const max = Math.max(...data.map((d) => d.value ?? 0), metric === "coverage" ? 0.05 : 1);
    return {
      tooltip: { ...tooltipBase(t), formatter: (p: any) => { const e = agg.get(GEO_TO_REGION[p.name]); return e ? `<b>${regionLabel(GEO_TO_REGION[p.name])}</b><br/>${e.n} δήμοι · ${e.contacts} επαφές<br/>${e.covered} δήμοι με επαφές · ${e.pilot} πιλοτικοί` : `<b>${regionLabel(GEO_TO_REGION[p.name])}</b><br/>Δεν υπάρχουν δήμοι στο μητρώο`; } },
      visualMap: { min: 0, max, orient: "horizontal", left: 12, bottom: 10, itemWidth: 10, itemHeight: 110, text: [metric === "coverage" ? percent(max) : number(max), "0"], textStyle: { color: t.text3, fontSize: 11 }, inRange: { color: [t.mapLow, t.mapHigh] } },
      series: [{ type: "map", map: "greece", nameProperty: "shapeName", roam: false, selectedMode: false, layoutCenter: ["50%", "50%"], layoutSize: "95%", data,
        itemStyle: { areaColor: t.mapEmpty, borderColor: t.bg2, borderWidth: 1 }, emphasis: { itemStyle: { areaColor: t.accent2 }, label: { show: false } }, label: { show: false } }],
    };
  }, [agg, metric]);
  return (
    <div className="grid min-h-[480px] flex-1 grid-cols-12 gap-3">
      <GlassCard className="col-span-12 lg:col-span-8" title="Δήμοι ανά περιφέρεια"
        actions={<GlassTabs size="sm" value={metric} onChange={setMetric} tabs={[{ id: "munis", label: "Δήμοι" }, { id: "contacts", label: "Επαφές" }, { id: "coverage", label: "Κάλυψη" }]} />}>
        <EChart needsMap option={option} ariaLabel="Χάρτης δήμων ανά περιφέρεια" className="min-h-[440px] w-full flex-1" onEvents={{ click: (p) => GEO_TO_REGION[p.name] && agg.has(GEO_TO_REGION[p.name]) && onRegion(GEO_TO_REGION[p.name]) }} />
        <p className="px-4 pb-3 text-[11.5px] text-text-3">Κλικ σε περιφέρεια ανοίγει τον κατάλογο φιλτραρισμένο. Όρια: geoBoundaries (CC BY 4.0), EuroGeographics. Δεν σχεδιάζονται σημεία δήμων: η βάση δεν έχει επίσημες συντεταγμένες.</p>
      </GlassCard>
      <GlassCard className="col-span-12 lg:col-span-4" title="Περιφέρειες" bodyClass="px-2 pb-2">
        <ul className="divide-y divide-[var(--hairline)]" aria-label="Πίνακας περιφερειών">
          {list.map(([r, e]) => (
            <li key={r}>
              <button onClick={() => onRegion(r)} className="flex w-full items-center gap-3 rounded-md px-2.5 py-2 text-left text-[12.5px] transition-ui hover:bg-[var(--row-hover)]">
                <span className="min-w-0 flex-1 truncate text-text-1">{regionLabel(r)}</span>
                <span className="num w-10 text-right text-text-2">{e.n}</span>
                <span className="num w-14 text-right text-text-3">{e.contacts} επ.</span>
                <span className="w-16"><Meter value={e.covered / e.n} label={`${regionLabel(r)}: ${percent(e.covered / e.n)} κάλυψη`} /></span>
              </button>
            </li>
          ))}
        </ul>
      </GlassCard>
    </div>
  );
}

/* "Update database": shows the real runs. Starting runs is wired in Stage B, and nationwide runs need explicit approval. */
function DiscoveryDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  const munis = useMunicipalities();
  const runs = useMemo(() => [...(munis.model?.raw.discovery_runs ?? [])].sort((a, b) => b.started_at.localeCompare(a.started_at)), [munis.model]);
  const st = munis.model?.stats;
  const totals = runs.reduce((s, r) => ({ pages: s.pages + r.pages_scanned, found: s.found + r.contacts_found, errors: s.errors + r.errors }), { pages: 0, found: 0, errors: 0 });
  return (
    <GlassDrawer
      open={open}
      onClose={onClose}
      width={600}
      title="Ενημέρωση βάσης δήμων"
      subtitle={<p className="mt-1 text-[13px] text-text-2">Ανακάλυψη επαφών από τους επίσημους ιστότοπους των δήμων</p>}
      footer={
        <>
          <GlassTooltip label="Συνδέεται με τη μηχανή ανακάλυψης στο Stage B">
            <span><GlassButton variant="primary" icon={DatabaseZap} disabled>Συνέχεια πιλοτικού</GlassButton></span>
          </GlassTooltip>
          <GlassTooltip label="Απαιτείται ρητή έγκριση πριν από οποιαδήποτε πανελλαδική εκτέλεση">
            <span><GlassButton disabled>Όλοι οι δήμοι (απαιτεί έγκριση)</GlassButton></span>
          </GlassTooltip>
          <span className="flex-1" />
          <GlassButton variant="ghost" onClick={onClose}>Κλείσιμο</GlassButton>
        </>
      }
    >
      <div className="space-y-5">
        <div className="flex gap-3 rounded-lg border border-[color-mix(in_oklab,var(--warning)_35%,transparent)] bg-warning-soft p-3.5 text-[13px]">
          <ShieldAlert size={18} className="mt-0.5 shrink-0 text-warning" aria-hidden />
          <div>
            <div className="font-medium text-text-1">Πιλοτικός περιορισμός σε ισχύ</div>
            <p className="mt-0.5 text-text-2">Η ενημέρωση τρέχει μόνο για {st?.pilot ?? 10} πιλοτικούς δήμους. Η εκτέλεση για όλους τους {st?.total ?? 332} δήμους δεν ξεκινά από αυτή την οθόνη χωρίς ρητή έγκριση. Σε αυτό το πρωτότυπο τα κουμπιά είναι ανενεργά· η κατάσταση παρακάτω είναι η πραγματική.</p>
          </div>
        </div>

        <dl className="grid grid-cols-4 gap-3">
          {[["Εκτελέσεις", runs.length], ["Σελίδες", totals.pages], ["Επαφές που βρέθηκαν", totals.found], ["Σφάλματα", totals.errors]].map(([l, v]) => (
            <div key={l as string} className="rounded-lg border border-line p-3">
              <dt className="text-[11.5px] text-text-3">{l}</dt>
              <dd className={cn("num mt-1 text-[18px] font-semibold", l === "Σφάλματα" && (v as number) > 0 && "text-warning")}>{number(v as number)}</dd>
            </div>
          ))}
        </dl>

        <div>
          <div className="mb-1.5 flex justify-between text-[12.5px]"><span className="text-text-2">Συνολική πρόοδος</span><span className="num text-text-3">{st?.processed} / {st?.total}</span></div>
          <Meter value={st?.discoveryShare ?? 0} label="Συνολική πρόοδος ενημέρωσης" />
        </div>

        <section>
          <h3 className="mb-2 text-[13px] font-semibold">Εκτελέσεις</h3>
          {runs.length === 0 ? (
            <p className="text-[13px] text-text-3">Δεν έχει γίνει καμία εκτέλεση ακόμη.</p>
          ) : (
            <ul className="divide-y divide-[var(--hairline)] rounded-lg border border-line">
              {runs.map((r) => {
                const d = discovery(r.status);
                const start = parseDate(r.started_at, true);
                const end = parseDate(r.completed_at, true);
                const mins = start && end ? Math.max(1, Math.round((end.getTime() - start.getTime()) / 60000)) : null;
                return (
                  <li key={r.id} className="flex items-center gap-3 px-3 py-2.5 text-[12.5px]">
                    <a href={href("municipality", String(r.municipality_id))} className="min-w-0 flex-1 truncate text-text-1 hover:text-accent-strong">{titleCase(r.name_el)}</a>
                    <span className="num w-20 text-right text-text-3">{r.pages_scanned} σελ.</span>
                    <span className="num w-20 text-right text-text-2">{r.contacts_found} επαφές</span>
                    <span className="num w-14 text-right text-text-3">{mins ? `${mins}′` : "—"}</span>
                    <GlassBadge tone={d.tone}>{d.label}</GlassBadge>
                  </li>
                );
              })}
            </ul>
          )}
          <p className="mt-2 text-[11.5px] text-text-3">Από τον πίνακα discovery_runs της τοπικής βάσης (μόνο ανάγνωση). Ώρες σε τοπική ώρα.</p>
        </section>
      </div>
    </GlassDrawer>
  );
}

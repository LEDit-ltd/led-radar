import { useEffect, useMemo, useState } from "react";
import { CircleCheck, Copy, ExternalLink, Filter, MonitorPlay, Search, Star, Timer, X, SearchX } from "lucide-react";
import { GlassHeader } from "@/components/shell/Header";
import { GlassButton, GlassCard, GlassInput, GlassSelect, GlassTabs, EmptyState } from "@/components/glass";
import { copy } from "@/components/glass/overlays";
import { DataTable, type Col } from "@/components/table/DataTable";
import { CategoryBadge, Countdown, PageBody, StatusDot, TenderActions, TenderBody, TenderDrawer, TenderTitle, openOriginal } from "@/components/domain";
import { useMediaQuery } from "@/lib/useMediaQuery";
import { cn, date, money, moneyShort, number, parseDate, titleCase, sentenceCase } from "@/lib/format";
import { deadlineInfo } from "@/lib/deadline";
import { regionLabel, REGION_LABEL } from "@/lib/regions";
import { matches } from "@/lib/text";
import { useRouter } from "@/store/router";
import { useUi } from "@/store/ui";
import { useTenders, type TenderRow } from "@/data/queries";

type Tab = "open" | "closed" | "fav" | "new";
type Cat = "all" | "led" | "timing";

export function Tenders() {
  const tenders = useTenders();
  const { route, setParam } = useRouter();
  const toggleFav = useUi((s) => s.toggleFavourite);
  const markRead = useUi((s) => s.markRead);
  const tab = (route.params.get("tab") as Tab) || "open";
  const [cat, setCat] = useState<Cat>("all");
  const [q, setQ] = useState("");
  const [source, setSource] = useState("all");
  const [region, setRegion] = useState("all");
  const [published, setPublished] = useState("all");
  const [minBudget, setMinBudget] = useState("");
  const [maxBudget, setMaxBudget] = useState("");
  const [minScore, setMinScore] = useState("0");
  const [selected, setSelected] = useState<string | null>(null);
  const drawerId = route.params.get("drawer");
  const drawerRow = tenders.rows.find((r) => r.id === drawerId) ?? null;
  useEffect(() => {
    if (drawerId) setSelected(drawerId);
  }, [drawerId]);
  // Split view on wide screens: the selected tender stays visible next to the table.
  const wide = useMediaQuery("(min-width: 1600px)");
  const selRow = tenders.rows.find((r) => r.id === selected) ?? null;

  const inTab = useMemo(() => {
    const r = tenders.rows;
    return {
      open: r.filter((x) => x.status === "open"),
      closed: r.filter((x) => x.status === "closed"),
      fav: r.filter((x) => x.favourite),
      new: r.filter((x) => x.status === "open" && (x.isNew || x.unread)),
    };
  }, [tenders.rows]);

  const base = inTab[tab];
  const split = useMemo(() => {
    const s = (c: "led" | "timing") => {
      const l = base.filter((r) => r.cat === c);
      return { n: l.length, v: l.reduce((a, r) => a + (r.budget ?? 0), 0) };
    };
    return { led: s("led"), timing: s("timing") };
  }, [base]);

  const rows = useMemo(() => {
    const lo = minBudget ? Number(minBudget) : null;
    const hi = maxBudget ? Number(maxBudget) : null;
    const since = published === "all" ? null : Date.now() - Number(published) * 86_400_000;
    return base.filter((r) =>
      (cat === "all" || r.cat === cat) &&
      (source === "all" || r.source === source) &&
      (region === "all" || (region === "none" ? !r.admin_region : r.admin_region === region)) &&
      (lo == null || (r.budget ?? 0) >= lo) &&
      (hi == null || (r.budget ?? 0) <= hi) &&
      r.score >= Number(minScore) &&
      (!since || (parseDate(r.published)?.getTime() ?? 0) >= since) &&
      (!q || matches(`${r.title} ${r.authority} ${r.ref} ${r.region ?? ""} ${r.reasons.join(" ")}`, q)),
    );
  }, [base, cat, source, region, minBudget, maxBudget, published, minScore, q]);

  const active = [cat !== "all", source !== "all", region !== "all", !!minBudget || !!maxBudget, published !== "all", minScore !== "0", !!q].filter(Boolean).length;
  const reset = () => {
    setCat("all"); setSource("all"); setRegion("all"); setMinBudget(""); setMaxBudget(""); setPublished("all"); setMinScore("0"); setQ("");
  };

  const sources = useMemo(() => [...new Set(tenders.rows.map((r) => r.source))], [tenders.rows]);
  const regions = useMemo(() => [...new Set(tenders.rows.map((r) => r.admin_region).filter(Boolean) as string[])].sort((a, b) => regionLabel(a).localeCompare(regionLabel(b), "el")), [tenders.rows]);

  const columns = useMemo<Col<TenderRow>[]>(() => [
    {
      id: "fav", header: "", size: 40, enableSorting: false, enableResizing: false, meta: { label: "Αγαπημένο", hideable: false, text: (r) => (r.favourite ? "★" : "") },
      cell: ({ row }) => (
        <button
          onClick={(e) => { e.stopPropagation(); toggleFav(row.original.id); }}
          aria-label={row.original.favourite ? "Αφαίρεση από τα αγαπημένα" : "Προσθήκη στα αγαπημένα"}
          aria-pressed={row.original.favourite}
          className={cn("grid size-6 place-items-center rounded-sm transition-ui hover:bg-[var(--row-hover)]", row.original.favourite ? "text-warning" : "text-text-3 opacity-60 hover:opacity-100")}
        >
          <Star size={14} fill={row.original.favourite ? "currentColor" : "none"} />
        </button>
      ),
    },
    { id: "status", header: "Κατάσταση", size: 128, accessorFn: (r) => (r.status === "closed" ? 3 : r.isNew ? 0 : r.unread ? 1 : 2), meta: { text: (r) => (r.status === "closed" ? "Έληξε" : r.isNew ? "Νέος" : r.unread ? "Μη αναγνωσμένος" : "Αναγνωσμένος") }, cell: ({ row }) => <StatusDot row={row.original} /> },
    { id: "cat", header: "Κατηγορία", size: 140, accessorKey: "cat", meta: { text: (r) => (r.cat === "timing" ? "Χρονομέτρηση" : "Οθόνες LED") }, cell: ({ row }) => <CategoryBadge cat={row.original.cat} /> },
    {
      id: "title", header: "Τίτλος", minSize: 260, accessorKey: "title", meta: { text: (r) => r.title },
      cell: ({ row }) => <span className={cn("truncate", row.original.unread ? "font-medium text-text-1" : "text-text-1")} title={row.original.title}>{sentenceCase(row.original.title)}</span>,
    },
    { id: "authority", header: "Φορέας", size: 230, accessorKey: "authority", cell: ({ row }) => <span className="truncate text-text-2" title={row.original.authority}>{titleCase(row.original.authority)}</span> },
    { id: "budget", header: "Προϋπολογισμός", size: 140, accessorFn: (r) => r.budget ?? -1, meta: { align: "right", text: (r) => r.budget }, cell: ({ row }) => <span className="num text-text-1">{money(row.original.budget)}</span> },
    { id: "published", header: "Δημοσίευση", size: 112, accessorFn: (r) => r.published ?? "", meta: { text: (r) => date(r.published) }, cell: ({ row }) => <span className="num text-text-2">{date(row.original.published)}</span> },
    { id: "deadline", header: "Προθεσμία", size: 112, accessorFn: (r) => r.deadline ?? "", meta: { text: (r) => date(r.deadline) }, cell: ({ row }) => <span className="num text-text-2">{date(row.original.deadline)}</span> },
    { id: "remaining", header: "Απομένουν", size: 140, accessorFn: (r) => deadlineInfo(r.deadline).days ?? 1e9, meta: { text: (r) => deadlineInfo(r.deadline).label }, cell: ({ row }) => <Countdown deadline={row.original.deadline} /> },
    { id: "region", header: "Περιφέρεια", size: 160, accessorFn: (r) => regionLabel(r.admin_region), cell: ({ row }) => <span className="truncate text-text-2">{row.original.admin_region ? regionLabel(row.original.admin_region) : "—"}</span> },
    { id: "source", header: "Πηγή", size: 92, accessorKey: "source", cell: ({ row }) => <span className="text-text-2">{row.original.source}</span> },
    { id: "ref", header: "ΑΔΑΜ / Αρ.", size: 160, accessorKey: "ref", cell: ({ row }) => <span className="num truncate text-text-3">{row.original.ref}</span> },
    {
      id: "score", header: "Συνάφεια", size: 112, accessorKey: "score", meta: { align: "right" },
      cell: ({ row }) => (
        <span className="flex items-center gap-2">
          <span className="h-1 w-10 overflow-hidden rounded-full bg-[var(--row-hover)]" aria-hidden><span className="block h-full rounded-full bg-accent-2" style={{ width: `${row.original.score}%` }} /></span>
          <span className="num w-7 text-right text-text-2">{row.original.score}</span>
        </span>
      ),
    },
  ], [toggleFav]);

  const open = (r: TenderRow) => setParam("drawer", r.id);

  return (
    <>
      <GlassHeader title="Διαγωνισμοί" />
      <PageBody className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <GlassTabs
            value={tab}
            onChange={(v) => setParam("tab", v === "open" ? undefined : v)}
            tabs={[
              { id: "open", label: "Ενεργοί", count: inTab.open.length },
              { id: "new", label: "Νέοι και μη αναγνωσμένοι", count: inTab.new.length },
              { id: "closed", label: `Έληξαν (${tenders.recentDays} ημ.)`, count: inTab.closed.length },
              { id: "fav", label: "Αγαπημένα", count: inTab.fav.length },
            ]}
          />
          <span className="ml-auto text-[12px] text-text-3">Κλικ για λεπτομέρειες · διπλό κλικ ανοίγει τη διακήρυξη · δεξί κλικ για ενέργειες</span>
        </div>

        {/* LED vs timing: the two product lines, also the quickest filter */}
        <div className="grid grid-cols-2 gap-3">
          {(["led", "timing"] as const).map((c) => {
            const on = cat === c;
            const Icon = c === "led" ? MonitorPlay : Timer;
            return (
              <button
                key={c}
                onClick={() => setCat(on ? "all" : c)}
                aria-pressed={on}
                className={cn("glass flex items-center gap-4 rounded-lg px-4 py-3 text-left transition-ui", on ? "border-[var(--accent-line)] shadow-[0_0_0_1px_var(--accent-line)]" : "hover:border-[var(--glass-border-strong)]")}
              >
                <span className={cn("grid size-10 place-items-center rounded-lg", c === "led" ? "bg-accent-soft text-accent-strong" : "bg-[color-mix(in_oklab,var(--accent-2)_14%,transparent)] text-accent-2")}><Icon size={20} strokeWidth={1.6} /></span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[13px] font-medium text-text-1">{c === "led" ? "Οθόνες LED" : "Χρονομέτρηση και πίνακες αποτελεσμάτων"}</span>
                  <span className="block text-[12px] text-text-3">{c === "led" ? "Οθόνες, video walls, πινακίδες LED" : "Χρονόμετρα, scoreboards, ηλεκτρονική χρονομέτρηση"}</span>
                </span>
                <span className="text-right">
                  <span className="num block text-[20px] leading-none font-semibold">{split[c].n}</span>
                  <span className="num block pt-1 text-[12px] text-text-2">{moneyShort(split[c].v)}</span>
                </span>
              </button>
            );
          })}
        </div>

        <div className="flex min-h-[420px] flex-1 gap-3">
        <GlassCard className="min-w-0 flex-1">
          <DataTable
            id="tenders"
            ariaLabel="Πίνακας διαγωνισμών"
            className="h-full"
            data={rows}
            columns={columns}
            getRowId={(r) => r.id}
            loading={tenders.isLoading}
            selectedId={selected}
            onSelect={(r) => setSelected(r.id)}
            onRowClick={wide ? undefined : open}
            onOpen={open}
            onActivate={openOriginal}
            initialSort={tab === "closed" ? [{ id: "deadline", desc: true }] : [{ id: "remaining", desc: false }]}
            exportName="ledit-radar-diagonismoi"
            defaultHidden={["published", "region", "source", "ref"]}
            rowActions={[
              { id: "open", label: "Λεπτομέρειες", icon: Filter, run: open },
              { id: "orig", label: "Άνοιγμα πρωτοτύπου", icon: ExternalLink, run: (r) => window.open(r.url, "_blank", "noopener,noreferrer") },
              { id: "link", label: "Αντιγραφή συνδέσμου", icon: Copy, run: (r) => copy(r.url, "Ο σύνδεσμος αντιγράφηκε") },
              { id: "read", label: "Σήμανση ως αναγνωσμένος", icon: CircleCheck, run: (r) => markRead([r.id]) },
              { id: "fav", label: "Αγαπημένο / αφαίρεση", icon: Star, run: (r) => toggleFav(r.id) },
            ]}
            toolbar={
              <>
                <GlassInput icon={Search} label="Αναζήτηση" placeholder="Τίτλος, φορέας, ΑΔΑΜ…" value={q} onChange={(e) => setQ(e.target.value)} className="w-[260px]"
                  trailing={q && <button aria-label="Καθαρισμός" onClick={() => setQ("")} className="mr-1.5 text-text-3 hover:text-text-1"><X size={14} /></button>} />
                <GlassSelect label="Πηγή" value={source} onChange={setSource} width={170} options={[{ id: "all", label: "Όλες οι πηγές" }, ...sources.map((s) => ({ id: s, label: s }))]} />
                <GlassSelect label="Περιφέρεια" value={region} onChange={setRegion} width={230}
                  options={[{ id: "all", label: "Όλες οι περιφέρειες" }, ...regions.map((r) => ({ id: r, label: REGION_LABEL[r] ?? r })), { id: "none", label: "Χωρίς αντιστοίχιση" }]} />
                <GlassSelect label="Δημοσίευση" value={published} onChange={setPublished} width={190}
                  options={[{ id: "all", label: "Κάθε ημερομηνία" }, { id: "7", label: "Τελευταίες 7 ημέρες" }, { id: "30", label: "Τελευταίες 30 ημέρες" }, { id: "90", label: "Τελευταίες 90 ημέρες" }]} />
                <GlassSelect label="Συνάφεια" value={minScore} onChange={setMinScore} width={170}
                  options={[{ id: "0", label: "Κάθε συνάφεια" }, { id: "70", label: "Συνάφεια 70+" }, { id: "85", label: "Συνάφεια 85+" }]} />
                <div className="flex items-center gap-1">
                  <GlassInput label="Ελάχιστος προϋπολογισμός" inputMode="numeric" placeholder="€ από" value={minBudget} onChange={(e) => setMinBudget(e.target.value.replace(/\D/g, ""))} className="w-[92px]" />
                  <span className="text-text-3">–</span>
                  <GlassInput label="Μέγιστος προϋπολογισμός" inputMode="numeric" placeholder="€ έως" value={maxBudget} onChange={(e) => setMaxBudget(e.target.value.replace(/\D/g, ""))} className="w-[92px]" />
                </div>
                {active > 0 && <GlassButton variant="ghost" size="sm" icon={X} onClick={reset}>Καθαρισμός ({active})</GlassButton>}
              </>
            }
            empty={
              <EmptyState icon={SearchX} title={base.length ? "Κανένας διαγωνισμός με αυτά τα φίλτρα" : tab === "fav" ? "Δεν έχεις αγαπημένα ακόμη" : "Δεν υπάρχουν διαγωνισμοί εδώ"}>
                {base.length ? <>Δοκίμασε λιγότερα φίλτρα. <button className="text-accent-strong hover:underline" onClick={reset}>Καθαρισμός φίλτρων</button></> : tab === "fav" ? "Πάτησε το αστέρι σε έναν διαγωνισμό για να τον κρατήσεις εδώ." : `Ο έλεγχος γίνεται κάθε 30 λεπτά.`}
              </EmptyState>
            }
          />
        </GlassCard>
        {wide && (
          <GlassCard className="w-[440px] shrink-0 overflow-hidden" aria-label="Επιλεγμένος διαγωνισμός">
            {selRow ? (
              <>
                <div className="hairline-b px-5 pt-4 pb-3.5"><TenderTitle row={selRow} /></div>
                <div className="scroll-area min-h-0 flex-1 px-5 py-4"><TenderBody row={selRow} /></div>
                <div className="hairline-t flex flex-wrap items-center gap-2 px-4 py-3"><TenderActions row={selRow} compact /></div>
              </>
            ) : (
              <EmptyState icon={MonitorPlay} title="Επίλεξε έναν διαγωνισμό" className="flex-1">
                Οι λεπτομέρειες εμφανίζονται εδώ. Διπλό κλικ ανοίγει το έγγραφο της διακήρυξης, όπως στην τρέχουσα εφαρμογή.
              </EmptyState>
            )}
          </GlassCard>
        )}
        </div>
        <p className="text-[11.5px] text-text-3">
          {number(rows.length)} εμφανίζονται · σύνολο προϋπολογισμού {money(rows.reduce((s, r) => s + (r.budget ?? 0), 0))}. Η κατάσταση «αναγνωσμένος» διαβάζεται από το ιστορικό της τρέχουσας εφαρμογής.
        </p>
      </PageBody>
      <TenderDrawer row={drawerRow} onClose={() => setParam("drawer", undefined)} />
    </>
  );
}

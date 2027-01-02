import { useMemo, useState } from "react";
import { Check, DatabaseZap, Download, Search, X } from "lucide-react";
import { GlassHeader } from "@/components/shell/Header";
import { EmptyState, GlassButton, GlassCard, GlassInput, GlassSelect } from "@/components/glass";
import { notify } from "@/components/glass/overlays";
import { PageBody } from "@/components/domain";
import { ContactDrawer, ContactsTable, contactRows, type ContactRow } from "@/components/domain/contacts";
import { ReadOnlyNotice } from "@/components/domain/contacts";
import { cn, number, titleCase } from "@/lib/format";
import { regionLabel, REGION_LABEL } from "@/lib/regions";
import { matches } from "@/lib/text";
import { useRouter } from "@/store/router";
import { ALL_ROLES, api, contactByKey, downloadWorkbook, ROLE_LABEL, useIntel, type IContact, type RoleKey } from "@/data/intel";
import { useQueryClient } from "@tanstack/react-query";

/** Toggle filters; several can be on at once (AND). Ids are also accepted from the URL (?f=review,primary). */
const CHIPS: { id: string; label: string; test: (c: IContact) => boolean }[] = [
  { id: "primary", label: "Κύρια τμήματα", test: (c) => c.intel.tier === 1 },
  { id: "secondary", label: "Δευτερεύοντα", test: (c) => c.intel.tier === 2 },
  { id: "relevant", label: "Σχετικές LEDit", test: (c) => c.eligible && c.intel.tier < 3 && c.intel.relevance >= 50 },
  { id: "verified", label: "Επιβεβαιωμένες", test: (c) => c.review_state === "CONFIRMED" || c.review_state === "CORRECTED" },
  { id: "unverified", label: "Μη ελεγμένες", test: (c) => c.review_state === "UNREVIEWED" },
  { id: "review", label: "Χρειάζονται έλεγχο", test: (c) => c.review_state === "UNREVIEWED" && (c.verification_status === "NEEDS_REVIEW" || c.intel.supplier_suspect || c.intel.third_party || !!c.intel.role_mismatch) },
  { id: "noemail", label: "Χωρίς email", test: (c) => !c.email },
  { id: "nophone", label: "Χωρίς τηλέφωνο", test: (c) => !c.phone },
  { id: "preferred", label: "Προτιμώμενες", test: (c) => c.preferred_for.length > 0 },
  { id: "recommended", label: "Προτεινόμενες", test: (c) => c.recommended_for.length > 0 },
  { id: "approved", label: "Εγκρίθηκαν για επικοινωνία", test: (c) => c.approved_outreach },
];

export function Contacts() {
  const intel = useIntel();
  const qc = useQueryClient();
  const { route, setParam } = useRouter();
  const I = intel.data ?? null;
  const chips = new Set((route.params.get("f") ?? "").split(",").filter(Boolean));
  const muni = route.params.get("m") ?? "all";
  const [region, setRegion] = useState("all");
  const [role, setRole] = useState<"all" | RoleKey>("all");
  const [q, setQ] = useState("");
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);

  const all = useMemo(() => contactRows(I), [I]);
  const munis = useMemo(() => (I?.data.municipalities ?? []).filter((m) => m.contact_count > 0).sort((a, b) => a.name_el.localeCompare(b.name_el, "el")), [I]);
  const regions = useMemo(() => [...new Set(all.map((c) => c.region).filter(Boolean) as string[])].sort((a, b) => regionLabel(a).localeCompare(regionLabel(b), "el")), [all]);
  const rows = useMemo(() => all.filter((c) =>
    (muni === "all" || c.official_code === muni) && (region === "all" || c.region === region) && (role === "all" || c.intel.roles.includes(role)) &&
    CHIPS.every((ch) => !chips.has(ch.id) || ch.test(c)) &&
    (!q || matches(`${c.email ?? ""} ${c.phone ?? ""} ${c.contact_name ?? ""} ${c.job_title ?? ""} ${c.department_name_el ?? ""} ${c.municipality}`, q)),
  ), [all, muni, region, role, q, route.params]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggleChip = (id: string) => {
    const next = new Set(chips);
    if (next.has(id)) next.delete(id); else next.add(id);
    if (id === "primary") next.delete("secondary");
    if (id === "secondary") next.delete("primary");
    if (id === "verified") next.delete("unverified");
    if (id === "unverified") next.delete("verified");
    setParam("f", next.size ? [...next].join(",") : undefined);
  };
  const active = chips.size + [muni !== "all", region !== "all", role !== "all", !!q].filter(Boolean).length;
  const reset = () => { setParam("f", undefined); setParam("m", undefined); setRegion("all"); setRole("all"); setQ(""); };

  const sel = route.params.get("contact");
  const [selCode, selKey] = sel ? [sel.slice(0, sel.indexOf("|")), sel.slice(sel.indexOf("|") + 1)] : [null, null];
  const selMuni = I?.data.municipalities.find((m) => m.official_code === selCode) ?? null;
  const current = selMuni ? contactByKey(I!.data, selMuni.id, selKey) : undefined;
  const open = (c: ContactRow) => setParam("contact", `${c.official_code}|${c.key}`);

  const tickedRows = rows.filter((c) => checked.has(`${c.official_code}|${c.key}`));
  const confirmSelected = async () => {
    setBusy(true);
    let ok = 0;
    for (const c of tickedRows) {
      if (c.review_state === "CONFIRMED" || c.review_state === "CORRECTED") continue;
      try { await api("contacts/action", { code: c.official_code, key: c.key, action: "confirm" }); ok++; } catch { /* reported below */ }
    }
    setBusy(false);
    qc.invalidateQueries({ queryKey: ["intel"] });
    notify({ tone: ok ? "success" : "warning", title: `${ok} επαφές επιβεβαιώθηκαν`, body: ok < tickedRows.length ? "Οι υπόλοιπες ήταν ήδη επιβεβαιωμένες ή δεν αποθηκεύτηκαν." : undefined });
  };
  const exportAll = async () => {
    try {
      const codes = [...new Set((tickedRows.length ? tickedRows : rows).map((c) => c.official_code))];
      const name = await downloadWorkbook(codes.length && codes.length < munis.length ? codes : undefined);
      notify({ tone: "success", title: "Βιβλίο Excel επαφών", body: `${name} · περιλαμβάνει το φύλλο «LEDIT Recommended Contacts»` });
    } catch (e) {
      notify({ tone: "warning", title: "Η εξαγωγή απέτυχε", body: (e as Error).message });
    }
  };

  if (!intel.isLoading && !I)
    return (
      <>
        <GlassHeader title="Επαφές" />
        <div className="grid flex-1 place-items-center">
          <EmptyState icon={DatabaseZap} title="Δεν υπάρχουν δεδομένα επαφών">Αναμένεται η βάση δήμων στο %APPDATA%\LEDitRadar\municipalities\municipalities.sqlite.</EmptyState>
        </div>
      </>
    );

  return (
    <>
      <GlassHeader
        title="Επαφές"
        crumbs={[{ label: "Πελατολόγιο" }]}
        actions={
          <>
            {I?.writable && tickedRows.length > 0 && <GlassButton icon={Check} loading={busy} onClick={confirmSelected}>Επιβεβαίωση {tickedRows.length} επιλεγμένων</GlassButton>}
            <GlassButton variant="primary" icon={Download} disabled={!I?.writable} onClick={exportAll} title={I?.writable ? undefined : "Απαιτεί την τοπική υπηρεσία επαφών"}>Βιβλίο Excel</GlassButton>
          </>
        }
      />
      <PageBody className="flex flex-col gap-3">
        {I && !I.writable && <ReadOnlyNotice />}
        <section className="flex flex-wrap items-center gap-1.5" aria-label="Γρήγορα φίλτρα">
          {CHIPS.map((ch) => {
            const on = chips.has(ch.id);
            const n = all.filter(ch.test).length;
            return (
              <button key={ch.id} type="button" aria-pressed={on} onClick={() => toggleChip(ch.id)}
                className={cn("inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-[12.5px] font-medium transition-ui",
                  on ? "border-[var(--accent-line)] bg-accent-soft text-accent-strong" : "border-line text-text-2 hover:border-line-strong hover:text-text-1")}>
                {on && <Check size={13} aria-hidden />}{ch.label}<span className="num text-[11.5px] opacity-75">{number(n)}</span>
              </button>
            );
          })}
        </section>
        <GlassCard className="min-h-[480px] flex-1">
          <ContactsTable
            id="all-contacts"
            rows={rows}
            showMunicipality
            loading={intel.isLoading}
            onOpen={open}
            checked={checked}
            onCheckedChange={setChecked}
            exportName="ledit-radar-epafes"
            toolbar={
              <>
                <GlassInput icon={Search} label="Αναζήτηση επαφής" placeholder="Email, τηλέφωνο, όνομα, τμήμα…" value={q} onChange={(e) => setQ(e.target.value)} className="w-[240px]"
                  trailing={q && <button aria-label="Καθαρισμός αναζήτησης" onClick={() => setQ("")} className="mr-1 grid size-6 place-items-center text-text-3 hover:text-text-1"><X size={14} /></button>} />
                <GlassSelect label="Δήμος" value={muni} width={240} onChange={(v) => setParam("m", v === "all" ? undefined : v)}
                  options={[{ id: "all", label: "Όλοι οι δήμοι" }, ...munis.map((m) => ({ id: m.official_code, label: `${titleCase(m.name_el).replace(/^Δήμος /, "")} (${m.contact_count})` }))]} />
                <GlassSelect label="Περιφέρεια" value={region} width={230} onChange={setRegion} options={[{ id: "all", label: "Όλες οι περιφέρειες" }, ...regions.map((r) => ({ id: r, label: REGION_LABEL[r] ?? r }))]} />
                <GlassSelect label="Τμήμα" value={role} width={250} onChange={setRole} options={[{ id: "all", label: "Όλα τα τμήματα" }, ...ALL_ROLES.map((r) => ({ id: r, label: ROLE_LABEL[r] }))]} />
                {active > 0 && <GlassButton variant="ghost" size="sm" icon={X} onClick={reset}>Καθαρισμός ({active})</GlassButton>}
              </>
            }
          />
        </GlassCard>
      </PageBody>
      <ContactDrawer c={current ?? null} m={selMuni} writable={!!I?.writable} initialEdit={route.params.get("edit") === "1"} onClose={() => { setParam("edit", undefined); setParam("contact", undefined); }} />
    </>
  );
}

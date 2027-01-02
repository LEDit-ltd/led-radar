import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Building, Check, Copy, Database, Download, ExternalLink, FileClock, FileSearch, Globe, Landmark, Lock, Mail, MessagesSquare,
  NotebookPen, RefreshCw, SearchX, ShieldAlert, UserPlus, X, Minus, Send,
} from "lucide-react";
import { GlassHeader } from "@/components/shell/Header";
import { EmptyState, GlassBadge, GlassButton, GlassCard, GlassInput, GlassSelect, GlassTabs, GlassTooltip, Meter } from "@/components/glass";
import { copy, notify } from "@/components/glass/overlays";
import { CategoryBadge, CompanyLogo, Countdown, Fact, PageBody } from "@/components/domain";
import { AddContactModal, ReadOnlyNotice, ContactDrawer, ContactsTable, contactRows, HistoryList, openUrl, RecommendedContacts, safeUrl, Score } from "@/components/domain/contacts";
import { date, dateTime, moneyShort, number, percent, relative, titleCase, sentenceCase, companyName } from "@/lib/format";
import { discovery, FIELD } from "@/lib/labels";
import { regionLabel } from "@/lib/regions";
import { fold } from "@/lib/text";
import { href, useRouter } from "@/store/router";
import { useCompetitors, useTenders } from "@/data/queries";
import {
  api, COMMERCIAL, contactByKey, downloadWorkbook, PRIMARY_ROLES, ROLE_LABEL, ROLE_SHORT, useAddNote, useCandidateDecision,
  useCommercialStatus, useHistory, useIntel, type CommercialStatus, type IMunicipality, type IntelResult, type RoleKey,
} from "@/data/intel";

type Tab = "overview" | "recommended" | "contacts" | "tenders" | "awards" | "facilities" | "communication" | "notes" | "sources";

export function MunicipalityProfile() {
  const { route, setParam } = useRouter();
  const intel = useIntel();
  const tenders = useTenders();
  const comps = useCompetitors();
  const I = intel.data ?? null;
  const m = I?.data.municipalities.find((r) => String(r.id) === route.id);
  const tab = (route.params.get("tab") as Tab) || "overview";
  const contactKey = route.params.get("contact");
  const [adding, setAdding] = useState<RoleKey | null>(null);
  const [tierFilter, setTierFilter] = useState<"all" | "primary" | "secondary" | "other">("all");

  const related = useMemo(() => {
    if (!m) return { tenders: [], awards: [] };
    const n = fold(m.name_el);
    return {
      tenders: tenders.rows.filter((r) => fold(r.authority) === n),
      awards: (comps.model?.awards ?? []).filter((a) => fold(a.org) === n).sort((a, b) => (b.date ?? "").localeCompare(a.date ?? "")),
    };
  }, [m, tenders.rows, comps.model]);

  if (!m || !I)
    return (
      <>
        <GlassHeader title="Δήμος" crumbs={[{ label: "Πελατολόγιο" }, { label: "Δήμοι", href: href("municipalities") }]} />
        <div className="grid flex-1 place-items-center">
          {intel.isLoading ? null : <EmptyState icon={SearchX} title="Ο δήμος δεν βρέθηκε"><a className="text-accent-strong hover:underline" href={href("municipalities")}>Επιστροφή στον κατάλογο</a></EmptyState>}
        </div>
      </>
    );

  const rows = contactRows(I, (c) => c.municipality_id === m.id);
  const shown = rows.filter((c) => tierFilter === "all" || (tierFilter === "primary" ? c.intel.tier === 1 : tierFilter === "secondary" ? c.intel.tier === 2 : c.intel.tier === 3));
  const openContact = (c: { key: string }) => setParam("contact", c.key);
  const current = contactByKey(I.data, m.id, contactKey);
  const facilities = rows.filter((c) => c.intel.roles.includes("SPORTS_FACILITIES"));
  const completeness = m.covered_roles.length / PRIMARY_ROLES.length;
  const lastRun = [...m.discovery_runs].sort((a, b) => b.started_at.localeCompare(a.started_at))[0];

  return (
    <>
      <GlassHeader
        title={titleCase(m.name_el)}
        crumbs={[{ label: "Πελατολόγιο" }, { label: "Δήμοι", href: href("municipalities") }, { label: regionLabel(m.region) }]}
        actions={<ProfileActions m={m} intel={I} onAdd={() => setAdding("PROCUREMENT")} onNote={() => setParam("tab", "notes")} />}
      />
      <PageBody className="flex flex-col gap-3">
        {!I.writable && <ReadOnlyNotice />}
        {/* identity strip */}
        <section className="glass grid grid-cols-12 gap-4 rounded-lg p-4" aria-label="Στοιχεία δήμου">
          <div className="col-span-12 flex items-start gap-3.5 lg:col-span-4">
            <span className="grid size-12 shrink-0 place-items-center rounded-lg bg-accent-soft text-accent-strong"><Landmark size={22} strokeWidth={1.6} aria-hidden /></span>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-1.5">
                <GlassBadge tone={discovery(m.discovery_status).tone}>{discovery(m.discovery_status).label}</GlassBadge>
                {m.searched && <GlassBadge tone="info">Πιλοτικός δήμος</GlassBadge>}
              </div>
              <p className="mt-1.5 text-[13px] text-text-2">{regionLabel(m.region)} · Π.Ε. {titleCase(m.regional_unit)}</p>
              <p className="num truncate text-[12.5px] text-text-3">{m.postal_address ?? "Χωρίς διεύθυνση"}</p>
            </div>
          </div>
          <dl className="col-span-12 grid grid-cols-2 gap-x-5 gap-y-2 sm:grid-cols-3 lg:col-span-5">
            <Fact label="ΑΦΜ"><CopyText v={m.afm} what="ΑΦΜ" /></Fact>
            <Fact label="Γενικό τηλέφωνο"><CopyText v={m.general_phone} what="Τηλέφωνο" /></Fact>
            <Fact label="Τελευταία αναζήτηση"><span className="num">{lastRun ? relative(lastRun.started_at, true) : "Ποτέ"}</span></Fact>
            <Fact label="Ιστότοπος" className="col-span-2">
              {safeUrl(m.website) ? <a href={m.website!} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-7 max-w-full items-center gap-1.5 hover:text-accent-strong"><Globe size={13} className="shrink-0 text-text-3" aria-hidden /><span className="truncate">{m.website!.replace(/^https?:\/\/(www\.)?/, "")}</span></a> : "—"}
            </Fact>
            <Fact label="Γενικό email"><CopyText v={m.general_email} what="Email" /></Fact>
          </dl>
          <div className="col-span-12 flex flex-col gap-2 lg:col-span-3">
            <div className="flex items-baseline justify-between">
              <span className="text-[12.5px] text-text-2">Πληρότητα επαφών</span>
              <span className="num text-[20px] font-semibold tracking-[-0.02em]">{m.covered_roles.length}/{PRIMARY_ROLES.length}</span>
            </div>
            <Meter value={completeness} label={`Κύρια τμήματα με προτεινόμενη επαφή: ${m.covered_roles.length} από ${PRIMARY_ROLES.length}`} tone={completeness >= 0.83 ? "success" : "accent"} />
            <div className="flex items-center justify-between gap-2 text-[12.5px]">
              <span className="text-text-2">Εμπορική κατάσταση</span>
              <CommercialSelect m={m} writable={I.writable} />
            </div>
          </div>
        </section>

        <div className="scroll-area -mx-1 overflow-x-auto px-1 pb-0.5">
          <GlassTabs
            value={tab}
            onChange={(v) => setParam("tab", v === "overview" ? undefined : v)}
            tabs={[
              { id: "overview", label: "Επισκόπηση" },
              { id: "recommended", label: "Προτεινόμενες Επαφές", count: m.recommended_count },
              { id: "contacts", label: "Όλες οι Επαφές", count: m.contact_count },
              { id: "tenders", label: "Διαγωνισμοί", count: related.tenders.length },
              { id: "awards", label: "Αναθέσεις", count: related.awards.length },
              { id: "facilities", label: "Εγκαταστάσεις", count: facilities.length },
              { id: "communication", label: "Επικοινωνία" },
              { id: "notes", label: "Σημειώσεις", count: m.notes.length },
              { id: "sources", label: "Πηγές" },
            ]}
          />
        </div>

        {tab === "overview" && <Overview m={m} intel={I} onOpen={openContact} goTab={(t) => setParam("tab", t)} />}
        {tab === "recommended" && <RecommendedContacts m={m} intel={I} onOpen={openContact} onAdd={(r) => setAdding(r)} />}
        {tab === "contacts" && (
          <GlassCard className="min-h-[460px] flex-1">
            <ContactsTable id="muni-contacts" rows={shown} onOpen={openContact} exportName={`ledit-radar-${m.official_code}-epafes`}
              toolbar={
                <>
                  <GlassTabs size="sm" value={tierFilter} onChange={setTierFilter} tabs={[
                    { id: "all", label: "Όλες", count: rows.length },
                    { id: "primary", label: "Κύριες", count: rows.filter((c) => c.intel.tier === 1).length },
                    { id: "secondary", label: "Δευτερεύουσες", count: rows.filter((c) => c.intel.tier === 2).length },
                    { id: "other", label: "Λοιπές", count: rows.filter((c) => c.intel.tier === 3).length },
                  ]} />
                  {I.writable && <GlassButton size="sm" icon={UserPlus} onClick={() => setAdding("PROCUREMENT")}>Νέα επαφή</GlassButton>}
                </>
              } />
          </GlassCard>
        )}
        {tab === "tenders" && <TendersTab rows={related.tenders} />}
        {tab === "awards" && <AwardsTab awards={related.awards} />}
        {tab === "facilities" && (
          <GlassCard title="Αθλητικές εγκαταστάσεις" actions={<span className="text-[12px] text-text-3">από τις επαφές του δήμου με τμήμα «Αθλητικές Εγκαταστάσεις»</span>} bodyClass="px-2 pb-2">
            {facilities.length === 0 ? (
              <EmptyState icon={Building} title="Δεν βρέθηκαν εγκαταστάσεις">Οι εγκαταστάσεις εμφανίζονται όταν οι επίσημες πηγές του δήμου αναφέρουν γήπεδα, κλειστά ή κολυμβητήρια με στοιχεία επικοινωνίας. Τίποτα δεν προστίθεται χωρίς πηγή.</EmptyState>
            ) : (
              <ul className="divide-y divide-[var(--hairline)]">
                {facilities.map((c) => (
                  <li key={c.key}>
                    <button onClick={() => openContact(c)} className="flex min-h-11 w-full items-center gap-3 rounded-md px-2.5 py-2 text-left hover:bg-[var(--row-hover)]">
                      <Building size={15} className="shrink-0 text-text-3" aria-hidden />
                      <span className="min-w-0 flex-1"><span className="block truncate text-[13px] text-text-1">{c.department_name_el ?? c.contact_name ?? "Εγκατάσταση"}</span><span className="num block truncate text-[12px] text-text-3">{[c.phone, c.email].filter(Boolean).join(" · ")}</span></span>
                      <Score value={c.intel.confidence} kind="confidence" compact />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </GlassCard>
        )}
        {tab === "communication" && <CommunicationTab m={m} intel={I} onOpen={openContact} />}
        {tab === "notes" && <NotesTab m={m} writable={I.writable} />}
        {tab === "sources" && <SourcesTab m={m} intel={I} />}
      </PageBody>
      <ContactDrawer c={current ?? null} m={m} writable={I.writable} initialEdit={route.params.get("edit") === "1"} onClose={() => { setParam("edit", undefined); setParam("contact", undefined); }} />
      <AddContactModal m={adding ? m : null} role={adding ?? undefined} onClose={() => setAdding(null)} />
    </>
  );
}

function CopyText({ v, what }: { v: string | null; what: string }) {
  if (!v) return <span className="text-text-3">—</span>;
  return (
    <button onClick={() => copy(v, `${what}: αντιγράφηκε`)} className="num group inline-flex min-h-7 max-w-full items-center gap-1.5 text-left hover:text-accent-strong" aria-label={`Αντιγραφή ${what}: ${v}`}>
      <span className="truncate">{v}</span><Copy size={12} className="shrink-0 opacity-40 group-hover:opacity-100" aria-hidden />
    </button>
  );
}

function CommercialSelect({ m, writable }: { m: IMunicipality; writable: boolean }) {
  const set = useCommercialStatus();
  if (!writable) return <GlassBadge tone="neutral">{COMMERCIAL[m.commercial_status]}</GlassBadge>;
  return <GlassSelect label="Εμπορική κατάσταση" value={m.commercial_status} width={200} onChange={(v: CommercialStatus) => set.mutate({ code: m.official_code, status: v })}
    options={(Object.keys(COMMERCIAL) as CommercialStatus[]).map((k) => ({ id: k, label: COMMERCIAL[k] }))} />;
}

/* ------------------------------------------------------------------ header actions */

interface RefreshState { running: boolean; official_code?: string; status?: string; summary?: any; stage?: string }

function ProfileActions({ m, intel, onAdd, onNote }: { m: IMunicipality; intel: IntelResult; onAdd: () => void; onNote: () => void }) {
  const qc = useQueryClient();
  const [exporting, setExporting] = useState(false);
  const refresh = useQuery({
    queryKey: ["refresh"],
    queryFn: () => api<RefreshState>("refresh"),
    enabled: intel.writable,
    refetchInterval: (q) => (q.state.data?.running ? 2000 : false),
  });
  const running = !!refresh.data?.running;
  const mine = refresh.data?.official_code === m.official_code;
  const wasRunning = useRef(false);
  useEffect(() => {
    if (!mine) return;
    if (running) { wasRunning.current = true; return; }
    if (!wasRunning.current || !refresh.data) return;
    wasRunning.current = false;
    qc.invalidateQueries({ queryKey: ["intel"] });
    const s = refresh.data.summary ?? {};
    notify(refresh.data.status === "FAILED"
      ? { tone: "warning", title: "Η ανανέωση απέτυχε", body: s.error }
      : { tone: "success", title: `Ανανέωση ${titleCase(m.name_el)}`, body: `${s.documents ?? 0} έγγραφα ΚΗΜΔΗΣ · ${s.kept ?? 0} επαφές αρχής (${s.new ?? 0} νέες) · ${s.rejected ?? 0} απορρίφθηκαν` });
  }, [running, mine, refresh.data, qc, m.name_el]);

  const start = async () => {
    try {
      await api("refresh", { code: m.official_code });
      wasRunning.current = true;
      refresh.refetch();
    } catch (e) {
      notify({ tone: "warning", title: "Η ανανέωση δεν ξεκίνησε", body: (e as Error).message });
    }
  };
  const exportOne = async () => {
    setExporting(true);
    try {
      const name = await downloadWorkbook([m.official_code]);
      notify({ tone: "success", title: "Εξαγωγή δήμου", body: name });
    } catch (e) {
      notify({ tone: "warning", title: "Η εξαγωγή απέτυχε", body: (e as Error).message });
    } finally {
      setExporting(false);
    }
  };
  const ro = "Απαιτεί την τοπική υπηρεσία επαφών (start_radar_v2.bat)";
  return (
    <>
      <GlassButton icon={ExternalLink} disabled={!safeUrl(m.website)} onClick={() => openUrl(m.website)}>Ιστότοπος</GlassButton>
      <GlassTooltip label={!intel.writable ? ro : !m.searched ? "Μόνο για τους πιλοτικούς δήμους· η πανελλαδική αναζήτηση δεν έχει εγκριθεί" : "Νέα ανάγνωση των επίσημων εγγράφων ΚΗΜΔΗΣ του δήμου για στοιχεία της αναθέτουσας αρχής"}>
        <span><GlassButton icon={RefreshCw} loading={running && mine} disabled={!intel.writable || !m.searched || (running && !mine)} onClick={start}>{running && mine ? "Ανανέωση…" : "Ανανέωση δήμου"}</GlassButton></span>
      </GlassTooltip>
      <GlassTooltip label={intel.writable ? "Excel με στοιχεία, επαφές και προτεινόμενες επαφές" : ro}>
        <span><GlassButton icon={Download} loading={exporting} disabled={!intel.writable} onClick={exportOne}>Εξαγωγή</GlassButton></span>
      </GlassTooltip>
      <GlassButton icon={NotebookPen} disabled={!intel.writable} onClick={onNote}>Σημείωση</GlassButton>
      <GlassButton variant="primary" icon={UserPlus} disabled={!intel.writable} onClick={onAdd}>Νέα επαφή</GlassButton>
    </>
  );
}

/* ------------------------------------------------------------------ tabs */

function Overview({ m, intel, onOpen, goTab }: { m: IMunicipality; intel: IntelResult; onOpen: (c: { key: string }) => void; goTab: (t: Tab) => void }) {
  const byKey = new Map(intel.data.contacts.filter((c) => c.municipality_id === m.id).map((c) => [c.key, c]));
  const cs = [...byKey.values()];
  return (
    <div className="grid grid-cols-12 gap-3">
      <GlassCard className="col-span-12 xl:col-span-7" title="Προτεινόμενες επαφές LEDit" actions={<GlassButton size="sm" variant="ghost" onClick={() => goTab("recommended")}>Όλες οι προτάσεις</GlassButton>} bodyClass="px-2 pb-2">
        <ul className="divide-y divide-[var(--hairline)]">
          {PRIMARY_ROLES.map((role) => {
            const c = m.recommendations[role]?.primary ? byKey.get(m.recommendations[role].primary!) : undefined;
            return (
              <li key={role}>
                <button disabled={!c} onClick={() => c && onOpen(c)} className="flex min-h-12 w-full items-center gap-3 rounded-md px-2.5 py-2 text-left enabled:hover:bg-[var(--row-hover)]">
                  <span className="w-56 shrink-0">
                    <span className="block truncate text-[12.5px] font-medium text-text-1">{ROLE_LABEL[role]}</span>
                    <span className="num block text-[11.5px] text-text-3">{m.recommendations[role]?.candidates ?? 0} υποψήφιες</span>
                  </span>
                  {c ? (
                    <>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[13px] text-text-1">{c.email ?? c.phone}</span>
                        <span className="block truncate text-[12px] text-text-3">{[c.contact_name, c.email && c.phone].filter(Boolean).join(" · ") || c.department_name_el || "—"}</span>
                      </span>
                      <span className="flex shrink-0 flex-col items-end gap-0.5"><Score value={c.intel.confidence} kind="confidence" reasons={c.intel.confidence_reasons} compact caption /><Score value={c.intel.relevance} kind="relevance" reasons={c.intel.relevance_reasons} compact caption /></span>
                    </>
                  ) : (
                    <span className="flex flex-1 items-center gap-1.5 text-[12.5px] text-text-3"><Minus size={13} aria-hidden />Λείπει</span>
                  )}
                </button>
              </li>
            );
          })}
        </ul>
      </GlassCard>
      <div className="col-span-12 flex flex-col gap-3 xl:col-span-5">
        <GlassCard title="Ποιότητα δεδομένων" bodyClass="px-4 pb-4">
          <dl className="grid grid-cols-3 gap-3">
            {[
              ["Επαφές", m.contact_count], ["Μοναδικά email", m.unique_emails], ["Μοναδικά τηλέφωνα", m.unique_phones],
              ["Κύριες", cs.filter((c) => c.intel.tier === 1).length], ["Προς έλεγχο", m.review_needed], ["Επιβεβαιωμένες", cs.filter((c) => c.review_state === "CONFIRMED" || c.review_state === "CORRECTED").length],
            ].map(([l, v]) => (
              <div key={l as string} className="rounded-md border border-line px-3 py-2"><dt className="text-[11.5px] text-text-3">{l}</dt><dd className="num text-[17px] font-semibold">{number(v as number)}</dd></div>
            ))}
          </dl>
          {m.missing_roles.length > 0 && (
            <p className="mt-3 flex flex-wrap items-center gap-1 text-[12.5px] text-text-2">Λείπουν: {m.missing_roles.map((r) => <GlassBadge key={r} tone="warning">{ROLE_SHORT[r]}</GlassBadge>)}</p>
          )}
          {m.supplier_suspects > 0 && <p className="mt-2 flex items-center gap-1.5 text-[12.5px] text-warning"><ShieldAlert size={14} aria-hidden />{m.supplier_suspects} πιθανές επαφές προμηθευτών (εκτός προτάσεων)</p>}
        </GlassCard>
        <GlassCard title="Αναζητήσεις" bodyClass="px-4 pb-4">
          {m.discovery_runs.length + m.refresh_runs.length === 0 ? (
            <p className="text-[13px] text-text-3">Δεν έχει γίνει ακόμη αναζήτηση. Ο δήμος δεν περιλαμβάνεται στο πιλοτικό.</p>
          ) : (
            <ul className="space-y-2 text-[12.5px]">
              {m.refresh_runs.map((r) => (
                <li key={`r${r.id}`} className="flex items-center gap-3">
                  <span className="num flex-1 text-text-2">{dateTime(r.started_at)}</span>
                  <span className="text-text-3">Έγγραφα ΚΗΜΔΗΣ{r.summary?.documents != null ? ` · ${r.summary.documents} έγγρ. · ${r.summary.kept} επαφές` : ""}</span>
                  <GlassBadge tone={r.status === "COMPLETED" ? "success" : r.status === "FAILED" ? "danger" : "warning"}>{r.status === "COMPLETED" ? "Ολοκληρώθηκε" : r.status === "FAILED" ? "Απέτυχε" : r.status === "RUNNING" ? "Τρέχει" : "Μερικώς"}</GlassBadge>
                </li>
              ))}
              {m.discovery_runs.map((r) => (
                <li key={r.id} className="flex items-center gap-3">
                  <span className="num flex-1 text-text-2">{dateTime(r.started_at, true)}</span>
                  <span className="num text-text-3">Ιστότοπος · {r.pages_scanned} σελ. · {r.contacts_found} επαφές{r.errors ? ` · ${r.errors} σφάλμ.` : ""}</span>
                  <GlassBadge tone={discovery(r.status).tone}>{discovery(r.status).label}</GlassBadge>
                </li>
              ))}
            </ul>
          )}
        </GlassCard>
      </div>
    </div>
  );
}

function TendersTab({ rows }: { rows: ReturnType<typeof useTenders>["rows"] }) {
  return (
    <GlassCard title="Διαγωνισμοί στο Radar" actions={<span className="text-[12px] text-text-3">ανοιχτοί και πρόσφατοι, οθόνες LED και χρονομέτρηση</span>} bodyClass="px-2 pb-2">
      {rows.length === 0 ? <EmptyState icon={FileClock} title="Κανένας ανοιχτός ή πρόσφατος διαγωνισμός" /> : (
        <ul className="divide-y divide-[var(--hairline)]">
          {rows.map((r) => (
            <li key={r.id}><a href={href("tenders", undefined, { drawer: r.id, tab: r.status === "closed" ? "closed" : undefined })} className="flex min-h-11 items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] hover:bg-[var(--row-hover)]">
              <CategoryBadge cat={r.cat} compact /><span className="min-w-0 flex-1 truncate">{sentenceCase(r.title)}</span>
              <span className="num shrink-0 text-text-2">{moneyShort(r.budget)}</span>
              {r.status === "open" ? <Countdown deadline={r.deadline} /> : <span className="text-text-3">έληξε</span>}
            </a></li>
          ))}
        </ul>
      )}
    </GlassCard>
  );
}

function AwardsTab({ awards }: { awards: NonNullable<ReturnType<typeof useCompetitors>["model"]>["awards"] }) {
  return (
    <GlassCard title="Αναθέσεις στη Διαύγεια" actions={<span className="text-[12px] text-text-3">οθόνες LED και χρονομέτρηση, από το 2023</span>} bodyClass="px-2 pb-2">
      {awards.length === 0 ? <EmptyState icon={FileClock} title="Καμία σχετική ανάθεση">Δεν βρέθηκαν αναθέσεις για οθόνες ή χρονομέτρηση από αυτόν τον δήμο.</EmptyState> : (
        <ul className="divide-y divide-[var(--hairline)]">
          {awards.map((a) => (
            <li key={a.ada + a.company} className="flex items-center gap-3 px-2.5 py-2.5">
              <CompanyLogo afm={a.afm} name={a.company} size={28} />
              <div className="min-w-0 flex-1">
                <div className="truncate text-[13px] text-text-1">{sentenceCase(a.subject)}</div>
                <div className="truncate text-[12px] text-text-3">{companyName(a.company)} · ΑΔΑ {a.ada}</div>
              </div>
              <div className="text-right"><div className="num text-[13px]">{moneyShort(a.amount)}</div><div className="num text-[11.5px] text-text-3">{date(a.date)}</div></div>
              <a href={a.url} target="_blank" rel="noopener noreferrer" aria-label="Άνοιγμα στη Διαύγεια" className="grid size-8 place-items-center rounded-md text-text-3 hover:bg-[var(--row-hover)] hover:text-accent-strong"><ExternalLink size={14} /></a>
            </li>
          ))}
        </ul>
      )}
    </GlassCard>
  );
}

function CommunicationTab({ m, intel, onOpen }: { m: IMunicipality; intel: IntelResult; onOpen: (c: { key: string }) => void }) {
  const approved = intel.data.contacts.filter((c) => c.municipality_id === m.id && c.approved_outreach);
  const history = useHistory(m.official_code, undefined, intel.writable);
  return (
    <div className="grid grid-cols-12 gap-3">
      <GlassCard className="col-span-12 xl:col-span-5" title="Εγκεκριμένες για επικοινωνία" bodyClass="px-2 pb-2">
        {approved.length === 0 ? (
          <EmptyState icon={Send} title="Καμία εγκεκριμένη επαφή">Η έγκριση δίνεται χειροκίνητα από την καρτέλα κάθε επαφής και είναι ξεχωριστή από τις προτάσεις. Η εφαρμογή δεν στέλνει μηνύματα.</EmptyState>
        ) : (
          <ul className="divide-y divide-[var(--hairline)]">
            {approved.map((c) => (
              <li key={c.key}><button onClick={() => onOpen(c)} className="flex min-h-11 w-full items-center gap-3 rounded-md px-2.5 py-2 text-left hover:bg-[var(--row-hover)]">
                <Mail size={14} className="shrink-0 text-text-3" aria-hidden /><span className="min-w-0 flex-1 truncate text-[13px]">{c.email ?? c.phone}</span><span className="text-[12px] text-text-3">{ROLE_SHORT[c.intel.role]}</span>
              </button></li>
            ))}
          </ul>
        )}
      </GlassCard>
      <GlassCard className="col-span-12 xl:col-span-7" title="Ιστορικό ενεργειών" bodyClass="px-4 pb-4">
        {intel.writable ? <HistoryList rows={history.data?.history ?? []} showContact /> : <EmptyState icon={MessagesSquare} title="Διαθέσιμο με την τοπική υπηρεσία" />}
      </GlassCard>
    </div>
  );
}

function NotesTab({ m, writable }: { m: IMunicipality; writable: boolean }) {
  const add = useAddNote();
  const [text, setText] = useState("");
  return (
    <GlassCard title="Ιδιωτικές σημειώσεις" actions={<span className="flex items-center gap-1 text-[12px] text-text-3"><Lock size={12} aria-hidden />μόνο σε αυτόν τον υπολογιστή</span>} bodyClass="px-4 pb-4">
      {writable && (
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim()) add.mutate({ code: m.official_code, body: text }, { onSuccess: () => setText("") }); }}>
          <GlassInput className="flex-1" label="Νέα σημείωση για τον δήμο" placeholder="Π.χ. ενδιαφέρον για οθόνη στο κλειστό γυμναστήριο…" value={text} onChange={(e) => setText(e.target.value)} maxLength={4000} />
          <GlassButton type="submit" variant="primary" icon={NotebookPen} disabled={!text.trim()} loading={add.isPending}>Προσθήκη σημείωσης</GlassButton>
        </form>
      )}
      <ul className="mt-3 space-y-2">
        {m.notes.map((n) => <li key={n.id} className="rounded-md border border-line px-3 py-2 text-[13px]"><span className="num block text-[11.5px] text-text-3">{dateTime(n.created_at)}</span>{n.body}</li>)}
        {!m.notes.length && <li className="text-[13px] text-text-3">Καμία σημείωση για τον δήμο.</li>}
      </ul>
    </GlassCard>
  );
}

function SourcesTab({ m, intel }: { m: IMunicipality; intel: IntelResult }) {
  const decide = useCandidateDecision();
  const pages = useMemo(() => {
    const by = new Map<string, { url: string; type: string; title: string | null; n: number }>();
    intel.data.contacts.filter((c) => c.municipality_id === m.id).forEach((c) => c.sources.forEach((s) => {
      const e = by.get(s.source_url) ?? { url: s.source_url, type: s.source_type, title: s.source_title, n: 0 };
      e.n += 1;
      by.set(s.source_url, e);
    }));
    return [...by.values()].sort((a, b) => b.n - a.n);
  }, [intel, m.id]);
  const pending = m.document_candidates.filter((d) => d.decision === "PENDING");
  return (
    <div className="grid grid-cols-12 gap-3">
      <GlassCard className="col-span-12" title={<h2 className="flex items-center gap-2 text-[15px] font-semibold"><FileSearch size={16} aria-hidden />Στοιχεία αρχής από έγγραφα ΚΗΜΔΗΣ</h2>}
        actions={<span className="text-[12px] text-text-3">μόνο προσκλήσεις του ίδιου ΑΦΜ · αποκλείονται «ΠΡΟΣ / οικονομικός φορέας / ανάδοχος»</span>} bodyClass="px-2 pb-2">
        {m.document_candidates.length + m.document_rejections.length === 0 ? (
          <p className="px-2.5 pb-3 text-[13px] text-text-3">Δεν έχει γίνει ακόμη έλεγχος εγγράφων. Χρησιμοποιήστε «Ανανέωση δήμου» (πιλοτικοί δήμοι).</p>
        ) : (
          <ul className="divide-y divide-[var(--hairline)]">
            {m.document_candidates.map((d) => (
              <li key={d.ckey + d.reference} className="flex items-center gap-3 px-2.5 py-2 text-[12.5px]">
                <GlassBadge tone="success" icon={Check}>Αρχή</GlassBadge>
                <span className="min-w-0 flex-1"><span className="block truncate text-text-1">{d.email ?? d.phone} {d.phone && d.email && <span className="num text-text-3">· {d.phone}</span>}</span>
                  <span className="block truncate text-text-3" title={d.evidence ?? undefined}>{d.department_type ? ROLE_LABEL[(d.department_type === "CULTURE_AND_SPORTS" ? "SPORTS" : d.department_type) as RoleKey] ?? d.department_type : "—"} · {d.evidence}</span></span>
                <a href={safeUrl(d.source_url) ?? undefined} target="_blank" rel="noopener noreferrer" className="num shrink-0 text-text-2 hover:text-accent-strong">{d.reference}</a>
                {d.decision === "PENDING" && intel.writable ? (
                  <span className="flex shrink-0 gap-1">
                    <GlassButton size="sm" icon={Check} onClick={() => decide.mutate({ code: m.official_code, key: d.ckey, reference: d.reference, decision: "ACCEPTED" })}>{(d as any).known ? "Επιβεβαίωση" : "Προσθήκη"}</GlassButton>
                    <GlassButton size="sm" variant="ghost" icon={X} aria-label="Απόρριψη ευρήματος" onClick={() => decide.mutate({ code: m.official_code, key: d.ckey, reference: d.reference, decision: "DISMISSED" })} />
                  </span>
                ) : <GlassBadge tone={d.decision === "ACCEPTED" ? "success" : d.decision === "DISMISSED" ? "neutral" : "info"}>{d.decision === "ACCEPTED" ? "Αποδεκτό" : d.decision === "DISMISSED" ? "Απορρίφθηκε" : "Προς απόφαση"}</GlassBadge>}
              </li>
            ))}
            {m.document_rejections.map((d, i) => (
              <li key={`x${i}`} className="flex items-center gap-3 px-2.5 py-2 text-[12.5px] opacity-80">
                <GlassBadge tone="danger" icon={X}>Εκτός</GlassBadge>
                <span className="min-w-0 flex-1"><span className="block truncate text-text-2 line-through decoration-text-3">{d.email}</span><span className="block truncate text-text-3">{d.reason}</span></span>
                <span className="num shrink-0 text-text-3">{d.reference}</span>
              </li>
            ))}
          </ul>
        )}
        {pending.length > 0 && <p className="px-2.5 pt-1 text-[11.5px] text-text-3">{pending.length} ευρήματα περιμένουν απόφαση· τίποτα δεν προστίθεται χωρίς έγκρισή σας.</p>}
      </GlassCard>
      <GlassCard className="col-span-12 xl:col-span-7" title="Σελίδες και έγγραφα επαφών" bodyClass="px-2 pb-2">
        {pages.length === 0 ? <EmptyState icon={Database} title="Δεν υπάρχουν πηγές επαφών" /> : (
          <ul className="divide-y divide-[var(--hairline)]">
            {pages.map((p) => (
              <li key={p.url} className="flex items-center gap-3 px-2.5 py-2 text-[12.5px]">
                <GlassBadge tone="neutral">{p.type}</GlassBadge>
                <span className="min-w-0 flex-1 truncate text-text-1" title={p.url}>{p.title || decodeURI(p.url)}</span>
                <span className="num shrink-0 text-text-2">{p.n} επαφές</span>
                {safeUrl(p.url) && <a href={p.url} target="_blank" rel="noopener noreferrer" aria-label={`Άνοιγμα ${p.url}`} className="grid size-8 shrink-0 place-items-center rounded-md text-text-3 hover:bg-[var(--row-hover)] hover:text-accent-strong"><ExternalLink size={14} /></a>}
              </li>
            ))}
          </ul>
        )}
      </GlassCard>
      <GlassCard className="col-span-12 xl:col-span-5" title="Προέλευση στοιχείων μητρώου" bodyClass="px-2 pb-2">
        {m.registry_sources.length === 0 ? <EmptyState icon={Database} title="Δεν υπάρχουν καταγεγραμμένες πηγές" /> : (
          <ul className="divide-y divide-[var(--hairline)]">
            {m.registry_sources.map((s, i) => (
              <li key={i} className="flex items-center gap-3 px-2.5 py-2 text-[12.5px]">
                <span className="w-36 shrink-0 text-text-1">{FIELD[s.field] ?? s.field}</span>
                <GlassBadge tone="neutral">{s.source}</GlassBadge>
                <span className="min-w-0 flex-1 truncate text-text-3">{s.source_url ?? "—"}</span>
                <span className="num text-text-3">{date(s.retrieved_at, true)}</span>
              </li>
            ))}
          </ul>
        )}
        <p className="px-2.5 pt-2 text-[11.5px] text-text-3">Βάση: {intel.source === "service" ? "ζωντανή ανάγνωση (μόνο ανάγνωση)" : "snapshot"} · αλλαγή {dateTime(intel.data.database_modified)} · {percent(m.recommended_confidence != null ? m.recommended_confidence / 100 : null)} μέση εμπιστοσύνη προτάσεων</p>
      </GlassCard>
    </div>
  );
}


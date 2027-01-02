/* Contact intelligence UI: scores, badges, the contacts table, recommended contacts and the edit/verify drawer. */
import { useEffect, useMemo, useState, type ReactNode } from "react";
import {
  AlertTriangle, Ban, BadgeCheck, Check, CircleSlash, Copy, ExternalLink, History, Lock, Mail, MailCheck, NotebookPen,
  Pencil, Phone, Plus, RotateCcw, Send, ShieldAlert, Star, StarOff, Trash2, UserPlus, Building, Clock,
} from "lucide-react";
import { EmptyState, GlassBadge, GlassButton, GlassInput, GlassSelect, GlassTooltip } from "@/components/glass";
import { copy, GlassDrawer, GlassModal } from "@/components/glass/overlays";
import { DataTable, type Col } from "@/components/table/DataTable";
import { cn, date, dateTime, titleCase } from "@/lib/format";
import { regionLabel } from "@/lib/regions";
import {
  ALL_ROLES, contactTitle, DOMAIN_LABEL, PRIMARY_ROLES, REVIEW, ROLE_LABEL, ROLE_SHORT, SECONDARY_ROLES, scoreTone, TIER_LABEL, TIER_TONE,
  useAddContact, useAddNote, useContactAction, useHistory, usePreferred,
  type IContact, type IMunicipality, type IntelResult, type RoleKey,
} from "@/data/intel";

/* ------------------------------------------------------------------ small pieces */

const TONE_TEXT = { success: "text-success", accent: "text-accent-strong", warning: "text-warning", danger: "text-danger" } as const;
const TONE_BAR = { success: "bg-success", accent: "bg-accent", warning: "bg-warning", danger: "bg-danger" } as const;

/** 0-100 score with a small bar. `kind` keeps the two scores visually distinct (data vs business). */
export function Score({ value, kind, reasons, compact, caption }: { value: number; kind: "confidence" | "relevance"; reasons?: string[]; compact?: boolean; caption?: boolean }) {
  const tone = scoreTone(value);
  const label = kind === "confidence" ? "Εμπιστοσύνη δεδομένων" : "Εμπορική συνάφεια";
  const body = (
    <span className={cn("inline-flex items-center gap-1.5", compact ? "w-[68px]" : "w-[92px]", caption && "w-auto")} aria-label={`${label} ${value} από 100`}>
      {caption && <span className="w-[54px] text-right text-[11px] text-text-3">{kind === "confidence" ? "Δεδομένα" : "Συνάφεια"}</span>}
      <span className={cn("num w-7 text-right text-[12.5px] font-medium", TONE_TEXT[tone])}>{value}</span>
      <span className={cn("relative h-1.5 overflow-hidden rounded-full bg-[var(--row-hover)]", caption ? "w-9" : "flex-1")} aria-hidden>
        <span className={cn("absolute inset-y-0 left-0 rounded-full", TONE_BAR[tone], kind === "relevance" && "opacity-80")} style={{ width: `${value}%` }} />
      </span>
    </span>
  );
  if (!reasons?.length) return body;
  return (
    <GlassTooltip label={<span className="block"><b className="block pb-0.5">{label}</b>{reasons.map((r, i) => <span key={i} className="block text-text-2">{r}</span>)}</span>}>
      <span tabIndex={0} className="rounded-xs outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent-line)]">{body}</span>
    </GlassTooltip>
  );
}

export function ReviewBadge({ c }: { c: IContact }) {
  const r = REVIEW[c.review_state];
  const Icon = c.review_state === "CONFIRMED" || c.review_state === "CORRECTED" ? BadgeCheck : c.review_state === "REJECTED" ? CircleSlash : c.review_state === "OUTDATED" ? Clock : undefined;
  return <GlassBadge tone={r.tone} icon={Icon}>{r.label}</GlassBadge>;
}

export function TierBadge({ c }: { c: IContact }) {
  return <GlassBadge tone={TIER_TONE[c.intel.tier]}>{TIER_LABEL[c.intel.tier]}</GlassBadge>;
}

/** Warnings the user must see before using a contact. */
export function Flags({ c, max = 3 }: { c: IContact; max?: number }) {
  const f: { label: string; tone: "danger" | "warning" | "neutral"; icon?: typeof Ban }[] = [];
  if (c.dnc) f.push({ label: "Να μη γίνει επικοινωνία", tone: "danger", icon: Ban });
  if (c.intel.supplier_suspect) f.push({ label: "Πιθανός προμηθευτής", tone: "danger", icon: AlertTriangle });
  if (c.intel.third_party) f.push({ label: "Σύλλογος / τρίτος", tone: "warning" });
  if (c.intel.role_mismatch) f.push({ label: "Άλλος τομέας", tone: "warning" });
  if (c.intel.domain === "FREEMAIL") f.push({ label: "Δωρεάν email", tone: "warning" });
  if (c.intel.domain === "SHARED_PUBLIC") f.push({ label: "Κοινή διεύθυνση", tone: "neutral" });
  if (c.intel.personal) f.push({ label: "Προσωπικό email", tone: "neutral" });
  if (c.missing_from_source) f.push({ label: "Δεν βρέθηκε ξανά στην πηγή", tone: "warning" });
  if (!f.length) return null;
  return <span className="flex flex-wrap gap-1">{f.slice(0, max).map((x) => <GlassBadge key={x.label} tone={x.tone} icon={x.icon}>{x.label}</GlassBadge>)}</span>;
}

function CopyBtn({ v, label, className, children }: { v: string; label: string; className?: string; children?: ReactNode }) {
  return (
    <button type="button" onClick={(e) => { e.stopPropagation(); copy(v, `${label}: αντιγράφηκε`); }}
      className={cn("group inline-flex min-h-7 min-w-0 items-center gap-1.5 rounded-xs text-left hover:text-accent-strong focus-visible:outline-2 focus-visible:outline-[var(--accent-line)]", className)}
      aria-label={`Αντιγραφή ${label}: ${v}`}>
      {children ?? <span className="truncate">{v}</span>}
      <Copy size={12} className="shrink-0 opacity-0 transition-opacity group-hover:opacity-70 group-focus-visible:opacity-70" aria-hidden />
    </button>
  );
}

export const safeUrl = (u?: string | null) => (u && /^https?:\/\//i.test(u) ? u : null);
export function openUrl(u?: string | null) {
  const s = safeUrl(u);
  if (s) window.open(s, "_blank", "noopener,noreferrer");
}

/* ------------------------------------------------------------------ contacts table */

export interface ContactRow extends IContact { municipality: string; region: string | null }

export function contactRows(intel: IntelResult | null | undefined, filter?: (c: IContact) => boolean): ContactRow[] {
  if (!intel) return [];
  const byId = new Map(intel.data.municipalities.map((m) => [m.id, m]));
  return intel.data.contacts.filter((c) => !filter || filter(c)).map((c) => {
    const m = byId.get(c.municipality_id)!;
    return { ...c, municipality: m.name_el, region: m.region };
  });
}

export function ContactsTable({ rows, id, showMunicipality, onOpen, checked, onCheckedChange, toolbar, loading, exportName, defaultHidden }: {
  rows: ContactRow[]; id: string; showMunicipality?: boolean; onOpen: (c: ContactRow) => void; checked?: Set<string>;
  onCheckedChange?: (s: Set<string>) => void; toolbar?: ReactNode; loading?: boolean; exportName: string; defaultHidden?: string[];
}) {
  const [sel, setSel] = useState<string | null>(null);
  const columns = useMemo<Col<ContactRow>[]>(() => [
    ...(showMunicipality ? [{
      id: "muni", header: "Δήμος", size: 170, accessorFn: (c: ContactRow) => titleCase(c.municipality),
      cell: ({ row: { original: c } }: any) => (
        <span className="min-w-0"><span className="block truncate text-text-1">{titleCase(c.municipality).replace(/^Δήμος /, "")}</span><span className="block truncate text-[11.5px] text-text-3">{regionLabel(c.region)}</span></span>
      ),
    } as Col<ContactRow>] : []),
    {
      id: "dept", header: "Τμήμα", size: 200, accessorFn: (c) => ROLE_LABEL[c.intel.role], meta: { label: "Τμήμα LEDit" },
      cell: ({ row: { original: c } }) => (
        <span className="min-w-0">
          <span className={cn("flex items-center gap-1.5 truncate", c.intel.tier === 1 ? "font-medium text-text-1" : "text-text-2")}>
            {c.preferred_for.length > 0 && <Star size={12} className="shrink-0 fill-current text-warning" aria-label="Προτιμώμενη" />}
            <span className="truncate">{ROLE_SHORT[c.intel.role]}</span>
          </span>
          <span className="block truncate text-[11.5px] text-text-3" title={c.department_name_el ?? undefined}>{c.department_name_el ?? "—"}</span>
        </span>
      ),
    },
    {
      id: "name", header: "Όνομα", size: 170, accessorFn: (c) => c.contact_name ?? "",
      cell: ({ row: { original: c } }) => (
        <span className="flex min-w-0 items-center gap-1.5">
          {(c.review_state === "CONFIRMED" || c.review_state === "CORRECTED") && <Lock size={12} className="shrink-0 text-success" aria-label="Προστατευμένη: ελέγχθηκε χειροκίνητα" />}
          <span className="truncate text-text-1">{c.contact_name ?? <span className="text-text-3">—</span>}</span>
        </span>
      ),
    },
    { id: "title", header: "Θέση", size: 160, accessorFn: (c) => c.job_title ?? "", cell: ({ getValue }) => <span className="truncate text-text-2">{(getValue() as string) || "—"}</span> },
    {
      id: "email", header: "Email", size: 230, accessorFn: (c) => c.email ?? "",
      cell: ({ row: { original: c } }) => c.email ? <CopyBtn v={c.email} label="email" className={cn(c.dnc ? "text-text-3 line-through" : "text-text-1")} /> : <span className="text-text-3">—</span>,
    },
    { id: "phone", header: "Τηλέφωνο", size: 140, accessorFn: (c) => c.phone ?? "", cell: ({ row: { original: c } }) => c.phone ? <CopyBtn v={c.phone} label="τηλέφωνο" className="num text-text-1" /> : <span className="text-text-3">—</span> },
    {
      id: "conf", header: "Εμπιστ.", size: 100, accessorFn: (c) => c.intel.confidence, meta: { label: "Εμπιστοσύνη δεδομένων" },
      cell: ({ row: { original: c } }) => <Score value={c.intel.confidence} kind="confidence" reasons={c.intel.confidence_reasons} compact />,
    },
    {
      id: "rel", header: "Συνάφεια", size: 100, accessorFn: (c) => c.intel.relevance, meta: { label: "Εμπορική συνάφεια" },
      cell: ({ row: { original: c } }) => <Score value={c.intel.relevance} kind="relevance" reasons={c.intel.relevance_reasons} compact />,
    },
    {
      id: "review", header: "Έλεγχος", size: 150, accessorFn: (c) => REVIEW[c.review_state].label, meta: { label: "Κατάσταση ελέγχου" },
      cell: ({ row: { original: c } }) => <span className="flex min-w-0 gap-1 overflow-hidden"><ReviewBadge c={c} />{c.approved_outreach && <GlassBadge tone="accent" icon={Send}>Εγκρίθηκε</GlassBadge>}</span>,
    },
    { id: "flags", header: "Προσοχή", size: 170, accessorFn: (c) => [c.dnc && "dnc", c.intel.supplier_suspect && "supplier", c.intel.domain].filter(Boolean).join(" "), meta: { label: "Προειδοποιήσεις", text: (c: ContactRow) => [c.dnc ? "Να μη γίνει επικοινωνία" : "", c.intel.supplier_suspect ? "Πιθανός προμηθευτής" : "", DOMAIN_LABEL[c.intel.domain as keyof typeof DOMAIN_LABEL]].filter(Boolean).join(", ") },
      cell: ({ row: { original: c } }) => <span className="min-w-0 overflow-hidden"><Flags c={c} max={2} /></span> },
    {
      id: "pref", header: "Προτίμ.", size: 80, accessorFn: (c) => (c.preferred_for.length ? 1 : 0), meta: { label: "Προτιμώμενη επαφή", align: "center", text: (c: ContactRow) => c.preferred_for.map((r) => ROLE_SHORT[r]).join(", ") },
      cell: ({ row: { original: c } }) => c.preferred_for.length ? <GlassTooltip label={c.preferred_for.map((r) => ROLE_LABEL[r]).join(", ")}><Star size={14} className="fill-current text-warning" aria-label="Προτιμώμενη" /></GlassTooltip> : <span className="text-text-3">—</span>,
    },
    {
      id: "src", header: "Πηγή", size: 76, accessorFn: (c) => c.sources[0]?.source_url ?? "", meta: { align: "center", label: "Πηγή" },
      cell: ({ row: { original: c } }) => c.sources[0] && safeUrl(c.sources[0].source_url) ? (
        <a href={c.sources[0].source_url} target="_blank" rel="noopener noreferrer" onClick={(e) => e.stopPropagation()}
          className="inline-flex size-7 items-center justify-center gap-0.5 rounded-md text-text-3 hover:bg-[var(--row-hover)] hover:text-accent-strong" aria-label={`Άνοιγμα πηγής: ${c.sources[0].source_title ?? c.sources[0].source_url}`}>
          <ExternalLink size={13} />{c.sources.length > 1 && <span className="num text-[10.5px]">{c.sources.length}</span>}
        </a>
      ) : <span className="text-text-3">{c.origin === "MANUAL" ? "χειρ." : "—"}</span>,
    },
    { id: "updated", header: "Ενημέρωση", size: 110, accessorFn: (c) => c.overlay?.updated_at ?? c.last_seen_at ?? "", meta: { label: "Τελευταία ενημέρωση", text: (c: ContactRow) => date(c.overlay?.updated_at ?? c.last_seen_at, true) },
      cell: ({ row: { original: c } }) => <span className="num text-text-3">{date(c.overlay?.updated_at ?? c.last_seen_at, true)}</span> },
  ], [showMunicipality]);
  return (
    <DataTable
      id={id}
      ariaLabel="Επαφές"
      className="h-full"
      data={rows}
      columns={columns}
      getRowId={(c) => `${c.official_code}|${c.key}`}
      selectedId={sel}
      onSelect={(c) => setSel(`${c.official_code}|${c.key}`)}
      onRowClick={onOpen}
      onOpen={onOpen}
      checked={checked}
      onCheckedChange={onCheckedChange}
      stickyFirst
      loading={loading}
      initialSort={[{ id: "rel", desc: true }]}
      exportName={exportName}
      defaultHidden={defaultHidden ?? ["title", "flags", "updated"]}
      rowClass={(c) => (c.review_state === "REJECTED" || c.review_state === "OUTDATED" ? "opacity-60" : undefined)}
      rowActions={[
        { id: "open", label: "Επεξεργασία και έλεγχος", icon: Pencil, run: onOpen },
        { id: "email", label: "Αντιγραφή email", icon: Mail, run: (c) => c.email && copy(c.email) },
        { id: "phone", label: "Αντιγραφή τηλεφώνου", icon: Phone, run: (c) => c.phone && copy(c.phone) },
        { id: "source", label: "Άνοιγμα πηγής", icon: ExternalLink, run: (c) => openUrl(c.sources[0]?.source_url) },
      ]}
      toolbar={toolbar}
      empty={<EmptyState icon={Mail} title="Καμία επαφή με αυτά τα φίλτρα" />}
    />
  );
}

/* ------------------------------------------------------------------ recommended contacts (per municipality) */

export function RecommendedContacts({ m, intel, onOpen, onAdd }: { m: IMunicipality; intel: IntelResult; onOpen: (c: IContact) => void; onAdd: (role: RoleKey) => void }) {
  const [showSecondary, setShowSecondary] = useState(false);
  const pref = usePreferred();
  const cs = intel.data.contacts.filter((c) => c.municipality_id === m.id);
  const byKey = new Map(cs.map((c) => [c.key, c]));
  const roles = showSecondary ? [...PRIMARY_ROLES, ...SECONDARY_ROLES] : PRIMARY_ROLES;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3 rounded-lg border border-line px-3.5 py-2.5 text-[12.5px] text-text-2">
        <MailCheck size={16} className="shrink-0 text-accent-strong" aria-hidden />
        <span className="min-w-0 flex-1">
          Η καλύτερη θεσμική επαφή ανά τμήμα: θεσμικό email του δήμου, ρητή αναφορά τμήματος, πρόσφατη επίσημη πηγή, εμπιστοσύνη, χειροκίνητος έλεγχος.
          <b className="font-medium text-text-1"> Η πρόταση δεν σημαίνει έγκριση για επικοινωνία</b> · αυτή δίνεται μόνο χειροκίνητα, ανά επαφή.
        </span>
        <GlassButton size="sm" variant="ghost" onClick={() => setShowSecondary((v) => !v)}>{showSecondary ? "Μόνο κύρια τμήματα" : "Και δευτερεύοντα τμήματα"}</GlassButton>
      </div>
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2 min-[1700px]:grid-cols-3">
        {roles.map((role) => {
          const r = m.recommendations[role];
          const primary = r?.primary ? byKey.get(r.primary) : undefined;
          const alts = (r?.alternatives ?? []).map((k) => byKey.get(k)).filter(Boolean) as IContact[];
          const primaryTier = PRIMARY_ROLES.includes(role);
          return (
            <section key={role} className="glass-dense flex flex-col rounded-lg" aria-label={ROLE_LABEL[role]}>
              <header className="flex items-center gap-2 px-4 pt-3 pb-2">
                <h3 className={cn("min-w-0 flex-1 truncate text-[14px] font-semibold", !primaryTier && "text-text-2")}>{ROLE_LABEL[role]}</h3>
                {r?.preferred && <GlassBadge tone="warning" icon={Star}>Προτίμηση χρήστη</GlassBadge>}
                <span className="num text-[11.5px] text-text-3">{r?.candidates ?? 0} {r?.candidates === 1 ? "υποψήφια" : "υποψήφιες"}</span>
              </header>
              {primary ? (
                <div className="flex flex-1 flex-col px-2 pb-2">
                  <RecContact c={primary} main onOpen={onOpen} />
                  {alts.length > 0 && <div className="mt-1 px-2.5 pt-1 text-[11.5px] text-text-3">Εναλλακτικές</div>}
                  {alts.map((a) => (
                    <RecContact key={a.key} c={a} onOpen={onOpen} action={
                      intel.writable && (
                        <GlassButton size="sm" variant="ghost" icon={Star} disabled={pref.isPending} onClick={() => pref.mutate({ code: m.official_code, role, key: a.key })}>Προτίμηση</GlassButton>
                      )
                    } />
                  ))}
                  {intel.writable && r?.preferred && (
                    <div className="mt-auto flex justify-end px-1 pt-1">
                      <GlassButton size="sm" variant="ghost" icon={StarOff} onClick={() => pref.mutate({ code: m.official_code, role, key: null })}>Αυτόματη επιλογή</GlassButton>
                    </div>
                  )}
                </div>
              ) : (
                <div className="flex flex-1 flex-col items-start gap-2 px-4 pb-4 text-[12.5px] text-text-3">
                  <span>Δεν βρέθηκε κατάλληλη επαφή για αυτό το τμήμα{m.searched ? "" : " — ο δήμος δεν έχει αναζητηθεί ακόμη"}.</span>
                  {intel.writable && <GlassButton size="sm" icon={UserPlus} onClick={() => onAdd(role)}>Προσθήκη επαφής</GlassButton>}
                </div>
              )}
            </section>
          );
        })}
      </div>
    </div>
  );
}

function RecContact({ c, main, onOpen, action }: { c: IContact; main?: boolean; onOpen: (c: IContact) => void; action?: ReactNode }) {
  return (
    <div className={cn("flex items-center gap-3 rounded-md px-2.5 py-2", main ? "bg-[var(--row-hover)]" : "")}>
      <button type="button" onClick={() => onOpen(c)} className="min-w-0 flex-1 rounded-xs text-left focus-visible:outline-2 focus-visible:outline-[var(--accent-line)]" aria-label={`Λεπτομέρειες: ${contactTitle(c)}`}>
        <span className={cn("flex items-center gap-1.5 truncate", main ? "text-[13.5px] font-medium text-text-1" : "text-[12.5px] text-text-1")}>
          <span className="truncate">{c.email ?? c.phone}</span>
          {c.intel.institutional && main && <GlassBadge tone="success">θεσμικό</GlassBadge>}
        </span>
        <span className="block truncate text-[11.5px] text-text-3">{[c.contact_name, c.email && c.phone, c.department_name_el].filter(Boolean).join(" · ") || "—"}</span>
      </button>
      <span className="flex shrink-0 flex-col items-end gap-0.5">
        <Score value={c.intel.confidence} kind="confidence" reasons={c.intel.confidence_reasons} compact caption />
        <Score value={c.intel.relevance} kind="relevance" reasons={c.intel.relevance_reasons} compact caption />
      </span>
      {main && <span className="hidden shrink-0 xl:block"><ReviewBadge c={c} /></span>}
      {action}
    </div>
  );
}

/* ------------------------------------------------------------------ edit / verify drawer */

const FIELDS = [
  ["contact_name", "Όνομα"], ["job_title", "Θέση"], ["email", "Email"], ["phone", "Τηλέφωνο"], ["department_label", "Τμήμα (κείμενο)"],
] as const;

export function ContactDrawer({ c, m, writable, onClose, initialEdit }: { c: IContact | null; m: IMunicipality | null; writable: boolean; onClose: () => void; initialEdit?: boolean }) {
  const act = useContactAction();
  const note = useAddNote();
  const pref = usePreferred();
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState<Record<string, string>>({});
  const [role, setRole] = useState<RoleKey>("OTHER");
  const [noteText, setNoteText] = useState("");
  const history = useHistory(c?.official_code, c?.key, !!c && writable);
  useEffect(() => {
    if (!c) return;
    setEditing(!!initialEdit && writable);
    setNoteText("");
    setRole(c.overlay?.role ?? c.intel.role);
    setForm({ contact_name: c.contact_name ?? "", job_title: c.job_title ?? "", email: c.email ?? "", phone: c.phone ?? "", department_label: c.department_name_el ?? "" });
  }, [c?.key, c?.official_code]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!c || !m) return <GlassDrawer open={false} onClose={onClose} title="">{null}</GlassDrawer>;
  const base = { code: c.official_code, key: c.key };
  const busy = act.isPending || note.isPending || pref.isPending;
  const run = (action: Parameters<typeof act.mutate>[0]["action"], payload?: Record<string, unknown>) => act.mutate({ ...base, action, payload });
  const saveCorrection = () => {
    const fields: Record<string, string | null> = {};
    const now = { contact_name: c.contact_name ?? "", job_title: c.job_title ?? "", email: c.email ?? "", phone: c.phone ?? "", department_label: c.department_name_el ?? "" } as Record<string, string>;
    for (const [k] of FIELDS) if ((form[k] ?? "") !== now[k]) fields[k] = form[k] || null;
    const roleChanged = role !== (c.overlay?.role ?? c.intel.role);
    if (!Object.keys(fields).length && !roleChanged) return setEditing(false);
    act.mutate({ ...base, action: "correct", payload: { fields, ...(roleChanged ? { role } : {}) } }, { onSuccess: () => setEditing(false) });
  };
  const locked = c.review_state === "CONFIRMED" || c.review_state === "CORRECTED";
  return (
    <GlassDrawer
      open
      onClose={onClose}
      width={640}
      title={
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5"><TierBadge c={c} /><ReviewBadge c={c} />{c.approved_outreach && <GlassBadge tone="accent" icon={Send}>Εγκρίθηκε για επικοινωνία</GlassBadge>}</div>
          <h2 className="mt-1.5 truncate text-[17px] leading-snug font-semibold tracking-[-0.01em]">{c.email ?? c.phone}</h2>
          <p className="truncate text-[12.5px] text-text-2">{ROLE_LABEL[c.intel.role]} · {titleCase(m.name_el)}</p>
        </div>
      }
      footer={writable ? (
        <>
          <GlassButton variant="primary" icon={Check} disabled={busy || c.review_state === "CONFIRMED"} onClick={() => run("confirm")}>Επιβεβαίωση</GlassButton>
          <GlassButton icon={Pencil} disabled={busy} onClick={() => setEditing((v) => !v)} aria-expanded={editing}>Διόρθωση</GlassButton>
          <GlassButton icon={Clock} disabled={busy || c.review_state === "OUTDATED"} onClick={() => run("outdated")}>Παλιά</GlassButton>
          <GlassButton variant="danger" icon={Trash2} disabled={busy || c.review_state === "REJECTED"} onClick={() => run("reject")}>Απόρριψη</GlassButton>
          {c.review_state !== "UNREVIEWED" && <GlassButton variant="ghost" icon={RotateCcw} disabled={busy} onClick={() => run("reset")}>Επαναφορά</GlassButton>}
        </>
      ) : (
        <span className="flex items-center gap-2 text-[12.5px] text-text-3"><Lock size={14} aria-hidden />Μόνο ανάγνωση: η τοπική υπηρεσία επαφών δεν τρέχει (start_radar_v2.bat).</span>
      )}
    >
      <div className="space-y-5">
        {(c.intel.supplier_suspect || c.intel.third_party || c.intel.role_mismatch || c.dnc) && (
          <div className="flex gap-2.5 rounded-lg border border-[color-mix(in_oklab,var(--warning)_35%,transparent)] bg-warning-soft p-3 text-[12.5px]">
            <ShieldAlert size={16} className="mt-0.5 shrink-0 text-warning" aria-hidden />
            <div className="space-y-0.5 text-text-1">
              {c.dnc && <p>Σημειωμένη «να μη γίνει επικοινωνία».</p>}
              {c.intel.supplier_reasons.map((r) => <p key={r}>{r}</p>)}
              {c.intel.third_party && <p>Μοιάζει με σύλλογο ή άλλο φορέα που απλώς εμφανίζεται στον ιστότοπο του δήμου.</p>}
              {c.intel.role_mismatch && <p>{c.intel.role_mismatch}</p>}
            </div>
          </div>
        )}

        {/* details / correction form */}
        <section aria-label="Στοιχεία">
          <h3 className="mb-2 flex items-center gap-2 text-[13px] font-semibold">Στοιχεία {locked && <span className="flex items-center gap-1 text-[11.5px] font-normal text-success"><Lock size={12} aria-hidden />προστατεύονται από αυτόματες ενημερώσεις</span>}</h3>
          {editing ? (
            <form className="grid grid-cols-2 gap-3" onSubmit={(e) => { e.preventDefault(); saveCorrection(); }}>
              {FIELDS.map(([k, label]) => (
                <label key={k} className={cn("text-[12px] text-text-3", (k === "email" || k === "department_label") && "col-span-2")}>
                  {label}
                  <GlassInput className="mt-1" value={form[k] ?? ""} onChange={(e) => setForm({ ...form, [k]: e.target.value })} type={k === "email" ? "email" : "text"} maxLength={300} data-autofocus={k === "contact_name" ? true : undefined} />
                  {c.original?.[k] !== undefined && <span className="mt-0.5 block truncate text-[11px]">Αρχική τιμή: {c.original[k] ?? "—"}</span>}
                </label>
              ))}
              <div className="col-span-2 text-[12px] text-text-3">
                <span className="mb-1 block">Τμήμα LEDit</span>
                <GlassSelect label="Τμήμα LEDit" value={role} onChange={setRole} width={280} options={ALL_ROLES.map((r) => ({ id: r, label: ROLE_LABEL[r] }))} />
              </div>
              <div className="col-span-2 flex justify-end gap-2">
                <GlassButton variant="ghost" onClick={() => setEditing(false)}>Ακύρωση</GlassButton>
                <GlassButton variant="primary" type="submit" icon={Check} loading={act.isPending}>Αποθήκευση διόρθωσης</GlassButton>
              </div>
            </form>
          ) : (
            <dl className="grid grid-cols-2 gap-x-5 gap-y-2.5 text-[13px]">
              <Detail label="Email">{c.email ? <CopyBtn v={c.email} label="email" /> : "—"}</Detail>
              <Detail label="Τηλέφωνο">{c.phone ? <CopyBtn v={c.phone} label="τηλέφωνο" className="num" /> : "—"}</Detail>
              <Detail label="Όνομα">{c.contact_name ?? "—"}</Detail>
              <Detail label="Θέση">{c.job_title ?? "—"}</Detail>
              <Detail label="Τμήμα στην πηγή" wide>{c.department_name_el ?? "—"}</Detail>
              <Detail label="Τμήματα LEDit" wide><span className="flex flex-wrap gap-1">{c.intel.roles.map((r) => <GlassBadge key={r} tone={PRIMARY_ROLES.includes(r) ? "accent" : "neutral"}>{ROLE_LABEL[r]}</GlassBadge>)}</span></Detail>
              <Detail label="Τύπος διεύθυνσης">{DOMAIN_LABEL[c.intel.domain]}{c.intel.personal ? " · προσωπική" : c.intel.institutional ? " · θεσμική" : ""}</Detail>
              <Detail label="Κατάσταση μηχανής">{c.verification_status}</Detail>
              {(c.intel.shared_phone_with > 0 || c.intel.shared_email_with > 0) && (
                <Detail label="Διπλότυπα" wide>{c.intel.shared_phone_with > 0 && `Το τηλέφωνο υπάρχει σε ${c.intel.shared_phone_with} ακόμη επαφές του δήμου. `}{c.intel.shared_email_with > 0 && `Το email υπάρχει ${c.intel.shared_email_with} ακόμη φορές.`}</Detail>
              )}
            </dl>
          )}
        </section>

        {/* scores */}
        <section aria-label="Βαθμολογίες" className="grid grid-cols-2 gap-3">
          {(["confidence", "relevance"] as const).map((k) => (
            <div key={k} className="rounded-lg border border-line p-3">
              <div className="flex items-center justify-between text-[12px] text-text-3">
                <span>{k === "confidence" ? "Εμπιστοσύνη δεδομένων" : "Εμπορική συνάφεια"}</span>
                <span className={cn("num text-[18px] font-semibold", TONE_TEXT[scoreTone(c.intel[k])])}>{c.intel[k]}</span>
              </div>
              <p className="mt-0.5 text-[11.5px] text-text-3">{k === "confidence" ? "Είναι σωστό, τρέχον και του δήμου;" : "Είναι χρήσιμο για οθόνες LED και χρονομέτρηση;"}</p>
              <ul className="mt-2 space-y-0.5 text-[12px] text-text-2">{c.intel[k === "confidence" ? "confidence_reasons" : "relevance_reasons"].map((r, i) => <li key={i}>{r}</li>)}</ul>
            </div>
          ))}
        </section>

        {/* commercial decisions, kept apart from verification */}
        {writable && (
          <section aria-label="Εμπορικές επιλογές" className="space-y-2">
            <h3 className="text-[13px] font-semibold">Εμπορική χρήση</h3>
            <div className="flex flex-wrap gap-2">
              {c.intel.roles.filter((r) => r !== "OTHER").map((r) => {
                const on = c.preferred_for.includes(r);
                return (
                  <GlassButton key={r} size="sm" icon={on ? StarOff : Star} disabled={busy || !c.eligible && !on} onClick={() => pref.mutate({ code: c.official_code, role: r, key: on ? null : c.key })}>
                    {on ? `Αφαίρεση προτίμησης (${ROLE_SHORT[r]})` : `Προτιμώμενη για ${ROLE_SHORT[r]}`}
                  </GlassButton>
                );
              })}
              <GlassButton size="sm" variant={c.dnc ? "secondary" : "danger"} icon={Ban} disabled={busy} onClick={() => run("dnc", { value: !c.dnc })}>{c.dnc ? "Άρση «να μη γίνει επικοινωνία»" : "Να μη γίνει επικοινωνία"}</GlassButton>
            </div>
            <div className="flex items-start gap-3 rounded-lg border border-line p-3">
              <Send size={16} className="mt-0.5 shrink-0 text-text-3" aria-hidden />
              <div className="min-w-0 flex-1 text-[12.5px]">
                <div className="font-medium text-text-1">Έγκριση για μελλοντική επικοινωνία</div>
                <p className="text-text-3">Ξεχωριστή από την πρόταση και την επιβεβαίωση. Δεν δίνεται ποτέ αυτόματα· η εφαρμογή δεν στέλνει μηνύματα.</p>
              </div>
              <GlassButton size="sm" variant={c.approved_outreach ? "secondary" : "primary"} disabled={busy || (!c.approved_outreach && (c.dnc || c.review_state === "REJECTED" || c.review_state === "OUTDATED"))}
                onClick={() => run("approve", { value: !c.approved_outreach })}>{c.approved_outreach ? "Ανάκληση έγκρισης" : "Έγκριση"}</GlassButton>
            </div>
          </section>
        )}

        {/* sources with evidence */}
        <section aria-label="Πηγές">
          <h3 className="mb-2 text-[13px] font-semibold">Πηγές ({c.sources.length})</h3>
          {c.sources.length === 0 ? <p className="text-[12.5px] text-text-3">{c.origin === "MANUAL" ? "Χειροκίνητη καταχώριση." : "Η εγγραφή της πηγής δεν υπάρχει πλέον στη βάση."}</p> : (
            <ul className="space-y-2">
              {c.sources.map((s, i) => (
                <li key={i} className="rounded-lg border border-line p-2.5 text-[12.5px]">
                  <div className="flex items-center gap-2">
                    <GlassBadge tone="neutral">{s.source_type}</GlassBadge>
                    <span className="min-w-0 flex-1 truncate text-text-1" title={s.source_url}>{s.source_title || s.source_url}</span>
                    <span className="num shrink-0 text-text-3">{date(s.source_publication_date ?? s.extracted_at, true)}</span>
                    {safeUrl(s.source_url) && <GlassButton size="sm" variant="ghost" icon={ExternalLink} onClick={() => openUrl(s.source_url)} aria-label={`Άνοιγμα πηγής ${s.source_url}`}>Άνοιγμα</GlassButton>}
                  </div>
                  {s.evidence_text && <p className="mt-1.5 line-clamp-3 border-l-2 border-line pl-2 text-[12px] text-text-2">{s.evidence_text}</p>}
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* notes */}
        <section aria-label="Σημειώσεις">
          <h3 className="mb-2 text-[13px] font-semibold">Εσωτερικές σημειώσεις</h3>
          {writable && (
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (noteText.trim()) note.mutate({ ...base, body: noteText }, { onSuccess: () => setNoteText("") }); }}>
              <GlassInput className="flex-1" label="Νέα σημείωση" placeholder="Μόνο τοπικά, σε αυτόν τον υπολογιστή…" value={noteText} onChange={(e) => setNoteText(e.target.value)} maxLength={4000} />
              <GlassButton type="submit" icon={NotebookPen} disabled={!noteText.trim()} loading={note.isPending}>Προσθήκη</GlassButton>
            </form>
          )}
          <ul className="mt-2 space-y-1.5">
            {c.notes.map((n) => <li key={n.id} className="rounded-md bg-[var(--row-hover)] px-2.5 py-1.5 text-[12.5px]"><span className="num mr-2 text-text-3">{dateTime(n.created_at)}</span>{n.body}</li>)}
            {!c.notes.length && <li className="text-[12.5px] text-text-3">Καμία σημείωση.</li>}
          </ul>
        </section>

        {/* history */}
        {writable && (
          <section aria-label="Ιστορικό αλλαγών">
            <h3 className="mb-2 flex items-center gap-1.5 text-[13px] font-semibold"><History size={14} aria-hidden />Ιστορικό αλλαγών</h3>
            <HistoryList rows={history.data?.history ?? []} />
          </section>
        )}
      </div>
    </GlassDrawer>
  );
}

function Detail({ label, children, wide }: { label: string; children: ReactNode; wide?: boolean }) {
  return <div className={cn("min-w-0", wide && "col-span-2")}><dt className="text-[11.5px] text-text-3">{label}</dt><dd className="mt-0.5 min-w-0 break-words text-text-1">{children}</dd></div>;
}

const ACTION_LABEL: Record<string, string> = {
  confirm: "Επιβεβαίωση", correct: "Διόρθωση", reject: "Απόρριψη", outdated: "Σήμανση ως παλιά", reset: "Επαναφορά", dnc: "Να μη γίνει επικοινωνία",
  approve: "Έγκριση επικοινωνίας", role: "Αλλαγή τμήματος", preferred: "Προτιμώμενη επαφή", add: "Χειροκίνητη προσθήκη", note: "Σημείωση",
  commercial_status: "Εμπορική κατάσταση", document_scan: "Έλεγχος εγγράφων ΚΗΜΔΗΣ", document_candidate: "Απόφαση για εύρημα ΚΗΜΔΗΣ",
};

function describe(h: { action: string; before: any; after: any }): string {
  const a = h.after ?? {}, b = h.before ?? {};
  if (h.action === "correct") {
    const ch = Object.keys(a.fields ?? {}).filter((k) => (b.fields ?? {})[k] !== a.fields[k]);
    return ch.length ? ch.map((k) => `${k}: «${(b.fields ?? {})[k] ?? "αρχική"}» → «${a.fields[k] ?? ""}»`).join(" · ") : a.role ? `τμήμα → ${ROLE_LABEL[a.role as RoleKey] ?? a.role}` : "";
  }
  if (h.action === "dnc") return a.do_not_contact ? "ενεργοποιήθηκε" : "άρθηκε";
  if (h.action === "approve") return a.approved_outreach ? "εγκρίθηκε" : "ανακλήθηκε";
  if (h.action === "preferred") return `${ROLE_LABEL[a.role as RoleKey] ?? a.role}: ${a.ckey ? "ορίστηκε" : "αφαιρέθηκε"}`;
  if (h.action === "note") return a.body ?? "";
  if (h.action === "commercial_status") return a.status ?? "";
  if (h.action === "document_scan") return `${a.kept} κρατήθηκαν · ${a.rejected} απορρίφθηκαν`;
  if (h.action === "document_candidate") return `${a.reference}: ${a.decision === "ACCEPTED" ? "προστέθηκε" : "απορρίφθηκε"}`;
  return "";
}

export function HistoryList({ rows, showContact }: { rows: { id: number; at: string; action: string; before: any; after: any; ckey: string | null; origin: string }[]; showContact?: boolean }) {
  if (!rows.length) return <p className="text-[12.5px] text-text-3">Καμία αλλαγή ακόμη.</p>;
  return (
    <ol className="space-y-1.5">
      {rows.map((h) => (
        <li key={h.id} className="flex gap-2.5 text-[12.5px]">
          <span className="num w-[118px] shrink-0 text-text-3">{dateTime(h.at)}</span>
          <span className="min-w-0 flex-1">
            <span className="font-medium text-text-1">{ACTION_LABEL[h.action] ?? h.action}</span>
            {h.origin !== "user" && <span className="ml-1.5 text-text-3">(αυτόματο)</span>}
            {showContact && h.ckey && <span className="ml-1.5 text-text-3">{h.ckey.replace(/^[epm]:/, "")}</span>}
            {describe(h) && <span className="block truncate text-text-2" title={describe(h)}>{describe(h)}</span>}
          </span>
        </li>
      ))}
    </ol>
  );
}

/* ------------------------------------------------------------------ add contact */

export function AddContactModal({ m, role, onClose }: { m: IMunicipality | null; role?: RoleKey; onClose: () => void }) {
  const add = useAddContact();
  const [f, setF] = useState<Record<string, string>>({});
  const [r, setR] = useState<RoleKey>(role ?? "PROCUREMENT");
  useEffect(() => { setF({}); setR(role ?? "PROCUREMENT"); }, [m?.id, role]);
  const valid = !!(f.email?.trim() || f.phone?.trim());
  const submit = () => m && add.mutate({ code: m.official_code, ...f, role: r }, { onSuccess: onClose });
  return (
    <GlassModal open={!!m} onClose={onClose} width={560} title={<span className="flex items-center gap-2"><Plus size={16} aria-hidden />Νέα επαφή · {m ? titleCase(m.name_el) : ""}</span>}
      footer={<><GlassButton variant="ghost" onClick={onClose}>Ακύρωση</GlassButton><GlassButton variant="primary" icon={Check} disabled={!valid} loading={add.isPending} onClick={submit}>Αποθήκευση</GlassButton></>}>
      <form className="grid grid-cols-2 gap-3 px-5 py-4" onSubmit={(e) => { e.preventDefault(); if (valid) submit(); }}>
        {([["email", "Email"], ["phone", "Τηλέφωνο"], ["contact_name", "Όνομα"], ["job_title", "Θέση"], ["department_label", "Τμήμα (όπως στην πηγή)"], ["source_url", "Πηγή (διεύθυνση http/https)"]] as const).map(([k, label]) => (
          <label key={k} className={cn("text-[12px] text-text-3", (k === "source_url" || k === "department_label") && "col-span-2")}>
            {label}
            <GlassInput className="mt-1" value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} type={k === "email" ? "email" : k === "source_url" ? "url" : "text"} maxLength={k === "source_url" ? 1000 : 300} data-autofocus={k === "email" ? true : undefined} />
          </label>
        ))}
        <div className="col-span-2 text-[12px] text-text-3">
          <span className="mb-1 block">Τμήμα LEDit</span>
          <GlassSelect label="Τμήμα LEDit" value={r} onChange={setR} width={280} options={ALL_ROLES.map((x) => ({ id: x, label: ROLE_LABEL[x] }))} />
        </div>
        <p className="col-span-2 flex items-center gap-1.5 text-[11.5px] text-text-3"><Building size={12} aria-hidden />Αποθηκεύεται μόνο τοπικά ως επιβεβαιωμένη επαφή· δεν εγκρίνεται αυτόματα για επικοινωνία.</p>
      </form>
    </GlassModal>
  );
}

export function ReadOnlyNotice() {
  return (
    <div className="flex items-center gap-2.5 rounded-lg border border-line bg-[var(--row-hover)] px-3.5 py-2 text-[12.5px] text-text-2" role="status">
      <Lock size={15} className="shrink-0 text-text-3" aria-hidden />
      Μόνο ανάγνωση από το τοπικό snapshot: η ιδιωτική υπηρεσία επαφών δεν τρέχει. Ξεκινήστε την εφαρμογή με το start_radar_v2.bat για επεξεργασία.
    </div>
  );
}


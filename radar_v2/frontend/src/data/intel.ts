/**
 * Contact intelligence (Phase 2). One model, two sources:
 *  - the private local service (/api, editable)          radar_v2/services/radar_service.py
 *  - the snapshot copy (/snapshot/intel.json, read-only)  when the service is not running
 * Both are produced by the same Python code (contact_model.build), so numbers never disagree.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { notify } from "@/components/glass/overlays";

export type RoleKey =
  | "PROTOCOL" | "PROCUREMENT" | "SPORTS" | "DEPUTY_MAYOR_SPORTS" | "TECHNICAL_SERVICES" | "SPORTS_FACILITIES"
  | "MAYOR" | "FINANCE" | "EDUCATION" | "CULTURE" | "DEPUTY_MAYOR_TECHNICAL" | "MUNICIPAL_WORKS" | "ADMINISTRATION" | "OTHER";
export type ReviewState = "UNREVIEWED" | "CONFIRMED" | "CORRECTED" | "REJECTED" | "OUTDATED";
export type CommercialStatus = "NOT_CONTACTED" | "RESEARCHING" | "CONTACTED" | "MEETING" | "OFFER_SENT" | "CUSTOMER" | "NOT_INTERESTED";

export interface IntelInfo {
  key: string;
  roles: RoleKey[];
  role: RoleKey;
  tier: 1 | 2 | 3;
  relevance: number;
  relevance_reasons: string[];
  confidence: number;
  confidence_reasons: string[];
  domain: "OFFICIAL" | "SHARED_PUBLIC" | "FREEMAIL" | "OTHER" | "NONE";
  personal: boolean;
  supplier_suspect: boolean;
  supplier_reasons: string[];
  third_party: boolean;
  role_mismatch: string | null;
  institutional: boolean;
  explicit: boolean;
  shared_phone_with: number;
  shared_email_with: number;
  hint_disagrees: boolean;
  evidence_level: string | null;
  latest_source: string | null;
}

export interface IntelSource {
  source_url: string;
  source_type: string;
  source_title: string | null;
  evidence_text: string | null;
  extracted_at: string | null;
  source_publication_date: string | null;
}

export interface Override {
  status: ReviewState;
  fields: Record<string, string | null>;
  role: RoleKey | null;
  do_not_contact: number;
  approved_outreach: number;
  updated_at: string;
}

export interface Note { id: number; official_code: string; ckey?: string; body: string; created_at: string }

export interface IContact {
  id: number | null;
  key: string;
  official_code: string;
  municipality_id: number;
  contact_name: string | null;
  job_title: string | null;
  email: string | null;
  phone: string | null;
  contact_type: string;
  verification_status: string;
  confidence_score: number;
  manually_verified: number;
  department_type: string | null;
  department_name_el: string | null;
  first_seen_at: string | null;
  last_seen_at: string | null;
  origin: "DISCOVERY" | "MANUAL" | "OVERLAY";
  missing_from_source?: boolean;
  original?: Record<string, string | null>;
  links: { department_type: string; evidence_level: string; evidence_text: string | null }[];
  sources: IntelSource[];
  overlay: Override | null;
  intel: IntelInfo;
  eligible: boolean;
  review_state: ReviewState;
  approved_outreach: boolean;
  dnc: boolean;
  notes: Note[];
  recommended_for: RoleKey[];
  preferred_for: RoleKey[];
}

export interface Recommendation { primary: string | null; alternatives: string[]; preferred: string | null; candidates: number }

export interface DocCandidate {
  official_code: string; ckey: string; email: string | null; phone: string | null; department_type: string | null;
  evidence: string | null; source_url: string | null; reference: string; page: number | null; decision: string; found_at: string;
}

export interface IMunicipality {
  id: number;
  official_code: string;
  name_el: string;
  name_en: string | null;
  afm: string | null;
  kimdis_key: string | null;
  region: string | null;
  regional_unit: string | null;
  postal_address: string | null;
  postal_code: string | null;
  website: string | null;
  general_email: string | null;
  general_phone: string | null;
  discovery_status: string;
  last_checked_at: string | null;
  recommendations: Record<RoleKey, Recommendation>;
  contact_count: number;
  unique_emails: number;
  unique_phones: number;
  recommended_count: number;
  covered_roles: RoleKey[];
  missing_roles: RoleKey[];
  recommended_confidence: number | null;
  searched: boolean;
  commercial_status: CommercialStatus;
  notes: Note[];
  document_candidates: DocCandidate[];
  document_rejections: { email: string | null; reason: string; reference: string; source_url: string | null; found_at: string }[];
  refresh_runs: { id: number; started_at: string; finished_at: string | null; status: string; summary: any }[];
  discovery_runs: { id: number; started_at: string; completed_at: string | null; status: string; pages_scanned: number; contacts_found: number; errors: number }[];
  procurement_links: any[];
  registry_sources: { field: string; source: string; source_url: string | null; retrieved_at: string | null }[];
  supplier_suspects: number;
  review_needed: number;
}

export interface Coverage {
  registered: number; with_afm: number; with_website: number; with_general_email: number;
  searched: number; completed: number; partial: number; with_contacts: number;
  roles: Record<RoleKey, number>; all_primary: number; contacts: number; unique_emails: number;
  recommended: number; review_needed: number; approved_outreach: number; confirmed: number;
}

export interface IntelData {
  municipalities: IMunicipality[];
  contacts: IContact[];
  coverage: Coverage;
  generated_at: string;
  database_modified: string;
  inactive_contacts: number;
  roles: [RoleKey, string, number, number][];
  tiers: Record<string, string>;
}

export interface IntelResult { data: IntelData; source: "service" | "snapshot"; writable: boolean }

async function getJson<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, { cache: "no-store", ...init });
  const ct = r.headers.get("content-type") ?? "";
  if (!ct.includes("json")) throw new Error(r.ok ? "Μη αναμενόμενη απάντηση" : `HTTP ${r.status}`);
  const body = await r.json();
  if (!r.ok) throw new Error(body?.error ?? `HTTP ${r.status}`);
  return body as T;
}

async function loadIntel(): Promise<IntelResult | null> {
  try {
    return { data: await getJson<IntelData>("/api/data"), source: "service", writable: true };
  } catch {
    const d = await getJson<IntelData | Record<string, never>>("/snapshot/intel.json").catch(() => ({}));
    return "municipalities" in d ? { data: d as IntelData, source: "snapshot", writable: false } : null;
  }
}

export const useIntel = () =>
  useQuery({ queryKey: ["intel"], queryFn: loadIntel, staleTime: 60_000, refetchInterval: 5 * 60_000, refetchOnWindowFocus: true });

/* ------------------------------------------------------------------ labels */

export const ROLE_LABEL: Record<RoleKey, string> = {
  PROTOCOL: "Κεντρικό Πρωτόκολλο",
  PROCUREMENT: "Τμήμα Προμηθειών",
  SPORTS: "Διεύθυνση / Τμήμα Αθλητισμού",
  DEPUTY_MAYOR_SPORTS: "Αντιδήμαρχος Αθλητισμού",
  TECHNICAL_SERVICES: "Τεχνικές Υπηρεσίες",
  SPORTS_FACILITIES: "Αθλητικές Εγκαταστάσεις",
  MAYOR: "Δήμαρχος / Γραφείο Δημάρχου",
  FINANCE: "Οικονομικές Υπηρεσίες",
  EDUCATION: "Διεύθυνση Παιδείας",
  CULTURE: "Διεύθυνση Πολιτισμού",
  DEPUTY_MAYOR_TECHNICAL: "Αντιδήμαρχος Τεχνικών Έργων",
  MUNICIPAL_WORKS: "Δημοτικά Έργα",
  ADMINISTRATION: "Διοίκηση",
  OTHER: "Λοιπά τμήματα",
};
export const ROLE_SHORT: Record<RoleKey, string> = {
  PROTOCOL: "Πρωτόκολλο", PROCUREMENT: "Προμήθειες", SPORTS: "Αθλητισμός", DEPUTY_MAYOR_SPORTS: "Αντιδ. Αθλητισμού",
  TECHNICAL_SERVICES: "Τεχνικές", SPORTS_FACILITIES: "Αθλ. Εγκαταστάσεις", MAYOR: "Δήμαρχος", FINANCE: "Οικονομικές",
  EDUCATION: "Παιδεία", CULTURE: "Πολιτισμός", DEPUTY_MAYOR_TECHNICAL: "Αντιδ. Τεχν. Έργων", MUNICIPAL_WORKS: "Δημοτικά Έργα",
  ADMINISTRATION: "Διοίκηση", OTHER: "Λοιπά",
};
export const PRIMARY_ROLES: RoleKey[] = ["PROTOCOL", "PROCUREMENT", "SPORTS", "DEPUTY_MAYOR_SPORTS", "TECHNICAL_SERVICES", "SPORTS_FACILITIES"];
export const SECONDARY_ROLES: RoleKey[] = ["MAYOR", "FINANCE", "EDUCATION", "CULTURE", "DEPUTY_MAYOR_TECHNICAL", "MUNICIPAL_WORKS", "ADMINISTRATION"];
export const ALL_ROLES: RoleKey[] = [...PRIMARY_ROLES, ...SECONDARY_ROLES, "OTHER"];
export const TIER_LABEL = { 1: "Κύριος στόχος", 2: "Δευτερεύων", 3: "Λοιπές" } as const;
export const TIER_TONE = { 1: "accent", 2: "info", 3: "neutral" } as const;

export const REVIEW: Record<ReviewState, { label: string; tone: "neutral" | "success" | "danger" | "warning" | "info" }> = {
  UNREVIEWED: { label: "Μη ελεγμένη", tone: "neutral" },
  CONFIRMED: { label: "Επιβεβαιωμένη", tone: "success" },
  CORRECTED: { label: "Διορθωμένη", tone: "success" },
  REJECTED: { label: "Απορρίφθηκε", tone: "danger" },
  OUTDATED: { label: "Παλιά", tone: "warning" },
};
export const COMMERCIAL: Record<CommercialStatus, string> = {
  NOT_CONTACTED: "Χωρίς επικοινωνία", RESEARCHING: "Σε έρευνα", CONTACTED: "Έγινε επαφή", MEETING: "Συνάντηση",
  OFFER_SENT: "Στάλθηκε προσφορά", CUSTOMER: "Πελάτης", NOT_INTERESTED: "Χωρίς ενδιαφέρον",
};
export const DOMAIN_LABEL: Record<IntelInfo["domain"], string> = {
  OFFICIAL: "Domain του δήμου", SHARED_PUBLIC: "Κοινή κρατική (π.χ. ΚΕΠ)", FREEMAIL: "Δωρεάν πάροχος", OTHER: "Τρίτος", NONE: "Χωρίς email",
};

export const scoreTone = (v: number) => (v >= 80 ? "success" : v >= 55 ? "accent" : v >= 30 ? "warning" : "danger");

/* ------------------------------------------------------------------ mutations (service only) */

export async function api<T = any>(path: string, body?: unknown): Promise<T> {
  return getJson<T>(`/api/${path}`, body === undefined ? undefined : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}

export function useIntelMutation<V>(fn: (v: V) => Promise<unknown>, success?: (v: V) => string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (_r, v) => {
      qc.invalidateQueries({ queryKey: ["intel"] });
      qc.invalidateQueries({ queryKey: ["history"] });
      const t = success?.(v);
      if (t) notify({ tone: "success", title: t });
    },
    onError: (e: Error) => notify({ tone: "warning", title: "Η αλλαγή δεν αποθηκεύτηκε", body: e.message }),
  });
}

export type ContactAction = "confirm" | "correct" | "reject" | "outdated" | "reset" | "dnc" | "approve" | "role";
export const ACTION_DONE: Record<ContactAction, string> = {
  confirm: "Η επαφή επιβεβαιώθηκε", correct: "Οι διορθώσεις αποθηκεύτηκαν", reject: "Η επαφή απορρίφθηκε",
  outdated: "Σημειώθηκε ως παλιά", reset: "Επαναφέρθηκε σε μη ελεγμένη", dnc: "Ενημερώθηκε το «να μη γίνει επικοινωνία»",
  approve: "Ενημερώθηκε η έγκριση για επικοινωνία", role: "Το τμήμα άλλαξε",
};

export const useContactAction = () =>
  useIntelMutation((v: { code: string; key: string; action: ContactAction; payload?: Record<string, unknown> }) => api("contacts/action", v),
    (v) => ACTION_DONE[v.action]);
export const usePreferred = () =>
  useIntelMutation((v: { code: string; role: RoleKey; key: string | null }) => api("preferred", v),
    (v) => (v.key ? `Προτιμώμενη επαφή για ${ROLE_LABEL[v.role]}` : "Η προτίμηση αφαιρέθηκε"));
export const useAddNote = () =>
  useIntelMutation((v: { code: string; key?: string; body: string }) => api("contacts/note", v), () => "Η σημείωση αποθηκεύτηκε");
export const useAddContact = () =>
  useIntelMutation((v: Record<string, string | null> & { code: string }) => api("contacts", v), () => "Η επαφή προστέθηκε");
export const useCommercialStatus = () =>
  useIntelMutation((v: { code: string; status: CommercialStatus }) => api("municipality/status", v), () => "Η εμπορική κατάσταση ενημερώθηκε");
export const useCandidateDecision = () =>
  useIntelMutation((v: { code: string; key: string; reference: string; decision: "ACCEPTED" | "DISMISSED" }) => api("candidates", v),
    (v) => (v.decision === "ACCEPTED" ? "Η επαφή προστέθηκε από το έγγραφο ΚΗΜΔΗΣ" : "Το εύρημα απορρίφθηκε"));

export interface HistoryRow { id: number; at: string; official_code: string; ckey: string | null; action: string; before: any; after: any; origin: string }
export const useHistory = (code?: string, key?: string, enabled = true) =>
  useQuery({
    queryKey: ["history", code, key],
    queryFn: () => api<{ history: HistoryRow[] }>(`history?${new URLSearchParams({ ...(code ? { code } : {}), ...(key ? { key } : {}) })}`),
    enabled,
  });

export async function downloadWorkbook(codes?: string[]) {
  const r = await fetch("/api/export", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(codes ? { codes } : {}) });
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw new Error(e.error ?? `HTTP ${r.status}`);
  }
  const name = /filename="([^"]+)"/.exec(r.headers.get("content-disposition") ?? "")?.[1] ?? "LEDit_Radar.xlsx";
  const blob = await r.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  return name;
}

/* ------------------------------------------------------------------ helpers */

export const contactTitle = (c: IContact) =>
  c.contact_name || c.job_title || c.department_name_el || c.email || c.phone || "Επαφή";

export function contactsOf(d: IntelData | undefined, id: number) {
  return (d?.contacts ?? []).filter((c) => c.municipality_id === id);
}
export function contactByKey(d: IntelData | undefined, id: number, key: string | null) {
  return key ? d?.contacts.find((c) => c.municipality_id === id && c.key === key) : undefined;
}

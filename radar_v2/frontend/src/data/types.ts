/**
 * Data shapes. Feed types mirror the production feed exactly
 * (https://ledit-ltd.github.io/led-radar/tenders.json, competitors.json) — the UI never renames feed fields.
 */

export type Category = "led" | "timing";

export interface Tender {
  id: string;                 // "ΚΗΜΔΗΣ:26PROC…" | "TED:…"
  source: "ΚΗΜΔΗΣ" | "TED" | string;
  ref: string;                // ΑΔΑΜ for ΚΗΜΔΗΣ, notice number for TED
  title: string;
  authority: string;
  region: string | null;      // free text from the source
  budget: number | null;
  procedure: string | null;
  url: string;
  deadline: string | null;
  published: string | null;
  score: number;
  reasons: string[];
  first_seen?: string | null;
  category?: Category;
  /** Added by the snapshot exporter: Περιφέρεια matched from `region` (approximate), or null. */
  admin_region?: string | null;
  admin_region_method?: "regional_unit" | "municipality_name" | null;
}

export interface TenderFeed {
  updated: string;
  count: number;
  tenders: Tender[];          // open
  recent_days: number;
  recent: Tender[];           // closed in the last `recent_days`
}

export interface Company {
  afm: string | null;
  name: string;
  jobs: number;
  total: number | null;
  last: string | null;
  buyers: number;
  topBuyers?: string[];
}

export interface Award {
  ada: string;
  date: string | null;
  subject: string;
  org: string;
  company: string;
  afm: string | null;
  amount: number | null;      // consortium amounts are already split evenly by the engine
  type: string;
  url: string;
}

export interface CompetitorFeed {
  updated: string;
  since: string;
  companies: Company[];
  awards: Award[];
}

/* ------------------------------------------------------------------ municipalities (local SQLite, read-only) */

export type DiscoveryStatus = "NOT_STARTED" | "QUEUED" | "RUNNING" | "COMPLETED" | "PARTIAL" | "FAILED" | "INTERRUPTED" | string;
export type VerificationStatus =
  | "DISCOVERED" | "SYNTAX_VALID" | "DOMAIN_VALID" | "OFFICIAL_SOURCE_CONFIRMED" | "MANUALLY_VERIFIED"
  | "NEEDS_REVIEW" | "INVALID" | "STALE" | "SUPPRESSED";

export interface Municipality {
  id: number;
  official_code: string | null;
  name_el: string;
  name_en: string | null;
  afm: string | null;
  diavgeia_uid: string | null;
  kimdis_key: string | null;
  region: string | null;
  regional_unit: string | null;
  postal_address: string | null;
  postal_code: string | null;
  website: string | null;
  general_email: string | null;
  general_phone: string | null;
  active: number | boolean;
  discovery_status: DiscoveryStatus;
  last_checked_at: string | null;
  updated_at: string | null;
}

export interface ContactSource {
  contact_id: number;
  source_url: string;
  source_type: string;
  source_title: string | null;
  extracted_at: string | null;
}

export interface Contact {
  id: number;
  municipality_id: number;
  contact_name: string | null;
  job_title: string | null;
  email: string | null;
  phone: string | null;
  contact_type: string;
  verification_status: VerificationStatus;
  confidence_score: number;
  manually_verified: number | boolean;
  do_not_contact: number | boolean;
  active: number | boolean;
  first_seen_at: string | null;
  last_seen_at: string | null;
  department_type: string | null;
  department_name_el: string | null;
  sources: ContactSource[];
  /** UI only: marks rows that come from the DEMO DATA set, never from the database. */
  demo?: true;
}

export interface ProcurementLink {
  municipality_id: number;
  source: string;
  external_reference: string;
  match_method: string;
  confidence_score: number;
  review_status: string;
  stage: string;
  procurement_group: string | null;
  event_date: string | null;
  title: string | null;
  amount: number | null;
  supplier: string | null;
  url: string | null;
}

export interface DiscoveryRun {
  id: number;
  municipality_id: number;
  name_el: string;
  started_at: string;
  completed_at: string | null;
  status: string;
  pages_scanned: number;
  contacts_found: number;
  contacts_updated: number;
  errors: number;
}

export interface RegistrySource {
  municipality_id: number;
  field: string;
  source: string;
  source_url: string | null;
  retrieved_at: string | null;
}

export interface MunicipalityData {
  municipalities: Municipality[];
  contacts: Contact[];
  departments: { municipality_id: number; department_type: string; department_name_el: string | null; website_url: string | null }[];
  procurement_links: ProcurementLink[];
  discovery_runs: DiscoveryRun[];
  registry_sources: RegistrySource[];
  database_file?: string;
  database_modified?: string;
}

export interface UserState {
  seen: string[];             // tender ids, from the existing app's %APPDATA%\LEDitRadar\seen.json
  feed_url?: string | null;
  source?: string;
}

export interface SnapshotMeta {
  exported_at: string;
  feed_origin: { tenders: string; competitors: string } | string;
  municipalities_db: boolean;
  logos?: string[];
  counts: Record<string, number>;
}

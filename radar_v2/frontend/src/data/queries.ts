import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { provider } from "./provider";
import type { Award, Company, Contact, Municipality, Tender } from "./types";
import { parseDate } from "@/lib/format";
import { fold } from "@/lib/text";
import { useUi } from "@/store/ui";

/** Same refresh rhythm as the existing desktop app. */
export const REFRESH_MS = 30 * 60 * 1000;
/** Existing app: a tender is "new" for 48 h after it first appears in the feed. */
export const NEW_HOURS = 48;

const common = { staleTime: REFRESH_MS, refetchInterval: REFRESH_MS, refetchOnWindowFocus: false } as const;

export const useMeta = () => useQuery({ queryKey: ["meta"], queryFn: () => provider.meta(), ...common });
export const useTenderFeed = () => useQuery({ queryKey: ["tenders"], queryFn: () => provider.tenders(), ...common });
export const useCompetitorFeed = () => useQuery({ queryKey: ["competitors"], queryFn: () => provider.competitors(), ...common });
export const useMunicipalityData = () => useQuery({ queryKey: ["municipalities"], queryFn: () => provider.municipalities(), ...common });
export const useUserState = () => useQuery({ queryKey: ["user"], queryFn: () => provider.userState(), ...common });

/* ------------------------------------------------------------------ tenders */

export interface TenderRow extends Tender {
  status: "open" | "closed";
  isNew: boolean;
  unread: boolean;
  favourite: boolean;
  cat: "led" | "timing";
  /** Same tender published again under another reference (same authority, title, budget and deadline). */
  republished?: { id: string; ref: string; url: string; published: string | null }[];
}

/** Keeps the newest of a republished tender and lists the others on it, so totals and counts are not doubled.
 *  View model only: the feed and the search engine are unchanged. */
function groupRepublished(rows: TenderRow[]): TenderRow[] {
  const key = (r: TenderRow) => [fold(r.authority), fold(r.title).replace(/\s+/g, " "), r.budget ?? "", r.deadline ?? "", r.status].join("|");
  const groups = new Map<string, TenderRow[]>();
  for (const r of rows) groups.set(key(r), [...(groups.get(key(r)) ?? []), r]);
  const out: TenderRow[] = [];
  for (const g of groups.values()) {
    if (g.length === 1 || !g[0].deadline || g[0].budget == null) { out.push(...g); continue; }
    const sorted = [...g].sort((a, b) => (b.published ?? "").localeCompare(a.published ?? ""));
    const [keep, ...rest] = sorted;
    out.push({ ...keep, unread: g.some((r) => r.unread), favourite: g.some((r) => r.favourite), isNew: g.some((r) => r.isNew),
      republished: rest.map((r) => ({ id: r.id, ref: r.ref, url: r.url, published: r.published })) });
  }
  const order = new Map(rows.map((r, i) => [r.id, i]));
  return out.sort((a, b) => order.get(a.id)! - order.get(b.id)!);
}

export function useTenders() {
  const feed = useTenderFeed();
  const user = useUserState();
  const readLocal = useUi((s) => s.readLocal);
  const favourites = useUi((s) => s.favourites);
  const rows = useMemo<TenderRow[]>(() => {
    if (!feed.data) return [];
    const seen = new Set([...(user.data?.seen ?? []), ...readLocal]);
    const fav = new Set(favourites);
    const now = Date.now();
    const map = (t: Tender, status: TenderRow["status"]): TenderRow => {
      const first = parseDate(t.first_seen);
      return {
        ...t,
        status,
        cat: t.category === "timing" ? "timing" : "led",
        isNew: status === "open" && !!first && now - first.getTime() < NEW_HOURS * 3_600_000,
        unread: status === "open" && !seen.has(t.id),
        favourite: fav.has(t.id),
      };
    };
    return groupRepublished([...feed.data.tenders.map((t) => map(t, "open")), ...feed.data.recent.map((t) => map(t, "closed"))]);
  }, [feed.data, user.data, readLocal, favourites]);
  return { ...feed, rows, updated: feed.data?.updated, recentDays: feed.data?.recent_days ?? 90 };
}

/* ------------------------------------------------------------------ municipalities */

export const PRIORITY_DEPTS = ["PROTOCOL", "PROCUREMENT", "SPORTS", "TECHNICAL_SERVICES"] as const;
export const VERIFIED = new Set(["OFFICIAL_SOURCE_CONFIRMED", "MANUALLY_VERIFIED"]);
const REGISTRY_FIELDS = ["website", "general_email", "general_phone", "postal_address", "afm"] as const;

export interface MunicipalityRow extends Municipality {
  contacts: Contact[];
  contactCount: number;
  verifiedCount: number;
  reviewCount: number;
  hasProcurement: boolean;
  hasProtocol: boolean;
  /** 0..1 — half registry fields present, half priority departments with at least one usable contact. */
  completeness: number;
  completenessParts: { registry: number; departments: number; missing: string[] };
  procurementCount: number;
}

export function useMunicipalities() {
  const q = useMunicipalityData();
  const model = useMemo(() => {
    const d = q.data;
    if (!d) return null;
    const byMuni = new Map<number, Contact[]>();
    for (const c of d.contacts) {
      if (!c.active || c.do_not_contact) continue;
      const list = byMuni.get(c.municipality_id) ?? [];
      list.push(c);
      byMuni.set(c.municipality_id, list);
    }
    // One purchase can appear at several stages (rows share procurement_group): count purchases, not rows.
    const groups = new Map<number, Set<string>>();
    d.procurement_links.forEach((l) => {
      const set = groups.get(l.municipality_id) ?? new Set<string>();
      set.add(l.procurement_group || `${l.source}:${l.external_reference}`);
      groups.set(l.municipality_id, set);
    });
    const links = new Map<number, number>([...groups].map(([k, v]) => [k, v.size]));

    const rows: MunicipalityRow[] = d.municipalities.map((m) => {
      const contacts = byMuni.get(m.id) ?? [];
      const usable = contacts.filter((c) => c.verification_status !== "INVALID" && c.verification_status !== "SUPPRESSED");
      const depts = new Set(usable.map((c) => c.department_type).filter(Boolean));
      const regPresent = REGISTRY_FIELDS.filter((f) => !!m[f]).length;
      const deptPresent = PRIORITY_DEPTS.filter((p) => depts.has(p)).length;
      const missing = PRIORITY_DEPTS.filter((p) => !depts.has(p)) as string[];
      return {
        ...m,
        contacts,
        contactCount: contacts.length,
        verifiedCount: contacts.filter((c) => VERIFIED.has(c.verification_status)).length,
        reviewCount: contacts.filter((c) => c.verification_status === "NEEDS_REVIEW").length,
        hasProcurement: depts.has("PROCUREMENT"),
        hasProtocol: depts.has("PROTOCOL"),
        completeness: 0.5 * (regPresent / REGISTRY_FIELDS.length) + 0.5 * (deptPresent / PRIORITY_DEPTS.length),
        completenessParts: { registry: regPresent / REGISTRY_FIELDS.length, departments: deptPresent / PRIORITY_DEPTS.length, missing },
        procurementCount: links.get(m.id) ?? 0,
      };
    });
    const total = rows.length;
    const processed = rows.filter((r) => ["COMPLETED", "PARTIAL"].includes(r.discovery_status)).length;
    const pilot = rows.filter((r) => r.discovery_status !== "NOT_STARTED");
    return {
      rows,
      raw: d,
      stats: {
        total,
        withContacts: rows.filter((r) => r.contactCount > 0).length,
        contacts: d.contacts.length,
        verified: d.contacts.filter((c) => VERIFIED.has(c.verification_status)).length,
        review: d.contacts.filter((c) => c.verification_status === "NEEDS_REVIEW").length,
        official: d.contacts.filter((c) => c.verification_status === "OFFICIAL_SOURCE_CONFIRMED").length,
        manual: d.contacts.filter((c) => c.manually_verified || c.verification_status === "MANUALLY_VERIFIED").length,
        missingProcurement: rows.filter((r) => !r.hasProcurement).length,
        missingProtocol: rows.filter((r) => !r.hasProtocol).length,
        processed,
        discoveryShare: total ? processed / total : 0,
        pilot: pilot.length,
        running: rows.filter((r) => r.discovery_status === "RUNNING").length,
        queued: rows.filter((r) => r.discovery_status === "QUEUED").length,
      },
    };
  }, [q.data]);
  return { ...q, model };
}

/* ------------------------------------------------------------------ competitors */

export interface CompanyRow extends Company {
  key: string;
  share: number;               // of the monitored value
  awards: Award[];
  avg: number | null;
}

export function useCompetitors() {
  const q = useCompetitorFeed();
  const model = useMemo(() => {
    const d = q.data;
    if (!d) return null;
    const keyOf = (afm: string | null | undefined, name: string) => afm || name;
    const byCo = new Map<string, Award[]>();
    for (const a of d.awards) {
      const k = keyOf(a.afm, a.company);
      byCo.set(k, [...(byCo.get(k) ?? []), a]);
    }
    // Consortium amounts are already split per member by the engine, so summing members never double counts.
    const totalValue = d.companies.reduce((s, c) => s + (c.total ?? 0), 0);
    const companies: CompanyRow[] = d.companies
      .map((c) => {
        const key = keyOf(c.afm, c.name);
        return { ...c, key, awards: byCo.get(key) ?? [], share: totalValue ? (c.total ?? 0) / totalValue : 0, avg: c.jobs ? (c.total ?? 0) / c.jobs : null };
      })
      .sort((a, b) => (b.total ?? 0) - (a.total ?? 0));
    const decisions = new Set(d.awards.map((a) => a.ada)).size;
    const orgs = new Map<string, { org: string; value: number; jobs: number; companies: Set<string> }>();
    for (const a of d.awards) {
      const o = orgs.get(a.org) ?? { org: a.org, value: 0, jobs: 0, companies: new Set<string>() };
      o.value += a.amount ?? 0;
      o.jobs += 1;
      o.companies.add(keyOf(a.afm, a.company));
      orgs.set(a.org, o);
    }
    return {
      companies,
      awards: d.awards,
      totalValue,
      decisions,
      since: d.since,
      updated: d.updated,
      authorities: [...orgs.values()].sort((a, b) => b.value - a.value),
    };
  }, [q.data]);
  return { ...q, model };
}

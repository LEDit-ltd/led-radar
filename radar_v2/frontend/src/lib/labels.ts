import { AlertTriangle, BadgeCheck, CircleDashed, CircleSlash, Clock, Globe, Lock, ShieldCheck, Ban, type LucideIcon } from "lucide-react";

type Tone = "neutral" | "accent" | "success" | "warning" | "danger" | "info" | "cyan";

/** Verification states from the municipalities module, in Greek, each with icon + tone (never colour alone). */
export const VERIFICATION: Record<string, { label: string; tone: Tone; icon: LucideIcon }> = {
  DISCOVERED: { label: "Εντοπίστηκε", tone: "neutral", icon: CircleDashed },
  SYNTAX_VALID: { label: "Έγκυρη μορφή", tone: "neutral", icon: CircleDashed },
  DOMAIN_VALID: { label: "Έγκυρο domain", tone: "info", icon: Globe },
  OFFICIAL_SOURCE_CONFIRMED: { label: "Επίσημη πηγή", tone: "success", icon: ShieldCheck },
  MANUALLY_VERIFIED: { label: "Επαληθευμένη", tone: "success", icon: Lock },
  NEEDS_REVIEW: { label: "Χρειάζεται έλεγχο", tone: "warning", icon: AlertTriangle },
  INVALID: { label: "Άκυρη", tone: "danger", icon: CircleSlash },
  STALE: { label: "Παλιά", tone: "warning", icon: Clock },
  SUPPRESSED: { label: "Εξαιρέθηκε", tone: "neutral", icon: Ban },
};
export const verification = (s: string) => VERIFICATION[s] ?? { label: s, tone: "neutral" as Tone, icon: BadgeCheck };

export const DEPARTMENT: Record<string, string> = {
  PROTOCOL: "Πρωτόκολλο",
  PROCUREMENT: "Προμήθειες",
  SPORTS: "Αθλητισμός",
  TECHNICAL_SERVICES: "Τεχνικές υπηρεσίες",
  SPORTS_FACILITIES: "Αθλητικές εγκαταστάσεις",
  ADMINISTRATION: "Διοικητικές υπηρεσίες",
  EDUCATION: "Παιδεία",
  FINANCIAL_SERVICES: "Οικονομικές υπηρεσίες",
  MAYOR_OFFICE: "Γραφείο Δημάρχου",
  DEPUTY_MAYOR_SPORTS: "Αντιδήμαρχος Αθλητισμού",
  CULTURE_AND_SPORTS: "Πολιτισμός και αθλητισμός",
  GENERAL: "Γενικά στοιχεία",
  OTHER: "Άλλο τμήμα",
  UNKNOWN: "Χωρίς τμήμα",
};
export const department = (t: string | null | undefined) => (t ? DEPARTMENT[t] ?? t : "—");

export const DISCOVERY: Record<string, { label: string; tone: Tone }> = {
  NOT_STARTED: { label: "Δεν ξεκίνησε", tone: "neutral" },
  QUEUED: { label: "Σε αναμονή", tone: "neutral" },
  RUNNING: { label: "Σε εξέλιξη", tone: "info" },
  COMPLETED: { label: "Ολοκληρώθηκε", tone: "success" },
  PARTIAL: { label: "Μερικώς", tone: "warning" },
  FAILED: { label: "Απέτυχε", tone: "danger" },
  INTERRUPTED: { label: "Διακόπηκε", tone: "warning" },
};
export const discovery = (s: string) => DISCOVERY[s] ?? { label: s, tone: "neutral" as Tone };

export const FIELD: Record<string, string> = {
  official_code: "Κωδικός ΕΛΣΤΑΤ",
  name_el: "Ονομασία",
  name_en: "Ονομασία (λατινικά)",
  afm: "ΑΦΜ",
  diavgeia_uid: "Φορέας Διαύγειας",
  kimdis_key: "Φορέας ΚΗΜΔΗΣ",
  region: "Περιφέρεια",
  regional_unit: "Περιφερειακή ενότητα",
  postal_address: "Διεύθυνση",
  postal_code: "Τ.Κ.",
  website: "Ιστότοπος",
  general_email: "Γενικό email",
  general_phone: "Γενικό τηλέφωνο",
};

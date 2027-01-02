import {
  BadgeCheck, Bell, Building, CalendarClock, ChartColumnBig, Database, FileText, Landmark, LayoutDashboard, Logs,
  ScanSearch, Send, Settings, UsersRound, type LucideIcon,
} from "lucide-react";
import type { Key } from "@/i18n";
import type { Page } from "@/store/router";

export interface NavItem {
  page: Page;
  label: Key;
  icon: LucideIcon;
  /** Not built yet: shown dimmed with this explanation, never with fake content. */
  soon?: string;
}

export const NAV: { group: Key; items: NavItem[] }[] = [
  {
    group: "group.overview",
    items: [
      { page: "dashboard", label: "nav.dashboard", icon: LayoutDashboard },
      { page: "alerts", label: "nav.alerts", icon: Bell, soon: "Κανόνες ειδοποιήσεων ανά περιοχή και κατηγορία. Οι νέοι διαγωνισμοί εμφανίζονται ήδη στο κουδούνι πάνω δεξιά." },
    ],
  },
  {
    group: "group.market",
    items: [
      { page: "tenders", label: "nav.tenders", icon: ScanSearch },
      { page: "competitors", label: "nav.competitors", icon: ChartColumnBig },
      { page: "awards", label: "nav.awards", icon: BadgeCheck, soon: "Αυτόνομη λίστα αποφάσεων ανάθεσης. Μέχρι τότε όλες οι αναθέσεις υπάρχουν στους Ανταγωνιστές." },
    ],
  },
  {
    group: "group.crm",
    items: [
      { page: "municipalities", label: "nav.municipalities", icon: Landmark },
      { page: "facilities", label: "nav.facilities", icon: Building, soon: "Γήπεδα, κλειστά και κολυμβητήρια ανά δήμο. Δεν υπάρχουν ακόμη δεδομένα εγκαταστάσεων στη βάση." },
      { page: "contacts", label: "nav.contacts", icon: UsersRound },
    ],
  },
  {
    group: "group.outreach",
    items: [
      { page: "campaigns", label: "nav.campaigns", icon: Send, soon: "Η εφαρμογή δεν στέλνει μηνύματα. Οι καμπάνιες θα σχεδιαστούν μετά την έγκριση του νομικού πλαισίου επικοινωνίας." },
      { page: "protocols", label: "nav.protocols", icon: FileText, soon: "Καταγραφή αιτήσεων προς πρωτόκολλα δήμων." },
      { page: "followups", label: "nav.followups", icon: CalendarClock, soon: "Υπενθυμίσεις επικοινωνίας ανά δήμο και διαγωνισμό." },
    ],
  },
  {
    group: "group.system",
    items: [
      { page: "sources", label: "nav.sources", icon: Database },
      { page: "activity", label: "nav.activity", icon: Logs, soon: "Ιστορικό ενεργειών χρήστη και ενημερώσεων βάσης. Έρχεται με τη σύνδεση στο Python (Stage B)." },
      { page: "settings", label: "nav.settings", icon: Settings },
    ],
  },
];

export const navItem = (p: Page) => NAV.flatMap((g) => g.items).find((i) => i.page === p);
export const navGroup = (p: Page) => NAV.find((g) => g.items.some((i) => i.page === p))?.group;

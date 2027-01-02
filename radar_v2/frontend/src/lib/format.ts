import { greekify } from "./text";
const eur0 = new Intl.NumberFormat("el-GR", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
const eur2 = new Intl.NumberFormat("el-GR", { style: "currency", currency: "EUR", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const int = new Intl.NumberFormat("el-GR", { maximumFractionDigits: 0 });
const pct = new Intl.NumberFormat("el-GR", { style: "percent", maximumFractionDigits: 1 });

export const money = (v: number | null | undefined, cents = false) =>
  v == null || Number.isNaN(v) ? "—" : (cents ? eur2 : eur0).format(v);

/** 1.234.567 € -> "1,2 εκ. €", 45.300 € -> "45,3 χιλ. €" (axis labels, tiles). */
export function moneyShort(v: number | null | undefined): string {
  if (v == null) return "—";
  const a = Math.abs(v);
  if (a >= 1e6) return `${(v / 1e6).toLocaleString("el-GR", { maximumFractionDigits: 1 })} εκ. €`;
  if (a >= 1e3) return `${(v / 1e3).toLocaleString("el-GR", { maximumFractionDigits: 1 })} χιλ. €`;
  return `${int.format(v)} €`;
}

export const number = (v: number | null | undefined) => (v == null ? "—" : int.format(v));
export const percent = (v: number | null | undefined) => (v == null || !Number.isFinite(v) ? "—" : pct.format(v));

/** The feeds write naive timestamps in Greek local time; SQLite writes naive UTC. */
export function parseDate(s: string | null | undefined, utc = false): Date | null {
  if (!s) return null;
  const iso = s.includes("T") ? s : s.replace(" ", "T");
  const d = new Date(utc && !/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? `${iso}Z` : iso);
  return Number.isNaN(d.getTime()) ? null : d;
}

const dFmt = new Intl.DateTimeFormat("el-GR", { day: "2-digit", month: "2-digit", year: "numeric" });
const dtFmt = new Intl.DateTimeFormat("el-GR", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
const dShort = new Intl.DateTimeFormat("el-GR", { day: "numeric", month: "short" });

export const date = (s: string | null | undefined, utc = false) => {
  const d = parseDate(s, utc);
  return d ? dFmt.format(d) : "—";
};
export const dateTime = (s: string | null | undefined, utc = false) => {
  const d = parseDate(s, utc);
  return d ? dtFmt.format(d) : "—";
};
export const dateShort = (d: Date) => dShort.format(d);

/** "πριν από 12 λεπτά", "σε 3 ημέρες" */
const rtf = new Intl.RelativeTimeFormat("el", { numeric: "auto" });
export function relative(s: string | Date | null | undefined, utc = false, now = Date.now()): string {
  const d = s instanceof Date ? s : parseDate(s ?? null, utc);
  if (!d) return "—";
  const diff = (d.getTime() - now) / 1000;
  const a = Math.abs(diff);
  if (a < 60) return rtf.format(Math.round(diff), "second");
  if (a < 3600) return rtf.format(Math.round(diff / 60), "minute");
  if (a < 86400) return rtf.format(Math.round(diff / 3600), "hour");
  if (a < 86400 * 45) return rtf.format(Math.round(diff / 86400), "day");
  return rtf.format(Math.round(diff / (86400 * 30)), "month");
}

export const cn = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

/*
 * Display-only casing. The feeds write many names in capitals without accents ("ΔΗΜΟΣ ΖΩΓΡΑΦΟΥ").
 * Lower-casing them loses nothing, but leaves words unaccented, so the most frequent procurement words get their
 * accent back from this fixed list. The original value is always kept (title attribute, copy, export, search).
 */
const ACCENT: Record<string, string> = Object.fromEntries(
  (
    "δήμος δήμου δήμων πειραιώς αθηναίων πατρέων λαρισαίων αμαρουσίου ηρακλείου ιλίου περιστερίου κηφισιάς θεσσαλονίκης δημοτική δημοτικού δημοτών περιφέρεια περιφέρειας περιφερειακή ενότητα προμήθεια προμήθειας προμήθειες " +
    "τοποθέτηση εγκατάσταση υπηρεσίας υπηρεσιών υπηρεσία οθόνη οθόνης οθονών οθόνες συστήματος συστημάτων σύστημα συστήματα πίνακα πίνακες πινάκων " +
    "πινακίδων πινακίδες αποτελεσμάτων χρονομέτρησης χρονομέτρηση ηλεκτρονικών ηλεκτρονικής ηλεκτρονικό ηλεκτρονικές ηλεκτρονικού πρόσκληση " +
    "διαδικασία διαδικασίας ανάθεσης ανάθεση απευθείας εθνικό μετσόβιο πολυτεχνείο υπουργείο υπουργείου οργανισμός οργανισμού πολιτισμού " +
    "πολιτισμός αθλητισμού αθλητισμός νεολαίας γηπέδου γηπέδων κλειστού γυμναστηρίου ασφαλείας σήμανσης ειδών οδών εξοπλισμού θόλου νέου " +
    "υλικών δαπάνες δαπάνη επισκευή μονάδων ποδοσφαίρου παροχή μίσθωσης μεταφοράς μεγάλου κοινωφελής επιχείρηση πολιτιστικής ανάπτυξης " +
    "συντήρηση συντήρησης λειτουργία ενημέρωση ενημέρωσης αθηνών αθηναίων ζωγράφου καλαμαριάς πρέβεζας ιλίου περιστερίου θεσσαλονίκης " +
    "λουτρακίου εταιρεία ελληνική ομοσπονδία ποδηλασίας παραγωγή εμπόριο προϊόντων τεχνικές τεχνικών υπολογιστών αίθουσα αίθουσας " +
    "προσφοράς υποβολής άρθρου τεχνολογίας επαγγελματικής επαγγελματική αεροϋποστηριζόμενου υπαίθριες εγκαταστάσεις εγκαταστάσεων " +
    "ψηφιακής ψηφιακή ψηφιακών πληροφορικής ανοιχτή πανεπιστήμιο πανεπιστημίου κέντρο κέντρου νοσοκομείο αναβάθμιση αναβάθμισης " +
    "κατασκευή σταδίου στάδιο κολυμβητηρίου πρόγραμμα έργο έργου ελλάδας αττικής κρήτης μακεδονίας θράκης ηπείρου θεσσαλίας πελοποννήσου " +
    "στερεάς ιονίων νήσων αιγαίου βορείου νοτίου δυτικής κεντρικής ανατολικής μαρουσίου κηφισιάς πειραιά ηρακλείου πατρέων λαρισαίων αμαρουσίου"
  ).split(" ").map((w) => [w.normalize("NFD").replace(/[\u0300-\u036f]/g, ""), w]),
);
const SMALL = new Set(["και", "του", "της", "των", "τον", "την", "το", "τα", "τη", "με", "για", "σε", "στο", "στη", "στην", "στα", "στις", "στους", "από", "ή", "η", "ο", "οι"]);

function fix(word: string): string {
  return ACCENT[word] ?? word;
}

function recase(raw: string, mode: "title" | "sentence", startFirst = true): string {
  let first = startFirst;
  const s = greekify(raw);
  return s.toLocaleLowerCase("el-GR").replace(/\p{L}[\p{L}\p{M}]*/gu, (w) => {
    const out = fix(w);
    const cap = mode === "title" ? first || !SMALL.has(out) : first;
    first = false;
    return cap ? out.charAt(0).toLocaleUpperCase("el-GR") + out.slice(1) : out;
  }).replace(/ς(?=\p{L})/gu, "σ").replace(/σ(?![\p{L}\p{M}])/gu, "ς");
}

/** Names (authorities, companies, municipalities): "ΔΗΜΟΣ ΖΩΓΡΑΦΟΥ" -> "Δήμος Ζωγράφου". Acronyms (LED, ΚΗΜΔΗΣ, ΟΑΚΑ) stay upper. */
export function titleCase(s: string | null | undefined): string {
  if (!s) return "";
  return greekify(s)
    .split(/(\s+)/)
    .map((tok, i) => {
      const low = tok.toLocaleLowerCase("el-GR");
      const acronym = /^[A-ZΑ-Ω0-9.&]{2,4}$/.test(tok) && !ACCENT[low] && !SMALL.has(low);
      return acronym ? tok : recase(tok, "title", i === 0);
    })
    .join("");
}

/** Long texts (tender titles, award subjects): sentence case, keeping Latin brand words like LED as written. */
export function sentenceCase(s: string | null | undefined): string {
  if (!s) return "";
  const keep = new Set(s.match(/\b[A-Z][A-Z0-9-]+\b/g) ?? []);
  let out = recase(s, "sentence");
  keep.forEach((k) => (out = out.replace(new RegExp(`\\b${k.toLowerCase()}\\b`, "g"), k)));
  return out;
}

/** Company display name: the existing app's rule, the trading name after "||" when present. */
export const companyName = (s: string | null | undefined) => titleCase((s ?? "").split("||").pop()!.trim());

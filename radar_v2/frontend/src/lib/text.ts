/**
 * Greek accent- and case-insensitive matching ("Περιστέρι" == "ΠΕΡΙΣΤΕΡΙ" == "περιστερι").
 * Latin look-alike capitals are folded too: the feeds sometimes mix "A" (Latin) into Greek words.
 */
const LOOKALIKE: Record<string, string> = {
  A: "Α", B: "Β", E: "Ε", H: "Η", I: "Ι", K: "Κ", M: "Μ", N: "Ν", O: "Ο", P: "Ρ", T: "Τ", X: "Χ", Y: "Υ", Z: "Ζ",
};

/** Replace Latin look-alike capitals inside Greek words ("BIZION" typed with Latin I) with the Greek letters. */
export function greekify(s: string): string {
  return s.replace(/\p{L}+/gu, (w) => (/[\u0370-\u03ff]/.test(w) ? w.replace(/[ABEHIKMNOPTXYZ]/g, (c) => LOOKALIKE[c] ?? c) : w));
}

export function fold(s: string | null | undefined): string {
  if (!s) return "";
  return s
    .replace(/[ABEHIKMNOPTXYZ](?=[\u0370-\u03ff])|(?<=[\u0370-\u03ff])[ABEHIKMNOPTXYZ]/g, (c) => LOOKALIKE[c] ?? c)
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLocaleLowerCase("el-GR")
    .replace(/ς/g, "σ")
    .replace(/\s+/g, " ")
    .trim();
}

/** Every word of the query appears somewhere in the haystack (order free). */
export function matches(haystack: string, query: string): boolean {
  const q = fold(query);
  if (!q) return true;
  const h = fold(haystack);
  return q.split(" ").every((w) => h.includes(w));
}

/** Simple relevance for the command palette: prefix of a word > substring. */
export function score(haystack: string, query: string): number {
  const q = fold(query);
  const h = fold(haystack);
  if (!q) return 0;
  if (h.startsWith(q)) return 100;
  if (h.includes(` ${q}`)) return 80;
  if (h.includes(q)) return 60;
  return q.split(" ").every((w) => h.includes(w)) ? 40 : 0;
}

/**
 * Translations. Greek is the default and the source of truth; English is prepared for the same keys.
 * Stage A translates the shell (navigation, page titles, common actions). Page body text moves here in Stage B.
 */
import { el } from "./el";
import { en } from "./en";

export type Lang = "el" | "en";
export type Key = keyof typeof el;
const dict: Record<Lang, Record<Key, string>> = { el, en };

let lang: Lang = "el";
export const setLang = (l: Lang) => {
  lang = l;
  document.documentElement.lang = l;
};
export const t = (k: Key): string => dict[lang][k] ?? el[k];

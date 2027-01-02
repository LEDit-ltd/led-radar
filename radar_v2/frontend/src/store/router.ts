import { create } from "zustand";

/**
 * Hash router (works from file:// inside Qt WebEngine and from the dev server alike).
 *   #/tenders?drawer=ΚΗΜΔΗΣ:26PROC…      deep links for every view
 *   ?theme=light&sidebar=collapsed       one-off overrides (used by the screenshot script)
 */
export type Page =
  | "dashboard" | "alerts" | "tenders" | "competitors" | "awards" | "municipalities" | "municipality"
  | "facilities" | "contacts" | "campaigns" | "protocols" | "followups" | "sources" | "activity" | "settings";

export interface Route {
  page: Page;
  id?: string;
  params: URLSearchParams;
}

const PAGES = new Set<Page>([
  "dashboard", "alerts", "tenders", "competitors", "awards", "municipalities", "municipality", "facilities",
  "contacts", "campaigns", "protocols", "followups", "sources", "activity", "settings",
]);

export function parseHash(hash = window.location.hash): Route {
  const [path, query = ""] = hash.replace(/^#\/?/, "").split("?");
  const [page, id] = path.split("/").map(decodeURIComponent);
  return { page: PAGES.has(page as Page) ? (page as Page) : "dashboard", id: id || undefined, params: new URLSearchParams(query) };
}

export function href(page: Page, id?: string, params?: Record<string, string | undefined>): string {
  const q = new URLSearchParams();
  Object.entries(params ?? {}).forEach(([k, v]) => v != null && v !== "" && q.set(k, v));
  const qs = q.toString();
  return `#/${page}${id ? `/${encodeURIComponent(id)}` : ""}${qs ? `?${qs}` : ""}`;
}

interface RouterState {
  route: Route;
  go: (page: Page, id?: string, params?: Record<string, string | undefined>) => void;
  setParam: (key: string, value: string | undefined) => void;
}

export const useRouter = create<RouterState>((set, get) => ({
  route: parseHash(),
  go: (page, id, params) => {
    window.location.hash = href(page, id, params);
  },
  setParam: (key, value) => {
    const { page, id, params } = get().route;
    const next = Object.fromEntries(params.entries());
    if (value == null) delete next[key];
    else next[key] = value;
    history.replaceState(null, "", href(page, id, next));
    set({ route: parseHash() });
  },
}));

window.addEventListener("hashchange", () => useRouter.setState({ route: parseHash() }));

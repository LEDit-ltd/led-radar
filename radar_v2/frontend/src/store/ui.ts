import { create } from "zustand";
import { persist, createJSONStorage } from "zustand/middleware";

export type Theme = "dark" | "light";
export type Density = "comfortable" | "compact";

interface UiState {
  theme: Theme;
  reducedTransparency: boolean;
  reducedMotion: boolean;
  density: Density;
  sidebarCollapsed: boolean;
  paletteOpen: boolean;
  notificationsOpen: boolean;
  /** Stage A only (browser storage). Stage B writes favourites/read state through the bridge to the existing files. */
  favourites: string[];
  readLocal: string[];
  columnPrefs: Record<string, { hidden?: string[]; sizes?: Record<string, number> }>;
  demoContacts: boolean;
  set: (p: Partial<UiState>) => void;
  toggleFavourite: (id: string) => void;
  markRead: (ids: string[]) => void;
  setColumns: (table: string, prefs: { hidden?: string[]; sizes?: Record<string, number> }) => void;
}

export const useUi = create<UiState>()(
  persist(
    (set, get) => ({
      theme: "dark",
      reducedTransparency: false,
      reducedMotion: false,
      density: "comfortable",
      sidebarCollapsed: false,
      paletteOpen: false,
      notificationsOpen: false,
      favourites: [],
      readLocal: [],
      columnPrefs: {},
      demoContacts: false,
      set: (p) => set(p),
      toggleFavourite: (id) => {
        const f = get().favourites;
        set({ favourites: f.includes(id) ? f.filter((x) => x !== id) : [...f, id] });
      },
      markRead: (ids) => set({ readLocal: Array.from(new Set([...get().readLocal, ...ids])) }),
      setColumns: (table, prefs) => set({ columnPrefs: { ...get().columnPrefs, [table]: { ...get().columnPrefs[table], ...prefs } } }),
    }),
    {
      name: "ledit-radar-2.ui",
      storage: createJSONStorage(() => localStorage),
      partialize: ({ paletteOpen, notificationsOpen, set, toggleFavourite, markRead, setColumns, ...keep }) => keep,
    },
  ),
);

/** Mirror the preferences onto <html> so tokens.css can switch themes without re-rendering React. */
export function applyUiToDocument(s: Pick<UiState, "theme" | "reducedTransparency" | "reducedMotion" | "density">) {
  const el = document.documentElement;
  el.dataset.theme = s.theme;
  el.dataset.density = s.density;
  if (s.reducedTransparency) el.dataset.transparency = "reduced";
  else delete el.dataset.transparency;
  if (s.reducedMotion) el.dataset.motion = "reduced";
  else delete el.dataset.motion;
}

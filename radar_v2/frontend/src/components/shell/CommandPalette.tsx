import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion } from "motion/react";
import { CornerDownLeft, Landmark, Moon, MonitorPlay, RefreshCw, Search, Sun, Timer, Trophy, PanelLeft, type LucideIcon } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { NAV } from "./nav";
import { t } from "@/i18n";
import { Kbd } from "@/components/glass";
import { cn, titleCase, sentenceCase } from "@/lib/format";
import { score } from "@/lib/text";
import { href } from "@/store/router";
import { useUi } from "@/store/ui";
import { useCompetitors, useMunicipalities, useTenders } from "@/data/queries";

interface Hit {
  id: string;
  group: string;
  label: string;
  sub?: string;
  icon: LucideIcon;
  hay: string;
  run: () => void;
  rank?: number;
}

const go = (h: string) => {
  window.location.hash = h;
};

/** Ctrl+K: pages, actions, tenders (title/ΑΔΑΜ/authority), municipalities (name/ΑΦΜ), competitors (name/ΑΦΜ). Accent-insensitive. */
export function CommandPalette() {
  const open = useUi((s) => s.paletteOpen);
  const set = useUi((s) => s.set);
  const theme = useUi((s) => s.theme);
  const collapsed = useUi((s) => s.sidebarCollapsed);
  const qc = useQueryClient();
  const tenders = useTenders();
  const munis = useMunicipalities();
  const comps = useCompetitors();
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        set({ paletteOpen: !useUi.getState().paletteOpen });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [set]);

  useEffect(() => {
    if (open) {
      setQ("");
      setActive(0);
      requestAnimationFrame(() => input.current?.focus());
    }
  }, [open]);

  const close = () => set({ paletteOpen: false });

  const all = useMemo<Hit[]>(() => {
    const hits: Hit[] = [];
    for (const g of NAV)
      for (const i of g.items)
        hits.push({ id: `p:${i.page}`, group: "Σελίδες", label: t(i.label), sub: i.soon ? t("soon") : t(g.group), icon: i.icon, hay: `${t(i.label)} ${i.page}`, run: () => go(href(i.page)) });
    hits.push(
      { id: "a:theme", group: "Ενέργειες", label: theme === "dark" ? t("action.theme.light") : t("action.theme.dark"), icon: theme === "dark" ? Sun : Moon, hay: "θεμα theme φωτεινο σκουρο light dark", run: () => set({ theme: theme === "dark" ? "light" : "dark" }) },
      { id: "a:sidebar", group: "Ενέργειες", label: collapsed ? t("action.expand") : t("action.collapse"), icon: PanelLeft, hay: "μενου sidebar πλαινη", run: () => set({ sidebarCollapsed: !collapsed }) },
      { id: "a:refresh", group: "Ενέργειες", label: t("action.refresh"), icon: RefreshCw, hay: "ανανεωση refresh sync", run: () => qc.invalidateQueries() },
    );
    for (const r of tenders.rows)
      hits.push({
        id: `t:${r.id}`, group: "Διαγωνισμοί", label: sentenceCase(r.title), sub: `${r.ref} · ${titleCase(r.authority)}${r.status === "closed" ? " · έληξε" : ""}`,
        icon: r.cat === "timing" ? Timer : MonitorPlay, hay: `${r.title} ${r.ref} ${r.authority} ${r.region ?? ""}`,
        run: () => go(href("tenders", undefined, { drawer: r.id, tab: r.status === "closed" ? "closed" : undefined })),
      });
    for (const m of munis.model?.rows ?? [])
      hits.push({ id: `m:${m.id}`, group: "Δήμοι", label: m.name_el, sub: [m.regional_unit, m.afm && `ΑΦΜ ${m.afm}`].filter(Boolean).join(" · "), icon: Landmark, hay: `${m.name_el} ${m.name_en ?? ""} ${m.afm ?? ""} ${m.regional_unit ?? ""}`, run: () => go(href("municipality", String(m.id))) });
    for (const c of comps.model?.companies ?? [])
      hits.push({ id: `c:${c.key}`, group: "Ανταγωνιστές", label: c.name, sub: c.afm ? `ΑΦΜ ${c.afm}` : undefined, icon: Trophy, hay: `${c.name} ${c.afm ?? ""}`, run: () => go(href("competitors", undefined, { company: c.key })) });
    return hits;
  }, [tenders.rows, munis.model, comps.model, theme, collapsed, set, qc]);

  const results = useMemo(() => {
    if (!q.trim()) return all.filter((h) => h.group === "Σελίδες" || h.group === "Ενέργειες" || (h.group === "Διαγωνισμοί" && !h.sub?.includes("έληξε")));
    const ranked = all.map((h) => ({ ...h, rank: score(h.hay, q) })).filter((h) => h.rank > 0);
    const per = new Map<string, number>();
    return ranked
      .sort((a, b) => b.rank - a.rank)
      .filter((h) => {
        const n = per.get(h.group) ?? 0;
        per.set(h.group, n + 1);
        return n < 6;
      })
      .sort((a, b) => groupOrder(a.group) - groupOrder(b.group));
  }, [all, q]);

  useEffect(() => setActive(0), [q]);
  useEffect(() => {
    list.current?.querySelector(`[data-index="${active}"]`)?.scrollIntoView({ block: "nearest" });
  }, [active]);

  const choose = (h?: Hit) => {
    if (!h) return;
    close();
    h.run();
  };

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") (e.preventDefault(), setActive((a) => Math.min(results.length - 1, a + 1)));
    else if (e.key === "ArrowUp") (e.preventDefault(), setActive((a) => Math.max(0, a - 1)));
    else if (e.key === "Enter") (e.preventDefault(), choose(results[active]));
    else if (e.key === "Escape") (e.preventDefault(), close());
  };

  let last = "";
  return createPortal(
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-[80] flex items-start justify-center px-4 pt-[12vh]">
          <motion.div className="absolute inset-0 bg-[rgba(3,6,14,0.5)]" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }} onClick={close} />
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label="Αναζήτηση και εντολές"
            initial={{ opacity: 0, y: -10, scale: 0.985 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -6, scale: 0.985 }}
            transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
            className="glass-elevated relative w-full max-w-[640px] overflow-hidden rounded-xl shadow-[var(--shadow-3)]"
          >
            <div className="hairline-b flex items-center gap-3 px-4">
              <Search size={18} strokeWidth={1.75} className="text-text-3" aria-hidden />
              <input
                ref={input}
                value={q}
                onChange={(e) => setQ(e.target.value)}
                onKeyDown={onKey}
                role="combobox"
                aria-expanded="true"
                aria-controls="palette-list"
                aria-activedescendant={results[active] ? `pal-${active}` : undefined}
                placeholder="Διαγωνισμός, ΑΔΑΜ, δήμος, ΑΦΜ, εταιρεία ή σελίδα"
                className="h-13 flex-1 bg-transparent text-[15px] text-text-1 outline-none placeholder:text-text-3"
                spellCheck={false}
              />
              <Kbd>Esc</Kbd>
            </div>
            <ul id="palette-list" ref={list} role="listbox" className="scroll-area max-h-[min(460px,60vh)] p-1.5">
              {results.length === 0 && <li className="px-3 py-10 text-center text-[13px] text-text-3">Κανένα αποτέλεσμα για «{q}». Η αναζήτηση αγνοεί τόνους και πεζά/κεφαλαία.</li>}
              {results.map((h, i) => {
                const head = h.group !== last;
                last = h.group;
                const Icon = h.icon;
                return (
                  <li key={h.id} role="presentation">
                    {head && <div className="px-2.5 pt-2.5 pb-1 text-[11.5px] font-medium text-text-3">{h.group}</div>}
                    <div
                      id={`pal-${i}`}
                      data-index={i}
                      role="option"
                      aria-selected={i === active}
                      onMouseMove={() => setActive(i)}
                      onClick={() => choose(h)}
                      className={cn("flex cursor-pointer items-center gap-3 rounded-md px-2.5 py-2", i === active ? "bg-[var(--row-selected)]" : "")}
                    >
                      <Icon size={16} strokeWidth={1.75} className={cn("shrink-0", i === active ? "text-accent-strong" : "text-text-3")} aria-hidden />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[13.5px] text-text-1">{h.label}</span>
                        {h.sub && <span className="block truncate text-[12px] text-text-3">{h.sub}</span>}
                      </span>
                      {i === active && <CornerDownLeft size={14} className="text-text-3" aria-hidden />}
                    </div>
                  </li>
                );
              })}
            </ul>
            <div className="hairline-t flex items-center gap-4 px-4 py-2 text-[11.5px] text-text-3">
              <span className="flex items-center gap-1"><Kbd>↑</Kbd><Kbd>↓</Kbd> επιλογή</span>
              <span className="flex items-center gap-1"><Kbd>Enter</Kbd> άνοιγμα</span>
              <span className="ml-auto">Χωρίς τόνους: «καλαμαρια» βρίσκει «ΔΗΜΟΣ ΚΑΛΑΜΑΡΙΑΣ»</span>
            </div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>,
    document.body,
  );
}

const ORDER = ["Σελίδες", "Ενέργειες", "Διαγωνισμοί", "Δήμοι", "Ανταγωνιστές"];
const groupOrder = (g: string) => ORDER.indexOf(g);

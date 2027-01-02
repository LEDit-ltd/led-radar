import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion } from "motion/react";
import { useQueryClient, useIsFetching } from "@tanstack/react-query";
import { Bell, ChevronRight, Moon, RefreshCw, Search, Sun, MonitorPlay, Timer, CheckCheck } from "lucide-react";
import { GlassIconButton, GlassTooltip, ICON, Kbd } from "@/components/glass";
import { notify } from "@/components/glass/overlays";
import { navGroup, navItem } from "./nav";
import { t } from "@/i18n";
import { cn, relative, titleCase, sentenceCase } from "@/lib/format";
import { deadlineInfo } from "@/lib/deadline";
import { href, useRouter } from "@/store/router";
import { useUi } from "@/store/ui";
import { useMeta, useMunicipalities, useTenders } from "@/data/queries";

export function GlassHeader({ title, crumbs, actions }: { title: string; crumbs?: { label: string; href?: string }[]; actions?: React.ReactNode }) {
  const route = useRouter((s) => s.route);
  const set = useUi((s) => s.set);
  const theme = useUi((s) => s.theme);
  const group = navGroup(route.page === "municipality" ? "municipalities" : route.page);
  const trail = crumbs ?? (group ? [{ label: t(group) }] : []);

  return (
    <header className="flex min-h-[60px] shrink-0 flex-wrap items-center gap-x-4 gap-y-2 pt-3">
      <div className="min-w-0 flex-1">
        <nav aria-label="Διαδρομή" className="flex items-center gap-1 text-[12px] text-text-3">
          {trail.map((c, i) => (
            <span key={i} className="flex items-center gap-1">
              {i > 0 && <ChevronRight size={12} aria-hidden />}
              {c.href ? <a className="transition-ui hover:text-text-1" href={c.href}>{c.label}</a> : <span>{c.label}</span>}
            </span>
          ))}
        </nav>
        <h1 className="mt-0.5 truncate text-[length:var(--fs-page)] leading-[1.15] font-semibold tracking-[-0.022em] text-text-1">{title}</h1>
      </div>

      {actions}

      <button
        onClick={() => set({ paletteOpen: true })}
        className="glass flex h-9 w-[clamp(200px,22vw,320px)] items-center gap-2 rounded-md px-3 text-[13px] text-text-3 transition-ui hover:text-text-2"
        aria-label="Αναζήτηση παντού (Ctrl+K)"
      >
        <Search {...ICON} size={15} aria-hidden />
        <span className="flex-1 truncate text-left">Αναζήτηση ΑΔΑΜ, δήμου, ΑΦΜ…</span>
        <Kbd>Ctrl K</Kbd>
      </button>

      <div className="glass flex h-9 items-center gap-0.5 rounded-md px-1">
        <SyncButton />
        <Notifications />
        <GlassIconButton
          size="sm"
          label={theme === "dark" ? t("action.theme.light") : t("action.theme.dark")}
          icon={theme === "dark" ? Sun : Moon}
          onClick={() => set({ theme: theme === "dark" ? "light" : "dark" })}
        />
      </div>
    </header>
  );
}

/* Last sync + refresh. Refresh re-reads the snapshot (Stage A); Stage B asks Python to fetch the feed. */
function SyncButton() {
  const qc = useQueryClient();
  const busy = useIsFetching() > 0;
  const tenders = useTenders();
  const meta = useMeta();
  const [, tick] = useState(0);
  useEffect(() => {
    const i = window.setInterval(() => tick((x) => x + 1), 60_000);
    return () => window.clearInterval(i);
  }, []);
  const refresh = async () => {
    await qc.invalidateQueries();
    notify({ tone: "info", title: "Τα δεδομένα ξαναδιαβάστηκαν", body: "Στο Stage A διαβάζεται το τοπικό snapshot. Νέα λήψη feed: python radar_v2/services/snapshot_export.py" });
  };
  return (
    <GlassTooltip
      label={
        <span className="block space-y-0.5">
          <span className="block">Feed: {tenders.updated ? relative(tenders.updated) : "—"}</span>
          <span className="block">Snapshot: {meta.data ? relative(meta.data.exported_at) : "—"}</span>
          <span className="block text-text-3">Αυτόματη ανανέωση κάθε 30 λεπτά</span>
        </span>
      }
    >
      <button onClick={refresh} aria-label={t("action.refresh")} className="flex h-7 items-center gap-1.5 rounded-sm px-2 text-[12px] text-text-2 transition-ui hover:bg-[var(--row-hover)] hover:text-text-1">
        <RefreshCw {...ICON} size={14} className={cn(busy && "animate-spin")} aria-hidden />
        <span className="num hidden xl:inline">{tenders.updated ? relative(tenders.updated) : "—"}</span>
      </button>
    </GlassTooltip>
  );
}

/* Notification centre: only real events — new (48 h) and unread open tenders, discovery runs in progress. */
function Notifications() {
  const open = useUi((s) => s.notificationsOpen);
  const set = useUi((s) => s.set);
  const markRead = useUi((s) => s.markRead);
  const tenders = useTenders();
  const munis = useMunicipalities();
  const btn = useRef<HTMLButtonElement>(null);
  const items = useMemo(() => tenders.rows.filter((r) => r.status === "open" && (r.unread || r.isNew)), [tenders.rows]);
  const running = munis.model?.stats.running ?? 0;
  const [pos, setPos] = useState({ top: 0, right: 0 });

  useEffect(() => {
    if (!open || !btn.current) return;
    const r = btn.current.getBoundingClientRect();
    setPos({ top: r.bottom + 8, right: window.innerWidth - r.right - 8 });
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && set({ notificationsOpen: false });
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, set]);

  const unread = items.filter((i) => i.unread).length;
  return (
    <>
      <GlassIconButton ref={btn} size="sm" label="Ειδοποιήσεις" icon={Bell} badge={unread || undefined} active={open} onClick={() => set({ notificationsOpen: !open })} aria-expanded={open} aria-haspopup="dialog" />
      {createPortal(
        <AnimatePresence>
          {open && (
            <div className="fixed inset-0 z-[55]" onClick={() => set({ notificationsOpen: false })}>
              <motion.div
                role="dialog"
                aria-label="Ειδοποιήσεις"
                onClick={(e) => e.stopPropagation()}
                initial={{ opacity: 0, y: -6, scale: 0.98 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: -4, scale: 0.98 }}
                transition={{ duration: 0.16 }}
                style={{ top: pos.top, right: pos.right }}
                className="glass-elevated absolute w-[380px] overflow-hidden rounded-lg shadow-[var(--shadow-3)]"
              >
                <div className="hairline-b flex items-center gap-2 px-4 py-3">
                  <div className="flex-1 text-[14px] font-semibold">Ειδοποιήσεις</div>
                  {unread > 0 && (
                    <button className="flex items-center gap-1 text-[12px] text-accent-strong hover:underline" onClick={() => markRead(items.map((i) => i.id))}>
                      <CheckCheck size={14} aria-hidden /> Σήμανση όλων ως αναγνωσμένα
                    </button>
                  )}
                </div>
                <ul className="scroll-area max-h-[420px] py-1">
                  {items.length === 0 && running === 0 && <li className="px-4 py-8 text-center text-[13px] text-text-3">Δεν υπάρχουν νέοι διαγωνισμοί. Ο έλεγχος γίνεται αυτόματα κάθε 30 λεπτά.</li>}
                  {items.map((r) => {
                    const d = deadlineInfo(r.deadline);
                    const Icon = r.cat === "timing" ? Timer : MonitorPlay;
                    return (
                      <li key={r.id}>
                        <a
                          href={href("tenders", undefined, { drawer: r.id })}
                          onClick={() => set({ notificationsOpen: false })}
                          className="flex gap-3 px-4 py-2.5 transition-ui hover:bg-[var(--row-hover)]"
                        >
                          <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-md bg-accent-soft text-accent-strong"><Icon size={15} aria-hidden /></span>
                          <span className="min-w-0 flex-1">
                            <span className="flex items-center gap-1.5 text-[11.5px] text-text-3">
                              {r.unread && <span className="size-1.5 rounded-full bg-accent" aria-label="Μη αναγνωσμένο" />}
                              {r.isNew ? "Νέος διαγωνισμός" : "Μη αναγνωσμένος"} · {relative(r.first_seen ?? r.published)}
                            </span>
                            <span className="truncate-2 mt-0.5 block text-[13px] leading-snug text-text-1">{sentenceCase(r.title)}</span>
                            <span className="mt-0.5 block truncate text-[12px] text-text-2">{titleCase(r.authority)} · λήξη σε {d.label}</span>
                          </span>
                        </a>
                      </li>
                    );
                  })}
                  {running > 0 && (
                    <li className="hairline-t mt-1 px-4 py-2.5 text-[12.5px] text-text-2">
                      <a href={href("municipalities", undefined, { panel: "discovery" })} onClick={() => set({ notificationsOpen: false })} className="hover:text-text-1">
                        Ενημέρωση βάσης δήμων σε εξέλιξη ({running} {running === 1 ? "δήμος" : "δήμοι"}).
                      </a>
                    </li>
                  )}
                </ul>
                <div className="hairline-t px-4 py-2 text-[11.5px] text-text-3">Οι ειδοποιήσεις Windows συνεχίζουν από την τρέχουσα εφαρμογή μέχρι τη μετάβαση (Stage B).</div>
              </motion.div>
            </div>
          )}
        </AnimatePresence>,
        document.body,
      )}
    </>
  );
}

export const usePageTitle = (fallback?: string) => {
  const route = useRouter((s) => s.route);
  const item = navItem(route.page);
  return fallback ?? (item ? t(item.label) : t("app.name"));
};

import { motion } from "motion/react";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { GlassTooltip, ICON } from "@/components/glass";
import { NAV } from "./nav";
import { t } from "@/i18n";
import { cn, relative } from "@/lib/format";
import { href, useRouter } from "@/store/router";
import { useUi } from "@/store/ui";
import { useMeta, useMunicipalities, useTenders } from "@/data/queries";

const EASE = [0.22, 1, 0.36, 1] as const;

/** Left floating glass sidebar: 240px expanded, 72px collapsed, state remembered. */
export function GlassSidebar() {
  const collapsed = useUi((s) => s.sidebarCollapsed);
  const set = useUi((s) => s.set);
  const route = useRouter((s) => s.route);
  const current = route.page === "municipality" ? "municipalities" : route.page;
  const tenders = useTenders();
  const unread = tenders.rows.filter((r) => r.status === "open" && r.unread).length;

  return (
    <motion.nav
      aria-label="Κύρια πλοήγηση"
      initial={false}
      animate={{ width: collapsed ? 72 : 240 }}
      transition={{ duration: 0.24, ease: EASE }}
      className="glass relative z-20 my-3 ml-3 flex shrink-0 flex-col overflow-hidden rounded-xl"
    >
      {/* brand */}
      <div className={cn("flex h-[60px] shrink-0 items-center gap-2.5", collapsed ? "justify-center px-0" : "px-4")}>
        <img src="/brand/ledit_icon_48.png" alt="" className="size-8 shrink-0 drop-shadow-[0_2px_8px_rgba(36,123,255,0.35)]" />
        {!collapsed && (
          <div className="min-w-0 leading-none">
            <div className="text-[15px] font-semibold tracking-[-0.015em] text-text-1">
              LEDit <span className="font-medium text-text-2">Radar</span>
            </div>
            <div className="mt-1 text-[11px] text-text-3">Διαγωνισμοί · Αγορά · Δήμοι</div>
          </div>
        )}
      </div>

      {/* groups */}
      <div className="scroll-area flex-1 px-3 pb-2">
        {NAV.map((g) => (
          <div key={g.group} className="mt-3 first:mt-1">
            {collapsed ? (
              <div className="mx-auto my-2 h-px w-6 bg-[var(--hairline)]" aria-hidden />
            ) : (
              <div className="px-2.5 pb-1 text-[11.5px] font-medium text-text-3">{t(g.group)}</div>
            )}
            <ul className="space-y-px">
              {g.items.map((item) => {
                const on = current === item.page;
                const Icon = item.icon;
                const count = item.page === "tenders" ? unread : 0;
                const link = (
                  <a
                    href={href(item.page)}
                    aria-current={on ? "page" : undefined}
                    aria-describedby={item.soon ? `soon-${item.page}` : undefined}
                    className={cn(
                      "group relative flex h-9 items-center gap-2.5 rounded-md text-[13px] font-medium transition-ui",
                      collapsed ? "justify-center px-0" : "px-2.5",
                      on ? "text-text-1" : item.soon ? "text-text-3 hover:text-text-2" : "text-text-2 hover:bg-[var(--row-hover)] hover:text-text-1",
                    )}
                  >
                    {on && (
                      <motion.span
                        layoutId="nav-active"
                        className="absolute inset-0 -z-10 rounded-md border border-[var(--accent-line)] bg-accent-soft shadow-[var(--inner-highlight)]"
                        transition={{ type: "spring", duration: 0.32, bounce: 0.14 }}
                      />
                    )}
                    {on && <span className="absolute top-2 bottom-2 -left-3 w-[3px] rounded-r-full bg-accent" aria-hidden />}
                    <Icon {...ICON} size={17} className={cn("shrink-0", on && "text-accent-strong", item.soon && "opacity-70")} aria-hidden />
                    {!collapsed && <span className="min-w-0 flex-1 truncate">{t(item.label)}</span>}
                    {!collapsed && item.soon && (
                      <span className="rounded-xs border border-line px-1 py-px text-[10.5px] font-medium text-text-3">{t("soon")}</span>
                    )}
                    {!collapsed && !!count && (
                      <span className="num rounded-full bg-[var(--count-bg)] px-1.5 py-px text-[11px] font-semibold text-[var(--count-fg)]">{count}</span>
                    )}
                    {collapsed && !!count && <span className="absolute top-1.5 right-3 size-2 rounded-full bg-accent ring-2 ring-[var(--bg-1)]" aria-hidden />}
                    {item.soon && <span id={`soon-${item.page}`} className="sr-only">Σύντομα διαθέσιμο. {item.soon}</span>}
                  </a>
                );
                return (
                  <li key={item.page}>
                    {collapsed || item.soon ? (
                      <GlassTooltip side="right" label={item.soon ? <><b className="font-semibold">{t(item.label)}</b> · {t("soon")}<br /><span className="text-text-2">{item.soon}</span></> : t(item.label)}>
                        {link}
                      </GlassTooltip>
                    ) : (
                      link
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>

      {/* footer: system health + collapse */}
      <div className="hairline-t flex shrink-0 flex-col gap-1 p-3">
        <SystemHealth collapsed={collapsed} />
        <GlassTooltip side="right" label={collapsed ? t("action.expand") : t("action.collapse")}>
          <button
            onClick={() => set({ sidebarCollapsed: !collapsed })}
            aria-label={collapsed ? t("action.expand") : t("action.collapse")}
            aria-expanded={!collapsed}
            className={cn("flex h-8 items-center gap-2.5 rounded-md text-[12.5px] text-text-3 transition-ui hover:bg-[var(--row-hover)] hover:text-text-1", collapsed ? "justify-center" : "px-2.5")}
          >
            {collapsed ? <PanelLeftOpen {...ICON} /> : <PanelLeftClose {...ICON} />}
            {!collapsed && t("action.collapse")}
          </button>
        </GlassTooltip>
      </div>
    </motion.nav>
  );
}

function SystemHealth({ collapsed }: { collapsed: boolean }) {
  const meta = useMeta();
  const tenders = useTenders();
  const munis = useMunicipalities();
  const feedOk = !!tenders.data && !tenders.isError;
  const dbOk = !!munis.model;
  const ok = feedOk && dbOk;
  const tone = ok ? "bg-success" : feedOk ? "bg-warning" : "bg-danger";
  const text = ok ? "Όλες οι πηγές διαθέσιμες" : feedOk ? "Χωρίς βάση δήμων" : "Χωρίς δεδομένα";
  const detail = (
    <span className="block space-y-0.5">
      <span className="block">Feed διαγωνισμών: {feedOk ? `ενημέρωση ${relative(tenders.updated)}` : "μη διαθέσιμο"}</span>
      <span className="block">Βάση δήμων: {dbOk ? `${munis.model!.stats.total} δήμοι` : "δεν βρέθηκε"}</span>
      <span className="block">Snapshot: {meta.data ? relative(meta.data.exported_at) : "—"}</span>
      <span className="block text-text-3">Λειτουργία μόνο ανάγνωσης (Stage A)</span>
    </span>
  );
  return (
    <GlassTooltip side="right" label={detail}>
      <a href={href("sources")} className={cn("flex h-8 items-center gap-2.5 rounded-md text-[12.5px] text-text-3 transition-ui hover:bg-[var(--row-hover)] hover:text-text-1", collapsed ? "justify-center" : "px-2.5")}>
        <span className="relative grid size-4 place-items-center" aria-hidden>
          <span className={cn("size-2 rounded-full", tone)} />
          <span className={cn("absolute size-4 rounded-full opacity-25", tone)} />
        </span>
        {!collapsed && <span className="truncate">{text}</span>}
        <span className="sr-only">{text}</span>
      </a>
    </GlassTooltip>
  );
}

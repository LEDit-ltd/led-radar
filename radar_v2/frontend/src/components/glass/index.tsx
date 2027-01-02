import {
  forwardRef, useEffect, useId, useLayoutEffect, useRef, useState,
  type ButtonHTMLAttributes, type HTMLAttributes, type InputHTMLAttributes, type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion } from "motion/react";
import { Check, ChevronDown, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/format";

export const ICON = { size: 16, strokeWidth: 1.75 } as const;

/* ------------------------------------------------------------------ surfaces */

type Div = HTMLAttributes<HTMLDivElement>;

/** Surrounding surface: real glass (blur). Use for shell areas and panels that hold little text. */
export const GlassPanel = forwardRef<HTMLDivElement, Div & { elevated?: boolean }>(function GlassPanel(
  { className, elevated, ...p }, ref) {
  return <div ref={ref} className={cn(elevated ? "glass-elevated" : "glass", "rounded-xl", className)} {...p} />;
});

/** Content card: near-opaque, no stacked blur — tables, lists and figures sit on this. */
export function GlassCard({ className, title, actions, children, bodyClass, ...p }: Omit<Div, "title"> & {
  title?: ReactNode; actions?: ReactNode; bodyClass?: string;
}) {
  return (
    <section className={cn("glass-dense flex min-h-0 flex-col rounded-lg", className)} {...p}>
      {(title || actions) && (
        <header className="flex min-h-11 items-center gap-3 px-4 pt-3 pb-2">
          {typeof title === "string" ? <h2 className="text-[15px] font-semibold tracking-[-0.01em] text-text-1">{title}</h2> : title}
          <div className="ml-auto flex items-center gap-1.5">{actions}</div>
        </header>
      )}
      <div className={cn("min-h-0 flex-1", bodyClass)}>{children}</div>
    </section>
  );
}

/* ------------------------------------------------------------------ buttons */

type Variant = "primary" | "secondary" | "ghost" | "danger";
const VARIANT: Record<Variant, string> = {
  primary: "bg-accent text-on-accent border-transparent hover:brightness-110 active:brightness-95 shadow-[0_1px_0_rgba(255,255,255,0.18)_inset,0_6px_16px_-8px_var(--accent)]",
  secondary: "bg-[var(--row-hover)] text-text-1 border-line hover:bg-[var(--glass-highlight)]/40 hover:border-line-strong",
  ghost: "bg-transparent text-text-2 border-transparent hover:bg-[var(--row-hover)] hover:text-text-1",
  danger: "bg-danger-soft text-danger border-transparent hover:brightness-110",
};

export interface GlassButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: "sm" | "md";
  icon?: LucideIcon;
  iconRight?: LucideIcon;
  loading?: boolean;
}

export const GlassButton = forwardRef<HTMLButtonElement, GlassButtonProps>(function GlassButton(
  { variant = "secondary", size = "md", icon: Icon, iconRight: IconR, loading, className, children, disabled, ...p }, ref) {
  return (
    <button
      ref={ref}
      type="button"
      disabled={disabled || loading}
      className={cn(
        "transition-ui inline-flex shrink-0 items-center justify-center gap-1.5 rounded-md border font-medium whitespace-nowrap select-none",
        "disabled:opacity-45 disabled:hover:brightness-100",
        size === "sm" ? "h-7 px-2.5 text-[12.5px]" : "h-8 px-3 text-[13px]",
        VARIANT[variant],
        className,
      )}
      {...p}
    >
      {Icon && <Icon {...ICON} size={size === "sm" ? 14 : 15} className={cn(loading && "animate-spin")} aria-hidden />}
      {children}
      {IconR && <IconR {...ICON} size={14} aria-hidden />}
    </button>
  );
});

/** Square icon button. `label` is required: it is the accessible name and the tooltip. */
export const GlassIconButton = forwardRef<HTMLButtonElement, Omit<GlassButtonProps, "children"> & { label: string; active?: boolean; badge?: number }>(
  function GlassIconButton({ icon: Icon, label, active, badge, className, variant = "ghost", size = "md", ...p }, ref) {
    return (
      <GlassTooltip label={label}>
        <button
          ref={ref}
          type="button"
          aria-label={label}
          aria-pressed={active}
          className={cn(
            "transition-ui relative inline-flex shrink-0 items-center justify-center rounded-md border",
            size === "sm" ? "size-7" : "size-8",
            VARIANT[variant],
            active && "bg-accent-soft text-accent-strong",
            className,
          )}
          {...p}
        >
          {Icon && <Icon {...ICON} aria-hidden />}
          {!!badge && (
            <span className="num absolute -top-1 -right-1 grid h-4 min-w-4 place-items-center rounded-full bg-[var(--count-bg)] px-1 text-[10px] font-semibold text-[var(--count-fg)] ring-2 ring-[var(--bg-1)]">
              {badge > 99 ? "99+" : badge}
            </span>
          )}
        </button>
      </GlassTooltip>
    );
  },
);

/* ------------------------------------------------------------------ inputs */

export const GlassInput = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & { icon?: LucideIcon; trailing?: ReactNode; label?: string }>(
  function GlassInput({ icon: Icon, trailing, className, label, ...p }, ref) {
    const id = useId();
    return (
      <div className={cn("relative flex h-8 items-center rounded-md border border-line bg-[var(--row-hover)] transition-ui focus-within:border-[var(--accent-line)] focus-within:bg-[var(--glass-dense)] focus-within:shadow-[0_0_0_3px_var(--accent-soft)]", className)}>
        {label && <label htmlFor={id} className="sr-only">{label}</label>}
        {Icon && <Icon {...ICON} size={15} className="pointer-events-none ml-2.5 text-text-3" aria-hidden />}
        <input
          ref={ref}
          id={id}
          className="h-full min-w-0 flex-1 bg-transparent px-2.5 text-[13px] text-text-1 outline-none placeholder:text-text-3 [&::-webkit-search-cancel-button]:hidden"
          {...p}
        />
        {trailing && <div className="mr-1.5 flex items-center gap-1">{trailing}</div>}
      </div>
    );
  },
);

/* ------------------------------------------------------------------ badge */

type Tone = "neutral" | "accent" | "success" | "warning" | "danger" | "info" | "cyan";
const TONE: Record<Tone, string> = {
  neutral: "bg-[var(--row-hover)] text-text-2 border-line",
  accent: "bg-accent-soft text-accent-strong border-[var(--accent-line)]/40",
  success: "bg-success-soft text-success border-transparent",
  warning: "bg-warning-soft text-warning border-transparent",
  danger: "bg-danger-soft text-danger border-transparent",
  info: "bg-info-soft text-info border-transparent",
  cyan: "bg-[color-mix(in_oklab,var(--accent-2)_14%,transparent)] text-[var(--cyan-text)] border-transparent",
};

export function GlassBadge({ tone = "neutral", icon: Icon, children, className, dot }: {
  tone?: Tone; icon?: LucideIcon; children: ReactNode; className?: string; dot?: boolean;
}) {
  return (
    <span className={cn("inline-flex h-[22px] shrink-0 items-center gap-1 rounded-sm border px-1.5 text-[11.5px] font-medium whitespace-nowrap", TONE[tone], className)}>
      {dot && <span className="size-1.5 rounded-full bg-current" aria-hidden />}
      {Icon && <Icon size={12} strokeWidth={2} aria-hidden />}
      {children}
    </span>
  );
}

/* ------------------------------------------------------------------ tabs / segmented */

export function GlassTabs<T extends string>({ tabs, value, onChange, className, size = "md" }: {
  tabs: { id: T; label: ReactNode; count?: number; icon?: LucideIcon; disabled?: boolean }[];
  value: T; onChange: (v: T) => void; className?: string; size?: "sm" | "md";
}) {
  const group = useId();
  return (
    <div role="tablist" className={cn("relative inline-flex items-center gap-0.5 rounded-md border border-line bg-[var(--row-hover)] p-0.5", className)}>
      {tabs.map((tb) => {
        const on = tb.id === value;
        const Icon = tb.icon;
        return (
          <button
            key={tb.id}
            role="tab"
            aria-selected={on}
            disabled={tb.disabled}
            onClick={() => onChange(tb.id)}
            className={cn(
              "relative z-0 inline-flex items-center gap-1.5 rounded-[5px] font-medium transition-ui disabled:opacity-40",
              size === "sm" ? "h-7 px-2 text-[12px]" : "h-8 px-2.5 text-[12.5px]",
              on ? "text-text-1" : "text-text-3 hover:text-text-1",
            )}
          >
            {on && (
              <motion.span
                layoutId={`tab-${group}`}
                className="absolute inset-0 -z-10 rounded-[5px] border border-line-strong bg-[var(--glass-elevated)] shadow-[var(--inner-highlight)]"
                transition={{ type: "spring", duration: 0.28, bounce: 0.12 }}
              />
            )}
            {Icon && <Icon size={13} strokeWidth={1.9} aria-hidden />}
            {tb.label}
            {tb.count != null && <span className={cn("num text-[11px]", on ? "text-text-2" : "text-text-3")}>{tb.count}</span>}
          </button>
        );
      })}
    </div>
  );
}

/* ------------------------------------------------------------------ tooltip */

export function GlassTooltip({ label, children, side = "bottom", delay = 350 }: {
  label: ReactNode; children: ReactNode; side?: "top" | "bottom" | "right"; delay?: number;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const show = () => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      const el = ref.current?.firstElementChild ?? ref.current;
      if (!el) return;
      const r = el.getBoundingClientRect();
      setPos(side === "right" ? { x: r.right + 10, y: r.top + r.height / 2 } : side === "top" ? { x: r.left + r.width / 2, y: r.top - 8 } : { x: r.left + r.width / 2, y: r.bottom + 8 });
    }, delay);
  };
  const hide = () => {
    window.clearTimeout(timer.current);
    setPos(null);
  };
  useEffect(() => () => window.clearTimeout(timer.current), []);
  return (
    <span ref={ref} className="contents" onMouseEnter={show} onMouseLeave={hide} onFocus={show} onBlur={hide} onPointerDown={hide}>
      {children}
      {createPortal(
        <AnimatePresence>
          {pos && (
            <motion.div
              role="tooltip"
              initial={{ opacity: 0, y: side === "bottom" ? -3 : side === "top" ? 3 : 0, x: side === "right" ? -3 : 0 }}
              animate={{ opacity: 1, y: 0, x: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.12 }}
              className="glass-elevated pointer-events-none fixed z-[90] max-w-xs rounded-md px-2 py-1 text-[12px] leading-snug text-text-1"
              style={{
                left: pos.x,
                top: pos.y,
                translate: side === "right" ? "0 -50%" : side === "top" ? "-50% -100%" : "-50% 0",
              }}
            >
              {label}
            </motion.div>
          )}
        </AnimatePresence>,
        document.body,
      )}
    </span>
  );
}

/* ------------------------------------------------------------------ dropdown (menu / select) */

export interface MenuItem {
  id: string;
  label: ReactNode;
  icon?: LucideIcon;
  hint?: ReactNode;
  checked?: boolean;
  disabled?: boolean;
  danger?: boolean;
  onSelect?: () => void;
}

export function GlassDropdown({ trigger, items, align = "end", width = 220, header, keepOpen }: {
  trigger: (p: { open: boolean; toggle: () => void; ref: React.Ref<HTMLButtonElement> }) => ReactNode;
  items: (MenuItem | "sep")[];
  align?: "start" | "end";
  width?: number;
  header?: ReactNode;
  keepOpen?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState(0);
  const enabled = items.filter((i): i is MenuItem => i !== "sep" && !i.disabled);

  useLayoutEffect(() => {
    if (open && btn.current) setRect(btn.current.getBoundingClientRect());
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (!menu.current?.contains(e.target as Node) && !btn.current?.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("mousedown", close);
    window.addEventListener("resize", () => setOpen(false), { once: true });
    menu.current?.focus();
    return () => window.removeEventListener("mousedown", close);
  }, [open]);

  const select = (i: MenuItem) => {
    i.onSelect?.();
    if (!keepOpen) {
      setOpen(false);
      btn.current?.focus();
    }
  };
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      setOpen(false);
      btn.current?.focus();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => (a + 1) % enabled.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => (a - 1 + enabled.length) % enabled.length);
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      if (enabled[active]) select(enabled[active]);
    }
  };

  const left = rect ? Math.min(Math.max(8, align === "end" ? rect.right - width : rect.left), window.innerWidth - width - 8) : 0;
  return (
    <>
      {trigger({ open, toggle: () => setOpen((o) => !o), ref: btn })}
      {createPortal(
        <AnimatePresence>
          {open && rect && (
            <motion.div
              ref={menu}
              role="menu"
              tabIndex={-1}
              onKeyDown={onKey}
              initial={{ opacity: 0, y: -4, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: -4, scale: 0.98 }}
              transition={{ duration: 0.16, ease: [0.22, 1, 0.36, 1] }}
              className="glass-elevated fixed z-[80] overflow-hidden rounded-lg p-1 outline-none"
              style={{ top: rect.bottom + 6, left, width, transformOrigin: align === "end" ? "top right" : "top left" }}
            >
              {header && <div className="px-2.5 pt-1.5 pb-1 text-[11.5px] font-medium text-text-3">{header}</div>}
              {items.map((i, n) =>
                i === "sep" ? (
                  <div key={`sep${n}`} className="my-1 h-px bg-[var(--hairline)]" />
                ) : (
                  <button
                    key={i.id}
                    role={i.checked === undefined ? "menuitem" : "menuitemcheckbox"}
                    aria-checked={i.checked}
                    disabled={i.disabled}
                    onMouseEnter={() => setActive(enabled.indexOf(i))}
                    onClick={() => select(i)}
                    className={cn(
                      "flex h-8 w-full items-center gap-2 rounded-md px-2.5 text-left text-[13px] transition-ui disabled:opacity-40",
                      enabled[active] === i ? "bg-[var(--row-hover)] text-text-1" : "text-text-2",
                      i.danger && "text-danger",
                    )}
                  >
                    {i.checked !== undefined ? (
                      <span className={cn("grid size-4 place-items-center rounded-[4px] border", i.checked ? "border-accent bg-accent text-on-accent" : "border-line-strong")}>
                        {i.checked && <Check size={11} strokeWidth={3} />}
                      </span>
                    ) : (
                      i.icon && <i.icon {...ICON} size={15} className="text-text-3" aria-hidden />
                    )}
                    <span className="min-w-0 flex-1 truncate">{i.label}</span>
                    {i.hint && <span className="text-[11.5px] text-text-3">{i.hint}</span>}
                  </button>
                ),
              )}
            </motion.div>
          )}
        </AnimatePresence>,
        document.body,
      )}
    </>
  );
}

/** Select built on GlassDropdown. */
export function GlassSelect<T extends string>({ value, options, onChange, label, icon, width = 200 }: {
  value: T; options: { id: T; label: string }[]; onChange: (v: T) => void; label: string; icon?: LucideIcon; width?: number;
}) {
  const cur = options.find((o) => o.id === value);
  return (
    <GlassDropdown
      width={width}
      align="start"
      header={label}
      items={options.map((o) => ({ id: o.id, label: o.label, checked: o.id === value, onSelect: () => onChange(o.id) }))}
      trigger={({ toggle, ref, open }) => (
        <GlassButton ref={ref} onClick={toggle} icon={icon} iconRight={ChevronDown} aria-haspopup="menu" aria-expanded={open} aria-label={`${label}: ${cur?.label}`}>
          <span className="max-w-40 truncate">{cur?.label}</span>
        </GlassButton>
      )}
    />
  );
}

/* ------------------------------------------------------------------ states */

export function EmptyState({ icon: Icon, title, children, action, className }: {
  icon: LucideIcon; title: string; children?: ReactNode; action?: ReactNode; className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center justify-center px-6 py-10 text-center", className)}>
      <div className="mb-3 grid size-10 place-items-center rounded-lg border border-line bg-[var(--row-hover)] text-text-3">
        <Icon size={18} strokeWidth={1.6} aria-hidden />
      </div>
      <p className="text-[14px] font-medium text-text-1">{title}</p>
      {children && <div className="mt-1 max-w-md text-[13px] leading-relaxed text-text-3">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export const Skeleton = ({ className }: { className?: string }) => <div className={cn("skeleton", className)} aria-hidden />;

export const Kbd = ({ children }: { children: ReactNode }) => <kbd className="kbd font-sans">{children}</kbd>;

/** Thin progress bar with an accessible value. */
export function Meter({ value, tone = "accent", label, className }: { value: number; tone?: "accent" | "success" | "warning" | "danger"; label: string; className?: string }) {
  const color = { accent: "var(--accent)", success: "var(--success)", warning: "var(--warning)", danger: "var(--danger)" }[tone];
  return (
    <div role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(value * 100)} className={cn("h-1.5 w-full overflow-hidden rounded-full bg-[var(--row-hover)]", className)}>
      <div className="h-full rounded-full transition-[width] duration-500" style={{ width: `${Math.max(0, Math.min(1, value)) * 100}%`, background: color }} />
    </div>
  );
}

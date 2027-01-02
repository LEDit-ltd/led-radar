import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, animate, motion, useReducedMotion } from "motion/react";
import { create } from "zustand";
import { AlertTriangle, CheckCircle2, Info, X } from "lucide-react";
import { GlassIconButton } from ".";
import { cn } from "@/lib/format";

const EASE = [0.22, 1, 0.36, 1] as const;

function useFocusTrap(open: boolean, onClose: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    if (!open) return;
    const prev = document.activeElement as HTMLElement | null;
    // Focus the dialog itself (or an explicit [data-autofocus]); Tab then moves into it.
    const t = window.setTimeout(() => (ref.current?.querySelector<HTMLElement>("[data-autofocus]") ?? ref.current)?.focus(), 30);
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        close.current();
      }
      if (e.key !== "Tab" || !ref.current) return;
      const f = [...ref.current.querySelectorAll<HTMLElement>("button:not(:disabled),a[href],input,select,textarea,[tabindex='0']")];
      if (!f.length) return;
      const [first, last] = [f[0], f[f.length - 1]];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", key, true);
    return () => {
      window.clearTimeout(t);
      window.removeEventListener("keydown", key, true);
      prev?.focus?.();
    };
  }, [open]);
  return ref;
}

/* ------------------------------------------------------------------ drawer */

export function GlassDrawer({ open, onClose, title, subtitle, children, footer, width }: {
  open: boolean; onClose: () => void; title: ReactNode; subtitle?: ReactNode; children: ReactNode; footer?: ReactNode; width?: number;
}) {
  const ref = useFocusTrap(open, onClose);
  return createPortal(
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-[60]">
          <motion.div
            className="absolute inset-0 bg-[rgba(3,6,14,0.38)]"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2 }}
            onClick={onClose}
          />
          <motion.aside
            ref={ref}
            role="dialog"
            aria-modal="true"
            tabIndex={-1}
            aria-label={typeof title === "string" ? title : undefined}
            initial={{ x: 40, opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            exit={{ x: 40, opacity: 0 }}
            transition={{ duration: 0.26, ease: EASE }}
            className="glass-elevated absolute top-3 right-3 bottom-3 flex flex-col overflow-hidden rounded-xl outline-none"
            style={{ width: `min(${width ?? 520}px, calc(100vw - 24px))` }}
          >
            <header className="hairline-b flex items-start gap-3 px-5 pt-4 pb-3.5">
              <div className="min-w-0 flex-1">{typeof title === "string" ? <h2 className="text-[17px] leading-snug font-semibold tracking-[-0.01em]">{title}</h2> : title}{subtitle}</div>
              <GlassIconButton icon={X} label="Κλείσιμο (Esc)" onClick={onClose} />
            </header>
            <div className="scroll-area min-h-0 flex-1 px-5 py-4">{children}</div>
            {footer && <footer className="hairline-t flex flex-wrap items-center gap-2 px-5 py-3">{footer}</footer>}
          </motion.aside>
        </div>
      )}
    </AnimatePresence>,
    document.body,
  );
}

/* ------------------------------------------------------------------ modal */

export function GlassModal({ open, onClose, title, children, footer, width = 520, className, top }: {
  open: boolean; onClose: () => void; title?: ReactNode; children: ReactNode; footer?: ReactNode; width?: number; className?: string; top?: boolean;
}) {
  const ref = useFocusTrap(open, onClose);
  return createPortal(
    <AnimatePresence>
      {open && (
        <div className={cn("fixed inset-0 z-[70] flex justify-center p-4", top ? "items-start pt-[12vh]" : "items-center")}>
          <motion.div className="absolute inset-0 bg-[rgba(3,6,14,0.45)]" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }} onClick={onClose} />
          <motion.div
            ref={ref}
            role="dialog"
            aria-modal="true"
            tabIndex={-1}
            initial={{ opacity: 0, y: 8, scale: 0.985 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 6, scale: 0.985 }}
            transition={{ duration: 0.2, ease: EASE }}
            className={cn("glass-elevated relative flex max-h-full w-full flex-col overflow-hidden rounded-xl outline-none", className)}
            style={{ maxWidth: width }}
          >
            {title && <header className="hairline-b px-5 py-3.5 text-[15px] font-semibold">{title}</header>}
            {children}
            {footer && <footer className="hairline-t flex justify-end gap-2 px-5 py-3">{footer}</footer>}
          </motion.div>
        </div>
      )}
    </AnimatePresence>,
    document.body,
  );
}

/* ------------------------------------------------------------------ notifications (toasts) */

type ToastTone = "success" | "info" | "warning";
interface Toast { id: number; tone: ToastTone; title: string; body?: string }
const useToasts = create<{ items: Toast[]; push: (t: Omit<Toast, "id">) => void; drop: (id: number) => void }>((set, get) => ({
  items: [],
  push: (t) => {
    const id = Date.now() + Math.random();
    set({ items: [...get().items.slice(-3), { ...t, id }] });
    window.setTimeout(() => get().drop(id), 3600);
  },
  drop: (id) => set({ items: get().items.filter((x) => x.id !== id) }),
}));
export const notify = (t: Omit<Toast, "id">) => useToasts.getState().push(t);

const TOAST_ICON = { success: CheckCircle2, info: Info, warning: AlertTriangle };
const TOAST_COLOR = { success: "text-success", info: "text-info", warning: "text-warning" };

export function GlassNotificationHost() {
  const items = useToasts((s) => s.items);
  const drop = useToasts((s) => s.drop);
  return createPortal(
    <div className="pointer-events-none fixed right-4 bottom-4 z-[95] flex w-[340px] flex-col gap-2" aria-live="polite">
      <AnimatePresence initial={false}>
        {items.map((t) => {
          const Icon = TOAST_ICON[t.tone];
          return (
            <motion.div
              key={t.id}
              layout
              initial={{ opacity: 0, y: 12, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, x: 24 }}
              transition={{ duration: 0.22, ease: EASE }}
              className="glass-elevated pointer-events-auto flex items-start gap-2.5 rounded-lg px-3.5 py-3"
            >
              <Icon size={17} strokeWidth={1.8} className={cn("mt-px shrink-0", TOAST_COLOR[t.tone])} aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="text-[13px] font-medium text-text-1">{t.title}</p>
                {t.body && <p className="mt-0.5 text-[12.5px] leading-snug text-text-3">{t.body}</p>}
              </div>
              <button className="text-text-3 hover:text-text-1" aria-label="Απόρριψη" onClick={() => drop(t.id)}>
                <X size={14} />
              </button>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>,
    document.body,
  );
}

/** Copy to the clipboard with a confirmation toast. */
export async function copy(text: string, what = "Αντιγράφηκε") {
  try {
    await navigator.clipboard.writeText(text);
    notify({ tone: "success", title: what, body: text.length > 80 ? `${text.slice(0, 77)}…` : text });
  } catch {
    notify({ tone: "warning", title: "Η αντιγραφή δεν επιτράπηκε από τον browser" });
  }
}

/* ------------------------------------------------------------------ animated number */

export function AnimatedNumber({ value, format, className }: { value: number; format: (v: number) => string; className?: string }) {
  const reduce = useReducedMotion() || document.documentElement.dataset.motion === "reduced";
  const [shown, setShown] = useState(reduce ? value : 0);
  const from = useRef(reduce ? value : 0);
  useEffect(() => {
    if (reduce) {
      setShown(value);
      return;
    }
    const c = animate(from.current, value, { duration: 0.7, ease: EASE, onUpdate: setShown });
    from.current = value;
    return () => c.stop();
  }, [value, reduce]);
  return <span className={cn("num", className)}>{format(shown)}</span>;
}

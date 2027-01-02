import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { AnimatePresence, motion } from "motion/react";
import { flexRender, type SortingState, type ColumnVisibilityState as VisibilityState, type ColumnSizingState } from "@tanstack/react-table";
import { getSortedRowModel, useLegacyTable, type LegacyColumnDef } from "@tanstack/react-table/legacy";
import { useVirtualizer } from "@tanstack/react-virtual";
import { ArrowDown, ArrowUp, ChevronsUpDown, Columns3, Copy, Download, ExternalLink, Rows3, Rows4 } from "lucide-react";
import { GlassDropdown, GlassIconButton, ICON } from "@/components/glass";
import { copy, notify } from "@/components/glass/overlays";
import { cn } from "@/lib/format";
import { useUi } from "@/store/ui";

export interface ColumnMeta {
  align?: "left" | "right" | "center";
  /** Plain text for header menus, export and screen readers when `header` is not a string. */
  label?: string;
  /** Value written to Excel / clipboard (defaults to the accessor value). */
  text?: (row: any) => string | number | null | undefined;
  hideable?: boolean;
}

export type Col<T extends object> = LegacyColumnDef<T, any> & { meta?: ColumnMeta };

export interface RowAction<T> {
  id: string;
  label: string;
  icon?: typeof Copy;
  run: (row: T) => void;
}

interface Props<T extends object> {
  id: string;                       // key for saved column preferences
  data: T[];
  columns: Col<T>[];
  getRowId: (row: T) => string;
  selectedId?: string | null;
  onSelect?: (row: T) => void;
  onOpen?: (row: T) => void;        // Enter (and double click unless onActivate is set)
  onActivate?: (row: T) => void;    // double click
  onRowClick?: (row: T) => void;
  defaultHidden?: string[];         // columns hidden until the user turns them on    // mouse click (keyboard moves only select)
  rowActions?: RowAction<T>[];
  rowClass?: (row: T) => string | undefined;
  initialSort?: SortingState;
  empty?: ReactNode;
  toolbar?: ReactNode;              // left side of the table bar (filters)
  exportName?: string;
  className?: string;
  ariaLabel: string;
  loading?: boolean;
  /** Bulk selection: row ids with a ticked checkbox. Export then offers only the ticked rows. */
  checked?: Set<string>;
  onCheckedChange?: (ids: Set<string>) => void;
  /** Keep the first column visible while scrolling sideways (narrow screens). */
  stickyFirst?: boolean;
}

export function DataTable<T extends object>({
  id, data, columns, getRowId, selectedId, onSelect, onOpen, onActivate, onRowClick, defaultHidden = [], rowActions = [], rowClass,
  initialSort = [], empty, toolbar, exportName, className, ariaLabel, loading, checked, onCheckedChange, stickyFirst,
}: Props<T>) {
  const bulk = !!onCheckedChange;
  const prefs = useUi((s) => s.columnPrefs[id]);
  const setColumns = useUi((s) => s.setColumns);
  const density = useUi((s) => s.density);
  const setUi = useUi((s) => s.set);

  const [sorting, setSorting] = useState<SortingState>(initialSort);
  const [visibility, setVisibility] = useState<VisibilityState>(() => Object.fromEntries((prefs?.hidden ?? defaultHidden).map((c) => [c, false])));
  const [sizing, setSizing] = useState<ColumnSizingState>(() => prefs?.sizes ?? {});

  useEffect(() => {
    const hidden = Object.entries(visibility).filter(([, v]) => v === false).map(([k]) => k);
    setColumns(id, { hidden, sizes: sizing });
  }, [visibility, sizing, id, setColumns]);

  const table = useLegacyTable<T>({
    data,
    columns: columns as LegacyColumnDef<T, any>[],
    getRowId: (r: T) => getRowId(r),
    getSortedRowModel: getSortedRowModel(),
    state: { sorting, columnVisibility: visibility, columnSizing: sizing },
    onSortingChange: setSorting,
    onColumnVisibilityChange: setVisibility,
    onColumnSizingChange: setSizing,
    columnResizeMode: "onChange",
    enableColumnResizing: true,
    defaultColumn: { minSize: 60, size: 140 },
  } as any);

  const rows = table.getRowModel().rows;
  const leaf = table.getVisibleLeafColumns();
  const scroller = useRef<HTMLDivElement>(null);
  const rowH = density === "compact" ? 34 : 40;
  const virtual = useVirtualizer({ count: rows.length, getScrollElement: () => scroller.current, estimateSize: () => rowH, overscan: 12 });
  useEffect(() => virtual.measure(), [rowH, virtual]);

  // Columns with no explicit size share the remaining width ("1fr"); explicit ones keep their pixels.
  const template = (bulk ? "40px " : "") + leaf
    .map((c) => {
      const fixed = (c.columnDef as Col<T>).size != null || sizing[c.id] != null;
      return fixed ? `${c.getSize()}px` : `minmax(${c.getSize()}px, 1fr)`;
    })
    .join(" ");
  const ticked = checked ?? new Set<string>();
  const tickedVisible = rows.filter((r) => ticked.has(r.id));
  const allTicked = rows.length > 0 && tickedVisible.length === rows.length;
  const toggleAll = () => onCheckedChange?.(allTicked ? new Set([...ticked].filter((id) => !rows.some((r) => r.id === id))) : new Set([...ticked, ...rows.map((r) => r.id)]));
  const toggleOne = (id: string) => {
    const next = new Set(ticked);
    if (next.has(id)) next.delete(id); else next.add(id);
    onCheckedChange?.(next);
  };
  const stickyCls = (i: number) => (stickyFirst && i === 0 ? cn("sticky z-[2] bg-[var(--bg-2)]", bulk ? "left-10" : "left-0") : "");

  const index = rows.findIndex((r) => r.id === selectedId);
  const move = useCallback((d: number) => {
    if (!rows.length) return;
    const next = rows[Math.max(0, Math.min(rows.length - 1, (index < 0 ? -1 : index) + d))];
    onSelect?.(next.original);
    virtual.scrollToIndex(rows.indexOf(next), { align: "auto" });
  }, [rows, index, onSelect, virtual]);

  const cellText = (row: T, colId: string): string => {
    const col = table.getColumn(colId);
    const meta = (col?.columnDef as Col<T>)?.meta;
    const v = meta?.text ? meta.text(row) : col?.accessorFn ? (col.accessorFn as any)(row, 0) : (row as any)[colId];
    return v == null ? "" : String(v);
  };
  const headerText = (colId: string) => {
    const col = table.getColumn(colId);
    const def = col?.columnDef as Col<T>;
    return def?.meta?.label ?? (typeof def?.header === "string" ? def.header : colId);
  };
  const rowTsv = (row: T) => leaf.map((c) => cellText(row, c.id)).join("\t");

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); move(1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); move(-1); }
    else if (e.key === "PageDown") { e.preventDefault(); move(10); }
    else if (e.key === "PageUp") { e.preventDefault(); move(-10); }
    else if (e.key === "Home") { e.preventDefault(); move(-1e6); }
    else if (e.key === "End") { e.preventDefault(); move(1e6); }
    else if (e.key === "Enter" && index >= 0) { e.preventDefault(); onOpen?.(rows[index].original); }
    else if (e.key === " " && bulk && index >= 0) { e.preventDefault(); toggleOne(rows[index].id); }
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "c" && index >= 0) {
      e.preventDefault();
      copy(rowTsv(rows[index].original), "Η γραμμή αντιγράφηκε");
    }
  };

  async function exportXlsx() {
    const { default: writeXlsxFile } = await import("write-excel-file/browser");
    const head = leaf.map((c) => ({ value: headerText(c.id), fontWeight: "bold" as const }));
    const out = bulk && tickedVisible.length ? tickedVisible : rows;
    const body = out.map((r) => leaf.map((c) => {
      const col = table.getColumn(c.id);
      const meta = (col?.columnDef as Col<T>)?.meta;
      const raw = meta?.text ? meta.text(r.original) : col?.accessorFn ? (col.accessorFn as any)(r.original, 0) : null;
      return { value: typeof raw === "number" ? raw : raw == null ? null : String(raw) };
    }));
    const name = `${exportName ?? id}-${new Date().toISOString().slice(0, 10)}.xlsx`;
    await writeXlsxFile([head, ...body] as any, { stickyRowsCount: 1, columns: leaf.map((c) => ({ width: Math.round(c.getSize() / 7) })) } as any).toFile(name);
    notify({ tone: "success", title: "Εξαγωγή σε Excel", body: `${out.length} γραμμές · ${name}` });
  }

  // context menu
  const [menu, setMenu] = useState<{ x: number; y: number; row: T; col: string } | null>(null);
  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(null);
    window.addEventListener("mousedown", close);
    window.addEventListener("scroll", close, true);
    return () => {
      window.removeEventListener("mousedown", close);
      window.removeEventListener("scroll", close, true);
    };
  }, [menu]);

  const hideable = table.getAllLeafColumns().filter((c) => (c.columnDef as Col<T>).meta?.hideable !== false);
  const total = useMemo(() => data.length, [data]);

  return (
    <div className={cn("flex min-h-0 flex-col", className)}>
      <div className="flex min-h-11 flex-wrap items-center gap-2 px-3 py-2">
        {toolbar}
        <div className="ml-auto flex items-center gap-1">
          {bulk && tickedVisible.length > 0 && (
            <span className="num mr-1 rounded-full bg-accent-soft px-2 py-0.5 text-[12px] font-medium text-accent-strong">{tickedVisible.length} επιλεγμένες</span>
          )}
          <span className="num mr-1.5 text-[12px] text-text-3">{rows.length === total ? `${total} εγγραφές` : `${rows.length} / ${total}`}</span>
          <GlassIconButton
            icon={density === "compact" ? Rows3 : Rows4}
            label={density === "compact" ? "Άνετη πυκνότητα" : "Πυκνή εμφάνιση"}
            onClick={() => setUi({ density: density === "compact" ? "comfortable" : "compact" })}
          />
          <GlassDropdown
            header="Στήλες"
            keepOpen
            width={230}
            items={hideable.map((c) => ({ id: c.id, label: headerText(c.id), checked: c.getIsVisible(), onSelect: () => c.toggleVisibility() }))}
            trigger={({ toggle, ref, open }) => (
              <GlassIconButton ref={ref} icon={Columns3} label="Στήλες" onClick={toggle} active={open} aria-haspopup="menu" aria-expanded={open} />
            )}
          />
          <GlassIconButton icon={Download} label={bulk && tickedVisible.length ? `Εξαγωγή ${tickedVisible.length} επιλεγμένων σε Excel` : "Εξαγωγή σε Excel"} onClick={exportXlsx} disabled={!rows.length} />
        </div>
      </div>

      <div
        ref={scroller}
        role="grid"
        aria-label={ariaLabel}
        aria-rowcount={rows.length + 1}
        aria-colcount={leaf.length}
        tabIndex={0}
        onKeyDown={onKey}
        className="scroll-area relative min-h-0 flex-1 outline-none focus-visible:shadow-[inset_0_0_0_2px_var(--accent-line)]"
      >
        <div style={{ minWidth: "100%", width: table.getTotalSize() > 0 ? "max-content" : undefined }}>
          {/* sticky header */}
          <div role="row" className="sticky top-0 z-10 grid border-y border-[var(--hairline)] bg-[var(--bg-2)]/95 backdrop-blur-sm" style={{ gridTemplateColumns: template, minWidth: "100%" }}>
            {bulk && (
              <div role="columnheader" className={cn("flex h-9 items-center justify-center", stickyFirst && "sticky left-0 z-[2] bg-[var(--bg-2)]")}>
                <input type="checkbox" className="check" checked={allTicked} ref={(el) => { if (el) el.indeterminate = !allTicked && tickedVisible.length > 0; }}
                  onChange={toggleAll} aria-label={allTicked ? "Αποεπιλογή όλων" : "Επιλογή όλων των γραμμών"} />
              </div>
            )}
            {table.getHeaderGroups()[0].headers.map((h, hi) => {
              const meta = (h.column.columnDef as Col<T>).meta;
              const sorted = h.column.getIsSorted();
              const canSort = h.column.getCanSort();
              return (
                <div
                  key={h.id}
                  role="columnheader"
                  aria-sort={sorted === "asc" ? "ascending" : sorted === "desc" ? "descending" : "none"}
                  title={headerText(h.column.id)}
                  className={cn("group relative flex h-9 items-center px-3 text-[11.5px] font-semibold text-text-3", meta?.align === "right" && "justify-end", meta?.align === "center" && "justify-center", stickyCls(hi))}
                >
                  {canSort ? (
                    <button
                      onClick={h.column.getToggleSortingHandler()}
                      className={cn("inline-flex min-w-0 items-center gap-1 rounded-xs hover:text-text-1", sorted && "text-text-1")}
                      tabIndex={-1}
                      title={`Ταξινόμηση: ${headerText(h.column.id)}`}
                    >
                      <span className="truncate">{flexRender(h.column.columnDef.header, h.getContext() as any)}</span>
                      {sorted === "asc" ? <ArrowUp size={12} /> : sorted === "desc" ? <ArrowDown size={12} /> : <ChevronsUpDown size={12} className="opacity-0 group-hover:opacity-60" />}
                    </button>
                  ) : (
                    <span className="truncate">{flexRender(h.column.columnDef.header, h.getContext() as any)}</span>
                  )}
                  {h.column.getCanResize() && (
                    <div
                      onMouseDown={h.getResizeHandler()}
                      onDoubleClick={() => h.column.resetSize()}
                      className={cn("absolute top-2 right-0 bottom-2 w-1.5 cursor-col-resize rounded-full opacity-0 transition-ui group-hover:opacity-100 hover:bg-[var(--accent-line)]", h.column.getIsResizing() && "bg-accent opacity-100")}
                      aria-hidden
                    />
                  )}
                </div>
              );
            })}
          </div>

          {loading ? (
            <div className="space-y-2 p-3">{Array.from({ length: 8 }, (_, i) => <div key={i} className="skeleton h-7" />)}</div>
          ) : rows.length === 0 ? (
            empty
          ) : (
            <div style={{ height: virtual.getTotalSize(), position: "relative" }}>
              {virtual.getVirtualItems().map((v) => {
                const row = rows[v.index];
                const sel = row.id === selectedId;
                return (
                  <div
                    key={row.id}
                    role="row"
                    aria-rowindex={v.index + 2}
                    aria-selected={sel}
                    onClick={() => {
                      onSelect?.(row.original);
                      onRowClick?.(row.original);
                    }}
                    onDoubleClick={() => (onActivate ?? onOpen)?.(row.original)}
                    onContextMenu={(e) => {
                      e.preventDefault();
                      onSelect?.(row.original);
                      const cell = (e.target as HTMLElement).closest("[data-col]") as HTMLElement | null;
                      setMenu({ x: e.clientX, y: e.clientY, row: row.original, col: cell?.dataset.col ?? leaf[0].id });
                    }}
                    className={cn(
                      "absolute left-0 grid w-full cursor-default border-b border-[var(--hairline)] text-[length:var(--fs-table)] transition-[background-color] duration-100",
                      sel ? "bg-[var(--row-selected)] shadow-[inset_2px_0_0_var(--accent)]" : "hover:bg-[var(--row-hover)]",
                      rowClass?.(row.original),
                    )}
                    style={{ top: v.start, height: v.size, gridTemplateColumns: template }}
                  >
                    {bulk && (
                      <div role="gridcell" className={cn("flex items-center justify-center", stickyFirst && "sticky left-0 z-[2] bg-[var(--bg-2)]")} onClick={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}>
                        <input type="checkbox" className="check" checked={ticked.has(row.id)} onChange={() => toggleOne(row.id)} aria-label="Επιλογή γραμμής" tabIndex={-1} />
                      </div>
                    )}
                    {row.getVisibleCells().map((c, ci) => {
                      const meta = (c.column.columnDef as Col<T>).meta;
                      return (
                        <div
                          key={c.id}
                          role="gridcell"
                          data-col={c.column.id}
                          className={cn("flex min-w-0 items-center px-3", meta?.align === "right" && "justify-end text-right", meta?.align === "center" && "justify-center", stickyCls(ci), stickyFirst && ci === 0 && sel && "bg-[color-mix(in_oklab,var(--bg-2)_80%,var(--accent))]")}
                        >
                          {flexRender(c.column.columnDef.cell, c.getContext() as any)}
                        </div>
                      );
                    })}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {createPortal(
        <AnimatePresence>
          {menu && (
            <motion.div
              role="menu"
              initial={{ opacity: 0, scale: 0.98 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.12 }}
              onMouseDown={(e) => e.stopPropagation()}
              className="glass-elevated fixed z-[85] w-56 rounded-lg p-1"
              style={{ left: Math.min(menu.x, window.innerWidth - 232), top: Math.min(menu.y, window.innerHeight - 220) }}
            >
              {[
                ...rowActions.map((a) => ({ ...a, run: () => a.run(menu.row) })),
                { id: "copy-cell", label: `Αντιγραφή «${headerText(menu.col)}»`, icon: Copy, run: () => copy(cellText(menu.row, menu.col)) },
                { id: "copy-row", label: "Αντιγραφή γραμμής", icon: Copy, run: () => copy(rowTsv(menu.row), "Η γραμμή αντιγράφηκε") },
              ].map((a) => (
                <button
                  key={a.id}
                  role="menuitem"
                  onClick={() => {
                    a.run();
                    setMenu(null);
                  }}
                  className="flex h-8 w-full items-center gap-2 rounded-md px-2.5 text-left text-[13px] text-text-2 hover:bg-[var(--row-hover)] hover:text-text-1"
                >
                  {a.icon ? <a.icon {...ICON} size={15} className="text-text-3" /> : <ExternalLink {...ICON} size={15} className="text-text-3" />}
                  {a.label}
                </button>
              ))}
            </motion.div>
          )}
        </AnimatePresence>,
        document.body,
      )}
    </div>
  );
}

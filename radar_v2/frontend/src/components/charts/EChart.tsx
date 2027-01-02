import { useEffect, useMemo, useRef } from "react";
import * as echarts from "echarts/core";
import { BarChart, LineChart, MapChart, PieChart, ScatterChart } from "echarts/charts";
import { DataZoomComponent, GeoComponent, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, VisualMapComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import type { EChartsCoreOption } from "echarts/core";
import { useUi } from "@/store/ui";

echarts.use([BarChart, LineChart, MapChart, PieChart, ScatterChart, GridComponent, TooltipComponent, LegendComponent,
  GeoComponent, VisualMapComponent, DataZoomComponent, MarkLineComponent, CanvasRenderer]);

/** Current token values, so charts follow the theme. */
export function chartTokens() {
  const s = getComputedStyle(document.documentElement);
  const v = (n: string) => s.getPropertyValue(n).trim();
  return {
    text1: v("--text-1"), text2: v("--text-2"), text3: v("--text-3"), grid: v("--chart-grid"), axis: v("--chart-axis"),
    c1: v("--chart-1"), c2: v("--chart-2"), c3: v("--chart-3"), c4: v("--chart-4"), c5: v("--chart-5"),
    accent: v("--accent"), accent2: v("--accent-2"), bg2: v("--bg-2"), border: v("--glass-border-strong"),
    tooltipBg: v("--glass-elevated"), mapEmpty: v("--map-empty"), mapLow: v("--map-low"), mapHigh: v("--map-high"),
    danger: v("--danger"), warning: v("--warning"), success: v("--success"),
    font: "Inter Variable, Segoe UI, sans-serif",
  };
}
export type ChartTokens = ReturnType<typeof chartTokens>;

/** Shared tooltip look: glass, tabular numbers, no default shadow. */
export const tooltipBase = (t: ChartTokens) => ({
  backgroundColor: t.tooltipBg,
  borderColor: t.border,
  borderWidth: 1,
  padding: [8, 10],
  textStyle: { color: t.text1, fontFamily: t.font, fontSize: 12 },
  extraCssText: "backdrop-filter: blur(20px); border-radius: 8px; box-shadow: 0 12px 32px -12px rgba(0,0,0,.6); font-variant-numeric: tabular-nums;",
});

let mapReady: Promise<void> | null = null;
export function loadGreeceMap() {
  mapReady ??= fetch("/geo/greece-regions.geojson")
    .then((r) => r.json())
    .then((geo) => echarts.registerMap("greece", geo as any));
  return mapReady;
}

export function EChart({ option, className, onEvents, ariaLabel, needsMap }: {
  option: (t: ChartTokens) => EChartsCoreOption;
  className?: string;
  onEvents?: Record<string, (p: any) => void>;
  ariaLabel: string;
  needsMap?: boolean;
}) {
  const el = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);
  const theme = useUi((s) => s.theme);
  const reduced = useUi((s) => s.reducedMotion);
  const events = useRef(onEvents);
  events.current = onEvents;

  useEffect(() => {
    if (!el.current) return;
    const c = echarts.init(el.current, undefined, { renderer: "canvas" });
    chart.current = c;
    const ro = new ResizeObserver(() => c.resize());
    ro.observe(el.current);
    return () => {
      ro.disconnect();
      c.dispose();
      chart.current = null;
    };
  }, []);

  const opt = useMemo(() => option, [option]);
  useEffect(() => {
    let live = true;
    (needsMap ? loadGreeceMap() : Promise.resolve()).then(() => {
      if (!live || !chart.current) return;
      const t = chartTokens();
      const o = opt(t) as any;
      chart.current.setOption({ animation: !reduced, animationDuration: 450, animationEasing: "cubicOut", textStyle: { fontFamily: t.font }, ...o }, { notMerge: true });
      chart.current.off("click");
      chart.current.off("mouseover");
      Object.entries(events.current ?? {}).forEach(([name, fn]) => chart.current!.on(name, fn));
    });
    return () => {
      live = false;
    };
  }, [opt, theme, reduced, needsMap]);

  return <div ref={el} role="img" aria-label={ariaLabel} className={className} />;
}

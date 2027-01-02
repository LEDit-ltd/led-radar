import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "motion/react";
import "./styles/app.css";
import { App } from "./App";
import { applyUiToDocument, useUi } from "./store/ui";

/*
 * One-off overrides from the page URL (not the hash), used by the screenshot script and handy for QA:
 *   ?theme=light|dark  &sidebar=collapsed|expanded  &transparency=reduced  &motion=reduced  &density=compact
 * They change the saved preferences like the in-app switches would.
 */
const qs = new URLSearchParams(window.location.search);
const ui = useUi.getState();
if (qs.get("theme") === "light" || qs.get("theme") === "dark") ui.set({ theme: qs.get("theme") as "light" | "dark" });
if (qs.has("sidebar")) ui.set({ sidebarCollapsed: qs.get("sidebar") === "collapsed" });
if (qs.has("transparency")) ui.set({ reducedTransparency: qs.get("transparency") === "reduced" });
if (qs.has("motion")) ui.set({ reducedMotion: qs.get("motion") === "reduced" });
if (qs.get("density") === "compact" || qs.get("density") === "comfortable") ui.set({ density: qs.get("density") as "compact" });

// First launch: follow the OS for motion.
if (!localStorage.getItem("ledit-radar-2.ui") && window.matchMedia("(prefers-reduced-motion: reduce)").matches) ui.set({ reducedMotion: true });

applyUiToDocument(useUi.getState());
useUi.subscribe((s) => applyUiToDocument(s));

const client = new QueryClient({ defaultOptions: { queries: { retry: 1 } } });

function Root() {
  const reduced = useUi((s) => s.reducedMotion);
  return (
    <MotionConfig reducedMotion={reduced ? "always" : "never"}>
      <App />
    </MotionConfig>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <Root />
    </QueryClientProvider>
  </StrictMode>,
);

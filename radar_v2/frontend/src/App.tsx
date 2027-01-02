import { lazy, Suspense, type ReactNode } from "react";
import { AlertTriangle } from "lucide-react";
import { GlassSidebar } from "@/components/shell/Sidebar";
import { CommandPalette } from "@/components/shell/CommandPalette";
import { GlassNotificationHost } from "@/components/glass/overlays";
import { EmptyState, Skeleton } from "@/components/glass";
import { useRouter, type Page } from "@/store/router";
import { useTenderFeed } from "@/data/queries";
import { Dashboard } from "@/pages/Dashboard";
import { ComingSoon } from "@/pages/ComingSoon";

const Tenders = lazy(() => import("@/pages/Tenders").then((m) => ({ default: m.Tenders })));
const Competitors = lazy(() => import("@/pages/Competitors").then((m) => ({ default: m.Competitors })));
const Municipalities = lazy(() => import("@/pages/Municipalities").then((m) => ({ default: m.Municipalities })));
const MunicipalityProfile = lazy(() => import("@/pages/MunicipalityProfile").then((m) => ({ default: m.MunicipalityProfile })));
const Contacts = lazy(() => import("@/pages/Contacts").then((m) => ({ default: m.Contacts })));
const Settings = lazy(() => import("@/pages/Settings").then((m) => ({ default: m.Settings })));
const Sources = lazy(() => import("@/pages/Sources").then((m) => ({ default: m.Sources })));

const PAGES: Partial<Record<Page, () => ReactNode>> = {
  dashboard: () => <Dashboard />,
  tenders: () => <Tenders />,
  competitors: () => <Competitors />,
  municipalities: () => <Municipalities />,
  municipality: () => <MunicipalityProfile />,
  contacts: () => <Contacts />,
  settings: () => <Settings />,
  sources: () => <Sources />,
};

export function App() {
  const route = useRouter((s) => s.route);
  const render = PAGES[route.page] ?? (() => <ComingSoon page={route.page} />);
  return (
    <>
      <div className="app-bg" aria-hidden />
      <div className="relative z-10 flex h-full">
        <GlassSidebar />
        <main className="flex min-w-0 flex-1 flex-col px-5 pb-3" id="main">
          <FeedGuard>
            <Suspense fallback={<PageSkeleton />}>
              <div key={route.page + (route.id ?? "")} className="flex min-h-0 flex-1 flex-col">
                {render()}
              </div>
            </Suspense>
          </FeedGuard>
        </main>
      </div>
      <CommandPalette />
      <GlassNotificationHost />
    </>
  );
}

/** If the snapshot is missing the app says exactly what to run, instead of showing empty charts. */
function FeedGuard({ children }: { children: ReactNode }) {
  const feed = useTenderFeed();
  if (feed.isError)
    return (
      <div className="grid flex-1 place-items-center">
        <EmptyState icon={AlertTriangle} title="Δεν βρέθηκαν δεδομένα">
          Τρέξε <code className="rounded-xs bg-[var(--row-hover)] px-1">start_radar_v2.bat</code> ή{" "}
          <code className="rounded-xs bg-[var(--row-hover)] px-1">python radar_v2/services/snapshot_export.py</code> για να δημιουργηθεί το τοπικό snapshot.
        </EmptyState>
      </div>
    );
  return <>{children}</>;
}

export function PageSkeleton() {
  return (
    <div className="flex flex-1 flex-col gap-4 pt-4">
      <Skeleton className="h-10 w-72" />
      <div className="grid grid-cols-4 gap-4">
        {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28" />)}
      </div>
      <Skeleton className="flex-1" />
    </div>
  );
}

import type { CompetitorFeed, MunicipalityData, SnapshotMeta, TenderFeed, UserState } from "./types";

/**
 * The only way UI code reaches data. Pages never call fetch() or the desktop bridge directly.
 *
 *  Stage A  SnapshotProvider  – read-only JSON exported by radar_v2/services/snapshot_export.py
 *  Stage B  BridgeProvider    – the same methods over QWebChannel to the existing Python services (see bridge.ts)
 *  Web      FeedProvider      – (future) the public production feed only; no municipality data
 */
export interface DataProvider {
  readonly kind: "snapshot" | "bridge" | "web";
  readonly readOnly: boolean;
  meta(): Promise<SnapshotMeta | null>;
  tenders(): Promise<TenderFeed>;
  competitors(): Promise<CompetitorFeed>;
  municipalities(): Promise<MunicipalityData | null>;
  userState(): Promise<UserState>;
}

class SnapshotProvider implements DataProvider {
  readonly kind = "snapshot" as const;
  readonly readOnly = true;

  private async get<T>(name: string, fallback?: T): Promise<T> {
    const r = await fetch(`/snapshot/${name}`, { cache: "no-store" });
    if (!r.ok) {
      if (fallback !== undefined) return fallback;
      throw new Error(`Δεν βρέθηκε το ${name}. Τρέξε: python radar_v2/services/snapshot_export.py`);
    }
    return (await r.json()) as T;
  }

  meta() {
    return this.get<SnapshotMeta | null>("meta.json", null);
  }
  tenders() {
    return this.get<TenderFeed>("tenders.json");
  }
  competitors() {
    return this.get<CompetitorFeed>("competitors.json");
  }
  async municipalities() {
    const d = await this.get<MunicipalityData | Record<string, never>>("municipalities.json", {});
    return "municipalities" in d ? (d as MunicipalityData) : null;
  }
  userState() {
    return this.get<UserState>("user_state.json", { seen: [] });
  }
}

export const provider: DataProvider = new SnapshotProvider();

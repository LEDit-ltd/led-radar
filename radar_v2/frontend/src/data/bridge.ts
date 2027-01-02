/**
 * Stage B contract: the narrow, explicit API the PySide6 host will expose over QWebChannel as `radar`.
 * Nothing is implemented in Stage A — this file only fixes the surface so UI and Python can be built against it.
 *
 * Rules the Python side must enforce (radar_v2/desktop):
 *  - The channel is attached only to the bundled app page (qrc/file origin), never to external pages.
 *  - Every method validates its arguments; ids are checked against the database, URLs against an allow-list
 *    (cerpp.eprocurement.gov.gr, ted.europa.eu, diavgeia.gov.gr, municipality websites from the registry).
 *  - No method runs arbitrary Python, shell commands or SQL.
 *  - Discovery obeys the existing pilot restriction; a nationwide run needs an explicit confirmation flag.
 */
export interface RadarBridge {
  // read
  getTenderFeed(): Promise<string>;                 // JSON, same format as the production feed (cached offline)
  getCompetitorFeed(): Promise<string>;
  getMunicipalities(): Promise<string>;             // read-only view of the SQLite database
  getUserState(): Promise<string>;                  // seen ids, favourites, window settings

  // tender actions (existing behaviour of the Tkinter app)
  openTenderPdf(tenderId: string): Promise<{ ok: boolean; path?: string; error?: string }>; // download + open
  openExternal(url: string): Promise<boolean>;      // allow-listed hosts only
  markSeen(tenderIds: string[]): Promise<void>;     // writes the existing seen.json
  setFavourite(tenderId: string, on: boolean): Promise<void>;

  // municipalities (Stage B, behind confirmation dialogs)
  verifyContact(contactId: number, undo: boolean): Promise<void>;
  startDiscovery(scope: { municipalityIds: number[] }): Promise<{ runId: string }>;
  pauseDiscovery(runId: string): Promise<void>;
  cancelDiscovery(runId: string): Promise<void>;

  // events pushed from Python
  feedUpdated: { connect(cb: (json: string) => void): void };
  discoveryProgress: { connect(cb: (json: string) => void): void };
}

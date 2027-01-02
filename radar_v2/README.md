# LEDit Radar 2.0 — Stage A (visual prototype)

A new interface for LEDit Radar, built next to the current Tkinter app. The current app (`desktop_app.py`, `LEDit Radar.exe`) is not modified and keeps working.

## Run

Double-click `start_radar_v2.bat` in the repository root. It:

1. runs `radar_v2/services/snapshot_export.py`, which copies today's data to `%LOCALAPPDATA%\LEDitRadar\radar_v2\snapshot`
2. starts the interface at **http://127.0.0.1:5174** (this computer only) and opens it

Manual: `python radar_v2/services/snapshot_export.py` then `cd radar_v2/frontend && npm run dev`.

## Data (all real, all read-only)

| Data | Source |
|---|---|
| Tenders, competitors | production feed → current app's offline cache → `docs/` |
| Municipalities, contacts, discovery runs | `%APPDATA%\LEDitRadar\municipalities\municipalities.sqlite`, opened `mode=ro` |
| Read history | current app's `%APPDATA%\LEDitRadar\seen.json` (read only) |
| Map | geoBoundaries GRC ADM2, CC BY 4.0, bundled in `frontend/public/geo` |

The snapshot holds private contact data, so it is written outside the repository and is never part of a build. There is no demo data.

## Layout

```
radar_v2/
  frontend/   React 19 + TypeScript + Vite + Tailwind 4, Motion, Lucide, ECharts, TanStack Table/Query/Virtual, Zustand
  services/   snapshot_export.py (Stage A data bridge)
  desktop/    Stage B/C: PySide6 + Qt WebEngine shell (empty)
  assets/     icon files for the future executable
  tests/      (empty)
```

`frontend/src/data/bridge.ts` defines the narrow Python ⇄ React contract planned for Stage B.

## Not in Stage A

These are shown as disabled or "Σύντομα" (coming soon), never simulated:

- PDF download to Documents
- writing read and favourite state back to `seen.json`
- Windows notifications
- starting discovery runs
- the desktop window and `LEDit Radar 2.0.exe`

`build_radar_v2.bat` only builds the web bundle for now.

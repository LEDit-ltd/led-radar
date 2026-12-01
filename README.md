# LEDit Radar

Finds Greek public-sector tenders for **LED displays** (LED screens, video walls, γιγαντοοθόνες,
LED signs/επιγραφές, variable-message signs, scoreboards). Lighting fixtures, PC monitors and
TVs are filtered out.

**Sources:** ΚΗΜΔΗΣ open data (all Greek public procurement notices) and TED (EU-level tenders).

## For the sales team

Download **LEDit Radar.exe** and run it. It checks for tenders every 30 minutes, highlights new ones,
shows a Windows notification, and opens the tender PDF when you double-click a row.
To start it with Windows, put a shortcut to it in `shell:startup`.

Web view: https://ledit-ltd.github.io/led-radar/

## How it works

| Part | What it does |
|---|---|
| `.github/workflows/tenders.yml` | Runs every 3 hours on GitHub Actions and publishes `docs/tenders.json` + `docs/index.html` |
| `main_app.py` | Tender search (ΚΗΜΔΗΣ + TED), LED-display relevance filter, HTML/CSV report |
| `desktop_app.py` | The salesmen's Windows app (tkinter); reads the feed |
| `competitors.py` | `python main_app.py --competitors`: chart of companies winning LED-display jobs (from Διαύγεια) |
| `build_desktop.bat` | Builds `dist\LED Radar.exe` with PyInstaller |

Local use: `python main_app.py --open` (open tenders, last 60 days). See `python main_app.py -h`.

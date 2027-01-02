# Municipalities – contact database for the 332 Greek municipalities

A separate command-line module (`municipalities/`) next to LEDit Radar. It does not touch the Radar app, its
scoring, its public feeds or the GitHub workflows. It has no graphical interface and it sends no e-mail.

## Privacy

The repository and its GitHub Pages site are **public**. The database, the Excel file, logs and downloaded pages
are therefore stored outside it, and the module refuses to start if its data folder is inside the repository:

    %APPDATA%\LEDitRadar\municipalities\
        municipalities.sqlite          the database
        exports\LEDit_Municipalities_Database.xlsx
        registry_coverage.json         result of the last registry import
        logs\   cache\                 can be deleted at any time

Never commit these files. A published address is not permission for marketing: check the legal basis for each
use, and use `suppress` for anyone who objects.

## Installation (Windows, Python 3.11+)

    python -m venv "%LOCALAPPDATA%\LEDitRadar\venv-municipalities"
    "%LOCALAPPDATA%\LEDitRadar\venv-municipalities\Scripts\pip" install -r municipalities\requirements.txt

## Use

Run from the repository folder. `PY` stands for `"%LOCALAPPDATA%\LEDitRadar\venv-municipalities\Scripts\python"`.

| Command | What it does |
|---|---|
| `PY -m municipalities.cli init-db` | create or upgrade the database (also done automatically) |
| `… import-registry [--no-kimdis]` | all municipalities from the official sources; repeatable |
| `… discover --municipality "Ιλίου" --municipality "Ηρακλείου Κρήτης"` | look for contacts in these municipalities |
| `… discover --region "Αττικής"`, `--limit 20`, `--all --yes` | larger groups |
| `… discover --resume` | finish a search that was interrupted (Ctrl+C is safe) |
| `… discover … --refresh` | ignore pages saved in the last 7 days |
| `… validate [--offline]` | recalculate status and score of all contacts |
| `… match-procurement [--live] [--kimdis]` | link municipalities with tenders and awards |
| `… export [--output FILE]` | the Excel file |
| `… stats` | totals |
| `… verify ID [--undo]` | mark a contact as checked by a person (ID = column Α/Α) |
| `… suppress EMAIL [--reason TEXT]` | never contact this address |

Typical order: `import-registry`, `discover`, `match-procurement --live --kimdis`, `export`.

## Where the data comes from

| Data | Source |
|---|---|
| List of municipalities, ΕΛΣΤΑΤ code, region, regional unit | ΕΛΣΤΑΤ decision 9429/Β4-2116/2022 (ΦΕΚ Β 6951/2022) |
| Website, address, postal code, phone, general e-mail | ΚΕΔΕ directory (kede.gr/dimoi) |
| ΑΦΜ, Diavgeia UID | Διαύγεια open data |
| ΚΗΜΔΗΣ key | ΚΗΜΔΗΣ open data; accepted only if a notice with that key has the municipality's ΑΦΜ |
| Contacts | the municipality's website, its PDFs, and the PDFs of notices it published in ΚΗΜΔΗΣ |

Every value keeps its source, link and date (sheet *Sources*). A registry value entered by hand (source `MANUAL`)
and a contact marked with `verify` are never overwritten.

## How a contact is accepted

* **Department**: from the words on the same line, just above, in the heading, or in the page title, in that order.
  The words used are stored as evidence.
* **Supplier or authority?** In invitations the municipality and the invited company appear side by side. A block
  that starts with «ΠΡΟΣ …» is the supplier's: its phone is ignored. From ΚΗΜΔΗΣ documents only addresses on the
  municipality's own domain are kept, and only if the notice carries the municipality's ΑΦΜ.
* **Never guessed**: no address is built from a pattern, and no mailbox is probed. DNS is asked only whether the
  domain accepts mail. Addresses hidden by an anti-harvesting script are counted, not decoded.
* **Personal addresses** are kept only for the departments of interest, and always go to *Needs Review*.
* **Score 0–100**: source 30, department words up to 20, closeness up to 15, domain 10, confirmations 10,
  syntax 5, mail domain 5, recent 5. Below 50 goes to review. The breakdown is in the Excel file.

## Politeness

At most 30 pages and 5 PDFs per municipality, depth 3, at least 2 s between requests to the same site (more if
robots.txt asks), 3 municipalities at a time. robots.txt is respected; logins and CAPTCHAs are skipped. ΚΗΜΔΗΣ:
only the published open-data endpoints, one request at a time, at least 3 s apart, up to 4 PDFs per municipality.

## Procurement

Each record has a stage: approved request / expense, invitation, tender, award, contract. Records of one purchase
are connected by their ΑΔΑΜ / ΑΔΑ codes, or by the same buyer, title and year, and share a number in *Procurement
History*. Only the row with «Μετράει στα σύνολα = ΝΑΙ» should be summed. The buyer is matched by ΑΦΜ, then by
official codes, then by name. The contractor's ΑΦΜ is never used for this.

## Settings (environment variables)

`MUNICIPALITIES_DATA_DIR`, `MUNICIPALITIES_DATABASE_URL` (e.g. PostgreSQL), `MUNICIPALITIES_USER_AGENT`.

## Tests

    PY -m pytest tests\municipalities

They use temporary databases and invented data, and fail if anything tries to use the network.

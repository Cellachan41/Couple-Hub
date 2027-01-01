# Couple Hub

Keeps track of where a couple's house deposit is held, how strong each bank is, how much the FSCS protects, and what needs doing when.

## Start

Double-click `start.bat` (Windows) or run `./start.sh` (Mac, Linux). It needs Python 3.10 or newer. The first start takes a minute to set up, then the app opens at http://localhost:8480. Keep its window open while you use it. On Windows, Settings can add a desktop shortcut. If another program already uses that address, the app picks the next free one and shows it in its window.

## Other devices

Settings > Use on your other devices: set a PIN and turn on sharing. Then open the address shown there on any device on the same network. If Windows asks, allow Python on private networks.

If the address does not load, your home network is probably marked as Public in Windows. Open Windows Settings > Network & internet, choose your home network and set it to Private. Only share on a network you trust: the connection is not encrypted.

## Language

Switch between English and Korean (한국어) at the bottom of the left-hand menu, or in Settings on a phone. Each device keeps its own choice. The Korean text is in `static/ko.js`.

## Appearance

The Appearance tab has the themes and fonts. The choice is kept on each device, so you can each have your own.

## Updates

1. Put these files in a **public** GitHub repository. `data/`, which holds your accounts, is left out by `.gitignore` when you use git. The upload page on the GitHub website ignores that file, so never drag in the folder you run the app from.
2. In Settings > Updates, enter the repository as `owner/name`.
3. To release an update, push your changes with a higher number in `VERSION`, then press **Check for updates**.

You can also install from a zip file. Each update has to pass a self-test first, and the old version and database are kept in `data/backups`.

## Where the figures come from

| Figure | Source |
|---|---|
| CET1, leverage, LCR, NSFR | Each bank's Pillar 3 report, table UK KM1 |
| S&P, Moody's and Fitch ratings | [bankcreditratings.co.uk/data](https://bankcreditratings.co.uk/data), an independent free dataset |
| Share prices (shown, not scored) | Yahoo Finance, through an unofficial address that may change |
| Savings rates | Each bank's own rates page, only for banks you switch on and only where the site's robots.txt allows it or the company has agreed |
| News | Bank of England and FCA news feeds |
| London schools | [Get Information About Schools](https://get-information-schools.service.gov.uk/), Open Government Licence |
| Exam results | Department for Education, [Explore Education Statistics](https://explore-education-statistics.service.gov.uk/), Open Government Licence |
| Inspections | [Ofsted](https://www.gov.uk/government/organisations/ofsted) management information, Open Government Licence |
| Private school results | Independent Schools Council spreadsheets, loaded by you. Personal use only, so never add them here |
| Postcode locations | [postcodes.io](https://postcodes.io/) |
| Journey times | Transport for London journey planner. Powered by TfL Open Data |
| Map | [MapLibre](https://maplibre.org/) (BSD licence, in `static/vendor`), [OpenFreeMap](https://openfreemap.org/), © OpenMapTiles, data from OpenStreetMap |

FSCS rules, bank mergers and the starting figures were checked on 29 December 2026. Mergers, brands that share a licence, and FSCS limits are part of the app itself (`banks.json`, `engine.py`), so a change to those needs an update.

The 1 to 10 ratings are this app's own arithmetic, explained on the Banks page. They are not official ratings or financial advice.

## Files

| File | Job |
|---|---|
| `engine.py` | Scoring and FSCS sums, with every weight and limit at the top |
| `performance.py`, `performance.json` | Exam results and Ofsted inspections |
| `grades.json` | The last overall Ofsted grades, from August 2024 |
| `schools.py`, `schools.json` | School list, postcodes and journey times |
| `ratings.py` | School ratings from 1 to 10 |
| `isc.py`, `fees.py` | Private school results files, and fees from school websites |
| `banks.json` | Bank list, shared licences, mergers, report locations |
| `savings.py`, `savings.json` | Savings accounts, how each rate is read, and the starting rates |
| `sources.py`, `pillar3.py` | Fetching data and reading reports |
| `app.py`, `store.py` | Web server and storage |
| `shortcut.py` | Desktop shortcut |
| `updater.py`, `run.py` | Updates and restarts |
| `static/` | The screens. Themes and fonts are at the top of `style.css` |

Run the tests with `python -m unittest discover tests`.

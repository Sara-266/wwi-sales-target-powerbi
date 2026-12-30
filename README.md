# Wide World Importers: Sales & Target Performance

A Power BI project on the Wide World Importers sales data. The source tables are deliberately corrupted with a seeded script, repaired in two stages (Python, then Power Query), modelled as a star schema, and reported through DAX measures and a multi-page dashboard.

## Overview

The workflow has three parts:

1. **Controlled corruption and verification.** `inject_corruption.py` damages 8 clean source tables in documented ways (seed `20261125`) and writes a manifest of every change. `verify_injection.py` checks the output independently.
2. **Two-stage cleaning.** `clean_part1.py` repairs the format-level defects (Part 1). Power Query repairs the structural and standard defects (Part 2).
3. **Modelling and reporting.** A star schema with `FactSale` and `FactTargets2020`, 44 DAX measures, and a report in `wwi_project.pbix`.

The corruption step works as test-data generation. The manifest says what was broken and which tool should fix it, so each repair can be checked.

**Status:** pages 1 and 2 of the dashboard are built (see [Dashboard Preview](#dashboard-preview)). Pages 3 and 4 exist as empty tabs.

## Repository Structure

```
.
├── data source/                  # 8 clean input CSVs
│   ├── City.csv
│   ├── Customer.csv
│   ├── Date.csv
│   ├── Employee.csv
│   ├── Sale.csv
│   ├── State_Province.csv
│   ├── Stock_Item.csv
│   └── Targets_for_2020.csv
├── Corrupted Files/              # output of inject_corruption.py
│   ├── City_corrupted.csv
│   ├── Customer_corrupted.csv
│   ├── Date_corrupted.csv
│   ├── Employee_corrupted.csv
│   ├── Sale_corrupted.csv
│   ├── State_Province_corrupted.csv
│   ├── Stock_Item_corrupted.csv
│   ├── Targets_for_2020_corrupted.csv
│   ├── corruption_manifest.csv
│   └── corruption_manifest.json
│                                 # corruption_cell_log.csv is not tracked (see Notes)
├── Python/
│   ├── inject_corruption.py
│   ├── verify_injection.py
│   └── clean_part1.py
├── python_cleaned_csvs/          # output of clean_part1.py
│   ├── City_cleaned.csv
│   ├── Customer_cleaned.csv
│   ├── Date_cleaned.csv
│   ├── Employee_cleaned.csv
│   ├── Sale_cleaned.csv
│   ├── State_Province_cleaned.csv
│   ├── Stock_Item_cleaned.csv
│   └── Targets_for_2020_cleaned.csv
├── power_query/                  # M queries, one per model table
│   ├── DimCity.m
│   ├── DimCustomer.m
│   ├── DimDate.m
│   ├── DimEmployee.m
│   ├── DimStateProvince.m
│   ├── DimStockItem.m
│   ├── FactSale.m
│   └── FactTargets2020.m
├── dax/
│   └── key_measures.dax          # 44 measures (home table: Key_Measures)
├── assets/                       # README images (add your two screenshots, see below)
│   ├── dashboard_p1_executive_overview.png
│   └── dashboard_p2_target_performance.png
├── wwi_project.pbix
└── LICENSE
```

## End-to-End Pipeline

```
data source/ ──► inject_corruption.py ──► Corrupted Files/ ──► verify_injection.py
                                               │
                                               ▼
                                        clean_part1.py ──► python_cleaned_csvs/
                                                                  │
                                                                  ▼
                                              power_query/*.m (Power Query in Power BI)
                                                                  │
                                                                  ▼
                              Star schema ──► dax/key_measures.dax ──► wwi_project.pbix
```

| # | Step | Script / location | Output |
|---|---|---|---|
| 1 | Clean inputs | `data source/` | 8 CSVs |
| 2 | Inject corruption | `Python/inject_corruption.py` | `Corrupted Files/*_corrupted.csv`, manifest (CSV + JSON), cell log |
| 3 | Verify the injection | `Python/verify_injection.py` | Pass/fail checks, including a reversal test: the output plus the cell log, applied backwards, must reproduce the source |
| 4 | Part 1 cleaning | `Python/clean_part1.py` | `python_cleaned_csvs/*_cleaned.csv`; reports recovery per issue when the cell log is present |
| 5 | Part 2 cleaning | `power_query/*.m` | 8 model tables (whitespace, casing, duplicates, sentinels, header typos, targets layout, orphan keys, Unknown members, calendar rebuild) |
| 6 | Model | Power BI | `FactSale`, `FactTargets2020`, `DimDate`, `DimCustomer`, `DimStockItem`, `DimEmployee`, `DimCity`, `DimStateProvince` |
| 7 | Measures | `dax/key_measures.dax` | 44 measures |
| 8 | Report | `wwi_project.pbix` | 4 pages (2 built) |

### Reproduce steps 2 to 4

From the repository root (Windows paths shown; requires Python with `pandas` and `numpy`):

```powershell
python Python\inject_corruption.py --source "data source" --output "Corrupted Files"
python Python\verify_injection.py  "data source" "Corrupted Files"
python Python\clean_part1.py --input "Corrupted Files" --output python_cleaned_csvs
```

The injector is seeded, so the corrupted files are identical on every run. Pass the folders explicitly: the scripts' built-in defaults point at `D:\Power BI project`.

### Model notes

- **Date roles.** `DimDate[Date]` relates to `FactSale[Invoice Date Key]` (active), `FactSale[Delivery Date Key]` (inactive, used through `USERELATIONSHIP`) and `FactTargets2020[Target Date]` (active).
- **Targets vs. actuals.** There is no relationship between `DimCustomer[Buying Group]` and `FactTargets2020[Buying Group]`. The measure `Actual Revenue (Target Basis)` bridges them with `TREATAS`, mapping the target label `Other` to the customer-side `Unknown`.
- **Orphan keys.** `FactSale.m` remaps orphaned foreign keys to an Unknown member and sets `Orphan Key Flag`. It does not delete rows.
- **Prior-year comparison.** `Revenue PY` is capped at the last invoice date, so the partial final year is compared with the same window of the previous year.

## Corruption & Quality Summary

Source of truth: `Corrupted Files/corruption_manifest.json`.

| Field | Value |
|---|---|
| Seed | `20261125` |
| Corruption entries | 54 |
| Fields affected | 152,667 |
| Row-level events | 4,684 |
| Cell-log rows | 157,357 |

**Remediation split (`intended_remediation` in the manifest)**

| Part | Entries | Fixed in | IDs | Content |
|---|---:|---|---|---|
| Part 1 | 9 | Python (`clean_part1.py`) | C1, C2a, C2b, C2c, C3 (Sale, Date), C4a, C4b, C4c | Geography hex / WKT coordinates, weights inside names, currency text in numeric fields, mixed date formats and Unix epochs, packed colour/size/branch metadata, T-Shirt casing |
| Part 2A | 34 | Power Query | A1 to A5 | Whitespace, casing, duplicate rows, sentinel tokens, header BOM and typos |
| Part 2B | 9 | Power Query | B1, B2a, B2b, B2c, B3, B5, B6 | Targets sheet layout, orphaned keys, text delivery dates, blank invoice dates, missing Unknown-member rows, calendar gaps, Employee `Valid To` hashes and title variants |
| Synthetic | 2 | n/a | S1 | Columns the injector adds (see below) |

**Synthetic and skipped items (from `skipped_or_synthetic`)**

- **Synthetic:** `Customer.Credit Limit` (8 seeded tiers, 5,000 to 250,000) and `Employee.Valid From / Valid To` are not in the source files. The injector generates them so the related corruptions have a known truth. Credit-based figures are illustrative.
- **Skipped:** the exchange-rate corruption (B4) was not applied, because none of the 8 files holds exchange-rate data.
- **Not present in the source:** no Photo columns, no key-0 row in `City` or `State_Province`, and no fiscal-year columns in `Date`.

## Dashboard Preview

Screenshots are from Power BI Desktop (`wwi_project.pbix`). Save them in `assets/` under these names:

**Page 1: Executive Overview** (`assets/dashboard_p1_executive_overview.png`)

![Executive Overview](assets/dashboard_p1_executive_overview.png)

KPI cards for revenue ($43.4M, up 2.8% vs PY), profit ($21.5M), margin (49.7%), quantity, invoice count and average invoice value; monthly revenue against the same period last year; like-for-like YoY growth; profit by sales territory; revenue by state. Slicers: Year and Sales Territory.

**Page 2: Target Performance** (`assets/dashboard_p2_target_performance.png`)

![Target Performance](assets/dashboard_p2_target_performance.png)

Sales Target, Target To Date, Actual Revenue (Target Basis) and Target Variance cards; monthly actual vs plan; attainment gauge (104.9%); variance to target by month; buying-group scorecard. Slicers: Buying Group and Quarter.

## Notes & Limitations

- **Local paths in the M code.** Every query in `power_query/` reads `E:\power bi project\python_cleaned_csvs\<Name>_cleaned.csv`. Edit the `Source` step of each query (Transform data, then Advanced Editor) to point to your copy of `python_cleaned_csvs/` before refreshing.
- **Cell log not tracked.** `corruption_cell_log.csv` (157,357 cell-level rows, about 10 MB) is left out of the repository to keep it lean. It is regenerated locally when you run `inject_corruption.py`. `verify_injection.py` and the recovery report in `clean_part1.py` both need it, so run step 2 first.
- **Python defaults.** `inject_corruption.py` and `clean_part1.py` default to `D:\Power BI project`. Pass `--source`, `--input` and `--output` explicitly, as shown above.
- **Scorecard formatting.** In the Page 2 screenshot, the Sales Target column of the buying-group scorecard shows a stray `,,M` suffix. The scaling-comma format string was set at visual level, where it is not supported. The fix is a custom format on the measure itself. Not yet applied.
- **Attainment.** The targets file has blank cells (Wingtip Toys October, Other July). They count as zero target, which raises the 104.9% attainment figure.
- **Dashboard scope.** Pages 3 and 4 are not built.
- **Lossy repairs.** Some Part 1 values cannot be restored: coordinates whose source precision was rounded, and prices and credit limits whose corrupted text carries no number.
- **Validation scope.** The Python stage is checked against the cell log. The Power Query and DAX stages are validated by refreshing the model and reconciling the visuals, not by automated tests.

## License

See [LICENSE](LICENSE).

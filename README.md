<div align="center">

# WWI Sales & Target Performance

**End-to-end analytics engineering pipeline — seeded data-quality testing, two-stage remediation (Python + Power Query M), star-schema modelling, DAX, and Power BI reporting.**

<p>
  <img alt="Python (pandas)" src="https://img.shields.io/badge/Python-pandas-0F2942?style=flat-square&logo=python&logoColor=white" />
  <img alt="Power Query M" src="https://img.shields.io/badge/Power%20Query-M-1D4E89?style=flat-square&logo=microsoftexcel&logoColor=white" />
  <img alt="DAX" src="https://img.shields.io/badge/DAX-44%20Measures-0D7377?style=flat-square&logo=powerbi&logoColor=white" />
  <img alt="Power BI Desktop" src="https://img.shields.io/badge/Power%20BI-Desktop-B7791F?style=flat-square&logo=powerbi&logoColor=white" />
  <img alt="Star Schema" src="https://img.shields.io/badge/Data%20Model-Star%20Schema-334155?style=flat-square" />
  <img alt="QA / Data Quality" src="https://img.shields.io/badge/QA-Data%20Quality%20Testing-1F7A4C?style=flat-square" />
</p>

<p>
  <a href="#overview">Overview</a> ·
  <a href="#dashboard-previews">Dashboards</a> ·
  <a href="#pipeline-architecture">Pipeline</a> ·
  <a href="#data-quality--recovery-qa">QA &amp; Recovery</a> ·
  <a href="#star-schema--dax-measures">Model &amp; DAX</a> ·
  <a href="#repository-structure">Repository</a> ·
  <a href="#engineering-trade-offs--roadmap">Trade-offs &amp; Roadmap</a>
</p>

</div>

---

## Overview

> **Business Question:** *Are we growing, and are we hitting the 2020 buying-group sales targets?* (**Sales Target vs. Actuals**)

This project delivers a reproducible BI engineering workflow built on the **Wide World Importers (WWI)** sample dataset (**8 tables**, **~228K sale lines**, **~70.5K invoices**, **Jan 2017 – 22 Oct 2020**).

Rather than modelling clean sample extracts directly, the pipeline treats data quality as an engineering discipline:

1. **Test-Data Generation:** A deterministic, seeded script (`inject_corruption.py`, seed `20261125`) injects **54 documented corruption entries** into the clean source tables and writes an answer key (`corruption_manifest.csv/.json` + per-cell log).
2. **Independent Injection Verification:** `verify_injection.py` replays the cell log backwards over every corrupted CSV and asserts exact reproduction of the clean source.
3. **Two-Stage Remediation:** Complex structural and mixed-format damage is repaired and automatically scored in **Python (pandas)** (`clean_part1.py`), followed by standardization, layout parsing, and schema shaping in **Power Query M**.
4. **Dimensional Modelling & Reporting:** Cleaned tables feed a **star schema** (2 facts, 6 dimensions), **44 DAX measures**, and an executive **Power BI Desktop** dashboard (**2 of 4 pages built**).

### 2020 Executive Snapshot

<table>
  <thead>
    <tr>
      <th align="left">Page 1 · Executive Overview (2020)</th>
      <th align="center">Value</th>
      <th align="left">Page 2 · Target Performance (2020)</th>
      <th align="center">Value</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><strong>Revenue</strong></td>
      <td align="center"><code>$43.4M</code> (+2.8% vs PY)</td>
      <td><strong>Full-Year Target</strong></td>
      <td align="center"><code>$50.95M</code></td>
    </tr>
    <tr>
      <td><strong>Profit</strong></td>
      <td align="center"><code>$21.5M</code></td>
      <td><strong>Target To Date (Jan–Oct)</strong></td>
      <td align="center"><code>$41.35M</code></td>
    </tr>
    <tr>
      <td><strong>Margin</strong></td>
      <td align="center"><code>49.7%</code></td>
      <td><strong>Actual Revenue (Target Basis)</strong></td>
      <td align="center"><code>$43.36M</code></td>
    </tr>
    <tr>
      <td><strong>Quantity Sold</strong></td>
      <td align="center"><code>2.31M</code></td>
      <td><strong>Variance</strong></td>
      <td align="center"><code>+$2.01M</code></td>
    </tr>
    <tr>
      <td><strong>Invoices / Avg Invoice</strong></td>
      <td align="center"><code>17,915</code> / <code>$2,420</code></td>
      <td><strong>Attainment (Gauge 0–120%)</strong></td>
      <td align="center"><code>104.9%</code></td>
    </tr>
  </tbody>
</table>

---

## Dashboard Previews

### Page 1 — Executive Overview (2020)

![Page 1 Executive Overview Dashboard](assets/dashboard_p1_executive_overview.png)

- **Core KPIs (2020):** Revenue `$43.4M` (`+2.8%` vs PY) · Profit `$21.5M` · Margin `49.7%` · Quantity `2.31M` · `17,915` invoices · Avg invoice `$2,420`.
- **Visuals:** Monthly revenue vs. same period last year · Like-for-like YoY comparison · Profit by sales territory · Revenue by state.
- **Interactive Slicers:** Year · Sales Territory.

### Page 2 — Target Performance (2020)

![Page 2 Target Performance Dashboard](assets/dashboard_p2_target_performance.png)

- **Plan vs. Actuals:** Full-year target `$50.95M` · Target to date `$41.35M` (Jan–Oct) · Actual `$43.36M` · Variance `+$2.01M` · Attainment `104.9%` (`0–120%` gauge).
- **Visuals:** Monthly actual vs. plan · Variance by month · Buying-group scorecard · Automated **Data Gap Alert** surfacing missing target months (`Wingtip Toys` Oct, `Other` Jul).
- **Interactive Slicers:** Buying Group · Quarter.

### Analytical Highlights

| Like-for-Like YoY Revenue Growth | Growth | Context |
| :--- | ---: | :--- |
| **2018** | `67.1%` | Prior-year baseline comparison |
| **2019** | `10.8%` | Prior-year baseline comparison |
| **2020 (through 22 Oct)** | `2.8%` | Capped at last invoice date for fair YoY |

> **Partial-year safeguard:** `Revenue PY` is capped at the last invoice date so 2020 (through 22 Oct) compares against the same window of 2019.

| 2020 Target vs. Actual (Buying-Group Basis) | Amount | Notes |
| :--- | ---: | :--- |
| **Target To Date (Jan–Oct)** | `$41.35M` | Includes only months with actuals |
| **Actual Revenue (Target Basis)** | `$43.36M` | Variance: `+$2.01M` (`104.9%` attainment) |
| **Full-Year Target** | `$50.95M` | Annual plan reference |

> **Target safeguard:** `Target To Date` counts only months with actuals (Jan–Oct) so future months do not dilute attainment. Blank targets (`Wingtip Toys` Oct, `Other` Jul) are flagged, not imputed.

> **Note:** **2 of 4** dashboard pages are currently built. Pages 3 (customer & credit) and 4 (operations & data quality) are listed in the [Roadmap](#engineering-trade-offs--roadmap).

---

## Pipeline Architecture

```mermaid
flowchart LR
    A["data source/<br/>8 clean CSVs"] --> B["inject_corruption.py<br/>Seed 20261125"]
    B --> C["Corrupted Files/<br/>8 CSVs + manifest"]
    B -.-> L["corruption_cell_log.csv<br/>157,357 rows (answer key)"]
    C --> D["verify_injection.py<br/>Reverse-replay QA"]
    L -.-> D
    C --> E["clean_part1.py<br/>Python (pandas)"]
    L -.-> E
    E --> F["python_cleaned_csvs/<br/>8 *_cleaned.csv"]
    F --> G["Power Query M<br/>8 queries (Part 2)"]
    G --> H["Star Schema<br/>2 Facts · 6 Dims"]
    H --> I["key_measures.dax<br/>44 DAX measures"]
    I --> J["Power BI Desktop<br/>wwi_project.pbix (P1 & P2)"]

    classDef src fill:#0F2942,stroke:#0F2942,color:#FFFFFF
    classDef qa fill:#1F7A4C,stroke:#1F7A4C,color:#FFFFFF
    classDef etl fill:#1D4E89,stroke:#1D4E89,color:#FFFFFF
    classDef bi fill:#0D7377,stroke:#0D7377,color:#FFFFFF
    classDef ui fill:#B7791F,stroke:#B7791F,color:#FFFFFF

    class A src
    class B,C,D,L qa
    class E,F,G etl
    class H,I bi
    class J ui
```

<details>
<summary><strong>Plain-text ASCII Pipeline View</strong></summary>

```text
data source (8 clean CSVs)
  └──► inject_corruption.py (seed 20261125)
         ├──► Corrupted Files/ (8 *_corrupted.csv + corruption_manifest.csv/.json)
         └──► corruption_cell_log.csv (157,357 rows, untracked — regenerated on run)
                └──► verify_injection.py (replays log backwards; exact match required)
                       └──► clean_part1.py (Python / pandas, 9 Part 1 entries)
                              └──► python_cleaned_csvs/ (8 *_cleaned.csv)
                                     └──► Power Query M (8 queries, 43 Part 2 entries)
                                            └──► Star Schema (2 facts, 6 dimensions)
                                                   └──► DAX (44 measures in Key_Measures)
                                                          └──► Power BI Dashboard (P1, P2)
```

</details>

---

## Data Quality & Recovery QA

The corruption harness acts as a **QA test-data generator**, its manifest and cell log serve as the **answer key**, and an independent verifier confirms integrity before any cleaning runs.

### Corruption Manifest Summary (Seed `20261125`)

| Metric | Count | Routing / Notes |
| :--- | ---: | :--- |
| **Total Manifest Entries** | `54` | Full test suite across 8 tables |
| **Part 1 Entries** | `9` | Repaired & automatically scored in Python (`clean_part1.py`) |
| **Part 2 Entries** | `43` | Repaired in Power Query M (`34` standard `A1–A5`, `9` structural `B`-series) |
| **Synthetic Entries** | `2` | Generated fields (`Credit Limit`, `Employee Valid From/Valid To`) |
| **Fields Affected** | `152,667` | Cell-level corruption injections |
| **Row-Level Events** | `4,684` | Structural / row-level events |
| **Cell-Log Rows** | `157,357` | Exact `original -> corrupted` audit trail |

### Engineering Problems & Solutions

#### 1. Proving Repairs, Not Eyeballing
- `inject_corruption.py` is strictly seeded (`20261125`) and produces **byte-identical output on every run**, recording every modified cell (`original -> corrupted`).
- `verify_injection.py` replays the cell log backwards over each corrupted CSV and must reproduce the clean `data source/` files exactly.

#### 2. Large-File Safe Ingestion (`Sale_corrupted.csv`)
- `Sale` expands to **~22 MB and 232,830 rows** after injection (displayed as `21 MB` on GitHub).
- Ingested **strictly as strings** (no type inference, no automatic NA parsing) with per-column rules applied column-wise so nothing is silently coerced.

| `Sale` Damage Profile | Count | Remediation |
| :--- | ---: | :--- |
| Rows with mixed date formats | `103,645` | Normalized in Python Part 1 (`C3`) |
| Text-formatted delivery dates | `27,392` | Normalized in Python Part 1 (`C3`) |
| Duplicate rows | `4,565` | Deduplicated in Power Query M |
| Orphaned keys | `1,363` | Remapped to Unknown member (`0`; stock `-1`) + flagged |
| Blank invoice dates | `913` | Filled from sibling lines sharing the same invoice ID |

#### 3. Part 1 Python Recovery Scores (`clean_part1.py`)

Scored programmatically against the injector's answer key:

| Rule | Target Corruption | Events | Exact / Recovered | Lossy / Unrecoverable | Visual Share |
| :--- | :--- | ---: | :--- | :--- | :--- |
| **C1** | City coordinates (geography hex, odd WKT, swapped lat/lon) | `1,560` | `1,053 exact` | `507 lossy (precision rounded)` | ![67%](https://img.shields.io/badge/-67%25_blue-1f5fa5?style=flat) |
| **C2a** | Weight tokens embedded in item names | `81` | `81 / 81` | `0` | ![100%](https://img.shields.io/badge/-100%25_green-1b7f4b?style=flat) |
| **C2b** | Currency text embedded in unit price | `67` | `45 / 67` | `22 unrecoverable` | ![67%](https://img.shields.io/badge/-67%25_amber-b87314?style=flat) |
| **C2c** | Credit-limit noise strings | `161` | `111 / 161` | `50 unrecoverable` | ![69%](https://img.shields.io/badge/-69%25_amber-b87314?style=flat) |
| **C3** | Mixed date formats incl. Unix epoch (seconds / ms) | `119,243` | `119,243 / 119,243` | `0` | ![100%](https://img.shields.io/badge/-100%25_green-1b7f4b?style=flat) |
| **C4a–c** | Packed colour/size/branch metadata & T-Shirt casing | `176` | `176 / 176` | `0` | ![100%](https://img.shields.io/badge/-100%25_green-1b7f4b?style=flat) |
<sub>Bars show approximate visual proportion of exact/recovered events relative to each rule's total events.</sub>

> **Automated Guardrails:**
> - Zero cells outside designated Part 1 columns are modified.
> - **Idempotent:** Re-running `clean_part1.py` produces byte-identical output.
> - **No-op on clean input:** Running against clean source files changes **`0` cells**.

#### 4. Part 2 Power Query M & Modelling Fixes

<details open>
<summary><strong>Click to collapse Part 2 &amp; modelling rules</strong></summary>

| Area | Problem | Solution |
| :--- | :--- | :--- |
| **Standard Cleaning** | Whitespace, inconsistent casing, duplicates, header typos, BOM characters | Standardized across all 8 M queries |
| **Sentinel Nulls** | `"N/A"`, `"None"`, `"Not Specified"` stored as text | Replaced with true `null` values |
| **Targets Sheet Layout** | Banner rows, repeated group headers, total row, `"1.5M"` / `"$1,300,000"` text amounts | Header-row detection, unpivot, and explicit numeric parsing |
| **Orphan Keys** | `1,363` `FactSale` rows referencing missing dimension keys | Remapped to Unknown member (key `0`; stock key `-1`) and flagged via `Orphan Key Flag` — **never deleted**, preserving revenue reconciliation and auditability |
| **Blank Invoice Dates** | `913` blank invoice dates on sale lines | Backfilled from other lines sharing the same invoice ID |
| **Calendar Gaps** | Incomplete date coverage in source | `DimDate` rebuilt as a full calendar from min to max year |
| **Blank Target Months** | `Wingtip Toys` (Oct) and `Other` (Jul) missing targets | Preserved as `null` (not imputed); surfaced via DAX `Data Gap Alert`. `Target To Date` counts only months with actuals |
| **Partial-Year YoY** | 2020 runs through 22 Oct vs. full-year 2019 | `Revenue PY` capped at the last invoice date for like-for-like comparison |

</details>

---

## Star Schema & DAX Measures

### Star Schema Diagram

```mermaid
erDiagram
    DimDate ||--o{ FactSale : "Invoice Date Key (active)"
    DimDate ||..o{ FactSale : "Delivery Date Key (inactive · USERELATIONSHIP)"
    DimDate ||--o{ FactTargets2020 : "Target Date (active)"
    DimCustomer ||--o{ FactSale : "Customer"
    DimStockItem ||--o{ FactSale : "Stock Item"
    DimEmployee ||--o{ FactSale : "Employee"
    DimCity ||--o{ FactSale : "City"
    DimStateProvince ||--o{ DimCity : "State Province"
    DimCustomer }o..o{ FactTargets2020 : "Buying Group (no physical link · DAX TREATAS)"
```

- **Facts:** `FactSale`, `FactTargets2020`
- **Dimensions:** `DimDate`, `DimCustomer`, `DimStockItem`, `DimEmployee`, `DimCity`, `DimStateProvince`
- **Date Relationships:**
  - `DimDate` → `FactSale[Invoice Date Key]` (**active**)
  - `DimDate` → `FactSale[Delivery Date Key]` (**inactive**, invoked via `USERELATIONSHIP`)
  - `DimDate` → `FactTargets2020[Target Date]` (**active**)
- **Buying Group Bridge:** No physical relationship exists between customer Buying Group and target Buying Group. They are bridged dynamically in DAX via `TREATAS`, mapping **`"Other"` → `"Unknown"`**.

### DAX Measure Groups (`dax/key_measures.dax`)

All **44 measures** reside in the dedicated home table **`Key_Measures`**:

| Measure Group | Included Metrics & Logic |
| :--- | :--- |
| **Core Sales** | Revenue, profit, margin, quantity, invoice count, avg invoice, active customers, chiller/dry share |
| **Time Intelligence** | `Revenue PY` (capped at last invoice date), YoY % |
| **Targets** | `Sales Target`, `Actual Revenue (Target Basis)`, `Target To Date`, Variance, Attainment % |
| **Customer & Credit** | Customer rank, credit limit, credit utilization |
| **Logistics** | Salesperson rank, revenue by delivery date (`USERELATIONSHIP`), avg lead time |
| **Data Quality** | Orphan rows, unknown-member rows / revenue %, missing dates |
| **Presentation Helpers** | Dynamic labels, `Data Gap Alert`, conditional-format colours |

---

## Repository Structure

```text
.
├── data source/                # 8 clean input CSVs
│                               #   City, Customer, Date, Employee, Sale,
│                               #   State_Province, Stock_Item, Targets_for_2020
├── Corrupted Files/            # 8 *_corrupted.csv + corruption_manifest.csv / .json
│   └── Sale_corrupted.csv      #   21 MB on GitHub — use Raw download (see note below)
├── Python/
│   ├── inject_corruption.py    # Deterministic test-data generator (seed 20261125)
│   ├── verify_injection.py     # Independent reverse-replay QA verifier
│   └── clean_part1.py          # Part 1 remediation + automated answer-key scoring
├── python_cleaned_csvs/        # 8 *_cleaned.csv (output of clean_part1.py; input to Power Query)
├── power_query/                # 8 Power Query M queries
│                               #   DimCity, DimCustomer, DimDate, DimEmployee,
│                               #   DimStateProvince, DimStockItem, FactSale, FactTargets2020
├── dax/
│   └── key_measures.dax        # 44 DAX measures (home table: Key_Measures)
├── assets/
│   ├── dashboard_executive_overview.png
│   └── dashboard_target_performance.png
├── wwi_project.pbix            # Power BI Desktop workbook (2 of 4 pages built)
└── LICENSE
```

> **Large-File Note (`Sale_corrupted.csv`):** At **21 MB** on GitHub (`~22 MB`, `232,830` rows after injection), `Corrupted Files/Sale_corrupted.csv` exceeds GitHub's inline browser preview limit. Use the **Raw** download button on GitHub or clone the repository locally to inspect or process it.

---

## Reproducing the Pipeline Locally

<details>
<summary><strong>Step-by-step reproduction notes</strong></summary>

1. **Clone the repository** (ensures large CSVs such as `Sale_corrupted.csv` are downloaded intact instead of via browser preview).
2. **Run the Python QA & Part 1 pipeline** from the repository root:
   - Execute `Python/inject_corruption.py` to deterministically regenerate the corrupted CSVs and the untracked `corruption_cell_log.csv` (`~10 MB`, `157,357` rows).
   - Execute `Python/verify_injection.py` to verify exact reverse-replay recovery against `data source/`.
   - Execute `Python/clean_part1.py` to produce `python_cleaned_csvs/` and view the automated recovery scorecard.
3. **Refresh the Power BI Model (`wwi_project.pbix`)**:
   - Power Query `Source` steps reference a local directory containing `python_cleaned_csvs/`.
   - On another machine, open **Transform Data → Advanced Editor** and update the `Source` path (or introduce a shared folder parameter) before clicking **Refresh**.

</details>

---

## Engineering Trade-offs & Roadmap

| Topic | Current Trade-off | Next Step / Roadmap |
| :--- | :--- | :--- |
| **GitHub Preview Limit** | `Sale_corrupted.csv` (`21 MB` on GitHub; `~22 MB`, `232,830` rows after injection) cannot be previewed inline in the browser. | Retrieve via GitHub **Raw** download or local `git clone`. |
| **Power Query Portability** | Each M query `Source` step points to a local folder of cleaned CSVs. | Edit `Source` in **Advanced Editor** on another machine, or parameterize with a single folder path parameter. |
| **Repository Weight** | `corruption_cell_log.csv` (`~10 MB`, `157,357` rows) is excluded from Git tracking to keep the repo lean. | Regenerated deterministically by `inject_corruption.py` (required by `verify_injection.py` and the recovery report). |
| **Lossy-by-Design Repairs** | `507` coordinates (source precision rounded), `22` unit prices, and `50` credit limits (corrupted text carries no number) cannot be recovered verbatim. | Documented in automated scoring; flagged rather than guessed. |
| **Synthetic & Skipped Rules** | `Credit Limit` and `Employee Valid From/Valid To` are generated by the injector (credit utilization is illustrative). Exchange-rate rule `B4` was skipped because the source contains no currency data. | Keep scope explicit in consumer-facing documentation. |
| **Blank Target Months** | `Wingtip Toys` (Oct) and `Other` (Jul) carry `null` targets, which raises total attainment (`104.9%`). | Preserved intentionally without imputation; surfaced via `Data Gap Alert`. |
| **Dashboard Scope & Formatting** | **2 of 4 pages** are built. Scorecard million-scale formatting is currently pending (needs a measure-level format string instead of a visual-level one). | Build **Page 3 (Customer & Credit)** and **Page 4 (Operations & Data Quality)**; migrate scorecard formatting to measure level. |
| **Automated Validation Scope** | The Python stage is scored automatically against the answer key; Power Query and DAX are verified through model refresh and visual reconciliation. | Extend with automated query/model assertion checks in a future iteration. |

---

<div align="center">
<sub>Built with Python (pandas) · Power Query M · DAX · Power BI Desktop · Star Schema · Deterministic QA Testing</sub>
</div>

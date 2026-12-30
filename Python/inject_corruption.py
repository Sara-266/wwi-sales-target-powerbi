#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
inject_corruption.py  -  Wide World Importers: CORRUPTION INJECTION SCRIPT
=============================================================================
Takes the 8 CLEAN source files and writes realistic, intentionally damaged copies plus a manifest that documents
every injected change.  It contains NO cleaning / remediation code on purpose: the damage it produces is the test
input for a Python cleaning pipeline (Part 1) and a Power Query M pipeline (Part 2).

    INPUT  (read only, never modified)         OUTPUT  (default  D:\\Power BI project)
    ---------------------------------------    ----------------------------------------------------------
    Sale.csv                                   Sale_corrupted.csv
    Targets_for_2020.csv   ("target for 2020") Targets_for_2020_corrupted.csv
    City.csv                                   City_corrupted.csv
    Employee.csv                               Employee_corrupted.csv
    State_Province.csv                         State_Province_corrupted.csv
    Customer.csv                               Customer_corrupted.csv
    Stock_Item.csv                             Stock_Item_corrupted.csv
    Date.csv                                   Date_corrupted.csv
                                               corruption_manifest.json   one entry per corruption: table, columns,
                                                                          rows affected, fields affected, parameters
                                               corruption_manifest.csv    the same, flat, for Excel / Power BI
                                               corruption_cell_log.csv    every damaged cell: original -> corrupted

PART 1  four creative corruptions  (remediate with Python)
    C1  City.Location            -> SQL Server geography WKB hex ("0xE6100000010C...") and irregular WKT, ~60 % of rows
    C2  Stock_Item / Customer    -> weights with mixed units inside names; currency symbols / text inside price and
                                    Credit Limit fields ("$45.00 USD", "? 100,000.00", "? -")
    C3  Sale / Date              -> several date formats in one column, incl. Unix epoch seconds / milliseconds
    C4  Stock_Item / Customer    -> parenthesised colour/size/branch metadata, T-Shirt casing cases

PART 2  standard + structural corruptions  (remediate with Power Query M)
    A1..A5  whitespace, casing, duplicate rows, missing values / sentinel tokens, header BOM + header typos
    B1..B6  Targets layout, Sale orphans / blank invoice dates / ISO-text delivery dates, missing "Key 0" rows,
            exchange rates (not in the data - reported as skipped), Date truncation and gaps, Employee Valid To "####"

Reproducibility: one seeded generator (SEED); the order of calls below is fixed, so the output is byte-identical on
every run.  Nothing depends on the clock.

Usage:
    python inject_corruption.py                         # reads files next to the script, writes to D:\\Power BI project
    python inject_corruption.py --source C:\\data --output "D:\\Power BI project" --seed 7
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import struct
import sys
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 20261125
DEFAULT_OUTPUT_DIR = r"D:\Power BI project"

# logical name -> accepted file stems (lower-cased, non-alphanumerics removed), so "target for 2020",
# "Targets_for_2020.csv" and "TargetsFor2020.csv" all resolve to the same file
INPUT_FILES = {
    "Sale": ["sale", "factsale"],
    "Targets_for_2020": ["targetsfor2020", "targetfor2020", "targets2020"],
    "City": ["city", "dimcity"],
    "Employee": ["employee", "dimemployee"],
    "State_Province": ["stateprovince", "dimstateprovince"],
    "Customer": ["customer", "dimcustomer"],
    "Stock_Item": ["stockitem", "dimstockitem"],
    "Date": ["date", "dimdate"],
}
SENTINELS = ["N/A", "", "NULL", "None", "Not Specified"]           # the five "no value" spellings requested
BOM_FILES = {"Sale", "City", "Customer", "Stock_Item", "State_Province", "Targets_for_2020"}   # Employee, Date stay BOM-free
NO_VALUE = {"", "N/A"}

rng = np.random.default_rng(SEED)

# ============================================================================================================
# 1. CATALOGUE  -  one record per corruption id (text that ends up in the manifest)
# ============================================================================================================
CATALOGUE = {
    # ---- PART 1 ----------------------------------------------------------------------------------------------
    "C1":  ("Part 1", "Geographic coordinates re-encoded", "City.Location",
            "~40 % of rows become SQL Server geography WKB hex (0xE6100000010C + latitude + longitude, little-endian "
            "IEEE-754 doubles); ~20 % become irregular WKT (rounded, lower-case, missing/extra spaces); ~0.5 % have "
            "longitude and latitude swapped. The remaining ~40 % keep the original 'POINT (lon lat)' text.", "Python"),
    "C2a": ("Part 1", "Weights with mixed units embedded in item names", "Stock_Item.Stock Item",
            "Weight tokens in g / kg / lb(s) / oz, with and without a space, appended to or inserted into product names.", "Python"),
    "C2b": ("Part 1", "Currency symbols and text inside a numeric price field", "Stock_Item.Unit Price",
            "'$45.00 USD', 'USD 45', '1.899,00' (European), '$1,899.00', plus malformed tokens '? 100,000.00', '? -', 'TBD'. "
            "The last three destroy the value (unrecoverable by design).", "Python"),
    "C2c": ("Part 1", "Currency symbols, text and delimiters inside Credit Limit", "Customer.Credit Limit",
            "Credit Limit does not exist in the source Customer file, so a SYNTHETIC numeric column is added first "
            "(see skipped_or_synthetic), then ~40 % of it is damaged: '$100,000.00', '100,000 USD', '100.000,00', "
            "'100 000', '100K', '? 100,000.00', '? -', 'N/A'.", "Python"),
    "C3":  ("Part 1", "Mixed date formats and Unix epoch timestamps", "Sale.Invoice Date Key, Sale.Delivery Date Key, Date.Date",
            "ISO 'yyyy-MM-dd HH:mm:ss' (original) mixed with M/D/YYYY (month first, no zero padding), DD-Mon-YYYY, "
            "ISO date-only text, epoch seconds (10 digits) and epoch milliseconds (13 digits), all at UTC midnight.", "Python"),
    "C4a": ("Part 1", "Colour / size metadata packed into item names in five styles", "Stock_Item.Stock Item",
            "The source already stores colour and size as 'Halloween zombie mask (Light Brown) XL'; ~30 % of such names are re-written as "
            "'(Light Brown, XL)', '(Light Brown XL)', '[Light Brown] XL', '(Light Brown) - XL' or 'XL (Light Brown)'.", "Python"),
    "C4b": ("Part 1", "T-Shirt protection cases", "Stock_Item.Stock Item",
            "Existing 't-shirt' items get casing variants (T-Shirt, T-shirt, T-SHIRT, t-Shirt); a share also swap '(Colour)' "
            "for ' - Colour' so a naive 'remove every dash' rule would break the hyphen inside T-Shirt.", "Python"),
    "C4c": ("Part 1", "Customer branch metadata in parentheses, drifting styles", "Customer.Customer",
            "'Tailspin Toys (Sylvanite, MT)' re-written as '( Sylvanite , MT )', '[Sylvanite, MT]', 'Tailspin Toys - Sylvanite, MT', "
            "or with a lower-case state '(Sylvanite, mt)'.", "Python"),
    # ---- PART 2A ---------------------------------------------------------------------------------------------
    "A1":  ("Part 2A", "Leading, trailing and extra inner whitespace", "City, Customer, State_Province, Stock_Item, Employee",
            "Leading / trailing spaces, tabs-free double spaces inside values ('  California ', 'Tailspin  Toys').", "Power Query"),
    "A2":  ("Part 2A", "Inconsistent text casing", "State_Province, City, Customer, Stock_Item, Employee, Date",
            "UPPER, lower and irregular (aLaBaMa) casing in text values.", "Power Query"),
    "A3":  ("Part 2A", "Duplicate records", "Sale, Customer, City, Stock_Item, Employee, State_Province, Date, Targets_for_2020",
            "Exact duplicate rows: Sale as a double-loaded batch appended at the end, other tables at random positions.", "Power Query"),
    "A4":  ("Part 2A", "Missing values and sentinel tokens", "Stock_Item, Customer, Employee, State_Province, City, Date, Targets_for_2020",
            "Real values replaced by '', NULL, None, N/A or Not Specified; existing 'N/A' cells re-spelled with the other four tokens.", "Power Query"),
    "A5":  ("Part 2A", "File and header damage", "all files",
            "UTF-8 BOM glued to the first column name in 6 files; trailing spaces, double spaces and case changes in selected headers.", "Power Query"),
    # ---- PART 2B ---------------------------------------------------------------------------------------------
    "B1":  ("Part 2B", "Targets sheet layout and content", "Targets_for_2020",
            "Wide layout with 12 month columns + Year Target, banner rows above the header, a 'Buying Group Total' row that "
            "double-counts if not removed; plus label noise, numbers stored as text, blank months, one Year Target that does "
            "not equal its months, one duplicated group row.", "Power Query"),
    "B2a": ("Part 2B", "Orphaned foreign keys in Sale", "Sale.City Key, Customer Key, Stock Item Key, Salesperson Key",
            "Keys that do not exist in the dimension (and are not the 0 Unknown member).", "Power Query"),
    "B2b": ("Part 2B", "Delivery dates as varied text", "Sale.Delivery Date Key",
            "ISO text variants: 'yyyy-MM-dd', 'yyyy-MM-ddTHH:mm:ss', 'yyyy/MM/dd'.", "Power Query"),
    "B2c": ("Part 2B", "Blank invoice dates recoverable from sibling lines", "Sale.Invoice Date Key",
            "Invoice date blanked on ONE line of an invoice that has other lines (the siblings still carry the date).", "Power Query"),
    "B3":  ("Part 2B", "Key 0 / Unknown member row removed or corrupted", "Customer, Stock_Item, Employee",
            "Customer and Employee: the key-0 row is deleted (sales on key 0 then show as (Blank)). Stock_Item: the key-0 row is re-keyed to -1.", "Power Query"),
    "B5":  ("Part 2B", "Date calendar truncated and gapped", "Date",
            "31-Dec removed in 2017, 2019 and 2021 (calendar 'ends' on 30-Dec) plus 10 further missing days.", "Power Query"),
    "B6":  ("Part 2B", "Employee Valid To hashes and job-title variants", "Employee.Valid To, Employee.Title",
            "Valid To for current records shown as '################' (an Excel column-too-narrow artefact saved as text); "
            "Title spelled several ways. Valid From / Valid To are SYNTHETIC columns (absent from the source).", "Power Query"),
    "S1":  ("Synthetic", "Synthetic column added", "see skipped_or_synthetic", "A column needed by the brief but absent from the source was generated.", "n/a"),
}
NON_CELL = {"(row)", "(file)", "(header)"}


class Ledger:
    """Collects every change; the manifest is aggregated from it, so counts can never drift from reality."""

    def __init__(self):
        self.chunks: list[pd.DataFrame] = []
        self.skipped: list[dict] = []
        self.params: dict[tuple[str, str], dict] = {}

    def cells(self, table, issue, column, keys, old, new):
        self.chunks.append(pd.DataFrame({"table": table, "issue_id": issue, "column": column,
                                         "row_key": np.asarray(keys, dtype=object), "original": np.asarray(old, dtype=object),
                                         "corrupted": np.asarray(new, dtype=object)}))

    def param(self, table, issue, **kw):
        self.params.setdefault((table, issue), {}).update(kw)

    def frame(self) -> pd.DataFrame:
        return pd.concat(self.chunks, ignore_index=True) if self.chunks else pd.DataFrame(
            columns=["table", "issue_id", "column", "row_key", "original", "corrupted"])


LEDGER = Ledger()


class Table:
    """A DataFrame of strings + a 'taken' mask per column, so one cell is never corrupted twice
    (every damaged cell therefore belongs to exactly one corruption id)."""

    def __init__(self, name: str, df: pd.DataFrame, key: str):
        self.name, self.df, self.key = name, df.reset_index(drop=True).copy(), key
        self.reset_taken()

    def reset_taken(self):
        self.taken = {c: np.zeros(len(self.df), dtype=bool) for c in self.df.columns}

    def col(self, c) -> np.ndarray:
        return self.df[c].to_numpy(dtype=object, copy=True)      # a copy: pandas 3 returns read-only views

    def pick(self, col, *, frac=None, n=None, eligible=None) -> np.ndarray:
        free = ~self.taken[col]
        if eligible is not None:
            free = free & eligible
        pool = np.flatnonzero(free)
        n = int(round(len(self.df) * frac)) if n is None else n
        n = max(0, min(n, len(pool)))
        return np.sort(rng.choice(pool, size=n, replace=False)) if n else np.array([], dtype=int)

    def apply(self, issue, col, pos, new) -> int:
        """Write `new` into df[col] at `pos`, log it. Cells whose value would not change are left alone."""
        pos = np.asarray(pos, dtype=int)
        new = np.asarray(new, dtype=object)
        if len(pos) == 0:
            return 0
        old = self.col(col)[pos]
        chg = old != new
        pos, old, new = pos[chg], old[chg], new[chg]
        if len(pos) == 0:
            return 0
        keys = self.col(self.key)[pos]
        LEDGER.cells(self.name, issue, col, keys, old, new)
        vals = self.col(col)
        vals[pos] = new
        self.df[col] = pd.Series(vals, dtype=object)
        self.taken[col][pos] = True
        return int(len(pos))

    def drop_rows(self, issue, mask: np.ndarray):
        keys = self.col(self.key)[mask]
        LEDGER.cells(self.name, issue, "(row)", keys, ["(row present)"] * len(keys), ["(row deleted)"] * len(keys))
        self.df = self.df[~mask].reset_index(drop=True)
        self.reset_taken()

    def duplicate_rows(self, issue, *, frac=None, n=None, tail=False):
        k = int(round(len(self.df) * frac)) if n is None else n
        src = np.sort(rng.choice(len(self.df), size=k, replace=False))
        dup = self.df.iloc[src].copy()
        LEDGER.cells(self.name, issue, "(row)", dup[self.key].to_numpy(dtype=object), ["(single row)"] * k, ["(row present twice)"] * k)
        order = np.concatenate([np.arange(len(self.df), dtype=float),
                                len(self.df) + 1.0 + np.arange(k) if tail else rng.uniform(0, len(self.df), size=k)])
        self.df = pd.concat([self.df, dup], ignore_index=True).iloc[np.argsort(order, kind="stable")].reset_index(drop=True)
        self.reset_taken()


# ============================================================================================================
# 2. STRING / DATE HELPERS
# ============================================================================================================
def has_letters(v: np.ndarray) -> np.ndarray:
    return np.array([bool(re.search(r"[A-Za-z]", x)) for x in v])


def ws_noise(values: np.ndarray, inner: bool) -> np.ndarray:
    """leading / trailing / both / (optionally) one doubled inner space"""
    kinds = rng.integers(0, 4 if inner else 3, size=len(values))
    out = []
    for v, k in zip(values, kinds):
        if k == 0:   out.append("  " + v)
        elif k == 1: out.append(v + "   ")
        elif k == 2: out.append(" " + v + " ")
        else:        out.append(v.replace(" ", "  ", 1) if " " in v else v + "  ")
    return np.array(out, dtype=object)


def case_noise(values: np.ndarray) -> np.ndarray:
    """UPPER / lower / irregular (alternating, random start) - chosen per value"""
    kind = rng.integers(0, 3, size=len(values))
    out = []
    for v, k in zip(values, kind):
        if k == 0:   out.append(v.upper())
        elif k == 1: out.append(v.lower())
        else:
            start = int(rng.integers(0, 2))
            out.append("".join(ch.upper() if (i + start) % 2 else ch.lower() for i, ch in enumerate(v)))
    return np.array(out, dtype=object)


def whitespace(t: Table, col, frac, *, inner=False, issue="A1"):
    elig = (t.col(col) != "") & (t.col(col) != "N/A")
    pos = t.pick(col, frac=frac, eligible=elig)
    return t.apply(issue, col, pos, ws_noise(t.col(col)[pos], inner))


def casing(t: Table, col, frac, *, issue="A2", exclude: np.ndarray | None = None):
    v = t.col(col)
    elig = has_letters(v) & (v != "N/A")
    if exclude is not None:
        elig &= ~exclude
    pos = t.pick(col, frac=frac, eligible=elig)
    return t.apply(issue, col, pos, case_noise(v[pos]))


def sentinels(t: Table, col, lossy_frac, variant_frac=0.4, *, issue="A4", protect: np.ndarray | None = None):
    """lossy: a real value is replaced by a sentinel (information lost).  variant: an existing N/A is re-spelled."""
    v = t.col(col)
    real = (v != "") & (v != "N/A")
    if protect is not None:
        real &= ~protect
    pos = t.pick(col, frac=lossy_frac, eligible=real)
    t.apply(issue, col, pos, rng.choice(SENTINELS, size=len(pos)).astype(object))
    na = t.col(col) == "N/A"
    pos = t.pick(col, n=int(na.sum() * variant_frac), eligible=na)
    t.apply(issue, col, pos, rng.choice(["", "NULL", "None", "Not Specified"], size=len(pos)).astype(object))


MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
EPOCH0 = pd.Timestamp("1970-01-01")


def fmt_date(ts: pd.Timestamp, style: str) -> str:
    if style == "M/D/YYYY":      return f"{ts.month}/{ts.day}/{ts.year}"                    # month first, no zero padding
    if style == "DD-Mon-YYYY":   return f"{ts.day:02d}-{MON[ts.month - 1]}-{ts.year}"
    if style == "ISO_date":      return ts.strftime("%Y-%m-%d")
    if style == "ISO_T":         return ts.strftime("%Y-%m-%dT%H:%M:%S")
    if style == "YYYY/MM/DD":    return ts.strftime("%Y/%m/%d")
    if style == "epoch_s":       return str(int((ts - EPOCH0).total_seconds()))              # 10 digits, UTC midnight
    if style == "epoch_ms":      return str(int((ts - EPOCH0).total_seconds()) * 1000)       # 13 digits
    raise ValueError(style)


def date_formats(t: Table, col, frac, mix: dict[str, float], issue, extra_eligible=None):
    v = t.col(col)
    elig = (v != "") & np.array([bool(re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", x)) for x in v])
    if extra_eligible is not None:
        elig &= extra_eligible
    pos = t.pick(col, frac=frac, eligible=elig)
    styles = rng.choice(list(mix), size=len(pos), p=np.array(list(mix.values()), dtype=float) / sum(mix.values()))
    ts = pd.to_datetime(pd.Series(v[pos]), format="%Y-%m-%d %H:%M:%S")
    new = np.array([fmt_date(d, s) for d, s in zip(ts, styles)], dtype=object)
    n = t.apply(issue, col, pos, new)
    LEDGER.param(t.name, issue, **{f"{col} format mix": {k: int((styles == k).sum()) for k in mix}})
    return n


# ============================================================================================================
# 3. TABLES
# ============================================================================================================
def do_city(df) -> Table:
    t = Table("City", df, "City Key")

    # ---- C1  coordinates ------------------------------------------------------------------------------------
    loc = t.col("Location")
    xy = pd.Series(loc).str.extract(r"^POINT \((-?[\d.]+) (-?[\d.]+)\)$").astype(float)
    ok = xy[0].notna().to_numpy()
    pos = t.pick("Location", frac=0.40, eligible=ok)
    hexs = ["0x" + "E6100000010C" + struct.pack("<dd", xy.iloc[i, 1], xy.iloc[i, 0]).hex().upper() for i in pos]   # lat, lon
    t.apply("C1", "Location", pos, hexs)
    pos = t.pick("Location", frac=0.195, eligible=ok)
    kinds = rng.integers(0, 4, size=len(pos))
    wkt = []
    for i, k in zip(pos, kinds):
        lon, lat = xy.iloc[i, 0], xy.iloc[i, 1]
        wkt.append([f"POINT ({lon:.2f} {lat:.2f})", f"point({lon:.4f} {lat:.4f})", f"POINT  ({lon:.3f}  {lat:.3f})",
                    f"POINT({lon:.1f} {lat:.1f})"][k])
    t.apply("C1", "Location", pos, wkt)
    pos = t.pick("Location", frac=0.005, eligible=ok)
    t.apply("C1", "Location", pos, [f"POINT ({xy.iloc[i, 1]} {xy.iloc[i, 0]})" for i in pos])               # swapped
    LEDGER.param("City", "C1", wkb_hex_rows=int(sum(1 for x in t.col("Location") if x.startswith("0x"))))

    # ---- A1 / A2 / A4 ----------------------------------------------------------------------------------------
    whitespace(t, "City", 0.06, inner=True)
    casing(t, "City", 0.06)
    pos = t.pick("Location", frac=0.006, eligible=np.array([x.startswith("POINT (") for x in t.col("Location")]))
    t.apply("A4", "Location", pos, rng.choice(["", "NULL"], size=len(pos)).astype(object))
    t.duplicate_rows("A3", frac=0.02)
    return t


def do_state(df) -> Table:
    t = Table("State_Province", df, "State Province Key")
    whitespace(t, "State Province", 0.10)
    whitespace(t, "Sales Territory", 0.08)
    whitespace(t, "Country", 0.06)
    # A2: "alabama" vs "ALASKA".  Puerto Rico keeps its "(US Territory)" suffix, so skip it (its casing is not the point)
    pr = np.array(["Puerto Rico" in x for x in t.col("State Province")])
    casing(t, "State Province", 0.20, exclude=pr)
    casing(t, "Sales Territory", 0.12)
    for c in ("Region", "Subregion", "Continent", "Sales Territory"):
        sentinels(t, c, 0.06, 0.0)
    t.duplicate_rows("A3", n=3)
    return t


def do_employee(df) -> Table:
    df = df.copy()
    # synthetic Valid From / Valid To (absent in the source): every employee is a current record
    vf = pd.to_datetime("2013-01-01") + pd.to_timedelta(rng.integers(0, 3 * 365, size=len(df)), unit="D")
    df["Valid From"] = vf.strftime("%Y-%m-%d 00:00:00")
    df["Valid To"] = "9999-12-31 23:59:59"
    LEDGER.cells("Employee", "S1", "Valid From, Valid To", ["(all rows)"], ["(column absent in source)"],
                 ["(synthetic columns added: Valid From = random day 2013-2015, Valid To = 9999-12-31 23:59:59)"])
    LEDGER.skipped.append({"item": "Employee.Valid From / Valid To", "status": "synthetic",
                           "detail": "Not present in Employee.csv; generated (Valid From = seeded random date in 2013-2015, Valid To = 9999-12-31 23:59:59) so the '####' corruption has something to hit."})
    t = Table("Employee", df, "Employee Key")

    # B3  key-0 (Unknown) row deleted  -> must happen BEFORE any cell-level work (row positions change)
    t.drop_rows("B3", t.col("Employee Key") == "0")
    # B6  Valid To -> "################" (the Excel '#### column too narrow' artefact, saved as text)
    pos = t.pick("Valid To", frac=0.60)
    t.apply("B6", "Valid To", pos, ["################"] * len(pos))
    # B6  job titles spelled several ways
    v = t.col("Title")
    sp = v == "Salesperson"
    pos = t.pick("Title", frac=0.55, eligible=sp)
    t.apply("B6", "Title", pos, rng.choice(["Sales Person", "SALESPERSON", "Sales Rep", "salesperson", "Sales Representative"], size=len(pos)).astype(object))
    pos = t.pick("Title", n=1, eligible=(t.col("Title") != "Salesperson") & (t.col("Title") != "N/A"))
    t.apply("B6", "Title", pos, [str(x).upper() for x in t.col("Title")[pos]])

    whitespace(t, "Employee", 0.25, inner=True)
    casing(t, "Employee", 0.25)
    whitespace(t, "Title", 0.15)
    sentinels(t, "Email", 0.10, 0.0)
    pos = t.pick("Email", n=2, eligible=has_letters(t.col("Email")) & (t.col("Email") != "N/A"))
    t.apply("A2", "Email", pos, [x.upper() for x in t.col("Email")[pos]])
    t.duplicate_rows("A3", n=2)
    return t


def do_customer(df) -> Table:
    df = df.copy()
    # synthetic Credit Limit (absent in the source), plain integers; Unknown member = 0
    tiers = np.array([5000, 10000, 25000, 50000, 75000, 100000, 150000, 250000])
    lim = rng.choice(tiers, size=len(df), p=[.08, .17, .2, .2, .12, .13, .06, .04])
    df["Credit Limit"] = np.where(df["Customer Key"] == "0", 0, lim).astype(str)
    LEDGER.cells("Customer", "S1", "Credit Limit", ["(all rows)"], ["(column absent in source)"],
                 ["(synthetic column added: seeded tiers 5,000 .. 250,000; Unknown member = 0)"])
    LEDGER.skipped.append({"item": "Customer.Credit Limit", "status": "synthetic",
                           "detail": "Not present in Customer.csv; generated from 8 seeded tiers (5,000 - 250,000) so the Credit Limit corruptions have a clean truth to be compared with (original values are in corruption_cell_log.csv)."})
    t = Table("Customer", df, "Customer Key")

    t.drop_rows("B3", t.col("Customer Key") == "0")                                           # B3 Unknown member removed

    # ---- C2c  Credit Limit -------------------------------------------------------------------------------------
    pos = t.pick("Credit Limit", frac=0.40)
    vals = t.col("Credit Limit")[pos].astype(int)
    style = rng.integers(0, 8, size=len(pos))
    f = [lambda v: f"${v:,.2f}", lambda v: f"{v:,} USD", lambda v: f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."),
         lambda v: f"{v:,}".replace(",", " "), lambda v: f"{v // 1000}K", lambda v: "? 100,000.00", lambda v: "? -", lambda v: "N/A"]
    t.apply("C2c", "Credit Limit", pos, [f[s](v) for v, s in zip(vals, style)])
    LEDGER.param("Customer", "C2c", style_counts={n: int((style == i).sum()) for i, n in enumerate(
        ["$100,000.00", "100,000 USD", "100.000,00 (EU)", "100 000", "100K", "'? 100,000.00' (value destroyed)", "'? -' (value destroyed)", "N/A (value destroyed)"])})

    # ---- C4c  branch metadata in the customer name ----------------------------------------------------------------
    nm = t.col("Customer")
    branch = np.array([bool(re.fullmatch(r"[^()]+ \([^()]+, [A-Z]{2}\)", x)) for x in nm])
    for frac, fn in ((0.05, lambda s: re.sub(r"^(.+) \((.+), ([A-Z]{2})\)$", r"\1 ( \2 , \3 )", s)),
                     (0.04, lambda s: re.sub(r"^(.+) \((.+)\)$", r"\1 [\2]", s)),
                     (0.03, lambda s: re.sub(r"^(.+) \((.+)\)$", r"\1 - \2", s)),
                     (0.03, lambda s: re.sub(r"^(.+) \((.+), ([A-Z]{2})\)$", lambda m: f"{m.group(1)} ({m.group(2)}, {m.group(3).lower()})", s))):
        pos = t.pick("Customer", frac=frac, eligible=branch)
        t.apply("C4c", "Customer", pos, [fn(x) for x in t.col("Customer")[pos]])

    # ---- A1 / A2 / A4 -----------------------------------------------------------------------------------------------
    whitespace(t, "Customer", 0.08, inner=True)
    for c in ("Bill To Customer", "Primary Contact", "Buying Group", "Category"):
        whitespace(t, c, 0.06)
    casing(t, "Buying Group", 0.06)
    casing(t, "Category", 0.06)
    casing(t, "Customer", 0.04)
    for c in ("Category", "Buying Group", "Primary Contact", "Bill To Customer", "Postal Code"):
        sentinels(t, c, 0.03, 0.0)
    t.duplicate_rows("A3", frac=0.04)
    return t


def do_stock(df) -> Table:
    t = Table("Stock_Item", df, "Stock Item Key")
    z = np.flatnonzero(t.col("Stock Item Key") == "0")
    t.apply("B3", "Stock Item Key", z, ["-1"] * len(z))                                       # Unknown member re-keyed

    nm, color, size = t.col("Stock Item"), t.col("Color"), t.col("Size")
    tshirt = np.array([bool(re.search(r"(?i)\bt-shirt", x)) for x in nm])

    # ---- C4b  T-Shirt cases (done first: they are the most delicate names) ---------------------------------------------
    pos = t.pick("Stock Item", frac=0.60 * tshirt.mean(), eligible=tshirt)
    variants = ["T-Shirt", "T-shirt", "T-SHIRT", "t-Shirt"]
    t.apply("C4b", "Stock Item", pos, [re.sub(r"(?i)t-shirt", variants[int(rng.integers(0, 4))], x, count=1) for x in t.col("Stock Item")[pos]])
    withcol = np.array([bool(re.search(r"\([A-Za-z ]+\)", x)) for x in t.col("Stock Item")])
    pos = t.pick("Stock Item", frac=0.25 * tshirt.mean(), eligible=tshirt & withcol)
    t.apply("C4b", "Stock Item", pos, [re.sub(r"\(([A-Za-z ]+)\)", r"- \1", x, count=1) for x in t.col("Stock Item")[pos]])

    # ---- C4a  colour / size metadata re-packed into varied styles --------------------------------------------------------
    # (In the source every real colour is ALREADY a '(Colour) Size' suffix, so nothing can honestly be "added"; instead the
    #  existing metadata is re-written in five different styles that a parser must all understand.)
    nm = t.col("Stock Item")
    pat = re.compile(r"^(.*) \(([^()]+)\) ([A-Za-z0-9/.]+)$")
    mt = [pat.match(x) for x in nm]
    can = np.array([bool(m) and m.group(3) == size[i] for i, m in enumerate(mt)]) & ~tshirt
    pos = t.pick("Stock Item", n=int(0.30 * can.sum()), eligible=can)
    styles = [lambda b, c, z: f"{b} ({c}, {z})", lambda b, c, z: f"{b} ({c} {z})", lambda b, c, z: f"{b} [{c}] {z}",
              lambda b, c, z: f"{b} ({c}) - {z}", lambda b, c, z: f"{b} {z} ({c})"]
    new = []
    for i in pos:
        b, c, z = mt[i].groups()
        new.append(styles[int(rng.integers(0, len(styles)))](b, c, z))
    t.apply("C4a", "Stock Item", pos, new)

    # ---- C2a  weights with mixed units inside the name --------------------------------------------------------------------
    nm = t.col("Stock Item")
    no_w = ~np.array([bool(re.search(r"(?i)\d\s?(kg|g|lbs?|oz)\b", x)) for x in nm])
    pos = t.pick("Stock Item", frac=0.12, eligible=no_w & (t.col("Stock Item Key") != "-1"))
    toks = ["250g", "500 g", "12 kg", "1.5 kg", "2 lbs", "8 oz", "750g", "3kg", "0.25 kg", "5 lb"]
    new = []
    for i in pos:
        w = toks[int(rng.integers(0, len(toks)))]
        m = re.search(r" \(", nm[i])
        new.append(nm[i][:m.start()] + " " + w + nm[i][m.start():] if (m and rng.random() < 0.3) else nm[i] + " " + w)
    t.apply("C2a", "Stock Item", pos, new)

    # ---- C2b  price field -----------------------------------------------------------------------------------------------------
    up = t.col("Unit Price")
    pos = t.pick("Unit Price", frac=0.10, eligible=(up != "") & (t.col("Stock Item Key") != "-1"))
    st = rng.integers(0, 10, size=len(pos))
    new = []
    for i, s in zip(pos, st):
        v = float(up[i])
        new.append([f"${v:,.2f} USD", f"{v:.2f} USD", f"USD {v:g}", f"${v:,.2f}", f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."),
                    f"${v:,.2f} USD", "? 100,000.00", "? -", "TBD", f"{v:g} $"][s])
    t.apply("C2b", "Unit Price", pos, new)
    LEDGER.param("Stock_Item", "C2b", destroyed_values=int(np.isin(st, [6, 7, 8]).sum()))

    # ---- A1 / A2 / A4 --------------------------------------------------------------------------------------------------------------------
    whitespace(t, "Stock Item", 0.06)
    for c in ("Color", "Selling Package", "Size"):
        whitespace(t, c, 0.04)
    casing(t, "Color", 0.06)
    casing(t, "Selling Package", 0.04)
    for c, lf in (("Color", 0.03), ("Size", 0.03), ("Brand", 0.10), ("Selling Package", 0.01), ("Buying Package", 0.01)):
        sentinels(t, c, lf, 0.4)
    t.duplicate_rows("A3", frac=0.03)
    LEDGER.skipped.append({"item": "Stock_Item.Photo / Employee.Photo", "status": "absent",
                           "detail": "The brief mentions photo attributes; neither file has a Photo column. Sentinel tokens were applied to Color, Size, Brand and the package columns instead."})
    return t


DEC31_YEARS = (2017, 2019, 2021)


def do_date(df) -> Table:
    t = Table("Date", df, "Date")
    ts = pd.to_datetime(pd.Series(t.col("Date")), format="%Y-%m-%d %H:%M:%S")
    dec31 = ((ts.dt.month == 12) & (ts.dt.day == 31) & ts.dt.year.isin(DEC31_YEARS)).to_numpy()
    cand = np.flatnonzero(~dec31 & (np.arange(len(ts)) > 5) & (np.arange(len(ts)) < len(ts) - 5))
    gap = np.zeros(len(ts), dtype=bool)
    gap[rng.choice(cand, size=10, replace=False)] = True
    t.drop_rows("B5", dec31 | gap)                                                           # truncation + gaps (before cell work)
    date_formats(t, "Date", 0.25, {"M/D/YYYY": 8, "DD-Mon-YYYY": 6, "ISO_date": 3, "epoch_s": 5, "epoch_ms": 3}, "C3")
    casing(t, "Month", 0.08)
    casing(t, "Quarter", 0.05)
    sentinels(t, "ISO Week Number", 0.02, 0.0)
    t.duplicate_rows("A3", n=10)
    return t


def do_sale(df) -> Table:
    t = Table("Sale", df, "Sale Key")
    n = len(df)

    # ---- B2a  orphaned foreign keys ---------------------------------------------------------------------------------
    for col, lo, hi in (("City Key", 900000, 999999), ("Customer Key", 5000, 9999), ("Stock Item Key", 8000, 9999), ("Salesperson Key", 90, 99)):
        pos = t.pick(col, frac=0.0015)
        t.apply("B2a", col, pos, rng.integers(lo, hi, size=len(pos)).astype(str).astype(object))

    # ---- B2c  blank invoice dates, ONE line per invoice that has siblings --------------------------------------------------
    inv = t.col("WWI Invoice ID")
    size_of = pd.Series(inv).map(pd.Series(inv).value_counts()).to_numpy()
    multi = np.flatnonzero(size_of >= 2)
    first_per_invoice = pd.Series(multi).groupby(inv[multi]).first().to_numpy()               # <= 1 candidate line per invoice
    elig = np.zeros(n, dtype=bool); elig[first_per_invoice] = True
    pos = t.pick("Invoice Date Key", frac=0.004, eligible=elig & (t.col("Invoice Date Key") != ""))
    t.apply("B2c", "Invoice Date Key", pos, [""] * len(pos))

    # ---- B2b  delivery dates as varied ISO text -----------------------------------------------------------------------------
    date_formats(t, "Delivery Date Key", 0.12, {"ISO_date": 5, "ISO_T": 3, "YYYY/MM/DD": 2}, "B2b")
    # ---- C3  mixed formats + epoch ------------------------------------------------------------------------------------------------
    mix = {"M/D/YYYY": 10, "DD-Mon-YYYY": 8, "ISO_date": 3, "epoch_s": 6, "epoch_ms": 3}
    date_formats(t, "Invoice Date Key", 0.30, mix, "C3")
    date_formats(t, "Delivery Date Key", 0.22, mix, "C3")

    # ---- A3  double-loaded batch: exact duplicates (of the already damaged rows) appended at the end ---------------------------
    t.duplicate_rows("A3", frac=0.02, tail=True)
    return t


# ---- Targets (a raw grid with banner rows, not a tidy table) ---------------------------------------------------------------------
def do_targets(path: Path) -> tuple[list[list[str]], dict]:
    raw = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig"))))
    h = next(i for i, r in enumerate(raw) if r and r[0].strip().lower() == "buying group")
    banner, header, body = [r for r in raw[:h]], raw[h], [r[:] for r in raw[h + 1:] if any(c.strip() for c in r)]
    months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
    # make sure the brief's layout is present (it already is in the source: wide months, Year Target, total row)
    if "Year Target" not in header:
        header.append("Year Target")
        for r in body:
            r.append(str(sum(int(x) for x in r[1:13] if x.strip().isdigit())))
    if not any(r[0].strip().lower().endswith("total") for r in body):
        body.append(["Buying Group Total"] + [str(sum(int(r[i]) for r in body)) for i in range(1, 14)])
    banner += [["DRAFT v3 - figures in USD, subject to change"]]
    LEDGER.cells("Targets_for_2020", "B1", "(banner)", ["(file top)"], ["3 source banner lines"], ["4 banner lines (1 added: 'DRAFT v3 ...')"])

    tbl = pd.DataFrame(body, columns=header)
    t = Table("Targets_for_2020", tbl, "Buying Group")
    groups = np.array([not x.lower().endswith("total") for x in t.col("Buying Group")])
    # label noise
    pos = t.pick("Buying Group", n=2, eligible=groups)
    t.apply("B1", "Buying Group", pos, [t.col("Buying Group")[pos[0]].lower().center(len(t.col("Buying Group")[pos[0]]) + 4)] +
            [t.col("Buying Group")[p].upper() for p in pos[1:]])
    # numbers as text with thousands separators / abbreviations
    for c, style in (("February", "{:,}"), ("May", "{:,}"), ("August", "${:,}"), ("December", "{:,}"), ("March", "{:.1f}M")):
        pos = t.pick(c, n=1, eligible=groups)
        v = int(t.col(c)[pos[0]])
        t.apply("B1", c, pos, [style.format(v / 1e6) if style.endswith("M") else style.format(v)])       # 1500000 -> "1.5M"
    # blank / sentinel months (recoverable from Year Target minus the other eleven months)
    for c, tok in (("July", ""), ("October", "N/A")):
        pos = t.pick(c, n=1, eligible=groups)
        t.apply("A4", c, pos, [tok])
    # one Year Target that does not equal its months
    pos = t.pick("Year Target", n=1, eligible=groups)
    t.apply("B1", "Year Target", pos, [str(int(t.col("Year Target")[pos[0]]) + 50000)])
    # one duplicated group row
    t.duplicate_rows("A3", n=1)
    LEDGER.param("Targets_for_2020", "B1", layout="wide: 12 month columns + Year Target", total_row_kept="Buying Group Total (double-counts if not removed)")
    return banner, {"table": t, "header": header}


# ============================================================================================================
# 4. HEADERS, FILE WRITING, MANIFEST
# ============================================================================================================
HEADER_DAMAGE = {                                    # clean header -> damaged header
    "Sale": {"Invoice Date Key": "Invoice Date Key ", "WWI Invoice ID": "WWI  Invoice ID", "Quantity": "quantity"},
    "City": {"City Key": "City Key ", "Location": "Location "},
    "Customer": {"Customer Key": "Customer Key ", "Bill To Customer": "Bill  To Customer", "Buying Group": "Buying group"},
    "Stock_Item": {"Unit Price": "Unit Price ", "Selling Package": "Selling  Package", "Is Chiller Stock": "Is Chiller  Stock"},
    "Employee": {"Employee Key": "Employee Key ", "Email": "Email "},
    "State_Province": {"State Province Key": "State Province Key ", "Sales Territory": "Sales  Territory"},
    "Date": {"Date": "Date ", "ISO Week Number": "ISO Week  Number"},
    "Targets_for_2020": {"Buying Group": "Buying Group ", "Year Target": "Year  Target"},
}


def damage_headers(name: str, cols: list[str]) -> list[str]:
    out = []
    for c in cols:
        new = HEADER_DAMAGE.get(name, {}).get(c, c)
        if new != c:
            LEDGER.cells(name, "A5", "(header)", [c], [c], [new])
        out.append(new)
    return out


def write_csv(path: Path, name: str, header: list[str], rows, banner: list[list[str]] | None = None):
    bom = name in BOM_FILES
    if bom:
        LEDGER.cells(name, "A5", "(file)", ["(file start)"], ["(no BOM)"], ["UTF-8 BOM (U+FEFF) before the first column name"])
    with open(path, "w", newline="", encoding="utf-8") as fh:
        if bom:
            fh.write("\ufeff")
        w = csv.writer(fh, lineterminator="\r\n")
        for b in banner or []:
            w.writerow(b)
        w.writerow(header)
        w.writerows(rows)


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_inputs(dirs: list[Path]) -> dict[str, Path]:
    found = {}
    for logical, stems in INPUT_FILES.items():
        for d in dirs:
            if not d.is_dir():
                continue
            for p in sorted(d.glob("*.csv")):
                if re.sub(r"[^a-z0-9]", "", p.stem.lower()) in stems and "corrupted" not in p.stem.lower():
                    found[logical] = p
                    break
            if logical in found:
                break
    missing = [k for k in INPUT_FILES if k not in found]
    if missing:
        sys.exit(f"Missing input file(s): {missing}. Searched: {[str(d) for d in dirs]}")
    return found


def build_manifest(log: pd.DataFrame) -> list[dict]:
    rows = []
    cell = log[~log["column"].isin(NON_CELL)]
    for (iid, table), g in log.groupby(["issue_id", "table"], sort=True):
        part, name, where, desc, remed = CATALOGUE[iid]
        gc = g[~g["column"].isin(NON_CELL)]
        row_events = g[g["column"] == "(row)"]
        rows.append({
            "id": iid, "part": part, "name": name, "table": table,
            "columns": sorted(set(g["column"])) if len(g) else [],
            "rows_affected": int(g["row_key"].nunique()) if iid != "A5" else 0,          # A5 damages headers/files, not data rows
            "fields_affected": int(len(gc)) if iid != "A5" else int((g["column"] == "(header)").sum()),
            "row_level_events": int(len(row_events)),
            "file_level_events": int((g["column"] == "(file)").sum()),
            "description": desc, "intended_remediation": remed,
            "parameters": LEDGER.params.get((table, iid), {}),
        })
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Inject realistic data-quality corruption into the 8 WWI files.")
    ap.add_argument("--source", type=Path, default=None, help="folder with the 8 clean CSVs (default: the script's folder, then the current folder)")
    ap.add_argument("--output", type=Path, default=Path(DEFAULT_OUTPUT_DIR), help=f"output folder (default {DEFAULT_OUTPUT_DIR}); created if missing")
    ap.add_argument("--seed", type=int, default=SEED)
    a = ap.parse_args(argv)
    global rng
    rng = np.random.default_rng(a.seed)

    dirs = ([a.source] if a.source else []) + [Path(__file__).resolve().parent, Path.cwd()]
    src = find_inputs(dirs)
    out = a.output
    out.mkdir(parents=True, exist_ok=True)
    src_hash = {k: sha256(p) for k, p in src.items()}
    for k, p in src.items():                                          # never overwrite a source file
        if (out / f"{k}_corrupted.csv").resolve() == p.resolve():
            sys.exit("refusing to overwrite an input file")

    rd = lambda k: pd.read_csv(src[k], dtype=str, keep_default_na=False, encoding="utf-8-sig")
    print("reading", {k: str(p) for k, p in src.items()})
    inputs = {k: {"rows": int(len(rd(k))) if k != "Targets_for_2020" else None, "sha256": src_hash[k], "path": str(src[k])} for k in src}

    tables = {"Sale": do_sale(rd("Sale")), "City": do_city(rd("City")), "Customer": do_customer(rd("Customer")),
              "Stock_Item": do_stock(rd("Stock_Item")), "Employee": do_employee(rd("Employee")),
              "State_Province": do_state(rd("State_Province")), "Date": do_date(rd("Date"))}
    banner, tg = do_targets(src["Targets_for_2020"])

    outputs = {}
    for name, t in tables.items():
        p = out / f"{name}_corrupted.csv"
        write_csv(p, name, damage_headers(name, list(t.df.columns)), t.df.itertuples(index=False, name=None))
        outputs[f"{name}_corrupted.csv"] = {"rows": int(len(t.df)), "columns": list(t.df.columns)}
    tt: Table = tg["table"]
    p = out / "Targets_for_2020_corrupted.csv"
    write_csv(p, "Targets_for_2020", damage_headers("Targets_for_2020", list(tt.df.columns)), tt.df.itertuples(index=False, name=None), banner)
    outputs["Targets_for_2020_corrupted.csv"] = {"rows": int(len(tt.df)), "columns": list(tt.df.columns), "banner_lines": len(banner)}

    LEDGER.skipped += [
        {"item": "Exchange rate data", "status": "not present", "detail": "None of the 8 files contains exchange rates, so the GBP/EUR month gaps and missing-USD-rows corruption (B4) was NOT applied. Add the file and a B4 step if you need it."},
        {"item": "City / State_Province key-0 row", "status": "not present", "detail": "Neither file has a key-0 Unknown row, so there is nothing to remove (B3 applied to Customer, Stock_Item and Employee only)."},
        {"item": "Date fiscal columns", "status": "not present", "detail": "Date.csv has no fiscal-year columns; the November-1 fiscal calendar must be derived downstream (the corruption B5 only damages the calendar itself)."},
    ]
    log = LEDGER.frame()
    log.to_csv(out / "corruption_cell_log.csv", index=False, encoding="utf-8")
    entries = build_manifest(log)
    for k, v in outputs.items():
        v["sha256"] = sha256(out / k)
        v["bom"] = k.replace("_corrupted.csv", "") in BOM_FILES
    manifest = {
        "seed": a.seed, "output_dir": str(out),
        "inputs": inputs, "outputs": outputs, "corruptions": entries, "skipped_or_synthetic": LEDGER.skipped,
        "totals": {"corruption_entries": len(entries), "fields_affected": int(sum(e["fields_affected"] for e in entries)),
                   "row_level_events": int(sum(e["row_level_events"] for e in entries)), "cell_log_rows": int(len(log))},
        "note": "intended_remediation: Part 1 -> Python, Part 2 -> Power Query. No cleaning code is included in this script.",
    }
    (out / "corruption_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame([{**e, "columns": "; ".join(e["columns"]), "parameters": json.dumps(e["parameters"], ensure_ascii=False)} for e in entries]).to_csv(
        out / "corruption_manifest.csv", index=False, encoding="utf-8")

    for k, p in src.items():                                          # prove the sources were not touched
        assert sha256(p) == src_hash[k], f"source file changed: {p}"
    print(f"\nwrote {len(outputs)} corrupted files + manifest (json/csv) + cell log to {out}")
    print(pd.DataFrame(entries)[["id", "table", "rows_affected", "fields_affected", "row_level_events", "file_level_events"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

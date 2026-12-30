#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
clean_part1.py  -  Remediate Part 1 ("creative") corruptions ONLY
===================================================================
Reads the 8 *_corrupted.csv files produced by ``inject_corruption.py`` and reverses
the eight Part 1 issues.  Every Part 2 issue (A1..A5, B1..B6) is deliberately LEFT IN
PLACE so it can be handled later in Power Query M.

    C1   City.Location                    SQL-Server geography hex / odd WKT / swapped lat-lon -> POINT (lon lat)
    C2a  Stock_Item.Stock Item            injected weight tokens (250g, 1.5 kg, 5 lb ...)     -> stripped
    C2b  Stock_Item.Unit Price            "$45.00 USD", "USD 45", "1.899,00", "45 $", ...     -> 45 ; destroyed -> ""
    C2c  Customer.Credit Limit            "$100,000.00", "100.000,00", "100 000", "100K" ...  -> 100000 ; destroyed -> "" / N/A
    C3   Sale.Invoice/Delivery Date Key,
         Date.Date                        M/D/YYYY, DD-Mon-YYYY, YYYY-MM-DD, epoch s / ms    -> YYYY-MM-DD 00:00:00
    C4a  Stock_Item.Stock Item            five re-packed colour/size styles                   -> Item (Colour) Size
    C4b  Stock_Item.Stock Item            T-Shirt casing variants and "- Colour"              -> t-shirt (Colour)
    C4c  Customer.Customer                drifted branch formats / lowercase state            -> Chain (City, ST)

Design rules
------------
* One small pure function per rule (``str -> str``).  A function returns its input UNCHANGED when
  the value does not look damaged - so clean values, and Part 2 noise such as whitespace, casing,
  NULL / None / Not Specified sentinels, blanks, are never touched.
* Leading / trailing whitespace of a cell (Part 2, A1) is detached before a rule runs and re-attached after.
* Rules only run on their own columns; every other column and row is passed through untouched
  (no dedup, no row removal / insertion, headers and header typos kept as they are).
* Files with no Part 1 issue (Targets_for_2020, Employee, State_Province) are copied byte-for-byte
  apart from the UTF-8 BOM, so banner rows and ``Buying Group Total`` (B1) survive.
* Strict I/O: ``dtype=str, keep_default_na=False, encoding="utf-8-sig"``; output is BOM-less UTF-8, CRLF.

Usage
-----
    python clean_part1.py
    python clean_part1.py --input "D:\\Power BI project" --output "D:\\Power BI project\\python_cleaned_csvs"
    python clean_part1.py --no-verify

Verification (when ``corruption_cell_log.csv`` is in the input folder) reports recovery per issue and
proves that no cell outside the Part 1 columns / rows changed.
"""
from __future__ import annotations

import argparse
import csv
import re
import struct
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Callable

import pandas as pd

DEFAULT_INPUT = r"D:\Power BI project"
DEFAULT_OUTPUT = r"D:\Power BI project\python_cleaned_csvs"

# corrupted file -> cleaned file
FILE_MAP = {
    "Sale_corrupted.csv": "Sale_cleaned.csv",
    "Targets_for_2020_corrupted.csv": "Targets_for_2020_cleaned.csv",
    "City_corrupted.csv": "City_cleaned.csv",
    "Employee_corrupted.csv": "Employee_cleaned.csv",
    "State_Province_corrupted.csv": "State_Province_cleaned.csv",
    "Customer_corrupted.csv": "Customer_cleaned.csv",
    "Stock_Item_corrupted.csv": "Stock_Item_cleaned.csv",
    "Date_corrupted.csv": "Date_cleaned.csv",
}
# table name used in corruption_cell_log.csv -> corrupted file name
TABLE_FILE = {k.replace("_corrupted.csv", ""): k for k in FILE_MAP}
# key column per table (used by the verifier only)
TABLE_KEY = {"Sale": "Sale Key", "City": "City Key", "Customer": "Customer Key",
             "Stock_Item": "Stock Item Key", "Date": "Date"}


# ======================================================================================================
# Generic helpers
# ======================================================================================================
def split_ws(s: str) -> tuple[str, str, str]:
    """Detach leading / trailing whitespace (Part 2 A1 noise) so rules see the core text only."""
    core = s.strip()
    if not core:
        return s, "", ""
    lead = s[: len(s) - len(s.lstrip())]
    trail = s[len(s.rstrip()):]
    return lead, core, trail


def keep_ws(rule: Callable[[str], str]) -> Callable[[str], str]:
    """Decorator: run ``rule`` on the stripped core and put the original outer whitespace back."""
    def wrapper(s: str) -> str:
        lead, core, trail = split_ws(s)
        if not core:
            return s
        out = rule(core)
        return s if out == core else f"{lead}{out}{trail}"
    wrapper.__name__ = rule.__name__
    wrapper.__doc__ = rule.__doc__
    return wrapper


def norm_header(h: str) -> str:
    """Header comparison key - tolerates the A5 header typos (trailing / double spaces, casing)."""
    return re.sub(r"\s+", " ", h.replace("\ufeff", "")).strip().casefold()


def find_col(df: pd.DataFrame, name: str) -> str | None:
    """Actual header in ``df`` that corresponds to the canonical ``name`` (None if absent)."""
    want = norm_header(name)
    for c in df.columns:
        if norm_header(c) == want:
            return c
    return None


def dec_str(d: Decimal) -> str:
    """Decimal -> minimal plain string (45.00 -> '45', 0.50 -> '0.5')."""
    d = d.normalize()
    if d == d.to_integral():
        return str(int(d))
    return format(d, "f")


# ======================================================================================================
# C1  City.Location
# ======================================================================================================
_NUM = r"-?\d+(?:\.\d+)?"
_HEX_RE = re.compile(r"^0x(E6100000010C)([0-9A-F]{32})$", re.I)           # SRID 4326, point, lat+lon doubles
_WKT_RE = re.compile(rf"^point\s*\(\s*({_NUM})\s+({_NUM})\s*\)$", re.I)


def _in_lon(v: float) -> bool:
    return -180.0 <= v <= -50.0


def _in_lat(v: float) -> bool:
    return 15.0 <= v <= 75.0


def _fmt_float(v: float) -> str:
    return dec_str(Decimal(repr(v)))


@keep_ws
def fix_location(s: str) -> str:
    """C1: hex geography / irregular WKT / swapped coordinates -> 'POINT (lon lat)'.  Others unchanged."""
    m = _HEX_RE.match(s)
    if m:
        body = m.group(2)
        lat = struct.unpack("<d", bytes.fromhex(body[:16]))[0]        # SQL Server stores LATITUDE first
        lon = struct.unpack("<d", bytes.fromhex(body[16:]))[0]
        a, b = _fmt_float(lon), _fmt_float(lat)
        first, second = lon, lat
    else:
        m = _WKT_RE.match(s)
        if not m:
            return s                                                   # NULL / blank / unknown -> leave (A4)
        a, b = dec_str(Decimal(m.group(1))), dec_str(Decimal(m.group(2)))
        first, second = float(a), float(b)
    # inverted order: first value looks like a latitude, second like a longitude
    if _in_lat(first) and _in_lon(second) and not _in_lon(first):
        a, b = b, a
    return f"POINT ({a} {b})"


# ======================================================================================================
# C2b / C2c  money parsing
# ======================================================================================================
_PLAIN_NUM = re.compile(r"^-?\d+(?:\.\d+)?$")
_DESTROYED = re.compile(r"^(?:\?.*|TBD)$", re.I)          # "? 100,000.00", "? -", "TBD"


def parse_money(core: str) -> str | None:
    """Parse a formatted amount into a plain number string; None when it is not a recognisable amount."""
    t = re.sub(r"(?i)usd|\$|\u20ac|\u00a3", " ", core).strip()
    t = t.replace("\u00a0", " ").replace("\u202f", " ")
    k = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*[Kk]", t)                # 100K -> 100000
    if k:
        return dec_str(Decimal(k.group(1).replace(",", ".")) * 1000)
    if not re.fullmatch(r"\d[\d.,\s]*", t):
        return None
    t = re.sub(r"\s+", "", t)                                       # "100 000" -> "100000"
    if "." in t and "," in t:                                       # both present: the LAST one is the decimal mark
        dec_mark, thou = ("," if t.rfind(",") > t.rfind(".") else "."), None
        thou = "." if dec_mark == "," else ","
        t = t.replace(thou, "").replace(dec_mark, ".")
    elif "," in t:
        if t.count(",") == 1 and re.search(r",\d{1,2}$", t):        # 45,00 -> decimal comma
            t = t.replace(",", ".")
        else:                                                       # 100,000 -> thousands
            t = t.replace(",", "")
    elif t.count(".") > 1 or re.fullmatch(r"\d{1,3}(?:\.\d{3})+", t) and t.count(".") > 1:
        t = t.replace(".", "")                                      # 1.000.000 -> thousands dots
    try:
        return dec_str(Decimal(t))
    except InvalidOperation:
        return None


def _fix_amount(core: str) -> str:
    if _PLAIN_NUM.match(core):
        return core                                                 # already clean
    if _DESTROYED.match(core):
        return ""                                                   # unrecoverable -> empty, never invented
    parsed = parse_money(core)
    return core if parsed is None else parsed                       # unknown tokens (NULL, N/A ...) untouched


@keep_ws
def fix_unit_price(s: str) -> str:
    """C2b: '$45.00 USD' / 'USD 45' / '1.899,00' / '45 $' -> number ; '? ...' and 'TBD' -> ''."""
    return _fix_amount(s)


@keep_ws
def fix_credit_limit(s: str) -> str:
    """C2c: '$100,000.00' / '100.000,00' / '100 000' / '100K' -> number ; '? ...' -> '' ; 'N/A' kept."""
    return _fix_amount(s)


# ======================================================================================================
# C3  dates
# ======================================================================================================
_MON = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_D_MDY = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")                  # month-first by contract
_D_DMONY = re.compile(r"^(\d{1,2})-([A-Za-z]{3})-(\d{4})$")
_D_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")                      # date only (no time part)
_D_EPOCH = re.compile(r"^(\d{10}|\d{13})$")
# Deliberately NOT matched (B2b / B2c are Power Query's job):  YYYY-MM-DDTHH:MM:SS , YYYY/MM/DD , "" , NULL


@keep_ws
def fix_date(s: str) -> str:
    """C3: unify the five mixed date formats to 'YYYY-MM-DD 00:00:00'.  B2b variants / blanks unchanged."""
    try:
        m = _D_EPOCH.match(s)
        if m:
            n = int(s)
            secs = n / 1000 if len(s) == 13 else n
            d = (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=secs)).date()
            return f"{d:%Y-%m-%d} 00:00:00"
        m = _D_MDY.match(s)
        if m:
            d = datetime(int(m[3]), int(m[1]), int(m[2]))
            return f"{d:%Y-%m-%d} 00:00:00"
        m = _D_DMONY.match(s)
        if m and m[2].lower() in _MON:
            d = datetime(int(m[3]), _MON[m[2].lower()], int(m[1]))
            return f"{d:%Y-%m-%d} 00:00:00"
        m = _D_ISO.match(s)
        if m:
            d = datetime(int(m[1]), int(m[2]), int(m[3]))
            return f"{d:%Y-%m-%d} 00:00:00"
    except (ValueError, OverflowError):
        pass                                                         # impossible date -> leave it for Power Query
    return s


# ======================================================================================================
# C2a / C4a / C4b  Stock Item names
# ======================================================================================================
_W = r"\d+(?:\.\d+)?\s?(?:kg|g|lbs?|oz)"                              # weight token
_W_END = re.compile(rf"\s+{_W}$", re.I)
# size tokens (clothing and the measurement sizes found in the data)
_SZ = (r"(?:[2-7]X[SL]|X{1,3}[SL]|[SML]|\d+(?:\.\d+)?(?:mm|cm|m|L|g|kg)|"
       r"\d+(?:\.\d+)?x\d+(?:\.\d+)?x\d+(?:\.\d+)?mm|\d+mmx\d+m)")
_TSHIRT_VARIANT = re.compile(r"(?<![A-Za-z])(?:T-Shirt|T-shirt|T-SHIRT|t-Shirt)(?![A-Za-z])")
_TSHIRT_DASH = re.compile(rf"^(.*?t-shirt) - ([A-Za-z]+(?: [A-Za-z]+)*?)(?: ({_SZ}))?$", re.I)


def _collapse(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().casefold()


def weight_whitelist(names: list[str], keys: list[str]) -> set[str]:
    """Weight tokens that belong to the product itself.  Injected tokens are random per row, whereas a
    legitimate one ('Express post box 5kg (White)') recurs across several distinct stock items."""
    seen: dict[str, set[str]] = defaultdict(set)
    for n, k in zip(names, keys):
        core = n.strip()
        for m in (_W_END.search(core), None):
            if m:
                seen[_collapse(core)].add(k)
        i = core.find(" (")
        if i > 0:
            m = _W_END.search(core[:i])
            if m:
                seen[_collapse(core[:i])].add(k)
    return {p for p, ks in seen.items() if len(ks) >= 3}


def _norm_wt(tok: str) -> str:
    return re.sub(r"\s+", "", tok).casefold()


def strip_weight(core: str, size: str, protected: set[str]) -> str:
    """C2a: drop an injected weight token, found either at the very end or just before the first ' ('.
    A token is kept when it is part of the genuine product name (same as the Size column, or recurring
    across >=3 stock items).  Two weight tokens in a row mean the LAST one was injected."""
    cands: list[tuple[int, int]] = []                                  # (start, end) spans
    m = _W_END.search(core)
    if m:
        cands.append((m.start(), m.end()))
    i = core.find(" (")
    if i > 0:
        m = _W_END.search(core[:i])
        if m:
            cands.append((m.start(), m.end()))
    for start, end in cands:
        before = core[:start]
        chained = bool(_W_END.search(before))                          # "... 250g 500 g"
        tok = core[start:end].strip()
        if not chained:
            if _norm_wt(tok) == _norm_wt(size or ""):
                continue                                               # matches the Size column -> original
            if _collapse(core[:end]) in protected:
                continue                                               # recurring product weight -> original
        return core[:start] + core[end:]
    return core


def fix_tshirt(core: str) -> str:
    """C4b: '- Colour' -> '(Colour)' (hyphen inside T-Shirt untouched) and T-Shirt casing -> 't-shirt'."""
    m = _TSHIRT_DASH.match(core)
    if m:
        core = f"{m.group(1)} ({m.group(2)})" + (f" {m.group(3)}" if m.group(3) else "")
    # fully upper-cased names are Part 2 (A2) damage - leave them alone
    if core.upper() != core:
        core = _TSHIRT_VARIANT.sub("t-shirt", core)
    return core


_STYLES = [
    # style 1  Item (Colour, Size)
    (re.compile(r"^(?P<b>.+?) \((?P<c>[^()\[\],]+?), (?P<z>[^()\[\],]+?)\)$"), None),
    # style 2  Item (Colour Size)
    (re.compile(rf"^(?P<b>.+?) \((?P<c>[^()\[\],]+?) (?P<z>{_SZ})\)$"), None),
    # style 3  Item [Colour] Size
    (re.compile(r"^(?P<b>.+?) \[(?P<c>[^()\[\]]+?)\] (?P<z>.+)$"), None),
    # style 4  Item (Colour) - Size
    (re.compile(r"^(?P<b>.+?) \((?P<c>[^()\[\]]+?)\) - (?P<z>.+)$"), None),
    # style 5  Item Size (Colour)
    (re.compile(rf"^(?P<b>.+?) (?P<z>{_SZ}) \((?P<c>[^()\[\]]+?)\)$"), None),
]


def unpack_metadata(core: str) -> str:
    """C4a: restore the five re-packed colour/size styles to 'Item (Colour) Size'."""
    for rx, _ in _STYLES:
        m = rx.match(core)
        if m:
            return f"{m['b']} ({m['c']}) {m['z']}"
    return core


def make_stock_item_fixer(names: list[str], sizes: list[str], keys: list[str]):
    protected = weight_whitelist(names, keys)

    def fix(name: str, size: str) -> str:
        lead, core, trail = split_ws(name)
        if not core:
            return name
        out = strip_weight(core, size.strip(), protected)              # C2a (applied last by the injector -> undo first)
        out = fix_tshirt(out)                                          # C4b
        out = unpack_metadata(out)                                     # C4a
        return name if out == core else f"{lead}{out}{trail}"
    return fix


# ======================================================================================================
# C4c  Customer branch metadata
# ======================================================================================================
_CUST_OK = re.compile(r"^.+ \([^,()\[\]]+, [A-Z]{2}\)$")
_CUST = [
    re.compile(r"^(?P<chain>.+?)\s*\(\s*(?P<city>[^,()\[\]]+?)\s*,\s*(?P<st>[A-Za-z]{2})\s*\)$"),   # ( City , ST ) / (City, st)
    re.compile(r"^(?P<chain>.+?)\s*\[\s*(?P<city>[^,()\[\]]+?)\s*,\s*(?P<st>[A-Za-z]{2})\s*\]$"),   # [City, ST]
    re.compile(r"^(?P<chain>.+?) - (?P<city>[^,()\[\]]+?)\s*,\s*(?P<st>[A-Za-z]{2})$"),             # Chain - City, ST
]


@keep_ws
def fix_customer(s: str) -> str:
    """C4c: -> 'Chain (City, ST)' with an upper-case state code."""
    if _CUST_OK.match(s):
        return s
    for rx in _CUST:
        m = rx.match(s)
        if m:
            st = m["st"]
            # mixed-case state ('cO', 'Il') is Part 2 (A2) casing noise, and a state inside an all-lower-case
            # cell is A2 too: only a lone lower-case state next to a normally-cased name is the C4c variant
            if not (st.isupper() or (st.islower() and s != s.lower())):
                return s
            return f"{m['chain']} ({m['city']}, {st.upper()})"
    return s


# ======================================================================================================
# Table processors
# ======================================================================================================
def read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")


def write_csv(df: pd.DataFrame, path: Path) -> None:
    df.to_csv(path, index=False, encoding="utf-8", lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)


def map_unique(series: pd.Series, fn: Callable[[str], str]) -> pd.Series:
    """Apply ``fn`` once per distinct value (Sale has ~230k rows but few distinct dates)."""
    cache = {v: fn(v) for v in series.unique()}
    return series.map(cache)


def clean_city(df: pd.DataFrame) -> dict[str, int]:
    c = find_col(df, "Location")
    return {"C1": _apply(df, c, fix_location)}


def clean_stock_item(df: pd.DataFrame) -> dict[str, int]:
    name_c, size_c = find_col(df, "Stock Item"), find_col(df, "Size")
    key_c, price_c = find_col(df, "Stock Item Key"), find_col(df, "Unit Price")
    names = df[name_c].tolist()
    sizes = df[size_c].tolist() if size_c else [""] * len(df)
    keys = df[key_c].tolist() if key_c else [str(i) for i in range(len(df))]
    fix = make_stock_item_fixer(names, sizes, keys)
    new = [fix(n, z) for n, z in zip(names, sizes)]
    changed = sum(a != b for a, b in zip(names, new))
    df[name_c] = new
    return {"C2a/C4a/C4b (Stock Item)": changed, "C2b": _apply(df, price_c, fix_unit_price)}


def clean_customer(df: pd.DataFrame) -> dict[str, int]:
    return {"C4c": _apply(df, find_col(df, "Customer"), fix_customer),
            "C2c": _apply(df, find_col(df, "Credit Limit"), fix_credit_limit)}


def clean_sale(df: pd.DataFrame) -> dict[str, int]:
    return {"C3 Invoice": _apply(df, find_col(df, "Invoice Date Key"), fix_date),
            "C3 Delivery": _apply(df, find_col(df, "Delivery Date Key"), fix_date)}


def clean_date(df: pd.DataFrame) -> dict[str, int]:
    return {"C3": _apply(df, find_col(df, "Date"), fix_date)}


def _apply(df: pd.DataFrame, col: str | None, fn: Callable[[str], str]) -> int:
    if col is None:
        return 0
    old = df[col]
    new = map_unique(old, fn)
    n = int((old != new).sum())
    df[col] = new
    return n


PROCESSORS: dict[str, Callable[[pd.DataFrame], dict[str, int]]] = {
    "City_corrupted.csv": clean_city,
    "Stock_Item_corrupted.csv": clean_stock_item,
    "Customer_corrupted.csv": clean_customer,
    "Sale_corrupted.csv": clean_sale,
    "Date_corrupted.csv": clean_date,
}
# no Part 1 issue -> bytes copied as-is (minus BOM): keeps banner rows / Buying Group Total (B1) intact
PASSTHROUGH = {"Targets_for_2020_corrupted.csv", "Employee_corrupted.csv", "State_Province_corrupted.csv"}


def process_file(src: Path, dst: Path) -> dict[str, int]:
    if src.name in PASSTHROUGH:
        raw = src.read_bytes()
        dst.write_bytes(raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw)
        return {}
    df = read_csv(src)
    counts = PROCESSORS[src.name](df)
    write_csv(df, dst)
    return counts


# ======================================================================================================
# Verification against corruption_cell_log.csv
# ======================================================================================================
def _num(s: str) -> float | None:
    try:
        return float(s)
    except ValueError:
        return None


def _pt(s: str):
    m = re.match(rf"^POINT \(({_NUM}) ({_NUM})\)$", s.strip())
    return (float(m[1]), float(m[2])) if m else None


def _loose(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().casefold()


def classify(issue: str, orig: str, cor: str, out: str) -> str:
    """exact | noise (equal after whitespace/case = Part 2 on top) | lossy (format fixed, precision lost) |
    destroyed_ok (unrecoverable by design, handled) | miss"""
    if out == orig:
        return "exact"
    if _loose(out) == _loose(orig):
        return "noise"
    if issue in ("C2b", "C2c") and (_DESTROYED.match(cor.strip()) or cor.strip().upper() == "N/A"):
        return "destroyed_ok" if out.strip() in ("", "N/A") else "miss"
    if issue == "C1":
        a, b = _pt(out), _pt(orig)
        if a and b:
            d = max(abs(a[0] - b[0]), abs(a[1] - b[1]))
            if d < 1e-9:
                return "exact"                       # same coordinates (text differs only in float digits)
            if d <= 0.0501:
                return "lossy"                       # rounded to <=1 decimal in the corrupted file: precision gone
    if issue in ("C2b", "C2c"):
        x, y = _num(out), _num(orig)
        if x is not None and y is not None and abs(x - y) < 1e-9:
            return "exact"
    return "miss"


def verify(inp: Path, outp: Path) -> bool:
    log_path = inp / "corruption_cell_log.csv"
    if not log_path.exists():
        print("\n[verify] corruption_cell_log.csv not found in the input folder - verification skipped.")
        return True
    log = read_csv(log_path)
    part1 = log[log["issue_id"].str.match(r"^C\d")].copy()
    part1["issue"] = part1["issue_id"]
    print("\n" + "=" * 100)
    print("VERIFICATION vs corruption_cell_log.csv")
    print("=" * 100)

    results: dict[str, Counter] = defaultdict(Counter)
    collateral: list[str] = []
    notes: list[str] = []
    ok = True
    for table, fname in TABLE_FILE.items():
        src_p, dst_p = inp / fname, outp / FILE_MAP[fname]
        if not dst_p.exists():
            continue
        if fname in PASSTHROUGH:
            same = src_p.read_bytes().removeprefix(b"\xef\xbb\xbf") == dst_p.read_bytes()
            print(f"  {table:<18} Part 2 only -> output identical to input (minus BOM): {'YES' if same else 'NO  <<<<'}")
            ok &= same
            continue
        a, b = read_csv(src_p), read_csv(dst_p)
        if list(a.columns) != list(b.columns) or len(a) != len(b):
            print(f"  {table:<18} STRUCTURE CHANGED  <<<<")
            ok = False
            continue
        key_c = find_col(a, TABLE_KEY[table])
        ev = part1[part1["table"] == table]
        cols_with_events = {find_col(a, c) for c in ev["column"].unique()}
        # --- collateral: columns that must not change at all
        for c in a.columns:
            if c not in cols_with_events and not a[c].equals(b[c]):
                collateral.append(f"{table}.{c.strip()} changed ({int((a[c] != b[c]).sum())} cells)")
        # --- collateral: changed cells in Part 1 columns must belong to rows that carry a Part 1 event
        ev_keys = {(find_col(a, r.column), r.row_key) for r in ev.itertuples()}
        # B2b also writes delivery dates as plain 'YYYY-MM-DD', which is textually identical to a C3 ISO value, so the
        # cleaner cannot tell them apart and converts both; those rows are reported as a note, not as collateral
        b2b = log[(log["table"] == table) & (log["issue_id"] == "B2b") & log["corrupted"].str.fullmatch(r"\d{4}-\d{2}-\d{2}")]
        b2b_keys = {(find_col(a, r.column), r.row_key) for r in b2b.itertuples()}
        for c in cols_with_events:
            changed = a.index[a[c] != b[c]]
            keys = b[key_c] if (find_col(a, TABLE_KEY[table]) != c) else b[c]
            if table == "Date":
                keys = b[c]                                   # Date is its own key: restored value == original key
            stray = [i for i in changed if (c, keys.iat[i]) not in ev_keys]
            # Stock_Item key 0 is re-keyed to -1 by B3 - tolerate that single remap
            stray = [i for i in stray if not (table == "Stock_Item" and keys.iat[i] == "-1")]
            amb = [i for i in stray if (c, keys.iat[i]) in b2b_keys]
            if amb:
                notes.append(f"{table}.{c.strip()}: {len(amb):,} B2b delivery dates written as plain YYYY-MM-DD are textually "
                             f"identical to C3 ISO dates and were standardised with them")
            stray = [i for i in stray if (c, keys.iat[i]) not in b2b_keys]
            if stray:
                collateral.append(f"{table}.{c.strip()}: {len(stray)} changed cells on rows with no Part 1 event")
        # --- recovery per event
        idx: dict[str, list[int]] = defaultdict(list)
        for i, k in enumerate(a[key_c].tolist()):
            idx[k].append(i)
        for r in ev.itertuples():
            c = find_col(a, r.column)
            rows = idx.get(r.corrupted if c == key_c else r.row_key) or (idx.get("-1") if table == "Stock_Item" and r.row_key == "0" else None)
            if not rows:
                results[r.issue]["not_located"] += 1
                continue
            res = [classify(r.issue, r.original, r.corrupted, b[c].iat[i]) for i in rows]
            results[r.issue][min(res, key=lambda x: ["exact", "noise", "lossy", "destroyed_ok", "miss"].index(x))] += 1

    print(f"\n  {'issue':<6}{'events':>9}{'exact':>9}{'+noise':>9}{'lossy':>8}{'destroyed':>11}{'miss':>7}{'unlocated':>11}   recovery")
    for issue in ["C1", "C2a", "C2b", "C2c", "C3", "C4a", "C4b", "C4c"]:
        r = results.get(issue)
        if not r:
            continue
        n = sum(r.values())
        rec = r["exact"] + r["noise"] + r["lossy"]
        recoverable = n - r["destroyed_ok"]
        print(f"  {issue:<6}{n:>9,}{r['exact']:>9,}{r['noise']:>9,}{r['lossy']:>8,}{r['destroyed_ok']:>11,}{r['miss']:>7,}"
              f"{r['not_located']:>11,}   {rec / recoverable * 100 if recoverable else 100:6.2f}% of recoverable"
              + (f"  (+{r['destroyed_ok']} destroyed handled as designed)" if r["destroyed_ok"] else ""))
        ok &= (r["miss"] == 0)
    print("\n  exact = identical to pre-corruption value | +noise = identical apart from Part 2 whitespace/casing on top")
    print("  lossy = format restored but source precision lost (rounded WKT) | destroyed = unrecoverable token, emitted as designed")
    if collateral:
        ok = False
        print("\n  COLLATERAL CHANGES (should be none):")
        for c in collateral:
            print("   -", c)
    else:
        print("\n  Collateral check: no cell outside the Part 1 columns/rows changed -> Part 2 damage preserved.")
    for n in notes:
        print("  NOTE:", n)
    return ok


# ======================================================================================================
# main
# ======================================================================================================
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Remediate Part 1 (C1..C4c) corruptions; leave Part 2 untouched.")
    ap.add_argument("--input", default=DEFAULT_INPUT, help=f"folder with *_corrupted.csv (default {DEFAULT_INPUT})")
    ap.add_argument("--output", default=DEFAULT_OUTPUT, help=f"output folder (default {DEFAULT_OUTPUT})")
    ap.add_argument("--no-verify", action="store_true", help="skip verification against corruption_cell_log.csv")
    args = ap.parse_args(argv)

    inp, outp = Path(args.input), Path(args.output)
    outp.mkdir(parents=True, exist_ok=True)
    missing = [f for f in FILE_MAP if not (inp / f).exists()]
    if missing:
        print("Missing input files:", ", ".join(missing), file=sys.stderr)
        return 2

    print(f"Input : {inp}\nOutput: {outp}\n")
    for fname, oname in FILE_MAP.items():
        counts = process_file(inp / fname, outp / oname)
        detail = ", ".join(f"{k}: {v:,}" for k, v in counts.items()) if counts else "no Part 1 issue - copied unchanged"
        print(f"  {fname:<34} -> {oname:<30} cells fixed  [{detail}]")

    if args.no_verify:
        return 0
    return 0 if verify(inp, outp) else 1


if __name__ == "__main__":
    sys.exit(main())

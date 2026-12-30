"""Independent verification of inject_corruption.py output (reads only the files; shares no code with the injector)."""
import sys, re, json, struct, hashlib, csv, io
from pathlib import Path
import numpy as np, pandas as pd
SRC, OUT = Path(sys.argv[1]), Path(sys.argv[2])
kw = dict(dtype=str, keep_default_na=False)
rd = lambda p: pd.read_csv(p, encoding="utf-8-sig", **kw)
log = pd.read_csv(OUT/"corruption_cell_log.csv", **kw)
man = json.loads((OUT/"corruption_manifest.json").read_text(encoding="utf-8"))
ok = True
def check(name, cond, detail=""):
    global ok
    ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))

# 1 -- REVERSAL: output + log (applied backwards) must equal the source, table by table
HDR = {"Sale": {"Invoice Date Key ":"Invoice Date Key","WWI  Invoice ID":"WWI Invoice ID","quantity":"Quantity"},
       "City": {"City Key ":"City Key","Location ":"Location"},
       "Customer": {"Customer Key ":"Customer Key","Bill  To Customer":"Bill To Customer","Buying group":"Buying Group"},
       "Stock_Item": {"Unit Price ":"Unit Price","Selling  Package":"Selling Package","Is Chiller  Stock":"Is Chiller Stock"},
       "Employee": {"Employee Key ":"Employee Key","Email ":"Email"},
       "State_Province": {"State Province Key ":"State Province Key","Sales  Territory":"Sales Territory"},
       "Date": {"Date ":"Date","ISO Week  Number":"ISO Week Number"}}
KEY = {"Sale":"Sale Key","City":"City Key","Customer":"Customer Key","Stock_Item":"Stock Item Key","Employee":"Employee Key","State_Province":"State Province Key","Date":"Date"}
RESTORED = {}
SYN = {"Customer":["Credit Limit"],"Employee":["Valid From","Valid To"]}
for t, key in KEY.items():
    s = rd(SRC/f"{t}.csv"); o = rd(OUT/f"{t}_corrupted.csv").rename(columns=HDR[t])
    nd = len(o) - len(o.drop_duplicates())
    o = o.drop_duplicates().reset_index(drop=True)
    ev = log[(log.table==t)&~log.column.isin(["(row)","(file)","(header)"])&(log.issue_id!="S1")]
    arr = {c: o[c].to_numpy(dtype=object, copy=True) for c in o.columns}
    where = {k: i for i, k in enumerate(arr[key])}
    if len(where) != len(o): check(f"{t}: key unique after de-duplication", False); continue
    bad = None
    for rk, col, orig, cor in zip(ev.row_key.to_numpy()[::-1], ev.column.to_numpy()[::-1], ev.original.to_numpy()[::-1], ev.corrupted.to_numpy()[::-1]):
        i = where.get(cor if col == key else rk)            # a key-changing event is looked up by its NEW value
        if i is None: bad = f"row_key {rk!r} not found ({col})"; break
        if arr[col][i] != cor: bad = f"{col} {rk}: file={arr[col][i]!r} log={cor!r}"; break
        arr[col][i] = orig
        if col == key: del where[cor]; where[orig] = i
    if bad: check(f"{t}: log matches file", False, bad); continue
    o = pd.DataFrame(arr); RESTORED[t] = o.copy()
    o = o.drop(columns=SYN.get(t, []))
    common = s[s[key].isin(o[key])]
    m = common.merge(o, on=key, suffixes=("_s","_o"), validate="1:1")
    diffs = sum(int((m[c+"_s"]!=m[c+"_o"]).sum()) for c in s.columns if c!=key)
    removed = len(s) - len(common)
    check(f"{t}: output + log reversed == source", diffs==0 and len(o)==len(common), f"cell diffs={diffs}, rows removed by design={removed}, exact dup rows={nd}")

# 2 -- targeted recounts straight from the files
S = rd(OUT/"Sale_corrupted.csv").rename(columns=HDR["Sale"]); S0 = rd(SRC/"Sale.csv")
check("Sale exact duplicate rows == manifest A3", len(S)-len(S.drop_duplicates()) == next(e["row_level_events"] for e in man["corruptions"] if e["id"]=="A3" and e["table"]=="Sale"))
Sd = S.drop_duplicates()
dims = {"City Key": rd(SRC/"City.csv")["City Key"], "Customer Key": rd(OUT/"Customer_corrupted.csv").rename(columns=HDR["Customer"])["Customer Key"],
        "Stock Item Key": rd(OUT/"Stock_Item_corrupted.csv").rename(columns=HDR["Stock_Item"])["Stock Item Key"], "Salesperson Key": rd(OUT/"Employee_corrupted.csv").rename(columns=HDR["Employee"])["Employee Key"]}
orph_rows = {c: set(Sd.loc[~Sd[c].isin(set(v)), "Sale Key"]) for c, v in dims.items()}
orph = {c: len(v) for c, v in orph_rows.items()}
b2a = next(e for e in man["corruptions"] if e["id"]=="B2a")["fields_affected"]
src_orph_vs_corrupted_dims = {c: int((~S0[c].isin(set(v))).sum()) for c, v in dims.items()}
print("   orphan counts vs the CORRUPTED dims (key-0 rows removed => legit key-0 sales now orphan):", orph)
print("   sales on removed key 0: customer", int((S0["Customer Key"]=="0").sum()), "| stock", int((S0["Stock Item Key"]=="0").sum()), "| salesperson", int((S0["Salesperson Key"]=="0").sum()))
inj = {c: int(((log.table=="Sale")&(log.issue_id=="B2a")&(log.column==c)).sum()) for c in dims}
inj_rows = {c: set(log[(log.table=="Sale")&(log.issue_id=="B2a")&(log.column==c)].row_key) for c in dims}
key0_rows = {c: set(S0.loc[S0[c]=="0", "Sale Key"]) for c in dims}
check("orphan rows in Sale == (injected B2a rows) UNION (sales on a removed key-0 member), exactly", all(orph_rows[c] == (inj_rows[c] | key0_rows[c]) for c in dims), f"injected={inj}")
bl = int((Sd["Invoice Date Key"]=="").sum()); check("blank invoice dates == B2c", bl == next(e for e in man["corruptions"] if e["id"]=="B2c")["fields_affected"], str(bl))
inv = Sd[Sd["Invoice Date Key"]==""]["WWI Invoice ID"]
sib = Sd[Sd["WWI Invoice ID"].isin(set(inv)) & (Sd["Invoice Date Key"]!="")].groupby("WWI Invoice ID").size()
check("every blank invoice date has >=1 dated sibling line", set(inv) <= set(sib.index))
# epoch decode == source
def census(v):
    return {"epoch_s": int(v.str.fullmatch(r"\d{10}").sum()), "epoch_ms": int(v.str.fullmatch(r"\d{13}").sum()),
            "M/D/YYYY": int(v.str.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}").sum()), "DD-Mon-YYYY": int(v.str.fullmatch(r"\d{2}-[A-Za-z]{3}-\d{4}").sum()),
            "ISO_date": int(v.str.fullmatch(r"\d{4}-\d{2}-\d{2}").sum()), "ISO_T": int(v.str.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}").sum()),
            "YYYY/MM/DD": int(v.str.fullmatch(r"\d{4}/\d{2}/\d{2}").sum()), "original": int(v.str.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}").sum())}
print("   Sale Invoice Date formats:", census(Sd["Invoice Date Key"])); print("   Sale Delivery Date formats:", census(Sd["Delivery Date Key"]))
m = Sd.merge(S0[["Sale Key","Invoice Date Key","Delivery Date Key"]], on="Sale Key", suffixes=("","_src"))
def dec(v):
    out = pd.Series(pd.NaT, index=v.index, dtype="datetime64[ns]")
    s10, s13 = v.str.fullmatch(r"\d{10}"), v.str.fullmatch(r"\d{13}")
    out[s10] = pd.to_datetime(v[s10].astype("int64"), unit="s"); out[s13] = pd.to_datetime(v[s13].astype("int64"), unit="ms")
    return out
for col in ("Invoice Date Key","Delivery Date Key"):
    d = dec(m[col]); sel = d.notna(); truth = pd.to_datetime(m.loc[sel, col+"_src"])
    check(f"Sale {col}: every epoch decodes (UTC) to the source date", (d[sel]==truth).all(), f"{int(sel.sum())} epoch cells")
# hex coordinates decode == source
C = rd(OUT/"City_corrupted.csv").rename(columns=HDR["City"]).drop_duplicates(); C0 = rd(SRC/"City.csv")
mm = C.merge(C0, on="City Key", suffixes=("","_s")); hx = mm[mm["Location"].str.startswith("0xE6100000010C")]
lat = hx["Location"].map(lambda x: struct.unpack("<d", bytes.fromhex(x[14:30]))[0]); lon = hx["Location"].map(lambda x: struct.unpack("<d", bytes.fromhex(x[30:46]))[0])
tr = hx["Location_s"].str.extract(r"POINT \((-?[\d.]+) (-?[\d.]+)\)").astype(float)
check("City: WKB hex decodes to the source lat/lon (exact doubles)", len(hx)>0 and np.allclose(lon, tr[0], atol=1e-12, rtol=0) and np.allclose(lat, tr[1], atol=1e-12, rtol=0) and hx["Location"].str.len().eq(46).all(), f"{len(hx)} hex rows")
share = ((mm["Location"].str.startswith("0x")) | (mm["Location"]!=mm["Location_s"])).mean()
print(f"   City Location rows changed (hex/WKT/swap/blank): {share:.1%}")
# T-Shirt
St = rd(OUT/"Stock_Item_corrupted.csv").rename(columns=HDR["Stock_Item"]).drop_duplicates(); St0 = rd(SRC/"Stock_Item.csv")
check("Stock: count of 't-shirt' tokens (any case, hyphen) unchanged", St["Stock Item"].str.count(r"(?i)t-shirt").sum()==St0.merge(St[["Stock Item Key"]],on="Stock Item Key")["Stock Item"].str.count(r"(?i)t-shirt").sum())
check("Stock: no broken 'T Shirt'/'TShirt'", not St["Stock Item"].str.contains(r"(?i)\bt\s?shirt|tshirt").any())
print("   T-Shirt spellings:", St["Stock Item"].str.extractall(r"(?i)(t-shirt)")[0].value_counts().to_dict())
# Date
D = RESTORED["Date"]; D0 = rd(SRC/"Date.csv")
miss = sorted(set(D0["Date"]) - set(D["Date"])); print("   Date rows missing:", len(miss), "| Dec-31 removed:", [x[:10] for x in miss if x[5:10]=="12-31"])
check("Date: 3 Dec-31 + 10 gaps removed", len(miss)==13 and sum(x[5:10]=="12-31" for x in miss)==3)
# Employee / key 0
E = rd(OUT/"Employee_corrupted.csv").rename(columns=HDR["Employee"]).drop_duplicates()
check("Employee: Valid To hashes == manifest; key 0 removed", (E["Valid To"]=="################").sum()==int(((log.table=="Employee")&(log.column=="Valid To")).sum()) and not (E["Employee Key"]=="0").any(), f"{int((E['Valid To']=='################').sum())} of {len(E)}")
check("Customer key 0 removed; Stock key 0 re-keyed -1", not (rd(OUT/"Customer_corrupted.csv").rename(columns=HDR["Customer"])["Customer Key"]=="0").any() and (St["Stock Item Key"]=="-1").sum()==1 and not (St["Stock Item Key"]=="0").any())
# bytes: BOM + headers
for f in sorted(OUT.glob("*_corrupted.csv")):
    b = f.read_bytes()[:3]; print(f"   {f.name:32} BOM={'yes' if b==b'\xef\xbb\xbf' else 'no '}  first line: {f.read_bytes().split(b'\n')[0][:90]!r}")
check("BOM files == config (6 with, Employee/Date without)", {f.name for f in OUT.glob('*_corrupted.csv') if f.read_bytes()[:3]==b'\xef\xbb\xbf'} == {f"{n}_corrupted.csv" for n in ("Sale","City","Customer","Stock_Item","State_Province","Targets_for_2020")})
# Targets
raw = (OUT/"Targets_for_2020_corrupted.csv").read_text(encoding="utf-8-sig"); print("   Targets file:\n" + "\n".join("     "+l for l in raw.splitlines()))
# source untouched
for k, v in man["inputs"].items(): check(f"input unchanged: {k}", hashlib.sha256(Path(v["path"]).read_bytes()).hexdigest()==v["sha256"])
print("\nOVERALL:", "ALL PASS" if ok else "FAILURES"); sys.exit(0 if ok else 1)

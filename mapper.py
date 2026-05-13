"""
CHEF_COMPENSWISS mapper — Compenswiss

Responsibility: EXTRACT + TRANSFORM.
  Reads two text snapshots produced by scraper.py (Playwright-rendered pages):

  performance.txt — "Overview of investment performance" table:
    Tab-separated rows: Category | Amount (CHF Mio.) | Perf% | Bench% | Diff% | Contrib%
    Amounts use space as thousands separator: "43 948" → 43948
    Negative amounts: "-582" → -582
    The year is identified from "Activity report YYYY" in the page text.

  strategic.txt — "Structure of the strategic allocation" paragraph:
    Plain prose: "Foreign currency bonds account for 37% of the allocations..."
    Five target percentages extracted via regex.

Row-to-code mapping (performance table):
    "Money market investments"           → MONEYMARKET.LEVEL.NONE
    "Loans to public entities"           → LOANS.LEVEL.NONE
    "Swiss francs bonds"                 → DOMESTICBONDSLOCALFX.LEVEL.NONE
    "Foreign currency bonds"             → FOREIGNBONDS.LEVEL.NONE
    "Government bonds"                   → GOVERNMENTBONDS.LEVEL.NONE
    "Inflation-protected bonds"          → ILBONDS.LEVEL.NONE
    "Emerging market bonds"              → EMBONDS.LEVEL.NONE
    "Corporate bonds"                    → CORPORATEBONDS.LEVEL.NONE
    "High yield bonds"                   → HIGHYIELD.LEVEL.NONE
    "Securitised bonds"                  → OTHERBONDS.LEVEL.NONE
    "Equities"                           → EQUITIES.LEVEL.NONE
    "Large caps"                         → LARGECAPEQUITIES.LEVEL.NONE
    "Emerging markets" (under Equities)  → EMEQUITIES.LEVEL.NONE
    "Small and mid caps"                 → SMALLCAPEQUITIES.LEVEL.NONE
    "Real estate"                        → REALESTATE.LEVEL.NONE
    "Switzerland direct"                 → DOMESTICREALESTATE.LEVEL.DIRECT
    "Switzerland listed"                 → DOMESTICREALESTATE.LEVEL.INDIRECT
    "Global listed"                      → FOREIGNREALESTATE.LEVEL.INDIRECT
    "Global not listed"                  → FOREIGNREALESTATE.LEVEL.DIRECT
    "Gold"                               → GOLD.LEVEL.NONE
    "Multi-Asset portfolio"              → MULTIASSET.LEVEL.NONE
    "Market portfolio" (not after hedge) → TOTAL.LEVEL.UNHEDGED
    "Hedging of currency risk"           → CURRENCYHEDGING.LEVEL.NONE
    "Market portfolio after hedging"     → TOTAL.LEVEL.HEDGED
    "Basic portfolio"                    → CASH.LEVEL.NONE

Output: 2 header rows (codes, descriptions) + one data row per year, sorted ascending.
33 series → loaded from headers.json
"""

import json
import logging
import os
import re

import pandas as pd

if hasattr(__import__("sys").stdout, "reconfigure"):
    __import__("sys").stdout.reconfigure(encoding="utf-8", errors="replace")

with open(os.path.join(os.path.dirname(__file__), "headers.json"), encoding="utf-8") as _f:
    COLUMN_HEADERS = json.load(_f)


# ── Label → RMP code ──────────────────────────────────────────────────────────

def _match_label(line: str):
    s = line.lower().strip()
    if s.startswith("money market"):                        return "MONEYMARKET.LEVEL.NONE"
    if s.startswith("loans"):                               return "LOANS.LEVEL.NONE"
    if s.startswith("swiss francs bonds"):                  return "DOMESTICBONDSLOCALFX.LEVEL.NONE"
    if s.startswith("foreign currency bonds"):              return "FOREIGNBONDS.LEVEL.NONE"
    if s.startswith("government bonds"):                    return "GOVERNMENTBONDS.LEVEL.NONE"
    if s.startswith("inflation-protected"):                 return "ILBONDS.LEVEL.NONE"
    if s.startswith("emerging market bonds"):               return "EMBONDS.LEVEL.NONE"
    if s.startswith("corporate bonds"):                     return "CORPORATEBONDS.LEVEL.NONE"
    if s.startswith("high yield"):                          return "HIGHYIELD.LEVEL.NONE"
    if s.startswith("securitised bonds"):                   return "OTHERBONDS.LEVEL.NONE"
    if s.startswith("equities:") or s == "equities":       return "EQUITIES.LEVEL.NONE"
    if s.startswith("large caps"):                          return "LARGECAPEQUITIES.LEVEL.NONE"
    if s.startswith("emerging markets"):                    return "EMEQUITIES.LEVEL.NONE"
    if s.startswith("small and mid"):                       return "SMALLCAPEQUITIES.LEVEL.NONE"
    if s.startswith("real estate:") or s == "real estate": return "REALESTATE.LEVEL.NONE"
    if s.startswith("switzerland direct"):                  return "DOMESTICREALESTATE.LEVEL.DIRECT"
    if s.startswith("switzerland listed"):                  return "DOMESTICREALESTATE.LEVEL.INDIRECT"
    if s.startswith("global listed"):                       return "FOREIGNREALESTATE.LEVEL.INDIRECT"
    if s.startswith("global not listed"):                   return "FOREIGNREALESTATE.LEVEL.DIRECT"
    if s.startswith("gold"):                                return "GOLD.LEVEL.NONE"
    if s.startswith("multi-asset"):                         return "MULTIASSET.LEVEL.NONE"
    if s.startswith("market portfolio after"):              return "TOTAL.LEVEL.HEDGED"
    if s.startswith("market portfolio"):                    return "TOTAL.LEVEL.UNHEDGED"
    if s.startswith("hedging of currency"):                 return "CURRENCYHEDGING.LEVEL.NONE"
    if s.startswith("basic portfolio"):                     return "CASH.LEVEL.NONE"
    return None


def _parse_amount(tok: str):
    """Parse '43\xa0948' or '-582' into int, return None on failure."""
    tok = tok.strip()
    # Remove thousands separators — site uses \xa0 (non-breaking space)
    tok = tok.replace("\xa0", "").replace(" ", "")
    try:
        return int(tok)
    except ValueError:
        return None


# ── Performance page parsing ──────────────────────────────────────────────────

def _extract_year(text: str) -> int | None:
    m = re.search(r"Activity report\s+(\d{4})", text)
    if m:
        return int(m.group(1))
    return None


def _parse_performance(text: str) -> tuple:
    """
    Return (year, data_dict) from the performance page text.
    data_dict: {rmp_suffix: value}  e.g. {"MONEYMARKET.LEVEL.NONE": 452}

    The page text contains "Overview of investment performance" twice — once
    in the nav and once as the section heading. We anchor on the "Category\t"
    table header line which only appears once, right before the data rows.
    """
    year = _extract_year(text)
    if year is None:
        logging.warning("[mapper] Year not found in performance text")
        return None, {}

    data = {}
    # Anchor on the column-header line; data rows follow immediately
    m = re.search(r"Category\t[^\n]+\n(.*?)(?:\n\n1\s|\nHistoric)", text, re.DOTALL)
    if not m:
        logging.warning("[mapper] Performance table body not found")
        return year, {}

    table_text = m.group(1)

    for line in table_text.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        label = parts[0].strip()
        amount_str = parts[1].strip()
        code = _match_label(label)
        if code is None:
            continue
        val = _parse_amount(amount_str)
        if val is not None:
            data[code] = val

    print(f"[mapper] Year: {year}, performance rows extracted: {len(data)}")
    for k, v in data.items():
        print(f"  {k}: {v}")
    return year, data


# ── Strategic allocation parsing ──────────────────────────────────────────────

def _parse_strategic(text: str) -> dict:
    """
    Extract target allocation percentages from the strategic allocation paragraph.
    Returns {rmp_suffix: float}

    Isolates the "Structure of the strategic allocation" section first to
    avoid false matches on nav items or other % values in the page text.
    """
    data = {}

    # Extract the strategic allocation section — the heading appears twice (nav + content);
    # split on it and take the last part to get the actual paragraph.
    parts = text.split("Structure of the strategic allocation")
    section = parts[-1] if len(parts) > 1 else text

    # "Foreign currency bonds account for 37% of the allocations"
    m = re.search(r"[Ff]oreign currency bonds\b[^%]*?(\d+)%", section)
    if m: data["FOREIGNBONDS.TARGETALLOCATION.NONE"] = float(m.group(1))

    # "Equities account for 28%"
    m = re.search(r"[Ee]quities\b[^%]*?(\d+)%", section)
    if m: data["EQUITIES.TARGETALLOCATION.NONE"] = float(m.group(1))

    # "denominated in CHF account for 17%"
    m = re.search(r"(?:denominated in CHF|Bonds[^.]*?CHF)[^%]*?(\d+)%", section)
    if m: data["DOMESTICBONDSLOCALFX.TARGETALLOCATION.NONE"] = float(m.group(1))

    # "Real estate, which accounts for 15% of the allocation"
    m = re.search(r"[Rr]eal estate\b[^%]*?(\d+)%", section)
    if m: data["REALESTATE.TARGETALLOCATION.NONE"] = float(m.group(1))

    # "compenswiss also invests 3% in precious metals"
    m = re.search(r"(\d+)%\s+in precious metals", section)
    if not m:
        m = re.search(r"precious metals[^%]*?(\d+)%", section)
    if m: data["PRECIOUSMETALS.TARGETALLOCATION.NONE"] = float(m.group(1))

    print(f"[mapper] Strategic allocation extracted: {len(data)} series")
    for k, v in data.items():
        print(f"  {k}: {v}")
    return data


# ── Code builder ─────────────────────────────────────────────────────────────

def _full_code(suffix: str) -> str:
    """Convert suffix like 'MONEYMARKET.LEVEL.NONE' to full RMP code."""
    parts = suffix.split(".")
    cls   = parts[0]
    mtype = parts[1]
    sub   = parts[2] if len(parts) > 2 else "NONE"
    return f"COMPENSWISS.{cls}.{mtype}.{sub}.A.1@COMPENSWISS"


# ── Output row assembly ───────────────────────────────────────────────────────

def _record_to_row(period: str, data: dict) -> list:
    codes = COLUMN_HEADERS["codes"]
    row = [period] + [None] * (len(codes) - 1)
    for i, code in enumerate(codes[1:], start=1):
        val = data.get(code)
        if val is not None:
            try:
                row[i] = float(val)
            except (ValueError, TypeError):
                row[i] = val
    return row


# ── Public interface ──────────────────────────────────────────────────────────

def map_to_output(paths: dict, existing_path: str = None) -> pd.DataFrame:
    """
    Extract data from the scraped page files and merge into existing history.

    paths:         dict with 'performance' and 'strategic' keys (file paths)
    existing_path: path to existing DATA xlsx (rows 0/1 = headers, row 2+ = data)

    Returns DataFrame with 2 header rows + date-sorted data rows.
    """
    existing_rows: dict = {}
    if existing_path and os.path.exists(existing_path):
        ex = pd.read_excel(existing_path, header=None)
        for _, r in ex.iloc[2:].iterrows():
            period = str(int(r.iloc[0])) if pd.notna(r.iloc[0]) else None
            if period:
                existing_rows[period] = list(r)
        print(f"[mapper] Loaded {len(existing_rows)} existing rows from {existing_path}")

    with open(paths["performance"], encoding="utf-8") as f:
        perf_text = f.read()
    with open(paths["strategic"], encoding="utf-8") as f:
        strat_text = f.read()

    year, perf_data   = _parse_performance(perf_text)
    strat_data        = _parse_strategic(strat_text)

    if year is None:
        raise RuntimeError("[mapper] Could not determine report year from performance page")

    period = str(year)
    combined = {}
    for suffix, val in perf_data.items():
        combined[_full_code(suffix)] = val
    for suffix, val in strat_data.items():
        combined[_full_code(suffix)] = val

    new_row = _record_to_row(period, combined)
    if period in existing_rows:
        merged = list(existing_rows[period])
        for i, val in enumerate(new_row):
            if val is not None:
                merged[i] = val
        existing_rows[period] = merged
    else:
        existing_rows[period] = new_row

    sorted_rows = [existing_rows[d] for d in sorted(existing_rows)]
    all_rows = [COLUMN_HEADERS["codes"], COLUMN_HEADERS["descriptions"]] + sorted_rows
    return pd.DataFrame(all_rows)


def build_metadata_rows() -> list:
    """Return list of metadata dicts for each series — used by main.py for META xlsx."""
    codes = COLUMN_HEADERS["codes"][1:]
    descs = COLUMN_HEADERS["descriptions"][1:]
    rows = []
    for code, desc in zip(codes, descs):
        unit = "CHF Mio." if "LEVEL" in code else "%"
        rows.append({
            "CODE":              code,
            "DESCRIPTION":       desc,
            "FREQUENCY":         "Annual",
            "UNIT":              unit,
            "SOURCE_NAME":       "COMPENSWISS",
            "SOURCE_URL":        "https://ar.compenswiss.ch/en_GB/investments",
            "DATASET":           "CHEF_COMPENSWISS",
            "NEXT_RELEASE_DATE": "",
        })
    return rows

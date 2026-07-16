"""Deterministic Python-based extraction for metadata and financial tables."""
from __future__ import annotations

import logging
import re
from typing import Any, Sequence

from app.schemas.document_schema import StructuredDocument
from app.schemas.report_schema import PeriodValue, FinancialRow, QuarterlyFinancial

logger = logging.getLogger(__name__)

KEYWORDS_PL = {
    "revenue", "sales", "ebitda", "depreciation", "amortisation", "finance cost",
    "interest", "pbt", "pat", "profit before tax", "profit after tax",
    "net profit", "net income", "eps", "earnings per share", "cost of sales",
    "gross profit", "selling", "general", "administration", "minority interest"
}

KEYWORDS_BS = {
    "net debt", "cash & cash equivalents", "cash and cash equivalents",
    "shareholders' funds", "total assets", "total liabilities", "net worth",
    "accounts receivable", "unbilled revenues", "investments", "property and equipment",
    "intangible assets", "goodwill", "current assets", "non-current assets",
    "current liabilities", "non-current liabilities"
}

KEYWORDS_CF = {
    "operating activities", "investing activities", "financing activities",
    "free cash flow", "capex", "capital expenditure", "cash flow summary",
    "net cash provided", "cash provided by"
}

KEYWORDS_RATIOS = {
    "margin", "debt/equity", "net debt/ebitda", "nd/ebitda", "return on",
    "roe", "roce", "dso", "receivable days", "leverage", "coverage"
}

KEYWORDS_VALUATION = {
    "valuation", "multiples", "p/e", "ev/ebitda", "pbv", "price target",
    "fair value", "target price", "cmp", "potential return", "net debt (₹ cr)",
    "adjusted net worth", "cash returns"
}


def clean_numeric(val: Any) -> float | int | str | None:
    if val is None:
        return None
    val_str = str(val).strip()
    if not val_str:
        return None
    
    val_lower = val_str.lower()
    if val_lower in {"", "-", "—", "n/a", "na", "null", "not disclosed", "not available", "— —"}:
        return None
        
    is_negative = False
    if val_str.startswith("(") and val_str.endswith(")"):
        is_negative = True
        val_str = val_str[1:-1].strip()
        
    val_clean = val_str.replace(",", "")
    if val_clean.endswith("%"):
        val_clean = val_clean[:-1].strip()
        
    if val_clean == "":
        return None
        
    try:
        if "." in val_clean:
            num = float(val_clean)
        else:
            num = int(val_clean)
        return -num if is_negative else num
    except ValueError:
        return val_str


def parse_quarter_key(key: str) -> tuple[int, int] | None:
    m = re.search(r"Q([1-4])\s*FY\s*(\d{2})", key, re.IGNORECASE)
    if m:
        return int(m.group(2)), int(m.group(1))
    m = re.search(r"FY\s*(\d{2})", key, re.IGNORECASE)
    if m:
        return int(m.group(1)), 4
    return None


def extract_metadata_from_text(text: str) -> dict[str, Any]:
    metadata = {}
    
    # Sector
    sector_match = re.search(r"Sector\s*:\s*([^\n|·\-\d]+)", text, re.IGNORECASE)
    if sector_match:
        metadata["sector"] = sector_match.group(1).strip()
        
    # Date
    date_patterns = [
        r"\b\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+\s*,\s*\d{4}\b",
        r"\b[A-Za-z]+\s+\d{1,2}\s*,\s*\d{4}\b",
        r"\b\d{1,2}\s+[A-Za-z]+\s+\d{4}\b"
    ]
    for pattern in date_patterns:
        date_match = re.search(pattern, text)
        if date_match:
            metadata["report_date"] = date_match.group(0).strip()
            break
            
    # CMP
    cmp_match = re.search(r"(?:CMP|Current Market Price)\s*(?:[\(₹Rs\)]*)*\s*[:]*\s*([0-9.,]+)", text, re.IGNORECASE)
    if cmp_match:
        val = clean_numeric(cmp_match.group(1))
        if isinstance(val, (int, float)):
            metadata["cmp"] = val
            
    # Target Price
    tp_match = re.search(r"Target Price\s*(?:[\(₹Rs\)]*)*\s*[:]*\s*([0-9.,]+)", text, re.IGNORECASE)
    if tp_match:
        val = clean_numeric(tp_match.group(1))
        if isinstance(val, (int, float)):
            metadata["target_price"] = val
            
    # Potential Return
    return_match = re.search(r"(?:Potential Return|Return Potential)\s*[:]*\s*([0-9.,%+ \-]+)", text, re.IGNORECASE)
    if return_match:
        metadata["return_potential"] = return_match.group(1).strip()
        
    # Recommendation
    rec_match = re.search(r"Recommendation\s*:\s*([A-Za-z/]+)", text, re.IGNORECASE)
    if rec_match:
        metadata["recommendation"] = rec_match.group(1).strip()
        
    return metadata


def is_period_name(cell: str) -> bool:
    cell = cell.strip()
    # Match Q2 FY26, H1 FY26, FY25, Jun 30,2025, Sep-25 etc.
    if re.match(r"^(?:Q[1-4]|H[12]|FY)?\s*FY?\d{2}(?:\s*\(TTM\))?$", cell, re.IGNORECASE):
        return True
    if re.match(r"^[A-Za-z]{3,9}\s*\d{1,2}\s*,\s*\d{4}$", cell, re.IGNORECASE):
        return True
    if re.match(r"^[A-Za-z]{3,9}[-']\d{2,4}$", cell, re.IGNORECASE):
        return True
    return False


def split_cell_values(cell: str) -> list[str]:
    cell = cell.strip()
    if not cell:
        return [""]
        
    if is_period_name(cell):
        return [cell]
        
    # Check for multiple period headers (e.g. Q2 FY26 Q2 FY25)
    periods = re.findall(r"(?:Q[1-4]|H[12]|FY)\s*FY?\d{2}", cell, re.IGNORECASE)
    if len(periods) > 1:
        return periods
        
    # Check for text followed by space-separated numbers
    last_letter_idx = -1
    for idx in range(len(cell) - 1, -1, -1):
        if cell[idx].isalpha():
            last_letter_idx = idx
            break
            
    if last_letter_idx != -1:
        label = cell[:last_letter_idx + 1].strip()
        numbers_part = cell[last_letter_idx + 1:].strip()
        if numbers_part and re.match(r"^(?:[0-9.,%+\-()—\s]+)$", numbers_part):
            parts = re.split(r"\s+", numbers_part)
            parts = [p for p in parts if p]
            if parts:
                return [label] + parts
                
    # Check if it consists of multiple numbers/percentages/dashes
    if re.match(r"^(?:[0-9.,%+\-()—\s]+)$", cell):
        parts = re.split(r"\s+", cell)
        if len(parts) > 1:
            return parts
            
    return [cell]


def unmerge_tables(rows: list[list[str]]) -> list[list[str]]:
    flat_rows = []
    for row in rows:
        non_empty = [str(c or "").strip() for c in row if str(c or "").strip()]
        if len(non_empty) == 1:
            flat_rows.append(split_cell_values(non_empty[0]))
            continue
            
        split_cells = [str(cell or "").split("\n") for cell in row]
        max_lines = max(len(lines) for lines in split_cells)
        
        for lines in split_cells:
            while len(lines) < max_lines:
                lines.append("")
                
        for line_idx in range(max_lines):
            flat_row = []
            for cell_idx in range(len(row)):
                cell_line = split_cells[cell_idx][line_idx]
                flat_row.extend(split_cell_values(cell_line))
            flat_rows.append(flat_row)
    return flat_rows


def parse_table_data(rows: list[list[str]]) -> tuple[int, list[str], list[dict[str, Any]]] | None:
    rows = unmerge_tables(rows)
    if not rows or len(rows) < 2 or len(rows[0]) < 2:
        return None
        
    # Heuristically identify label column index (column with most financial keyword overlap)
    scores = []
    for col_idx in range(len(rows[0])):
        score = 0
        for row in rows:
            if col_idx < len(row):
                cell = str(row[col_idx]).lower().strip()
                words = set(re.findall(r"[a-z0-9]+", cell))
                all_keywords = KEYWORDS_PL | KEYWORDS_BS | KEYWORDS_CF | KEYWORDS_RATIOS | KEYWORDS_VALUATION
                score += len(words.intersection(all_keywords))
        scores.append(score)
    label_col_idx = int(scores.index(max(scores))) if scores else 0
    
    # Identify header row (typically row 0, or first row with period indicators)
    header_row_idx = 0
    for idx, row in enumerate(rows[:3]):
        # if other columns contain text like FY, Q1, Q2, Jun, Sep etc.
        has_period = False
        for c_idx, cell in enumerate(row):
            if c_idx != label_col_idx and any(p in str(cell).upper() for p in ["FY", "Q1", "Q2", "Q3", "Q4", "JUN", "SEP", "DEC", "MAR"]):
                has_period = True
                break
        if has_period:
            header_row_idx = idx
            break
            
    header_row = rows[header_row_idx]
    
    # Map non-label columns
    columns_map = []
    for col_idx in range(len(header_row)):
        if col_idx == label_col_idx:
            columns_map.append({"role": "label"})
        else:
            hdr_text = str(header_row[col_idx]).strip()
            if not hdr_text:
                # check if there's text below or above in header
                for offset in [-1, 1]:
                    adj_idx = header_row_idx + offset
                    if 0 <= adj_idx < len(rows) and col_idx < len(rows[adj_idx]):
                        hdr_text = str(rows[adj_idx][col_idx]).strip()
                        if hdr_text:
                            break
            
            hdr_lower = hdr_text.lower()
            if "yoy" in hdr_lower:
                columns_map.append({"role": "yoy_growth"})
            elif "qoq" in hdr_lower:
                columns_map.append({"role": "qoq_growth"})
            elif hdr_text:
                columns_map.append({"role": "period", "name": hdr_text})
            else:
                columns_map.append({"role": "unknown"})
                
    parsed_rows = []
    for idx in range(header_row_idx + 1, len(rows)):
        row = rows[idx]
        if label_col_idx >= len(row):
            continue
        label = str(row[label_col_idx]).strip()
        if not label or label.lower() in {"particulars", "metric", "particulars in", "assets", "liabilities and shareholders' equity", "margins (%)", "client profile is based on", "client contribution is"}:
            continue
            
        values_dict = {}
        yoy_growth = None
        qoq_growth = None
        
        for col_idx in range(len(row)):
            if col_idx >= len(columns_map):
                continue
            col_meta = columns_map[col_idx]
            cell_val = row[col_idx]
            
            if col_meta["role"] == "period":
                values_dict[col_meta["name"]] = clean_numeric(cell_val)
            elif col_meta["role"] == "yoy_growth":
                yoy_growth = clean_numeric(cell_val)
            elif col_meta["role"] == "qoq_growth":
                qoq_growth = clean_numeric(cell_val)
                
        parsed_rows.append({
            "label": label,
            "values": values_dict,
            "yoy_growth": yoy_growth,
            "qoq_growth": qoq_growth
        })
        
    return label_col_idx, [m.get("name", "") for m in columns_map if m["role"] == "period" and "name" in m], parsed_rows


def extract_python_data(company_name: str, document: StructuredDocument) -> dict[str, Any]:
    extracted = {
        "company_name": company_name,
        "sector": None,
        "report_date": None,
        "recommendation": None,
        "cmp": None,
        "target_price": None,
        "return_potential": None,
        "profit_loss": [],
        "balance_sheet": [],
        "cash_flow": [],
        "ratios": [],
        "valuation_metrics": [],
        "quarterly_financials": [],
        "revenue_trend": [],
        "ebitda_trend": [],
        "pat_trend": []
    }
    
    # 1. Extract metadata from first 3 pages text
    for page in document.pages[:3]:
        meta = extract_metadata_from_text(page.text)
        for k, v in meta.items():
            if v is not None and extracted[k] is None:
                extracted[k] = v
                
    # 2. Iterate through all tables
    for page in document.pages:
        for source_table in page.tables:
            parsed = parse_table_data(source_table.rows)
            if not parsed:
                continue
                
            label_col_idx, period_names, parsed_rows = parsed
            
            # Score this table for each type
            pl_score = 0
            bs_score = 0
            cf_score = 0
            ratio_score = 0
            val_score = 0
            
            for prow in parsed_rows:
                lbl = prow["label"].lower()
                words = set(re.findall(r"[a-z0-9]+", lbl))
                pl_score += len(words.intersection(KEYWORDS_PL))
                bs_score += len(words.intersection(KEYWORDS_BS))
                cf_score += len(words.intersection(KEYWORDS_CF))
                ratio_score += len(words.intersection(KEYWORDS_RATIOS))
                val_score += len(words.intersection(KEYWORDS_VALUATION))
                
            scores = {
                "profit_loss": pl_score,
                "balance_sheet": bs_score,
                "cash_flow": cf_score,
                "ratios": ratio_score,
                "valuation_metrics": val_score
            }
            
            best_type = max(scores, key=scores.get)
            best_score = scores[best_type]
            
            if best_score == 0:
                continue
                
            logger.info("Matched table on page %d as %s (score=%d)", page.number, best_type, best_score)
            
            financial_rows = []
            for prow in parsed_rows:
                financial_rows.append(FinancialRow(label=prow["label"], values=prow["values"]))
                
            if best_type == "profit_loss":
                extracted["profit_loss"].extend(financial_rows)
                
                # Extract trend lists
                for prow in parsed_rows:
                    lbl = prow["label"].lower()
                    
                    # Quarterly financials conversion
                    # Find latest period, prior year, prior quarter
                    latest_period = None
                    prior_year_period = None
                    prior_quarter_period = None
                    
                    parsed_periods = []
                    for p in prow["values"].keys():
                        pkey = parse_quarter_key(p)
                        if pkey:
                            parsed_periods.append((pkey, p))
                            
                    if parsed_periods:
                        parsed_periods.sort(key=lambda x: x[0])
                        latest_key, latest_period = parsed_periods[-1]
                        
                        # Prior year (latest_year - 1, latest_quarter)
                        py_key = (latest_key[0] - 1, latest_key[1])
                        pq_key = (latest_key[0], latest_key[1] - 1) if latest_key[1] > 1 else (latest_key[0] - 1, 4)
                        
                        for key, p_name in parsed_periods:
                            if key == py_key:
                                prior_year_period = p_name
                            elif key == pq_key:
                                prior_quarter_period = p_name
                                
                    curr_val = prow["values"].get(latest_period) if latest_period else None
                    prev_yr_val = prow["values"].get(prior_year_period) if prior_year_period else None
                    prev_qtr_val = prow["values"].get(prior_quarter_period) if prior_quarter_period else None
                    
                    extracted["quarterly_financials"].append(QuarterlyFinancial(
                        metric=prow["label"],
                        values=prow["values"],
                        current=curr_val,
                        previous_year=prev_yr_val,
                        yoy_growth=prow["yoy_growth"],
                        previous_quarter=prev_qtr_val,
                        qoq_growth=prow["qoq_growth"]
                    ))
                    
                    if "revenue" in lbl or "sales" in lbl or "turnover" in lbl:
                        if not "cost" in lbl:
                            extracted["revenue_trend"] = [{"label": prow["label"], "values": prow["values"]}]
                    elif "ebitda" in lbl and not "margin" in lbl:
                        extracted["ebitda_trend"] = [{"label": prow["label"], "values": prow["values"]}]
                    elif ("pat" in lbl or "net profit" in lbl or "net income" in lbl) and not "margin" in lbl and not "cash" in lbl:
                        extracted["pat_trend"] = [{"label": prow["label"], "values": prow["values"]}]
                        
            elif best_type == "balance_sheet":
                extracted["balance_sheet"].extend(financial_rows)
            elif best_type == "cash_flow":
                extracted["cash_flow"].extend(financial_rows)
            elif best_type == "ratios":
                extracted["ratios"].extend(financial_rows)
            elif best_type == "valuation_metrics":
                extracted["valuation_metrics"].extend(financial_rows)
                
    # Calculate return potential if target price and cmp are found
    if extracted["cmp"] and extracted["target_price"] and extracted["return_potential"] is None:
        try:
            cmp_val = float(str(extracted["cmp"]).replace(",", ""))
            tp_val = float(str(extracted["target_price"]).replace(",", ""))
            if cmp_val > 0:
                ret = ((tp_val / cmp_val) - 1) * 100
                extracted["return_potential"] = f"{ret:.1f}%"
        except Exception:
            pass
            
    return extracted

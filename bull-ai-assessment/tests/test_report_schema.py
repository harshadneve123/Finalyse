import unittest

from app.schemas.report_schema import ReportData
from app.services.llm_service import _merge, _parse_json


class ReportSchemaTests(unittest.TestCase):
    def test_nested_agent_payloads_validate_without_flattening(self):
        report = ReportData.model_validate({
            "company_name": "Example Ltd",
            "risk_factors": [{"label": "Leverage", "Net debt to EBITDA": "3.2x", "mitigants": ["Asset sales"]}],
            "management_commentary": {"narrative": "Management expects growth.", "guidance": [{"topic": "Capacity", "detail": "Expansion planned"}]},
        })
        self.assertEqual(report.risk_factors[0].metrics["Net debt to EBITDA"], "3.2x")
        self.assertEqual(report.management_commentary.guidance[0].topic, "Capacity")

    def test_legacy_text_is_preserved_in_nested_models(self):
        report = ReportData.model_validate({"company_name": "Example", "summary": "Legacy summary", "key_highlights": ["Strong growth"]})
        self.assertEqual(report.summary.narrative, "Legacy summary")
        self.assertEqual(report.key_highlights[0].title, "Strong growth")

    def test_merge_recursively_preserves_nested_data(self):
        report = _merge([
            {"management_commentary": {"narrative": "Commentary", "initiatives": ["Solar"]}},
            {"management_commentary": {"guidance": [{"topic": "Capex", "detail": "Funded"}], "initiatives": ["Solar", "Wind"]}},
        ], "Example")
        self.assertEqual(report.management_commentary.initiatives, ["Solar", "Wind"])
        self.assertEqual(report.management_commentary.guidance[0].topic, "Capex")

    def test_complete_fields_survive_truncated_agent_json(self):
        payload = '''{"profit_loss":[{"label":"Revenue","values":{"Q2 FY26":5361}}],"cash_flow":[],"revenue_trend":[{"label":"Revenue","values":{"Q2 FY26":5361}}],"ebitda_trend":[{"label":"EBITDA"'''
        report = _merge([_parse_json(payload)], "Example")
        self.assertEqual(report.profit_loss[0].values["Q2 FY26"], 5361)
        self.assertEqual(report.revenue_trend[0].value, 5361)

    def test_clean_numeric_helper(self):
        from app.services.python_extractor import clean_numeric
        self.assertEqual(clean_numeric("10,772"), 10772)
        self.assertEqual(clean_numeric("29.3%"), 29.3)
        self.assertEqual(clean_numeric("(24)"), -24)
        self.assertEqual(clean_numeric("-"), None)
        self.assertEqual(clean_numeric("N/A"), None)
        self.assertEqual(clean_numeric("Some text"), "Some text")

    def test_parse_quarter_key(self):
        from app.services.python_extractor import parse_quarter_key
        self.assertEqual(parse_quarter_key("Q2 FY26"), (26, 2))
        self.assertEqual(parse_quarter_key("FY25"), (25, 4))
        self.assertEqual(parse_quarter_key("Random text"), None)

    def test_parse_table_data_heuristic(self):
        from app.services.python_extractor import parse_table_data
        rows = [
            ["", "Q2 FY25", "Q2 FY26"],
            ["Revenue", "25,729", "29,795"],
            ["EBITDA", "4,660", "4,908"]
        ]
        label_col, periods, parsed = parse_table_data(rows)
        self.assertEqual(label_col, 0)
        self.assertEqual(periods, ["Q2 FY25", "Q2 FY26"])
        self.assertEqual(parsed[0]["label"], "Revenue")
        self.assertEqual(parsed[0]["values"]["Q2 FY26"], 29795)

    def test_python_extraction_from_jsw_debug_json(self):
        import glob
        import json
        from pathlib import Path
        from app.schemas.document_schema import StructuredDocument, DocumentPage, SourceTable
        from app.services.python_extractor import extract_python_data
        
        debug_files = glob.glob("debug_runs/*/01_parsed_document.json")
        if not debug_files:
            self.skipTest("No debug run JSON files found to verify JSW/LTTS parsing")
            
        found_any = False
        for filepath in debug_files:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            pages = []
            for p in data.get("pages", []):
                tables = []
                for t in p.get("tables", []):
                    tables.append(SourceTable(rows=t.get("rows", [])))
                pages.append(DocumentPage(
                    number=p.get("number"),
                    text=p.get("text", ""),
                    heading=p.get("heading"),
                    tables=tables,
                    image_count=p.get("image_count", 0)
                ))
            doc = StructuredDocument(pages=pages)
            
            is_ltts = any("LTTS" in page.text for page in doc.pages)
            is_jsw = any("JSW" in page.text or "iuhyuy" in page.text for page in doc.pages)
            
            if is_ltts:
                extracted = extract_python_data("LTTS", doc)
                self.assertEqual(extracted["company_name"], "LTTS")
                self.assertTrue(len(extracted["profit_loss"]) > 0)
                rev_row = next((r for r in extracted["profit_loss"] if "revenue" in r.label.lower()), None)
                self.assertIsNotNone(rev_row)
                self.assertEqual(rev_row.values.get("Q2 FY26"), 29795)
                found_any = True
            elif is_jsw:
                extracted = extract_python_data("JSW Energy", doc)
                self.assertTrue(len(extracted["profit_loss"]) > 0)
                rev_row = next((r for r in extracted["profit_loss"] if "revenue" in r.label.lower()), None)
                self.assertIsNotNone(rev_row)
                self.assertEqual(rev_row.values.get("Q2 FY26"), 5361)
                found_any = True
                
        self.assertTrue(found_any, "Should have parsed and tested at least one debug document")


if __name__ == "__main__":
    unittest.main()



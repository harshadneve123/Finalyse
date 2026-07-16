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


if __name__ == "__main__":
    unittest.main()

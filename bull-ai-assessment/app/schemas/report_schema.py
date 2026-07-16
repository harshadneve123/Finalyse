"""Validated, structured contract for the generated financial research report."""
from __future__ import annotations

from typing import Any
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Scalar = float | int | str | bool | None


class StructuredModel(BaseModel):
    """Preserve unexpected source-backed keys while the extraction contract evolves."""
    model_config = ConfigDict(extra="allow")


class NarrativeSection(StructuredModel):
    narrative: str | None = None
    points: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_string(cls, value: Any) -> Any:
        return {"narrative": value} if isinstance(value, str) else value


class Highlight(StructuredModel):
    title: str
    detail: str | None = None

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_string(cls, value: Any) -> Any:
        return {"title": value} if isinstance(value, str) else value


class RiskFactor(StructuredModel):
    label: str
    description: str | None = None
    impact: str | None = None
    mitigants: list[str] = Field(default_factory=list)
    metrics: dict[str, Scalar] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def normalize_risk(cls, value: Any) -> Any:
        if isinstance(value, str):
            return {"label": value}
        if not isinstance(value, dict):
            return value
        result = dict(value)
        result.setdefault("label", result.pop("title", result.pop("name", "Unlabelled risk")))
        known = {"label", "description", "impact", "mitigants", "metrics"}
        additional = {key: item for key, item in result.items() if key not in known}
        if additional:
            result["metrics"] = {**additional, **result.get("metrics", {})}
        return result


class GuidanceItem(StructuredModel):
    topic: str
    detail: str | None = None

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_string(cls, value: Any) -> Any:
        return {"topic": value} if isinstance(value, str) else value


class ManagementCommentary(StructuredModel):
    narrative: str | None = None
    guidance: list[GuidanceItem] = Field(default_factory=list)
    initiatives: list[str] = Field(default_factory=list)
    metrics: dict[str, Scalar] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_string(cls, value: Any) -> Any:
        return {"narrative": value} if isinstance(value, str) else value


class PeriodValue(StructuredModel):
    period: str = "N/A"
    value: float | None = None


class FinancialRow(StructuredModel):
    label: str
    values: dict[str, Scalar] = Field(default_factory=dict)


class QuarterlyFinancial(StructuredModel):
    metric: str
    values: dict[str, Scalar] = Field(default_factory=dict)
    current: Scalar = None
    previous_year: Scalar = None
    yoy_growth: Scalar = None
    previous_quarter: Scalar = None
    qoq_growth: Scalar = None

    @model_validator(mode="before")
    @classmethod
    def accept_table_row(cls, value: Any) -> Any:
        if isinstance(value, dict) and "metric" not in value and "label" in value:
            result = dict(value)
            result["metric"] = result["label"]
            return result
        return value


class ReportData(StructuredModel):
    company_name: str
    sector: str | None = None
    report_date: str | None = None
    recommendation: str | None = None
    cmp: Scalar = None
    target_price: Scalar = None
    return_potential: Scalar = None
    summary: NarrativeSection | None = None
    investment_thesis: NarrativeSection | None = None
    key_highlights: list[Highlight] = Field(default_factory=list)
    outlook: NarrativeSection | None = None
    risk_factors: list[RiskFactor] = Field(default_factory=list)
    management_commentary: ManagementCommentary | None = None
    revenue_trend: list[PeriodValue] = Field(default_factory=list)
    ebitda_trend: list[PeriodValue] = Field(default_factory=list)
    pat_trend: list[PeriodValue] = Field(default_factory=list)
    quarterly_financials: list[QuarterlyFinancial] = Field(default_factory=list)
    valuation_metrics: list[FinancialRow] = Field(default_factory=list)
    profit_loss: list[FinancialRow] = Field(default_factory=list)
    balance_sheet: list[FinancialRow] = Field(default_factory=list)
    cash_flow: list[FinancialRow] = Field(default_factory=list)
    ratios: list[FinancialRow] = Field(default_factory=list)
    pending_sections: list[str] = Field(default_factory=list)

    @field_validator("revenue_trend", "ebitda_trend", "pat_trend", mode="before")
    @classmethod
    def expand_table_trends(cls, value: Any) -> Any:
        """Accept agent table rows while preserving every period as a chart point."""
        if not isinstance(value, list):
            return value
        expanded: list[Any] = []
        for item in value:
            if isinstance(item, dict) and isinstance(item.get("values"), dict):
                expanded.extend({"period": period, "value": number} for period, number in item["values"].items())
            else:
                expanded.append(item)
        return expanded

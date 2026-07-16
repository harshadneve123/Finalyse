"""Deterministic classification and section labelling for financial documents."""
from app.schemas.document_schema import DocumentType, StructuredDocument

_TYPE_HINTS: dict[DocumentType, tuple[str, ...]] = {
    DocumentType.RESEARCH_REPORT: ("target price", "recommendation", "investment thesis", "current market price"),
    DocumentType.INVESTOR_PRESENTATION: ("investor presentation", "investor day", "presentation"),
    DocumentType.QUARTERLY_RESULT: ("quarterly results", "quarter ended", "q1", "q2", "q3", "q4"),
    DocumentType.ANNUAL_REPORT: ("annual report", "annual accounts", "directors' report"),
    DocumentType.FINANCIAL_STATEMENT: ("balance sheet", "statement of profit", "cash flow statement"),
}
_SECTION_HINTS: dict[str, tuple[str, ...]] = {
    "company_overview": ("company overview", "about the company", "business overview"),
    "investment_highlights": ("investment highlights", "key highlights", "highlights"),
    "management_commentary": ("management commentary", "management discussion", "md&a"),
    "profit_loss": ("profit and loss", "statement of profit", "income statement"),
    "balance_sheet": ("balance sheet",), "cash_flow": ("cash flow",),
    "ratios": ("ratios", "return on equity", "return on assets"),
    "valuation": ("valuation", "target price", "price target"),
    "risk_factors": ("risk factors", "principal risks"), "guidance": ("guidance", "outlook"),
    "asset_quality": ("npa", "non-performing", "asset quality"),
    "capital": ("capital adequacy", "capital ratio"), "shareholding": ("shareholding",),
}


def classify_document(document: StructuredDocument) -> DocumentType:
    sample = document.text[:120_000].lower()
    scores = {kind: sum(sample.count(hint) for hint in hints) for kind, hints in _TYPE_HINTS.items()}
    kind, score = max(scores.items(), key=lambda item: item[1])
    return kind if score else DocumentType.UNKNOWN


def detect_sections(text: str, heading: str | None = None) -> tuple[str, ...]:
    haystack = f"{heading or ''}\n{text[:3000]}".lower()
    return tuple(name for name, hints in _SECTION_HINTS.items() if any(hint in haystack for hint in hints))

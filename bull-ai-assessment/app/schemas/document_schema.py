"""Structured representations used between document ingestion and extraction."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class DocumentType(StrEnum):
    RESEARCH_REPORT = "research_report"
    INVESTOR_PRESENTATION = "investor_presentation"
    QUARTERLY_RESULT = "quarterly_result"
    ANNUAL_REPORT = "annual_report"
    FINANCIAL_STATEMENT = "financial_statement"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class SourceTable:
    rows: list[list[str]]

    def as_text(self) -> str:
        return "\n".join(" | ".join(cell for cell in row) for row in self.rows if any(row))


@dataclass(frozen=True)
class DocumentPage:
    number: int
    text: str
    heading: str | None = None
    tables: list[SourceTable] = field(default_factory=list)
    image_count: int = 0


@dataclass(frozen=True)
class StructuredDocument:
    pages: list[DocumentPage]
    document_type: DocumentType = DocumentType.UNKNOWN

    @property
    def text(self) -> str:
        return "\n\n".join(page.text for page in self.pages)


@dataclass(frozen=True)
class DocumentChunk:
    content: str
    page_start: int
    page_end: int
    section_title: str | None
    document_type: DocumentType
    chunk_id: str
    sections: tuple[str, ...] = ()

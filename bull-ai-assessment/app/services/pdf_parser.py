"""Parse supported financial documents into pages, headings, and tables."""
from pathlib import Path
import logging
import pandas as pd
import pdfplumber
import fitz
from docx import Document

from app.services.ocr_service import extract_pdf_with_ocr
from app.schemas.document_schema import DocumentPage, SourceTable, StructuredDocument

logger = logging.getLogger(__name__)
SUPPORTED_EXTENSIONS = {".pdf", ".csv", ".xlsx", ".xls", ".txt", ".docx"}


class DocumentParseError(ValueError):
    """Raised for unsupported or unreadable uploads."""


def _frame_text(frame: pd.DataFrame, name: str) -> str:
    return f"\n--- {name} ---\n" + frame.fillna("").to_csv(index=False)


def _heading(page: fitz.Page) -> str | None:
    blocks = page.get_text("dict").get("blocks", [])
    candidates = []
    for block in blocks:
        for line in block.get("lines", []):
            text = "".join(span.get("text", "") for span in line.get("spans", [])).strip()
            if text and max((span.get("size", 0) for span in line.get("spans", [])), default=0) >= 12:
                candidates.append(text)
    return candidates[0] if candidates else None


def _parse_pdf(path: Path) -> StructuredDocument:
    document = fitz.open(path)
    raw_pages = [page.get_text("text").strip() for page in document]
    text = "\n".join(raw_pages).strip()
    if len(text.replace(" ", "")) < 80:
        logger.info("Low text density in %s; switching to OCR", path.name)
        return StructuredDocument([DocumentPage(1, extract_pdf_with_ocr(path))])
    with pdfplumber.open(path) as plumber:
        pages = []
        for number, page in enumerate(document, 1):
            tables = [SourceTable([[str(cell or "").strip() for cell in row] for row in table]) for table in plumber.pages[number - 1].extract_tables()]
            pages.append(DocumentPage(number, raw_pages[number - 1], _heading(page), tables, len(page.get_images(full=True))))
    return StructuredDocument(pages)


def _single_page(text: str) -> StructuredDocument:
    return StructuredDocument([DocumentPage(1, text.strip())])


def parse_structured_document(path: Path) -> StructuredDocument:
    """Return a structured document; no PDF is collapsed into a single LLM prompt."""
    extension = path.suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise DocumentParseError("Unsupported file type. Upload PDF, CSV, XLSX, XLS, TXT, or DOCX.")
    try:
        if extension == ".pdf":
            return _parse_pdf(path)
        if extension == ".csv":
            return _single_page(_frame_text(pd.read_csv(path), path.name))
        if extension in {".xlsx", ".xls"}:
            sheets = pd.read_excel(path, sheet_name=None)
            return StructuredDocument([DocumentPage(i, _frame_text(frame, sheet), sheet) for i, (sheet, frame) in enumerate(sheets.items(), 1)])
        if extension == ".txt":
            return _single_page(path.read_text(encoding="utf-8", errors="replace"))
        document = Document(path)
        paragraphs = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
        tables = [SourceTable([[cell.text for cell in row.cells] for row in table.rows]) for table in document.tables]
        return StructuredDocument([DocumentPage(1, "\n".join(paragraphs), tables=tables)])
    except Exception as exc:
        logger.exception("Parsing failed for %s", path.name)
        raise DocumentParseError("The uploaded file could not be read.") from exc


def parse_document(path: Path) -> str:
    """Backward-compatible normalized text accessor for older integrations."""
    return parse_structured_document(path).text

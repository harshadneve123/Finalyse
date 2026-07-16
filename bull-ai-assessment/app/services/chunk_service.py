"""Token-aware, page-preserving chunks for retrieval and LLM calls."""
from __future__ import annotations

import re
from app.config import settings
from app.schemas.document_schema import DocumentChunk, StructuredDocument
from app.services.document_classifier import detect_sections


def count_tokens(text: str) -> int:
    """Use a local tokenizer when available; fall back to a conservative estimate."""
    try:
        import tiktoken
        return len(tiktoken.get_encoding(settings.TOKENIZER_ENCODING).encode(text))
    except Exception:
        return len(re.findall(r"\w+|[^\w\s]", text))


def _page_content(page) -> str:
    table_text = "\n\n".join(f"TABLE:\n{table.as_text()}" for table in page.tables if table.rows)
    heading = f"Heading: {page.heading}\n" if page.heading else ""
    return f"Page {page.number}\n{heading}{page.text}\n{table_text}".strip()


def chunk_document(document: StructuredDocument) -> list[DocumentChunk]:
    """Build chunks without splitting pages or tables; overlap by complete pages."""
    limit, overlap = settings.CHUNK_SIZE_TOKENS, settings.CHUNK_OVERLAP_TOKENS
    chunks: list[DocumentChunk] = []
    current: list[tuple[object, str]] = []
    current_tokens = 0
    for page in document.pages:
        content = _page_content(page)
        tokens = count_tokens(content)
        if current and current_tokens + tokens > limit:
            chunks.append(_build_chunk(current, document, f"chunk-{len(chunks) + 1:03d}"))
            retained: list[tuple[object, str]] = []
            retained_tokens = 0
            for item in reversed(current):
                item_tokens = count_tokens(item[1])
                if retained and retained_tokens + item_tokens > overlap:
                    break
                retained.insert(0, item)
                retained_tokens += item_tokens
            current, current_tokens = retained, retained_tokens
        current.append((page, content))
        current_tokens += tokens
    if current:
        chunks.append(_build_chunk(current, document, f"chunk-{len(chunks) + 1:03d}"))
    return chunks


def _build_chunk(items: list[tuple[object, str]], document: StructuredDocument, chunk_id: str) -> DocumentChunk:
    pages = [item[0] for item in items]
    content = "\n\n".join(item[1] for item in items)
    heading = next((page.heading for page in pages if page.heading), None)
    return DocumentChunk(content, pages[0].number, pages[-1].number, heading, document.document_type, chunk_id, detect_sections(content, heading))

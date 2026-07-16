"""Retrieval-augmented, specialist extraction orchestration for Groq."""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any

from langchain_groq import ChatGroq

from app.config import settings
from app.schemas.document_schema import StructuredDocument
from app.schemas.report_schema import ReportData
from app.services.chunk_service import chunk_document
from app.services.document_classifier import classify_document
from app.services.retrieval_service import build_index
from app.services.debug_service import DebugRun

logger = logging.getLogger(__name__)


class LLMExtractionError(RuntimeError):
    """Raised when no usable structured report can be produced."""


@dataclass(frozen=True)
class ExtractionAgent:
    name: str
    query: str
    fields: tuple[str, ...]
    excluded_types: tuple[str, ...] = ()


AGENTS = (
    ExtractionAgent("company_profile", "company name sector report date company overview", ("sector", "report_date")),
    ExtractionAgent("financial_statements", "quarter highlights revenue EBITDA PAT cash PAT profit loss balance sheet cash flow financial performance", ("profit_loss", "balance_sheet", "cash_flow", "quarterly_financials", "revenue_trend", "ebitda_trend", "pat_trend")),
    ExtractionAgent("key_ratios", "financial ratios margins leverage debt coverage asset quality NPA", ("ratios",)),
    ExtractionAgent("risk_analysis", "risk factors risks challenges", ("risk_factors",)),
    ExtractionAgent("management_commentary", "strategic updates capacity expansion projects management commentary guidance future plans", ("management_commentary",)),
    ExtractionAgent("investment_highlights", "company highlights quarterly highlights key highlights strategic updates catalysts growth drivers", ("key_highlights",)),
    ExtractionAgent("valuation", "valuation multiples fair value target price", ("valuation_metrics", "target_price", "return_potential"), ("investor_presentation",)),
    ExtractionAgent("recommendation", "recommendation rating current market price CMP target price", ("recommendation", "cmp"), ("investor_presentation", "annual_report", "financial_statement")),
)
SUMMARY_AGENT = ExtractionAgent("business_summary", "", ("summary", "investment_thesis", "outlook"))


def _llm() -> ChatGroq:
    return ChatGroq(model=settings.GROQ_MODEL, api_key=settings.GROQ_API_KEY, timeout=settings.LLM_TIMEOUT_SECONDS,
                    temperature=settings.LLM_TEMPERATURE, max_tokens=settings.AGENT_MAX_COMPLETION_TOKENS,
                    max_retries=settings.LLM_MAX_RETRIES, model_kwargs={"top_p": settings.LLM_TOP_P})


def _parse_json(content: str) -> dict[str, Any]:
    cleaned = content.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    candidate = match.group() if match else cleaned
    if not candidate.startswith("{"):
        raise ValueError("Model response did not contain a JSON object")
    try:
        value = json.loads(candidate)
    except json.JSONDecodeError:
        value = _salvage_complete_fields(cleaned)
        if not value:
            raise
    if not isinstance(value, dict):
        raise ValueError("Model response must be a JSON object")
    return value


def _salvage_complete_fields(payload: str) -> dict[str, Any]:
    """Recover complete top-level JSON fields when generation ends mid-response.

    This deliberately never invents or repairs values: it retains only syntactically
    complete fields emitted before a truncated trailing field.
    """
    recovered: dict[str, Any] = {}
    decoder, position = json.JSONDecoder(), payload.find("{") + 1
    while position > 0 and position < len(payload):
        while position < len(payload) and payload[position] in " \t\r\n,":
            position += 1
        try:
            key, position = decoder.raw_decode(payload, position)
            if not isinstance(key, str):
                break
            while position < len(payload) and payload[position].isspace():
                position += 1
            if position >= len(payload) or payload[position] != ":":
                break
            position += 1
            while position < len(payload) and payload[position].isspace():
                position += 1
            value, position = decoder.raw_decode(payload, position)
        except json.JSONDecodeError:
            break
        recovered[key] = value
    return recovered


def _prompt(agent: ExtractionAgent, company_name: str, document_type: str, chunks: list) -> str:
    evidence = "\n\n---\n\n".join(
        f"Pages {chunk.page_start}-{chunk.page_end}; section: {chunk.section_title or 'unknown'}\n{chunk.content}"
        for chunk in chunks
    )
    fields = ", ".join(agent.fields)
    structures = {
        "business_summary": "summary, investment_thesis, and outlook: {\"narrative\": string|null, \"points\": [string]}",
        "risk_analysis": "risk_factors: [{\"label\": string, \"description\": string|null, \"impact\": string|null, \"mitigants\": [string], \"metrics\": {key: scalar}}]",
        "management_commentary": "management_commentary: {\"narrative\": string|null, \"guidance\": [{\"topic\": string, \"detail\": string|null}], \"initiatives\": [string], \"metrics\": {key: scalar}}",
        "investment_highlights": "key_highlights: [{\"title\": string, \"detail\": string|null}]",
    }.get(agent.name, "financial tables: [{\"label\": string, \"values\": {period: number|string|null}}]")
    return f"""You are the {agent.name} specialist in a financial-report extraction pipeline.
Extract only facts explicitly present in the evidence. Do not infer, calculate, or use outside knowledge.
Document type: {document_type}. Company supplied by user: {company_name}.
Return one valid JSON object containing only these keys: {fields}.
Use null for every unavailable scalar, [] for every unavailable list, and preserve table periods as keys.
Required JSON shape: {structures}
Evidence:\n{evidence}"""


def _is_empty(value: Any) -> bool:
    return value is None or value == [] or value == {} or (isinstance(value, str) and value.strip().lower() in {"", "n/a", "na", "not disclosed", "not available"})


def _merge_value(existing: Any, incoming: Any) -> Any:
    """Recursively merge source-backed dictionaries and de-duplicate lists."""
    if _is_empty(existing):
        return incoming
    if _is_empty(incoming):
        return existing
    if isinstance(existing, dict) and isinstance(incoming, dict):
        return {key: _merge_value(existing.get(key), value) if key in existing else value for key, value in {**existing, **incoming}.items()}
    if isinstance(existing, list) and isinstance(incoming, list):
        merged = list(existing)
        seen = {json.dumps(item, sort_keys=True, default=str) for item in merged}
        for item in incoming:
            key = json.dumps(item, sort_keys=True, default=str)
            if key not in seen:
                merged.append(item)
                seen.add(key)
        return merged
    return existing


def _merge(outputs: list[dict[str, Any]], company_name: str) -> ReportData:
    merged: dict[str, Any] = {"company_name": company_name}
    for output in outputs:
        for key, value in output.items():
            merged[key] = _merge_value(merged.get(key), value)
    return ReportData.model_validate(merged)


def _summary_prompt(company_name: str, extracted: dict[str, Any]) -> str:
    return f"""You are the summary specialist. Use only the structured extraction JSON below for {company_name}.
Do not invent figures or facts. Return JSON with exactly summary, investment_thesis, and outlook.
Each value must be {{"narrative": string|null, "points": [string]}}. Derive these sections from the available metrics,
highlights, management commentary, and risks; do not require matching source headings.
Structured extraction JSON:\n{json.dumps(extracted, default=str)}"""


def extract_report_data(company_name: str, document: StructuredDocument) -> ReportData:
    """Retrieve small relevant chunks for each specialist and merge validated JSON."""
    if not settings.GROQ_API_KEY:
        raise LLMExtractionError("GROQ_API_KEY is not configured. Add it to .env and try again.")
    debug = DebugRun()
    debug.write("01_parsed_document.json", {
        "page_count": len(document.pages),
        "paragraph_count": sum(len([line for line in page.text.splitlines() if line.strip()]) for page in document.pages),
        "table_count": sum(len(page.tables) for page in document.pages),
        "heading_count": sum(page.heading is not None for page in document.pages),
        "image_count": sum(page.image_count for page in document.pages),
        "pages": document.pages,
    })
    document_type = classify_document(document)
    document = StructuredDocument(document.pages, document_type)
    parse_started = time.perf_counter()
    chunks = chunk_document(document)
    if not chunks:
        raise LLMExtractionError("No extractable document chunks were produced.")
    index = build_index(chunks)
    debug.write("02_chunks.json", [{
        "chunk_id": chunk.chunk_id, "page_start": chunk.page_start, "page_end": chunk.page_end,
        "section_title": chunk.section_title, "sections": chunk.sections, "content": chunk.content,
    } for chunk in chunks])
    debug.write("03_embeddings.json", {
        "embedding_dimensions": settings.EMBEDDING_DIMENSIONS,
        "chunk_count": len(chunks),
        "cache_key": "in_memory_hashed_embeddings",
    })
    logger.info("event=chunking document_type=%s chunk_count=%d elapsed_ms=%d", document_type, len(chunks), (time.perf_counter() - parse_started) * 1000)
    outputs: list[dict[str, Any]] = []
    retrieved: dict[str, Any] = {}
    llm = _llm()
    for agent in AGENTS:
        if document_type in agent.excluded_types:
            continue
        started = time.perf_counter()
        scored_evidence = index.search_with_scores(agent.query, settings.RETRIEVAL_CHUNKS_PER_AGENT)
        evidence = [chunk for chunk, _ in scored_evidence]
        retrieved[agent.name] = {
            "query": agent.query,
            "chunks": [{"chunk_id": chunk.chunk_id, "score": score, "page_start": chunk.page_start, "page_end": chunk.page_end, "section_title": chunk.section_title, "sections": chunk.sections} for chunk, score in scored_evidence],
        }
        try:
            response = llm.invoke(_prompt(agent, company_name, document_type, evidence))
            if not isinstance(response.content, str):
                raise TypeError("Groq returned non-text content")
            debug.agent(agent.name, {"raw_response": response.content})
            parsed = _parse_json(response.content)
            outputs.append(parsed)
            debug.agent(agent.name, {"raw_response": response.content, "parsed_output": parsed})
            logger.info("event=agent_extraction agent=%s chunks=%d elapsed_ms=%d", agent.name, len(evidence), (time.perf_counter() - started) * 1000)
        except Exception as exc:
            debug.write(f"05_agent_outputs/agent_{agent.name}_error.json", {"error": str(exc)})
            logger.warning("event=agent_failure agent=%s error=%s", agent.name, exc)
    try:
        extracted = _merge(outputs, company_name).model_dump(mode="json", exclude={"summary", "investment_thesis", "outlook"})
        summary_started = time.perf_counter()
        response = llm.invoke(_summary_prompt(company_name, extracted))
        if not isinstance(response.content, str):
            raise TypeError("Groq returned non-text content")
        debug.agent(SUMMARY_AGENT.name, {"raw_response": response.content})
        summary_output = _parse_json(response.content)
        outputs.append(summary_output)
        debug.agent(SUMMARY_AGENT.name, {"raw_response": response.content, "parsed_output": summary_output})
        retrieved[SUMMARY_AGENT.name] = {"query": "synthesize from extracted facts", "chunks": []}
        logger.info("event=agent_extraction agent=%s chunks=0 elapsed_ms=%d", SUMMARY_AGENT.name, (time.perf_counter() - summary_started) * 1000)
    except Exception as exc:
        debug.write("05_agent_outputs/agent_business_summary_error.json", {"error": str(exc)})
        logger.warning("event=agent_failure agent=%s error=%s", SUMMARY_AGENT.name, exc)
    debug.write("04_retrieved_chunks.json", retrieved)
    debug.write("06_merged_output.json", {"company_name": company_name, "outputs": outputs})
    try:
        final = _merge(outputs, company_name)
        debug.write("07_final_reportdata.json", final)
        logger.info("event=debug_artifacts path=%s", debug.path)
        return final
    except Exception as exc:
        debug.write("07_final_reportdata.json", {"validation_error": str(exc), "outputs": outputs})
        logger.exception("event=validation_failure error=%s", exc)
        raise LLMExtractionError("AI extraction returned invalid structured data.") from exc

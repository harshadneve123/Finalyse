"""Retrieval-augmented, specialist extraction orchestration for Groq."""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from langchain_groq import ChatGroq

from app.config import settings
from app.schemas.document_schema import StructuredDocument
from app.schemas.report_schema import ReportData
from app.services.chunk_service import chunk_document
from app.services.document_classifier import classify_document
from app.services.retrieval_service import build_index
from app.services.debug_service import DebugRun
from app.services.python_extractor import extract_python_data, clean_numeric

logger = logging.getLogger(__name__)


class LLMExtractionError(RuntimeError):
    """Raised when no usable structured report can be produced."""


def _llm() -> ChatGroq:
    return ChatGroq(
        model=settings.GROQ_MODEL,
        api_key=settings.GROQ_API_KEY,
        timeout=settings.LLM_TIMEOUT_SECONDS,
        temperature=settings.LLM_TEMPERATURE,
        max_tokens=settings.AGENT_MAX_COMPLETION_TOKENS,
        max_retries=settings.LLM_MAX_RETRIES,
        model_kwargs={"top_p": settings.LLM_TOP_P}
    )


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
    """Recover complete top-level JSON fields when generation ends mid-response."""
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


def _qualitative_prompt(company_name: str, document_type: str, chunks: list, missing_metadata: list[str]) -> str:
    evidence = "\n\n---\n\n".join(
        f"Pages {chunk.page_start}-{chunk.page_end}; section: {chunk.section_title or 'unknown'}\n{chunk.content}"
        for chunk in chunks
    )
    
    meta_desc = ""
    meta_shape = ""
    if missing_metadata:
        meta_desc = "\nAlso extract the following metadata fields if they are explicitly present:\n"
        for field in missing_metadata:
            meta_desc += f"- {field}\n"
        meta_shape = ", ".join(f'"{f}": scalar|null' for f in missing_metadata) + ", "
        
    return f"""You are a financial-report qualitative extraction specialist.
Extract only facts explicitly present in the evidence. Do not infer, calculate, or use outside knowledge.
Document type: {document_type}. Company: {company_name}.
Return one valid JSON object containing exactly these keys: {", ".join(missing_metadata + ["key_highlights", "management_commentary", "risk_factors"])}.

Required JSON shape:
{{
    {meta_shape}
    "key_highlights": [
        {{"title": string, "detail": string|null}}
    ],
    "management_commentary": {{
        "narrative": string|null,
        "guidance": [
            {{"topic": string, "detail": string|null}}
        ],
        "initiatives": [string],
        "metrics": {{key: scalar}}
    }},
    "risk_factors": [
        {{"label": string, "description": string|null, "impact": string|null, "mitigants": [string], "metrics": {{key: scalar}}}}
    ]
}}

Use null for every unavailable scalar, and [] for every unavailable list.
{meta_desc}
Evidence:
{evidence}"""


def _summary_prompt(company_name: str, extracted: dict[str, Any]) -> str:
    return f"""You are the summary specialist. Use only the structured extraction JSON below for {company_name}.
Do not invent figures or facts. Return JSON with exactly summary, investment_thesis, and outlook.
Each value must be {{"narrative": string|null, "points": [string]}}. Derive these sections from the available metrics,
highlights, management commentary, and risks; do not require matching source headings.

Structured extraction JSON:
{json.dumps(extracted, default=str)}"""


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


def extract_report_data(company_name: str, document: StructuredDocument) -> ReportData:
    """Run Python-based table extraction, retrieve qualitative chunks, call Groq LLM, and merge results."""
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
    
    # 1. Run Python extraction
    python_start = time.perf_counter()
    python_data = extract_python_data(company_name, document)
    logger.info("event=python_extraction elapsed_ms=%d", (time.perf_counter() - python_start) * 1000)
    
    # 2. Chunking & Indexing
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
    
    outputs: list[dict[str, Any]] = [python_data]
    retrieved: dict[str, Any] = {}
    llm = _llm()
    
    # 3. Retrieve chunks for Qualitative Extraction Agent
    # Query multiple terms to collect a set of unique relevant chunks
    unique_chunks = {}
    queries = ["highlights", "risk factors", "management commentary"]
    
    for query in queries:
        scored_evidence = index.search_with_scores(query, settings.RETRIEVAL_CHUNKS_PER_AGENT)
        for chunk, score in scored_evidence:
            if chunk.chunk_id not in unique_chunks:
                unique_chunks[chunk.chunk_id] = (chunk, score)
                
    # Sort chunks by page number for natural reading flow
    sorted_scored_evidence = sorted(unique_chunks.values(), key=lambda x: x[0].page_start)
    evidence = [chunk for chunk, _ in sorted_scored_evidence]
    
    retrieved["qualitative_extraction"] = {
        "queries": queries,
        "chunks": [{"chunk_id": chunk.chunk_id, "score": score, "page_start": chunk.page_start, "page_end": chunk.page_end, "section_title": chunk.section_title, "sections": chunk.sections} for chunk, score in sorted_scored_evidence],
    }
    
    # Check for missing metadata fields
    missing_metadata = []
    if not python_data.get("sector"):
        missing_metadata.append("sector")
    if not python_data.get("report_date"):
        missing_metadata.append("report_date")
    if python_data.get("cmp") is None:
        missing_metadata.append("cmp")
    if python_data.get("target_price") is None:
        missing_metadata.append("target_price")
    if not python_data.get("recommendation"):
        missing_metadata.append("recommendation")
        
    # Call Qualitative Agent
    qual_started = time.perf_counter()
    try:
        prompt_text = _qualitative_prompt(company_name, document_type, evidence, missing_metadata)
        response = llm.invoke(prompt_text)
        if not isinstance(response.content, str):
            raise TypeError("Groq returned non-text content")
        
        parsed = _parse_json(response.content)
        
        # Clean any potentially returned numeric values from LLM (like cmp or target_price)
        for k in ["cmp", "target_price"]:
            if k in parsed:
                parsed[k] = clean_numeric(parsed[k])
                
        outputs.append(parsed)
        debug.agent("qualitative_extraction", {"raw_response": response.content, "parsed_output": parsed})
        logger.info("event=agent_extraction agent=qualitative_extraction chunks=%d elapsed_ms=%d", len(evidence), (time.perf_counter() - qual_started) * 1000)
    except Exception as exc:
        debug.write("05_agent_outputs/agent_qualitative_extraction_error.json", {"error": str(exc)})
        logger.warning("event=agent_failure agent=qualitative_extraction error=%s", exc)
        
    # 4. Call Summary / Synthesis Agent
    try:
        # Merge currently extracted data to feed into Summary agent
        extracted = _merge(outputs, company_name).model_dump(mode="json", exclude={"summary", "investment_thesis", "outlook"})
        summary_started = time.perf_counter()
        
        response = llm.invoke(_summary_prompt(company_name, extracted))
        if not isinstance(response.content, str):
            raise TypeError("Groq returned non-text content")
            
        summary_output = _parse_json(response.content)
        outputs.append(summary_output)
        debug.agent("business_summary", {"raw_response": response.content, "parsed_output": summary_output})
        retrieved["business_summary"] = {"query": "synthesize from extracted facts", "chunks": []}
        logger.info("event=agent_extraction agent=business_summary chunks=0 elapsed_ms=%d", (time.perf_counter() - summary_started) * 1000)
    except Exception as exc:
        debug.write("05_agent_outputs/agent_business_summary_error.json", {"error": str(exc)})
        logger.warning("event=agent_failure agent=business_summary error=%s", exc)
        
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

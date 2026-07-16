# Bull AI Financial Research Report Generator

FastAPI service that turns financial PDFs, statements, presentations, spreadsheets, and documents into a sourced, analyst-style research PDF. It is designed for long documents: no full upload is sent to an LLM.

## Architecture

```text
Upload → structured parsing (pages/headings/tables) → document classification
       → token-aware page chunks → cached embeddings / retrieval
       → specialist extraction agents → JSON merge + Pydantic validation
       → charts → HTML → PDF
```

PDF pages are read with PyMuPDF and tables with pdfplumber. Low-text PDFs use the existing OCR fallback. Chunks retain page boundaries, headings, tables, document type, and detected sections. A local hashed embedding index uses FAISS when available (with a NumPy fallback); cached indices avoid rebuilding embeddings for duplicate content. Every extraction specialist receives only its most relevant chunk, not the full document.

## Supported document types

- Research report
- Investor presentation
- Quarterly result
- Annual report
- Financial statement
- Unknown

The classifier controls which specialist runs. For example, recommendation and target-price agents do not run for investor presentations, so those fields remain `null` rather than being inferred.

## Extraction agents

Company profile, business summary, financial statements, key ratios, risk analysis, management commentary, investment highlights, valuation, and recommendation each use a focused prompt and retrieved evidence. Agents return JSON only; unavailable values must be `null` (or `[]` for lists). The merge keeps populated values and de-duplicates lists before Pydantic validates the final report.

## Installation

Python 3.12+ is recommended.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Create `.env`:

```dotenv
GROQ_API_KEY=your_key
GROQ_MODEL=llama-3.3-70b-versatile
CHUNK_SIZE_TOKENS=700
CHUNK_OVERLAP_TOKENS=70
RETRIEVAL_CHUNKS_PER_AGENT=1
AGENT_MAX_COMPLETION_TOKENS=350
LLM_TIMEOUT_SECONDS=90
LLM_MAX_RETRIES=2
```

`CHUNK_SIZE_TOKENS`, `CHUNK_OVERLAP_TOKENS`, embedding dimensions, tokenizer, model, temperature, top-p, timeout, and retries are configurable in `app/config.py` or the environment. Defaults are deliberately conservative for Groq’s on-demand TPM limit.

## Run

```powershell
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000` or send:

```powershell
curl.exe -X POST http://127.0.0.1:8000/report/generate -F "company_name=Example Ltd" -F "document=@annual-report.pdf" --output report.pdf
```

The route returns a PDF attachment. Invalid uploads return JSON errors such as `422` for unreadable files and `502` for unavailable LLM extraction.

## Folder structure

```text
app/
  routers/              FastAPI endpoints
  schemas/              report and structured-document contracts
  services/             parsing, chunking, retrieval, extraction, charts, PDF
  templates/            UI and PDF HTML templates
  static/               browser assets
```

## Operations and troubleshooting

Structured logs record chunking, agent latency, failures, and validation failures. Each generation also creates `debug_runs/<timestamp>/` containing parsed pages/tables, chunks, embedding metadata, retrieved chunk IDs with scores, raw and parsed agent outputs, merged JSON, and final validated `ReportData`. This makes it possible to locate any lost value stage by stage; see [DEBUG_REPORT.md](DEBUG_REPORT.md) for the JSW Energy regression analysis. For scanned files, install PaddleOCR dependencies. On Windows, WeasyPrint requires Pango/GLib (MSYS2 `mingw-w64-x86_64-pango`). If FAISS is unavailable for the current platform, retrieval automatically uses the NumPy cosine-search fallback.

For low Groq TPM plans, reduce `CHUNK_SIZE_TOKENS` or `AGENT_MAX_COMPLETION_TOKENS`; do not increase a character slice. Future improvements include persistent vector storage, source citations in the PDF, and async job queues for very high-volume workloads.

## License

Add the license appropriate for your deployment before distribution.

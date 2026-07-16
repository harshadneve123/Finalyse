# Bull AI Financial Research Report Generator

An AI-powered Financial Research Report Generator optimized to produce professional, data-driven analyst reports. It extracts structured information (such as financial tables and metadata) and synthesizes qualitative commentary from PDFs, investor presentations, quarterly/annual results, and financial spreadsheets.

Designed specifically to operate reliably on the **Groq Free Tier** (100,000 daily token limit), this system uses a hybrid Python-extraction and LLM-synthesis approach to achieve maximum efficiency and accuracy.

---

## Project Overview

The Bull AI Research Report Generator takes a financial document (e.g. PDF) as input and outputs a professional, publication-quality research report PDF containing:
- Executive Summary, Business Overview, and Investment Thesis.
- Quarterly Highlights and Growth Drivers.
- High-fidelity Financial Tables (Profit & Loss, Balance Sheet, Cash Flow, and Key Ratios).
- Interactive Financial Charts (Revenue, EBITDA, and PAT trends).
- Comprehensive Risk Factors and Mitigants.

---

## Architecture & Data Flow

```text
Upload File
    ↓
PDF Page Parsing & OCR (fitz + pdfplumber)
    ↓
Python Extraction (python_extractor.py)
   ├── Metadata (Sector, Date, CMP, Target Price, Rating)
   └── Financial Tables (P&L, Balance Sheet, Cash Flow, Ratios)
    ↓
Token-Aware Page Chunking & De-duplicated Retrieval
    ↓
Consolidated Qualitative Agent (1st LLM call)
   └── Highlights, Management Commentary, Risks, and missing metadata
    ↓
Summary & Synthesis Agent (2nd LLM call)
   └── Executive Summary, Investment Thesis, Future Outlook
    ↓
Recursive JSON Merge & Pydantic Validation
    ↓
Chart Generation (matplotlib) & HTML/PDF Rendering (WeasyPrint)
```

---

## Folder Structure

```text
bull-ai-assessment/
│
├── app/
│   ├── routers/          # FastAPI report endpoint router
│   ├── schemas/          # Pydantic models for Document and Report schemas
│   ├── services/         # Core processing logic
│   │   ├── python_extractor.py  # Deterministic table and metadata extraction
│   │   ├── llm_service.py       # LLM qualitative extraction & synthesis pipeline
│   │   ├── pdf_parser.py        # PDF text and table reader (PyMuPDF + pdfplumber)
│   │   ├── pdf_generator.py     # WeasyPrint PDF report renderer
│   │   ├── chart_service.py     # Matplotlib trend charts generator
│   │   ├── chunk_service.py     # Token-aware text chunking
│   │   ├── retrieval_service.py # In-memory hashed similarity index
│   │   └── debug_service.py     # Diagnostics run logger
│   │
│   ├── templates/        # Jinja2 HTML templates for PDF rendering
│   ├── static/           # UI static assets
│   └── config.py         # Application and token budget configuration
│
├── tests/                # Unit and integration tests
├── debug_runs/           # Diagnostic artifacts directory
└── README.md             # Project documentation
```

---

## Installation

### Prerequisites
- Python 3.12+
- MSYS2 (For Windows WeasyPrint dependencies like Pango/GLib)
  ```powershell
  # Run in MSYS2 terminal
  pacman -S mingw-w64-x86_64-pango
  ```

### Steps
1. Clone the repository and navigate to the project directory.
2. Initialize virtual environment and install dependencies:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

---

## Environment Variables

Create a `.env` file in the project directory:

```dotenv
APP_NAME="Bull AI Research Report Generator"
GROQ_API_KEY="your_groq_api_key_here"
GROQ_MODEL="llama-3.3-70b-versatile"
CHUNK_SIZE_TOKENS=1800
CHUNK_OVERLAP_TOKENS=180
NUMBER_OF_RETRIEVED_CHUNKS=2
MAX_OUTPUT_TOKENS=500
LLM_TIMEOUT_SECONDS=90
LLM_MAX_RETRIES=2
DEBUG=true
```

---

## Running the Project

Start the FastAPI application:
```powershell
uvicorn app.main:app --reload
```

Use `curl` or Postman to request a report:
```powershell
curl.exe -X POST http://127.0.0.1:8000/report/generate -F "company_name=JSW Energy" -F "document=@jsw_presentation.pdf" --output report.pdf
```

---

## Deep Dive: Report Generation Flow

### 1. PDF Parsing
- Extracts text using PyMuPDF (`fitz`) and page tables using `pdfplumber`.
- Triggers PaddleOCR fallback if text density is too low (e.g. scanned documents).

### 2. Table Extraction & Newline Unmerging
- Scans parsed raw tables and scores columns to find the row label column (Particulars).
- Dynamically splits newline-merged columns and space-separated single-cell PAT/metrics to flat grids.
- Identifies current, previous year, and previous quarter values automatically.

### 3. Chunking & Retrieval
- Builds page-preserving chunks of `CHUNK_SIZE_TOKENS` (default 1,800).
- Uses a local hashed TF-IDF index to retrieve relevant sections for qualitative facts.

### 4. AI Pipeline (Consolidated 2-Agent Setup)
- **Qualitative Extraction Agent**: Fetches highlights, commentary, and risk factors in one request. Dynamically requests metadata fields (Sector, date, CMP, target price) if Python failed to find them.
- **Summary & Synthesis Agent**: Builds the Executive Summary, Outlook, and Investment Thesis using only the consolidated JSON extraction, ensuring no hallucination.

### 5. Merge Pipeline
- Merges Python-extracted data and LLM outputs recursively.
- Placeholders like `None`, `[]`, `{}`, or `"N/A"` are treated as empty, preventing them from overwriting populated values.

---

## Groq Free Tier & Token Optimization Strategy

To run on Groq’s free tier without hitting the 100k daily token limit or triggering HTTP 429 rate limit errors:
1. **Zero-LLM Financials**: Financial tables and simple metadata are processed 100% locally with Python, saving over 20k tokens per run and assuring perfect numeric accuracy.
2. **Dynamic Combined Agent**: Qualitative extraction is consolidated from 8 separate agent calls into a single agent, saving thousands of tokens in duplicated prompt instructions.
3. **No-Retrieval Synthesis**: The synthesis agent is fed only with the parsed JSON rather than full retrieved text chunks, minimizing context payload sizes.

---

## Troubleshooting

- **WeasyPrint Pango Error**: Ensure MSYS2 is installed and `mingw-w64-x86_64-pango` is in the system path or set in WeasyPrint DLL locations.
- **Rate Limit Exceeded (HTTP 429)**: The consolidated agent structure reduces calls to 2 requests. If you still encounter limits, adjust `CHUNK_SIZE_TOKENS` or increase delay between consecutive report runs.
- **Missing Sections (N/A)**: Inspect the latest subfolder under `debug_runs/` to trace parsed tables and text from your PDF.

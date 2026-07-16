"""Report-generation endpoints."""
from pathlib import Path
from uuid import uuid4
import logging
from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse

from app.config import settings
from app.services.chart_service import generate_charts
from app.services.llm_service import LLMExtractionError, extract_report_data
from app.services.pdf_generator import PDFGenerationError, generate_pdf
from app.services.pdf_parser import DocumentParseError, SUPPORTED_EXTENSIONS, parse_structured_document
from app.utils.helpers import safe_download_name

router = APIRouter(prefix="/report", tags=["Report"])
logger = logging.getLogger(__name__)


@router.post("/generate")
async def generate_report(company_name: str = Form(..., min_length=1, max_length=120), document: UploadFile = File(...)):
    """Save, parse, extract, chart, and return a generated research-report PDF."""
    suffix = Path(document.filename or "").suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="Unsupported file type. Upload PDF, CSV, XLSX, XLS, TXT, or DOCX.")
    content = await document.read()
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(content) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File exceeds the {settings.MAX_UPLOAD_MB} MB limit.")
    upload_path = settings.UPLOAD_DIR / f"{uuid4().hex}{suffix}"
    try:
        upload_path.write_bytes(content)
        document_data = parse_structured_document(upload_path)
        if not document_data.text.strip():
            raise DocumentParseError("No readable content was found in the uploaded document.")
        data = extract_report_data(company_name.strip(), document_data)
        charts = generate_charts(data)
        pdf_path = generate_pdf(data, charts)
        return FileResponse(pdf_path, media_type="application/pdf", filename=f"{safe_download_name(data.company_name)}-research-report.pdf")
    except DocumentParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LLMExtractionError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except PDFGenerationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Unexpected report generation failure")
        raise HTTPException(status_code=500, detail="Could not generate the report. Please try again.") from exc
    finally:
        upload_path.unlink(missing_ok=True)

"""OCR support for image-only PDF documents."""
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class OCRFailure(RuntimeError):
    """Raised when a scanned document cannot be read by OCR."""


def extract_pdf_with_ocr(pdf_path: Path) -> str:
    """Render each PDF page and extract text with PaddleOCR on demand."""
    try:
        import fitz
        from paddleocr import PaddleOCR
    except ImportError as exc:
        raise OCRFailure("PaddleOCR is not installed or could not be initialized.") from exc
    try:
        ocr = PaddleOCR(use_angle_cls=True, lang="en")
        document = fitz.open(pdf_path)
        pages: list[str] = []
        for page in document:
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            image = pixmap.tobytes("png")
            result = ocr.predict(image) if hasattr(ocr, "predict") else ocr.ocr(image, cls=True)
            lines = []
            for item in result:
                if isinstance(item, dict):
                    lines.extend(str(value) for value in item.get("rec_texts", []))
                elif isinstance(item, list):
                    lines.extend(str(entry[1][0]) for entry in item if len(entry) > 1)
            pages.append("\n".join(lines))
        text = "\n\n".join(pages).strip()
        if not text:
            raise OCRFailure("OCR completed but no readable text was found.")
        return text
    except OCRFailure:
        raise
    except Exception as exc:
        logger.exception("OCR failed for %s", pdf_path.name)
        raise OCRFailure("Could not OCR the scanned PDF.") from exc

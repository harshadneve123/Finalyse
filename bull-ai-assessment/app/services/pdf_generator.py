"""Jinja2 and WeasyPrint report generation."""
from pathlib import Path
import os
from uuid import uuid4
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.config import settings
from app.schemas.report_schema import ReportData


class PDFGenerationError(RuntimeError):
    """Raised when WeasyPrint or its native rendering libraries are unavailable."""


def _weasyprint_html():
    """Load WeasyPrint after exposing a standard MSYS2 Pango location on Windows."""
    if os.name == "nt" and not os.environ.get("WEASYPRINT_DLL_DIRECTORIES"):
        for directory in (Path("C:/msys64/mingw64/bin"), Path("C:/msys64/ucrt64/bin")):
            if directory.is_dir():
                os.environ["WEASYPRINT_DLL_DIRECTORIES"] = str(directory)
                break
    try:
        from weasyprint import HTML
        return HTML
    except OSError as exc:
        raise PDFGenerationError(
            "WeasyPrint cannot find Pango/GLib. On Windows, install MSYS2 and run "
            "pacman -S mingw-w64-x86_64-pango in its shell, then restart the app."
        ) from exc


def generate_pdf(data: ReportData, charts: dict[str, str | None]) -> Path:
    """Render the reusable research template as a PDF and return its filesystem path."""
    environment = Environment(loader=FileSystemLoader(settings.TEMPLATE_DIR), autoescape=select_autoescape(["html", "xml"]))
    html = environment.get_template("report_template.html").render(report=data, charts=charts)
    filename = f"{data.company_name.lower().replace(' ', '-')[:50]}-{uuid4().hex[:8]}.pdf"
    output = settings.REPORT_DIR / filename
    _weasyprint_html()(string=html, base_url=str(settings.BASE_DIR)).write_pdf(output)
    return output

"""Internal report-generation domain objects."""
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class GeneratedReport:
    """A successfully produced report and the data artifacts behind it."""

    pdf_path: Path
    company_name: str

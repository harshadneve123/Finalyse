"""Small shared utility functions."""
import re


def safe_download_name(value: str) -> str:
    """Return a filesystem/download-safe report name without losing readability."""
    normalized = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip())
    return normalized.strip(".-")[:80] or "bull-ai-research-report"

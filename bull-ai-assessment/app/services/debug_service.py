"""Persist inspectable pipeline artifacts for each generated report."""
from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.config import settings


def _json_default(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, Path):
        return str(value)
    return str(value)


class DebugRun:
    """One report's immutable diagnostics directory."""
    def __init__(self) -> None:
        stamp = datetime.now().strftime("%Y%m%dT%H%M%S_%f")
        self.path = settings.DEBUG_RUN_DIR / stamp
        self.path.mkdir(parents=True, exist_ok=False)
        (self.path / "05_agent_outputs").mkdir()

    def write(self, name: str, payload: Any) -> None:
        (self.path / name).write_text(json.dumps(payload, indent=2, default=_json_default, ensure_ascii=False), encoding="utf-8")

    def agent(self, name: str, payload: Any) -> None:
        self.write(f"05_agent_outputs/agent_{name}.json", payload)

    def text(self, name: str, content: str) -> None:
        (self.path / name).write_text(content, encoding="utf-8")

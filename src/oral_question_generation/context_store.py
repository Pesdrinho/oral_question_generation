"""Persistência atômica dos contextos preparados antes da geração."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .models.generation_context import GenerationContext

DEFAULT_CONTEXTS_DIR = Path(os.getenv("API_CONTEXTS_DIR", ".contexts"))


class ContextStore:
    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or DEFAULT_CONTEXTS_DIR

    def _path(self, context_id: str) -> Path:
        safe_id = "".join(char for char in context_id if char.isalnum() or char in "-_")
        return self.directory / f"{safe_id}.json"

    def save(self, context: GenerationContext) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        destination = self._path(context.context_id)
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=self.directory, delete=False, suffix=".tmp"
        ) as temporary:
            json.dump(context.model_dump(mode="json"), temporary, ensure_ascii=False, indent=2)
            temporary_path = Path(temporary.name)
        temporary_path.replace(destination)

    def get(self, context_id: str) -> GenerationContext | None:
        path = self._path(context_id)
        if not path.exists():
            return None
        try:
            return GenerationContext.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None


context_store = ContextStore()

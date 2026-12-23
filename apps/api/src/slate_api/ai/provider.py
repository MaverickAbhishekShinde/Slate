from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Protocol


class AIResponse:
    def __init__(self, text: str, model: str, input_tokens: int = 0, output_tokens: int = 0) -> None:
        self.text = text
        self.model = model
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


class AIProvider(Protocol):
    model_name: str

    def is_configured(self) -> bool:
        ...

    def generate_json(self, system_prompt: str, user_payload: str) -> tuple[dict[str, Any], AIResponse]:
        ...


def parse_json_response(text: str) -> dict[str, Any]:
    """Safely parse JSON from model output, stripping optional markdown code fences."""
    cleaned = text.strip()
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fenced:
        cleaned = fenced.group(1).strip()
    return json.loads(cleaned)


class PromptLoader:
    def __init__(self, prompts_dir: Path) -> None:
        self.prompts_dir = prompts_dir

    def load(self, name: str) -> str:
        path = self.prompts_dir / f"{name}.md"
        if not path.exists():
            raise FileNotFoundError(f"Prompt file not found: {path}")
        return path.read_text(encoding="utf-8")

"""Versioned prompt loading with schema validation.

Prompts are data, not code: each agent's system prompt, instructions, allowed
tools, and decoding settings live in a JSON file that is validated at load
time. Versioning them separately from the code makes behaviour changes
reviewable and lets evaluation compare prompt versions.

User text is never interpolated into ``system_prompt``; it is passed as the
user turn, which keeps untrusted input out of privileged instructions.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

PROMPT_DIR = Path(__file__).resolve().parent


class PromptSpec(BaseModel):
    """Runtime wiring for one agent."""

    name: str
    version: str
    system_prompt: str = Field(min_length=1)
    instructions: list[str] = Field(default_factory=list)
    allowed_tools: list[str] = Field(default_factory=list)
    output_schema: str | None = None
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_output_tokens: int = Field(default=512, ge=1, le=8192)

    def system_text(self) -> str:
        """System prompt plus numbered instructions, as sent to the provider."""
        if not self.instructions:
            return self.system_prompt
        rules = "\n".join(f"{i}. {line}" for i, line in enumerate(self.instructions, 1))
        return f"{self.system_prompt}\n\nRules:\n{rules}"


class PromptLoadError(RuntimeError):
    """Raised when a prompt file is missing or malformed."""


@cache
def load_prompt(name: str) -> PromptSpec:
    """Load and validate ``<name>.json`` from this package."""
    if not name.isidentifier():
        raise PromptLoadError(f"Invalid prompt name: {name!r}")
    path = PROMPT_DIR / f"{name}.json"
    if not path.is_file():
        raise PromptLoadError(f"Prompt file not found: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PromptLoadError(f"Prompt {name} is not valid JSON: {exc}") from exc
    try:
        return PromptSpec.model_validate(payload)
    except ValidationError as exc:
        raise PromptLoadError(f"Prompt {name} failed validation: {exc}") from exc


def load_all() -> dict[str, PromptSpec]:
    """Load every prompt; call at startup to fail fast on a bad file."""
    return {path.stem: load_prompt(path.stem) for path in sorted(PROMPT_DIR.glob("*.json"))}

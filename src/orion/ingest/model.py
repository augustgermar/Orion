"""Provider-neutral model interface for extraction. No tools are ever offered to the model (SPEC §5.3)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class ModelRequest:
    system: str
    user: str
    params: dict = field(default_factory=lambda: {"temperature": 0})
    meta: dict = field(default_factory=dict)  # structured side-channel for replay/test extractors; live adapters ignore it


@dataclass(frozen=True)
class ModelResponse:
    text: str
    model: str
    model_version: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    seed: int | None = None


class Extractor(Protocol):
    def __call__(self, request: ModelRequest) -> ModelResponse: ...


class AnthropicExtractor:
    """Optional live adapter (lazy import; not exercised by CI). Sends no tools."""

    def __init__(self, model: str = "claude-sonnet-5-5", max_tokens: int = 8000):
        import anthropic  # noqa: PLC0415

        self._client = anthropic.Anthropic()
        self.model, self.max_tokens = model, max_tokens

    def __call__(self, request: ModelRequest) -> ModelResponse:
        r = self._client.messages.create(
            model=self.model, max_tokens=self.max_tokens, system=request.system,
            messages=[{"role": "user", "content": request.user}], temperature=request.params.get("temperature", 0))
        text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
        return ModelResponse(text=text, model=self.model, model_version=getattr(r, "model", self.model),
                             input_tokens=r.usage.input_tokens, output_tokens=r.usage.output_tokens)

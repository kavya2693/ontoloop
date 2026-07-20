"""Ollama client with per-call model selection and token accounting.

Deliberately thin. There is no framework here because the loop is the product;
wrapping a 30-line HTTP call in an abstraction layer would hide the one number
that matters, which is what each step actually cost in time and tokens.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass

import httpx

from ontoloop.config import settings


@dataclass(frozen=True)
class Completion:
    text: str
    model: str
    prompt_tokens: int
    output_tokens: int
    seconds: float

    @property
    def tokens_per_second(self) -> float:
        return self.output_tokens / self.seconds if self.seconds > 0 else 0.0


class OllamaError(RuntimeError):
    pass


def complete(prompt: str, model: str, *, json_mode: bool = True) -> Completion:
    payload: dict[str, object] = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {
            "num_gpu": settings.num_gpu,
            "temperature": settings.temperature,
            "seed": 0,
        },
    }
    if json_mode:
        payload["format"] = "json"

    started = time.perf_counter()
    try:
        response = httpx.post(
            f"{settings.ollama_host}/api/generate",
            json=payload,
            timeout=settings.request_timeout_s,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise OllamaError(f"{model}: {exc}") from exc

    body = response.json()
    return Completion(
        text=body.get("response", ""),
        model=model,
        prompt_tokens=int(body.get("prompt_eval_count", 0)),
        output_tokens=int(body.get("eval_count", 0)),
        seconds=time.perf_counter() - started,
    )


def parse_json(text: str) -> dict:
    """Ollama's JSON mode is reliable but not guaranteed; fall back to a brace scan."""
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise
        parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError(f"expected a JSON object, got {type(parsed).__name__}")
    return parsed


def health() -> list[str]:
    """Return installed model names, or raise if the daemon is not reachable."""
    try:
        response = httpx.get(f"{settings.ollama_host}/api/tags", timeout=5.0)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise OllamaError(
            f"cannot reach ollama at {settings.ollama_host}; start it with `ollama serve`"
        ) from exc
    return [model["name"] for model in response.json().get("models", [])]

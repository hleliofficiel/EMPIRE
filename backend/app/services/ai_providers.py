"""AI Provider Manager.

* Chooses a provider per task from the configured fallback chain.
* Switches providers when one fails or its circuit is open.
* Records tokens and cost for every call.
* Stops when the monthly AI budget is gone.
* Falls back to LiteLLM for models without a direct adapter (optional).

API keys are read from settings (environment) and never logged.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..logging_setup import get_logger
from ..models import AiUsage
from . import audit, finance

log = get_logger(__name__)

# USD per 1M tokens: (input, output)
PRICE_TABLE: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "claude-3-5-haiku-20241022": (0.80, 4.00),
    "claude-3-5-sonnet-20241022": (3.00, 15.00),
    "gemini-1.5-flash": (0.075, 0.30),
    "gemini-1.5-pro": (1.25, 5.00),
}

PROVIDER_BY_PREFIX = {
    "gpt": "openai",
    "o1": "openai",
    "o3": "openai",
    "claude": "anthropic",
    "gemini": "gemini",
}


def provider_for_model(model: str) -> str:
    for prefix, provider in PROVIDER_BY_PREFIX.items():
        if model.startswith(prefix):
            return provider
    return "litellm"


def estimate_cost_cents(model: str, prompt_tokens: int, completion_tokens: int) -> int:
    input_price, output_price = PRICE_TABLE.get(model, (1.0, 3.0))
    usd = (prompt_tokens / 1_000_000) * input_price + (completion_tokens / 1_000_000) * output_price
    return int(round(usd * 100))


@dataclass
class AIResult:
    ok: bool
    text: str = ""
    provider: str = ""
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_cents: int = 0
    error: str = ""

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "text": self.text,
            "provider": self.provider,
            "model": self.model,
            "cost_cents": self.cost_cents,
            "error": self.error,
        }


class ProviderManager:
    """Stateless manager; breaker state is kept in process memory."""

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self._open_until: dict[str, datetime] = {}

    # -- availability ------------------------------------------------------ #
    def configured_models(self, preferred: list[str] | None = None) -> list[str]:
        models = preferred or self.settings.fallback_models or [self.settings.ai_default_model]
        available = {
            "openai": bool(self.settings.openai_api_key),
            "anthropic": bool(self.settings.anthropic_api_key),
            "gemini": bool(self.settings.gemini_api_key),
        }
        result = []
        for model in models:
            provider = provider_for_model(model)
            if provider == "litellm":
                if any(available.values()):
                    result.append(model)
            elif available.get(provider):
                result.append(model)
        return result

    def _is_open(self, model: str) -> bool:
        until = self._open_until.get(model)
        return bool(until and until > datetime.now(timezone.utc))

    def _trip(self, model: str) -> None:
        self._open_until[model] = datetime.now(timezone.utc) + timedelta(minutes=5)

    # -- public API -------------------------------------------------------- #
    def complete(
        self,
        db: Session,
        *,
        agent_slug: str,
        task_kind: str,
        messages: list[dict],
        max_tokens: int = 800,
        temperature: float = 0.2,
        preferred_models: list[str] | None = None,
        force_json: bool = False,
    ) -> AIResult:
        if not self.settings.ai_enabled:
            return AIResult(ok=False, error="no AI provider configured")

        if finance.ai_budget_remaining_cents(db, self.settings) <= 0:
            audit.record(
                db,
                actor=agent_slug,
                action="ai.budget_exhausted",
                entity="ai_usage",
                data={"task_kind": task_kind},
            )
            return AIResult(ok=False, error="monthly AI budget exhausted")

        models = self.configured_models(preferred_models)
        if not models:
            return AIResult(ok=False, error="no configured model matches the provider keys")

        last_error = "all providers failed"
        for model in models:
            if self._is_open(model):
                last_error = f"{model} circuit open"
                continue
            provider = provider_for_model(model)
            try:
                if provider == "openai":
                    result = self._call_openai(model, messages, max_tokens, temperature, force_json)
                elif provider == "anthropic":
                    result = self._call_anthropic(model, messages, max_tokens, temperature)
                elif provider == "gemini":
                    result = self._call_gemini(model, messages, max_tokens, temperature)
                else:
                    result = self._call_litellm(model, messages, max_tokens, temperature)
            except Exception as exc:
                result = AIResult(ok=False, model=model, provider=provider, error=str(exc)[:300])

            cost = estimate_cost_cents(result.model or model, result.prompt_tokens, result.completion_tokens)
            if cost > int(self.settings.ai_max_cost_per_task_usd * 100):
                result = AIResult(
                    ok=False,
                    model=model,
                    provider=provider,
                    error=f"task cost {cost}c exceeds per-task cap",
                )
            usage = AiUsage(
                provider=result.provider or provider,
                model=result.model or model,
                agent_slug=agent_slug,
                task_kind=task_kind,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                cost_cents=cost if result.ok or result.prompt_tokens else 0,
                success=result.ok,
                error=result.error[:300],
            )
            db.add(usage)
            db.flush()
            if result.ok:
                return AIResult(
                    ok=True,
                    text=result.text,
                    provider=usage.provider,
                    model=usage.model,
                    prompt_tokens=result.prompt_tokens,
                    completion_tokens=result.completion_tokens,
                    cost_cents=usage.cost_cents,
                )
            last_error = result.error or "provider error"
            self._trip(model)
            log.warning(
                "ai provider failed, switching",
                extra={"extra_data": {"model": model, "error": last_error}},
            )
        return AIResult(ok=False, error=last_error)

    # -- adapters ---------------------------------------------------------- #
    def _call_openai(
        self, model, messages, max_tokens, temperature, force_json
    ) -> AIResult:
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if force_json:
            payload["response_format"] = {"type": "json_object"}
        response = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.settings.openai_api_key}"},
            json=payload,
            timeout=self.settings.ai_request_timeout_seconds,
        )
        if response.status_code >= 400:
            return AIResult(ok=False, model=model, provider="openai", error=f"HTTP {response.status_code}")
        data = response.json()
        usage = data.get("usage", {})
        return AIResult(
            ok=True,
            text=data["choices"][0]["message"]["content"] or "",
            provider="openai",
            model=data.get("model", model),
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
        )

    def _call_anthropic(self, model, messages, max_tokens, temperature) -> AIResult:
        system_parts = [m["content"] for m in messages if m.get("role") == "system"]
        chat = [m for m in messages if m.get("role") != "system"]
        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": chat,
        }
        if system_parts:
            payload["system"] = "\n".join(system_parts)
        response = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.settings.anthropic_api_key,
                "anthropic-version": "2023-06-01",
            },
            json=payload,
            timeout=self.settings.ai_request_timeout_seconds,
        )
        if response.status_code >= 400:
            return AIResult(ok=False, model=model, provider="anthropic", error=f"HTTP {response.status_code}")
        data = response.json()
        usage = data.get("usage", {})
        text = "".join(block.get("text", "") for block in data.get("content", []) if block.get("type") == "text")
        return AIResult(
            ok=True,
            text=text,
            provider="anthropic",
            model=data.get("model", model),
            prompt_tokens=int(usage.get("input_tokens", 0)),
            completion_tokens=int(usage.get("output_tokens", 0)),
        )

    def _call_gemini(self, model, messages, max_tokens, temperature) -> AIResult:
        contents = [
            {"role": "user" if m.get("role") == "user" else "model", "parts": [{"text": m["content"]}]}
            for m in messages
            if m.get("role") != "system"
        ]
        response = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            params={"key": self.settings.gemini_api_key},
            json={
                "contents": contents,
                "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperature},
            },
            timeout=self.settings.ai_request_timeout_seconds,
        )
        if response.status_code >= 400:
            return AIResult(ok=False, model=model, provider="gemini", error=f"HTTP {response.status_code}")
        data = response.json()
        usage = data.get("usageMetadata", {})
        candidates = data.get("candidates", [])
        text = ""
        if candidates:
            text = "".join(p.get("text", "") for p in candidates[0].get("content", {}).get("parts", []))
        return AIResult(
            ok=True,
            text=text,
            provider="gemini",
            model=model,
            prompt_tokens=int(usage.get("promptTokenCount", 0)),
            completion_tokens=int(usage.get("candidatesTokenCount", 0)),
        )

    def _call_litellm(self, model, messages, max_tokens, temperature) -> AIResult:
        try:
            from litellm import completion  # imported lazily so tests stay fast
        except ImportError:  # pragma: no cover - optional dependency
            return AIResult(ok=False, model=model, provider="litellm", error="litellm not installed")
        response = completion(
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            timeout=self.settings.ai_request_timeout_seconds,
        )
        usage = getattr(response, "usage", None)
        return AIResult(
            ok=True,
            text=response.choices[0].message.content or "",
            provider="litellm",
            model=model,
            prompt_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
            completion_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
        )


_manager: ProviderManager | None = None


def get_manager(settings: Settings | None = None) -> ProviderManager:
    global _manager
    if _manager is None:
        _manager = ProviderManager(settings)
    return _manager


def reset_manager() -> None:
    global _manager
    _manager = None

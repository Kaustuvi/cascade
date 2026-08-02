"""LLM provider abstraction for Cascade.

Supports OpenAI, Anthropic, and Ollama. Provider selection is driven by
environment variables (CASCADE_LLM_PROVIDER, CASCADE_LLM_MODEL,
CASCADE_LLM_API_KEY) via the ``from_env`` class method.

Requirements: 9.4, 9.5
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx


class LLMClient:
    """LLM provider abstraction supporting OpenAI, Anthropic, and Ollama."""

    PROVIDER_DEFAULTS: dict[str, str] = {
        "openai": "gpt-4o",
        "anthropic": "claude-sonnet-4-20250514",
        "ollama": "llama3.2",
        "gemini": "gemini-2.0-flash",
        "groq": "llama-3.3-70b-versatile",
    }

    def __init__(
        self,
        provider: str,
        model: str | None = None,
        api_key: str | None = None,
    ) -> None:
        self.provider = provider.lower()
        self.model = model or self.PROVIDER_DEFAULTS.get(self.provider, "gpt-4o")
        self.api_key = api_key
        self._validate_provider()

    # ------------------------------------------------------------------
    # Construction helpers
    # ------------------------------------------------------------------

    @classmethod
    def from_env(cls) -> "LLMClient | None":
        """Create an LLMClient from environment variables.

        Reads:
            CASCADE_LLM_PROVIDER  — ``openai``, ``anthropic``, or ``ollama``
            CASCADE_LLM_MODEL     — optional model override
            CASCADE_LLM_API_KEY   — optional API key (not needed for Ollama)

        Returns ``None`` when no provider is configured (triggers rule-based
        fallback in the ImpactAnalyzer).
        """
        provider = os.getenv("CASCADE_LLM_PROVIDER", "").strip().lower()
        if not provider:
            return None
        model = os.getenv("CASCADE_LLM_MODEL") or None
        api_key = os.getenv("CASCADE_LLM_API_KEY") or None
        return cls(provider=provider, model=model, api_key=api_key)

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def _validate_provider(self) -> None:
        if self.provider not in ("openai", "anthropic", "ollama", "gemini", "groq"):
            raise ValueError(
                f"Unsupported provider: {self.provider}. "
                "Use 'openai', 'anthropic', 'ollama', 'gemini', or 'groq'."
            )

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    async def analyze(self, prompt: str) -> dict[str, Any]:
        """Send *prompt* to the configured LLM and return a parsed JSON dict.

        The response content is expected to be a JSON object. Markdown code
        fences (```json … ```) are stripped automatically before parsing.
        """
        if self.provider == "openai":
            return await self._call_openai(prompt)
        elif self.provider == "anthropic":
            return await self._call_anthropic(prompt)
        elif self.provider == "ollama":
            return await self._call_ollama(prompt)
        elif self.provider == "gemini":
            return await self._call_gemini(prompt)
        elif self.provider == "groq":
            return await self._call_groq(prompt)
        # _validate_provider already raises for unknown values, but satisfy
        # type-checkers with an explicit return.
        return {}

    # ------------------------------------------------------------------
    # Provider-specific implementations
    # ------------------------------------------------------------------

    async def _call_openai(self, prompt: str) -> dict[str, Any]:
        """Call OpenAI Chat Completions API with JSON response format enforced."""
        import openai  # optional dependency — imported lazily

        client = openai.AsyncOpenAI(api_key=self.api_key)
        response = await client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.1,
        )
        return self._parse_json(response.choices[0].message.content)

    async def _call_anthropic(self, prompt: str) -> dict[str, Any]:
        """Call Anthropic Messages API."""
        import anthropic  # optional dependency — imported lazily

        client = anthropic.AsyncAnthropic(api_key=self.api_key)
        response = await client.messages.create(
            model=self.model,
            max_tokens=2048,
            messages=[{"role": "user", "content": prompt}],
        )
        return self._parse_json(response.content[0].text)

    async def _call_ollama(self, prompt: str) -> dict[str, Any]:
        """Call a local Ollama instance (no API key required)."""
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                "http://localhost:11434/api/generate",
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "stream": False,
                    "format": "json",
                },
            )
            response.raise_for_status()
            data = response.json()
            return self._parse_json(data.get("response", "{}"))

    async def _retry_with_backoff(self, coro_factory, max_retries: int = 5):
        """Retry an async operation with exponential backoff on 429/5xx errors."""
        import asyncio
        for attempt in range(max_retries):
            try:
                return await coro_factory()
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 429 or e.response.status_code >= 500:
                    wait = (2 ** attempt) * 5  # 5s, 10s, 20s, 40s, 80s
                    if attempt < max_retries - 1:
                        await asyncio.sleep(wait)
                        continue
                raise

    async def _call_gemini(self, prompt: str) -> dict[str, Any]:
        """Call Google Gemini API with retry on rate limits."""
        async def _do_call():
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}",
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"}
                    },
                )
                response.raise_for_status()
                data = response.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return self._parse_json(text)
        return await self._retry_with_backoff(_do_call)

    async def _call_groq(self, prompt: str) -> dict[str, Any]:
        """Call Groq API (OpenAI-compatible endpoint) with retry."""
        async def _do_call():
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": "You are a data impact analyzer. Always respond with valid JSON only."},
                            {"role": "user", "content": prompt},
                        ],
                        "response_format": {"type": "json_object"},
                        "temperature": 0.1,
                    },
                )
                response.raise_for_status()
                data = response.json()
                return self._parse_json(data["choices"][0]["message"]["content"])
        return await self._retry_with_backoff(_do_call)

    # ------------------------------------------------------------------
    # Text generation (for narrative composition)
    # ------------------------------------------------------------------

    async def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        """Generate free-form text (for narrative composition). Returns raw text, not JSON."""
        if self.provider == "gemini":
            async def _do_call():
                async with httpx.AsyncClient(timeout=60.0) as client:
                    response = await client.post(
                        f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}",
                        json={
                            "systemInstruction": {"parts": [{"text": system_prompt}]},
                            "contents": [{"parts": [{"text": user_prompt}]}],
                            "generationConfig": {"temperature": 0.7}
                        },
                    )
                    response.raise_for_status()
                    data = response.json()
                    return data["candidates"][0]["content"]["parts"][0]["text"]
            return await self._retry_with_backoff(_do_call)
        elif self.provider == "openai":
            import openai
            client = openai.AsyncOpenAI(api_key=self.api_key)
            response = await client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.7,
            )
            return response.choices[0].message.content
        elif self.provider == "anthropic":
            import anthropic
            client = anthropic.AsyncAnthropic(api_key=self.api_key)
            response = await client.messages.create(
                model=self.model,
                max_tokens=2048,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
            )
            return response.content[0].text
        elif self.provider == "ollama":
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    "http://localhost:11434/api/generate",
                    json={"model": self.model, "system": system_prompt, "prompt": user_prompt, "stream": False},
                )
                response.raise_for_status()
                return response.json().get("response", "")
        elif self.provider == "groq":
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                        "temperature": 0.7,
                    },
                )
                response.raise_for_status()
                data = response.json()
                return data["choices"][0]["message"]["content"]
        return ""

    # ------------------------------------------------------------------
    # JSON parsing
    # ------------------------------------------------------------------

    def _parse_json(self, text: str | None) -> dict[str, Any]:
        """Parse a JSON object from an LLM response string.

        Handles:
        - Empty / None responses → returns ``{}``
        - Markdown code fences (````json … ``` ``) → strips before parsing
        - Responses with surrounding prose → extracts the first ``{…}`` block
        - Irrecoverable parse errors → returns ``{"raw_response": text, "parse_error": True}``
        """
        if not text:
            return {}

        text = text.strip()

        # Strip markdown code fences if present (```json or ``` at top/bottom)
        if text.startswith("```"):
            lines = text.split("\n")
            inner_lines = lines[1:-1] if lines[-1].strip() == "```" else lines[1:]
            text = "\n".join(inner_lines).strip()

        # Fast path: the entire text is a JSON object
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Fallback: extract the first top-level JSON object from surrounding prose
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass

        # Irrecoverable — return raw text so callers can surface the error
        return {"raw_response": text, "parse_error": True}

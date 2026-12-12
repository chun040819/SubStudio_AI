"""The single boundary to the iAI API (ASR + LLM). Tests replace it with a fake."""

import base64
import json
import struct
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from fastapi import Depends
from openai import APIError, APIStatusError, AuthenticationError, OpenAI, omit

from app.config import Settings, get_settings


class GatewayError(Exception):
    """An iAI request failed; the message is shown to the user."""

    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable
        """True when the same request may well succeed a moment later."""


_REJECTED = "The iAI gateway rejected the API key"
_UNREACHABLE = "Cannot reach the iAI gateway; check the network and API_BASE_URL"
_NO_KEY = "API_KEY is not set in .env"


def _reason(error: APIError) -> str:
    if isinstance(error, AuthenticationError):
        return _REJECTED
    if isinstance(error, APIStatusError):
        return f"The iAI gateway returned HTTP {error.status_code}"
    return _UNREACHABLE


def _transient(error: APIError) -> bool:
    if isinstance(error, APIStatusError):
        return error.status_code >= 500 or error.status_code in (408, 429)
    return True


@dataclass(frozen=True)
class KeyStatus:
    ok: bool
    message: str


@dataclass(frozen=True)
class ProbeOutcome:
    status: Literal["verified", "unsupported"]
    reason: str


def _synthetic_image() -> str:
    """A solid red 16x16 PNG as a data URL; carries no Project data."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    rows = b"".join(b"\x00" + b"\xff\x00\x00" * 16 for _ in range(16))
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 16, 16, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )
    return "data:image/png;base64," + base64.b64encode(png).decode()


_ECHO_TOOL = {
    "type": "function",
    "function": {
        "name": "echo",
        "description": "Return the given word.",
        "parameters": {
            "type": "object",
            "properties": {"word": {"type": "string"}},
            "required": ["word"],
        },
    },
}


class AIGateway(Protocol):
    def check_key(self) -> KeyStatus: ...

    def probe(self, model: str, capability: str) -> ProbeOutcome:
        """Test one capability of one model with a synthetic request.

        Raises GatewayError when the outcome is unknown (outage, key, rate limit)."""
        ...

    def transcribe(self, audio: Path, language: str | None) -> dict:
        """`verbose_json` for one audio file; `language` None means detect."""
        ...

    def complete_json(self, system: str, user: str, before_request: Callable[[], None]) -> str:
        """The LLM's reply, asked for as a JSON object; not checked to be one."""
        ...


def _outcome(ok: bool, passed: str, failed: str) -> ProbeOutcome:
    return ProbeOutcome("verified", passed) if ok else ProbeOutcome("unsupported", failed)


class IAIGateway:
    def __init__(self, settings: Settings) -> None:
        from app.providers import ProviderRegistry  # providers imports this module

        self._settings = settings
        registry = ProviderRegistry(settings)
        self.asr_model = registry.model("asr")
        self.translation_model = registry.model("translation")

    def check_key(self) -> KeyStatus:
        if not self._settings.api_key:
            return KeyStatus(False, _NO_KEY)
        client = self._client(timeout=8, max_retries=0)
        try:
            client.models.list()
        except APIError as error:
            return KeyStatus(False, _reason(error))
        return KeyStatus(True, "API key accepted")

    def transcribe(self, audio: Path, language: str | None) -> dict:
        if not self._settings.api_key:
            raise GatewayError(_NO_KEY)
        client = self._client(timeout=60, max_retries=0)
        try:
            with audio.open("rb") as handle:
                response = client.audio.transcriptions.create(
                    model=self.asr_model,
                    file=handle,
                    response_format="verbose_json",
                    language=language or omit,
                )
        except APIError as error:
            raise GatewayError(_reason(error), _transient(error)) from None
        # The gateway sends `duration` as a string, which the SDK model warns about.
        return response.model_dump(warnings=False)

    def complete_json(self, system: str, user: str, before_request: Callable[[], None]) -> str:
        if not self._settings.api_key:
            raise GatewayError(_NO_KEY)
        with self._client(timeout=120, max_retries=0) as client:
            for attempt in range(3):
                before_request()
                try:
                    response = client.chat.completions.create(
                        model=self.translation_model,
                        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                        response_format={"type": "json_object"},
                        temperature=0.2,
                    )
                    return response.choices[0].message.content or ""
                except APIError as error:
                    if attempt == 2 or not _transient(error):
                        raise GatewayError(_reason(error), _transient(error)) from None
                before_request()
                time.sleep(self._settings.retry_delay_sec * 2**attempt)
        raise AssertionError("LLM attempts exhausted")

    def probe(self, model: str, capability: str) -> ProbeOutcome:
        if not self._settings.api_key:
            raise GatewayError(_NO_KEY)
        client = self._client(timeout=30, max_retries=0)
        extra: dict = {}
        content: str | list = "Reply with the JSON object {\"ok\": true}."
        if capability == "images":
            content = [
                {"type": "text", "text": "Name the colour of this image in one lowercase word."},
                {"type": "image_url", "image_url": {"url": _synthetic_image()}},
            ]
        elif capability == "json":
            extra["response_format"] = {"type": "json_object"}
        elif capability == "tools":
            content = "Call the echo tool with the word hello."
            extra.update(tools=[_ECHO_TOOL], tool_choice="required")
        else:
            raise ValueError(capability)
        try:
            response = client.chat.completions.create(
                model=model, messages=[{"role": "user", "content": content}], temperature=0, **extra
            )
        except APIStatusError as error:
            if error.status_code in (400, 415, 422):
                return ProbeOutcome("unsupported", f"The gateway rejected {capability} requests (HTTP {error.status_code})")
            raise GatewayError(_reason(error), _transient(error)) from None
        except APIError as error:
            raise GatewayError(_reason(error), _transient(error)) from None
        message = response.choices[0].message
        if capability == "images":
            ok = "red" in (message.content or "").lower()
            return _outcome(ok, "Recognised a synthetic image", "The reply ignored the image")
        if capability == "json":
            try:
                ok = isinstance(json.loads(message.content or ""), dict)
            except ValueError:
                ok = False
            return _outcome(ok, "Returned a JSON object", "The reply was not a JSON object")
        calls = message.tool_calls or []
        try:
            ok = any(c.function.name == "echo" and "word" in json.loads(c.function.arguments) for c in calls)
        except (ValueError, TypeError, AttributeError):
            ok = False
        return _outcome(ok, "Made a valid native tool call", "No valid native tool call was returned")

    def _client(self, timeout: float, max_retries: int) -> OpenAI:
        return OpenAI(
            api_key=self._settings.api_key,
            base_url=self._settings.api_base_url,
            timeout=timeout,
            max_retries=max_retries,
        )


def get_gateway(settings: Settings = Depends(get_settings)) -> AIGateway:
    return IAIGateway(settings)

"""The single boundary to the iAI API (ASR + LLM). Tests replace it with a fake."""

import base64
import json
import struct
import time
import zlib
from collections.abc import Callable
from copy import copy
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol, cast

from fastapi import Depends
from openai.types.chat import ChatCompletionFunctionToolParam
from openai import APIError, APIStatusError, AuthenticationError, DefaultHttpxClient, OpenAI, omit

from app.config import Settings, get_settings


if TYPE_CHECKING:
    from app.project_ai import DataType, ProjectAI


class GatewayError(Exception):
    """An iAI request failed; the message is shown to the user."""

    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable
        """True when the same request may well succeed a moment later."""


class ConsentDenied(GatewayError):
    """The Project has not allowed this data type to go to this destination."""


_SUBTITLE_TOOL: ChatCompletionFunctionToolParam = {
    "type": "function",
    "function": {
        "name": "propose_subtitle_edit",
        "description": "Return one subtitle action or null to ask for clarification.",
        "parameters": {
            "type": "object",
            "properties": {"tool": {"type": ["string", "null"]}, "args": {"type": "object"}},
            "required": ["tool"],
            "additionalProperties": False,
        },
    },
}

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
        return error.status_code >= 500 or error.status_code == 408
    return True


def _failure(error: APIError) -> GatewayError:
    if isinstance(error.__cause__, GatewayError):
        return error.__cause__
    return GatewayError(_reason(error), _transient(error))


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

    def transcribe(self, audio: Path, language: str | None, *, duration: float = 0) -> dict:
        """`verbose_json` for one audio file; `language` None means detect."""
        ...

    def align(self, audio: Path, text: str, language: str | None, *, duration: float = 0) -> dict:
        """`{"words": [{"word", "start", "end", "confidence"?}]}`, times from the audio's start.

        The reply is untrusted; callers validate it against `text`."""
        ...

    def record_cache_hit(self, task: Literal["asr", "translation"]) -> None: ...

    def describe_image(self, image: Path, system: str, user: str, before_request: Callable[[], None]) -> str:
        """The vision model's reply about one JPEG; untrusted, not checked to be JSON."""
        ...

    def ocr_image(self, image: Path, before_request: Callable[[], None]) -> str:
        """Dedicated OCR of one JPEG as `{"texts": [...]}`; raises GatewayError when no OCR service is available."""
        ...

    def complete_json(
        self, system: str, user: str, before_request: Callable[[], None], data: tuple[str, ...] = (),
    ) -> str:
        """The LLM's reply, asked for as a JSON object; not checked to be one.

        `data` names further data types in the request beyond subtitle text (e.g. "ocrText")."""
        ...


def _outcome(ok: bool, passed: str, failed: str) -> ProbeOutcome:
    return ProbeOutcome("verified", passed) if ok else ProbeOutcome("unsupported", failed)


class IAIGateway:
    def __init__(self, settings: Settings, project_ai: "ProjectAI | None" = None) -> None:
        from app.providers import ProviderRegistry  # providers imports this module

        self._settings = settings
        self._project_ai = project_ai
        registry = ProviderRegistry(settings)
        self.asr_model = registry.model("asr")
        self.translation_model = registry.model("translation")
        self.alignment_model = registry.model("alignment")
        self.vision_model = registry.model("vision")

    def check_key(self) -> KeyStatus:
        if not self._settings.api_key:
            return KeyStatus(False, _NO_KEY)
        client = self._client(timeout=8, max_retries=0)
        try:
            client.models.list()
        except APIError as error:
            return KeyStatus(False, _reason(error))
        return KeyStatus(True, "API key accepted")

    def for_project(self, scope: "ProjectAI") -> "IAIGateway":
        gateway = copy(self)
        gateway._project_ai = scope
        return gateway

    def _scope(self) -> "ProjectAI":
        if self._project_ai is None:
            raise GatewayError("Project consent is required for AI requests")
        return self._project_ai

    def transcribe(self, audio: Path, language: str | None, *, duration: float = 0) -> dict:
        from app.project_ai import Destination, record_tokens

        if not self._settings.api_key:
            raise GatewayError(_NO_KEY)
        scope = self._scope()
        destination = Destination(self._settings.api_base_url, self.asr_model)
        try:
            with scope.request("asr", destination, "audio", audio_seconds=duration) as (admit, usage):
                with audio.open("rb") as handle, self._client(timeout=60, max_retries=0, admit=admit) as client:
                    response = client.audio.transcriptions.create(
                        model=self.asr_model,
                        file=handle,
                        response_format="verbose_json",
                        language=language or omit,
                    )
                # Some gateway versions send duration as a string.
                transcript = response.model_dump(warnings=False)
                tokens = transcript.get("usage")
                record_tokens(usage, tokens if isinstance(tokens, dict) else None)
                return transcript
        except APIError as error:
            raise _failure(error) from None

    def align(self, audio: Path, text: str, language: str | None, *, duration: float = 0) -> dict:
        from app.project_ai import Destination

        if not self._settings.api_key:
            raise GatewayError(_NO_KEY)
        scope = self._scope()
        destination = Destination(self._settings.api_base_url, self.alignment_model)
        body = {"model": self.alignment_model, "text": text, **({"language": language} if language else {})}
        try:
            with scope.request("alignment", destination, "audio", "subtitleText", audio_seconds=duration) as (admit, _):
                with audio.open("rb") as handle, self._client(timeout=60, max_retries=0, admit=admit) as client:
                    reply = client.post(
                        "/audio/alignments", cast_to=object, body=body, files={"file": handle},
                        options={"headers": {"Content-Type": "multipart/form-data"}},
                    )
        except APIError as error:
            raise _failure(error) from None
        return reply if isinstance(reply, dict) else {}

    def record_cache_hit(self, task: Literal["asr", "translation"]) -> None:
        from app.project_ai import Destination

        model = self.asr_model if task == "asr" else self.translation_model
        self._scope().record(Destination(self._settings.api_base_url, model), {"cacheHits": 1})

    def complete_json(
        self, system: str, user: str, before_request: Callable[[], None], data: tuple[str, ...] = (),
    ) -> str:
        return self._complete_json("translation", self.translation_model, system, user, before_request, data)

    def plan_json(self, system: str, user: str, before_request: Callable[[], None]) -> str:
        from app.providers import ProviderRegistry

        planning = ProviderRegistry(self._settings).describe("planning")
        native = planning["capabilities"]["tools"]["status"] == "verified"
        return self._complete_json("planning", planning["model"], system, user, before_request, (), native=native)

    def _complete_json(
        self, task: str, model: str, system: str, user: str, before_request: Callable[[], None],
        data: tuple[str, ...], *, native: bool = False,
    ) -> str:
        from app.project_ai import Destination, record_tokens

        if not self._settings.api_key:
            raise GatewayError(_NO_KEY)
        scope = self._scope()
        destination = Destination(self._settings.api_base_url, model)
        for attempt in range(3):
            before_request()
            try:
                with scope.request(task, destination, "subtitleText", *cast("tuple[DataType, ...]", data)) as (admit, usage):
                    with self._client(timeout=120, max_retries=0, admit=admit) as client:
                        response = client.chat.completions.create(
                            model=model,
                            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                            response_format=omit if native else {"type": "json_object"},
                            tools=[_SUBTITLE_TOOL] if native else omit,
                            tool_choice="required" if native else omit,
                            temperature=0.2,
                        )
                    record_tokens(usage, response.usage.model_dump() if response.usage else None)
                    message = response.choices[0].message
                    if not native:
                        return message.content or ""
                    calls = message.tool_calls or []
                    if len(calls) != 1 or calls[0].type != "function" or calls[0].function.name != "propose_subtitle_edit":
                        raise GatewayError("Expected one subtitle tool call")
                    return calls[0].function.arguments
            except APIError as error:
                failure = _failure(error)
                if attempt == 2 or not failure.retryable:
                    raise failure from None
            before_request()
            time.sleep(self._settings.retry_delay_sec * 2**attempt)
        raise AssertionError("LLM attempts exhausted")

    def describe_image(self, image: Path, system: str, user: str, before_request: Callable[[], None]) -> str:
        from app.project_ai import Destination, record_tokens

        if not self._settings.api_key:
            raise GatewayError(_NO_KEY)
        scope = self._scope()
        destination = Destination(self._settings.api_base_url, self.vision_model)
        url = "data:image/jpeg;base64," + base64.b64encode(image.read_bytes()).decode()
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": [
                {"type": "text", "text": user}, {"type": "image_url", "image_url": {"url": url}},
            ]},
        ]
        for attempt in range(3):
            before_request()
            try:
                with scope.request("vision", destination, "images", frames=1) as (admit, usage):
                    with self._client(timeout=120, max_retries=0, admit=admit) as client:
                        response = client.chat.completions.create(
                            model=self.vision_model, messages=messages, temperature=0,
                        )
                    record_tokens(usage, response.usage.model_dump() if response.usage else None)
                    return response.choices[0].message.content or ""
            except APIError as error:
                failure = _failure(error)
                if attempt == 2 or not failure.retryable:
                    raise failure from None
            before_request()
            time.sleep(self._settings.retry_delay_sec * 2**attempt)
        raise AssertionError("Vision attempts exhausted")

    def ocr_image(self, image: Path, before_request: Callable[[], None]) -> str:
        # No OCR service is selected or verified (docs/p1/PLAN.md); never fall back to another provider.
        raise GatewayError("No OCR service is configured")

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

    def _client(self, timeout: float, max_retries: int, admit: Callable[[], None] | None = None) -> OpenAI:
        def before_send(_request: object) -> None:
            if admit is not None:
                admit()

        return OpenAI(
            api_key=self._settings.api_key,
            base_url=self._settings.api_base_url,
            timeout=timeout,
            max_retries=max_retries,
            http_client=DefaultHttpxClient(follow_redirects=False, event_hooks={"request": [before_send]}),
        )


def get_gateway(settings: Settings = Depends(get_settings)) -> AIGateway:
    return IAIGateway(settings)

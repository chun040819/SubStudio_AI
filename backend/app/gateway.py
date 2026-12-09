"""The single boundary to the iAI API (ASR + LLM). Tests replace it with a fake."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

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


class AIGateway(Protocol):
    def check_key(self) -> KeyStatus: ...

    def transcribe(self, audio: Path, language: str | None) -> dict:
        """`verbose_json` for one audio file; `language` None means detect."""
        ...

    def complete_json(self, system: str, user: str) -> str:
        """The LLM's reply, asked for as a JSON object; not checked to be one."""
        ...


class IAIGateway:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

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
                    model=self._settings.asr_model,
                    file=handle,
                    response_format="verbose_json",
                    language=language or omit,
                )
        except APIError as error:
            raise GatewayError(_reason(error), _transient(error)) from None
        # The gateway sends `duration` as a string, which the SDK model warns about.
        return response.model_dump(warnings=False)

    def complete_json(self, system: str, user: str) -> str:
        if not self._settings.api_key:
            raise GatewayError(_NO_KEY)
        client = self._client(timeout=120, max_retries=2)
        try:
            response = client.chat.completions.create(
                model=self._settings.llm_model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                response_format={"type": "json_object"},
                temperature=0.2,
            )
        except APIError as error:
            raise GatewayError(_reason(error), _transient(error)) from None
        return response.choices[0].message.content or ""

    def _client(self, timeout: float, max_retries: int) -> OpenAI:
        return OpenAI(
            api_key=self._settings.api_key,
            base_url=self._settings.api_base_url,
            timeout=timeout,
            max_retries=max_retries,
        )


def get_gateway(settings: Settings = Depends(get_settings)) -> AIGateway:
    return IAIGateway(settings)

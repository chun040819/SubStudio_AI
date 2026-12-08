"""The single boundary to the iAI API (ASR + LLM). Tests replace it with a fake."""

from dataclasses import dataclass
from typing import Protocol

from fastapi import Depends
from openai import APIConnectionError, APIStatusError, AuthenticationError, OpenAI

from app.config import Settings, get_settings


@dataclass(frozen=True)
class KeyStatus:
    ok: bool
    message: str


class AIGateway(Protocol):
    def check_key(self) -> KeyStatus: ...


class IAIGateway:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def check_key(self) -> KeyStatus:
        if not self._settings.api_key:
            return KeyStatus(False, "API_KEY is not set in .env")
        client = OpenAI(
            api_key=self._settings.api_key,
            base_url=self._settings.api_base_url,
            timeout=8,
            max_retries=0,
        )
        try:
            client.models.list()
        except AuthenticationError:
            return KeyStatus(False, "The iAI gateway rejected the API key")
        except APIConnectionError:
            return KeyStatus(False, "Cannot reach the iAI gateway; check the network and API_BASE_URL")
        except APIStatusError as error:
            return KeyStatus(False, f"The iAI gateway returned HTTP {error.status_code}")
        return KeyStatus(True, "API key accepted")


def get_gateway(settings: Settings = Depends(get_settings)) -> AIGateway:
    return IAIGateway(settings)

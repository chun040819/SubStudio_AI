"""Transcribe Chunks: cached, retried, a few at a time, in one locked language."""

import json
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from app import cues, media
from app.config import Settings
from app.gateway import AIGateway, GatewayError
from app.project_paths import project_path

_CONCURRENT = 4
_RETRIES = 2
# A Chunk with less sound than this is silence; sending it only invites hallucinations.
_MIN_SPEECH_SEC = 0.1

def transcribe(
    settings: Settings,
    gateway: AIGateway,
    audio: Path,
    cache: Path,
    chunks: list[media.Chunk],
    silences: list[media.Silence],
    language: str | None,
    on_progress: Callable[[int, int], None],
    check: Callable[[], None],
) -> tuple[list[dict], str | None, list[dict]]:
    """Segments on the whole audio's clock, and the language they are in.

    With `language` None, the first Chunk that yields speech decides it for the rest.
    Responses are kept in `cache`, so a later call only requests what is missing.
    """
    cache.mkdir(exist_ok=True)
    pending = [chunk for chunk in chunks if _has_speech(chunk, silences)]
    total = len(pending)
    responses: dict[media.Chunk, dict] = {}
    failed = threading.Event()

    def one(chunk: media.Chunk, requested: str | None) -> dict | None:
        name = f"{round(chunk[0] * 1000)}-{round(chunk[1] * 1000)}-{requested or 'auto'}"
        # Another model's answers must not be mixed into this run.
        saved = project_path(cache, f"{name}-{re.sub(r'[^A-Za-z0-9]', '_', settings.asr_model)}.json")
        if saved.is_file():
            result = json.loads(saved.read_text("utf-8"))
            gateway.record_cache_hit("asr")
            return result
        if failed.is_set():
            return None
        piece = project_path(cache, f"{name}.mp3")
        try:
            media.cut_audio(settings.ffmpeg_bin, audio, *chunk, piece)
            response = _request(gateway, piece, requested, settings.retry_delay_sec, failed, check, chunk[1] - chunk[0])
        except BaseException:
            failed.set()
            raise
        finally:
            piece.unlink(missing_ok=True)
        if response is None:
            return None
        partial = project_path(cache, saved.with_suffix(".tmp").name)
        partial.write_text(json.dumps(response, ensure_ascii=False), "utf-8")
        partial.replace(saved)
        return response

    def done(chunk: media.Chunk, response: dict) -> None:
        responses[chunk] = response
        on_progress(len(responses), total)

    locked = language
    while locked is None and pending:
        check()
        chunk = pending.pop(0)
        response = one(chunk, None)
        assert response is not None  # Nothing runs alongside, so nothing else has failed.
        done(chunk, response)
        if response.get("segments"):
            locked = cues.language_code(response.get("language"), response["segments"])
            break

    # Only a short code can be sent back to the ASR.
    requested = locked if locked and len(locked) == 2 else None
    errors: list[BaseException] = []
    with ThreadPoolExecutor(_CONCURRENT) as pool:
        for offset in range(0, len(pending), _CONCURRENT):
            check()
            batch = pending[offset : offset + _CONCURRENT]
            futures = {pool.submit(one, chunk, requested): chunk for chunk in batch}
            for future in as_completed(futures):
                error = future.exception()
                if error:
                    errors.append(error)
                elif (response := future.result()) is not None:
                    done(futures[future], response)
            if errors:
                raise errors[0]
    originals = [{"chunk": chunk, "response": response} for chunk, response in sorted(responses.items())]
    return _merge(responses), locked, originals


def _request(
    gateway: AIGateway, piece: Path, language: str | None, delay: float, failed: threading.Event,
    check: Callable[[], None], duration: float,
) -> dict | None:
    for attempt in range(_RETRIES + 1):
        check()
        if failed.is_set():
            return None
        try:
            return gateway.transcribe(piece, language, duration=duration)
        except GatewayError as error:
            # Once another Chunk has given up, waiting here only delays the report.
            if attempt == _RETRIES or not error.retryable or failed.is_set():
                raise
        time.sleep(delay * 2**attempt)
    raise AssertionError("ASR attempts exhausted")


def _has_speech(chunk: media.Chunk, silences: list[media.Silence]) -> bool:
    start, end = chunk
    quiet = sum(max(0.0, min(b, end) - max(a, start)) for a, b in silences)
    return end - start - quiet >= _MIN_SPEECH_SEC


def _merge(responses: dict[media.Chunk, dict]) -> list[dict]:
    merged = []
    for (start, end), response in sorted(responses.items()):
        for segment in response.get("segments") or []:
            # The ASR can report times past the audio it was given.
            if segment["start"] >= end - start or not segment["text"].strip():
                continue
            merged.append(
                {
                    "start": start + segment["start"],
                    "end": min(start + segment["end"], end),
                    "text": segment["text"],
                }
            )
    return merged

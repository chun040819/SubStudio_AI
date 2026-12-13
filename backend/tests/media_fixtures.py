"""Fixture media generated at test time with real ffmpeg and a speech synthesiser
(macOS `say`, or `espeak-ng` on Linux / in the container)."""

import os
import shutil
import subprocess
from pathlib import Path

from app.config import load_settings

_settings = load_settings()
FFMPEG = shutil.which(_settings.ffmpeg_bin) or shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which(_settings.ffprobe_bin) or shutil.which("ffprobe") or "ffprobe"

LANDSCAPE = (320, 180)
PORTRAIT = (180, 320)


def _ffmpeg(*args: str) -> None:
    subprocess.run([FFMPEG, "-v", "error", "-y", *args], check=True)


def _video_source(size: tuple[int, int], seconds: float) -> list[str]:
    return ["-f", "lavfi", "-i", f"testsrc=size={size[0]}x{size[1]}:rate=10:duration={seconds}"]


def speech(path: Path, size: tuple[int, int] = LANDSCAPE) -> Path:
    """Video whose audio track is synthesised speech."""
    line = "Hello, this is a subtitle test."
    if shutil.which("say"):
        voice = path.with_suffix(".aiff")
        subprocess.run(["say", "-o", os.fspath(voice), line], check=True)
    else:
        voice = path.with_suffix(".wav")
        subprocess.run(["espeak-ng", "-w", os.fspath(voice), line], check=True)
    _ffmpeg(*_video_source(size, 3), "-i", os.fspath(voice), "-shortest", "-pix_fmt", "yuv420p", os.fspath(path))
    return path


def tones(path: Path, *parts: tuple[float, float]) -> Path:
    """Video whose audio is a run of (seconds, loudness) tones; loudness 0 is silence."""
    terms, start = [], 0.0
    for seconds, loudness in parts:
        terms.append(f"{loudness}*gte(t,{start})*lt(t,{start + seconds})")
        start += seconds
    sound = f"aevalsrc='({'+'.join(terms)})*sin(2*PI*440*t)':s=16000:d={start}"
    _ffmpeg(
        *_video_source(LANDSCAPE, start), "-f", "lavfi", "-i", sound,
        # ffmpeg 9.1's own AAC encoder can loop forever on pure digital silence.
        "-c:a", "libmp3lame", "-pix_fmt", "yuv420p", os.fspath(path),
    )
    return path


def slides(path: Path, *parts: tuple[str, float]) -> Path:
    """Video of solid-colour slides, each shown for (colour, seconds), with audio."""
    total = sum(seconds for _, seconds in parts)
    inputs = [
        arg for colour, seconds in parts
        for arg in ("-f", "lavfi", "-i", f"color=c={colour}:size={LANDSCAPE[0]}x{LANDSCAPE[1]}:rate=10:duration={seconds}")
    ]
    joined = "".join(f"[{i}:v]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=0[v]"
    _ffmpeg(
        *inputs, "-f", "lavfi", "-i", f"sine=duration={total}",
        "-filter_complex", joined, "-map", "[v]", "-map", f"{len(parts)}:a",
        "-pix_fmt", "yuv420p", os.fspath(path),
    )
    return path


def silent(path: Path, size: tuple[int, int] = LANDSCAPE) -> Path:
    """Video with an audio track that contains only silence."""
    _ffmpeg(
        *_video_source(size, 2), "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono",
        "-shortest", "-pix_fmt", "yuv420p", os.fspath(path),
    )
    return path


def no_audio(path: Path, size: tuple[int, int] = LANDSCAPE) -> Path:
    _ffmpeg(*_video_source(size, 2), "-pix_fmt", "yuv420p", os.fspath(path))
    return path


def long_video(path: Path, minutes: int) -> Path:
    """A tiny file with one frame per minute and a real container duration."""
    _ffmpeg(
        "-f", "lavfi", "-i", f"color=size=32x32:rate=1/60:duration={minutes * 60}",
        "-f", "lavfi", "-i", "sine=duration=1",
        "-pix_fmt", "yuv420p", os.fspath(path),
    )
    return path


def rotated(path: Path) -> Path:
    """Phone-style portrait clip: stored landscape with a 90 degree display matrix."""
    flat = silent(path.with_name(f"flat-{path.name}"))
    _ffmpeg("-display_rotation", "90", "-i", os.fspath(flat), "-c", "copy", os.fspath(path))
    return path


def streamed_webm(path: Path) -> Path:
    """WebM written to a pipe, like a browser recorder: no duration in the header."""
    result = subprocess.run(
        [FFMPEG, "-v", "error", *_video_source(LANDSCAPE, 2), "-f", "lavfi", "-i", "sine=duration=2",
         "-c:v", "libvpx", "-c:a", "libopus", "-f", "webm", "pipe:1"],
        check=True, capture_output=True,
    )
    path.write_bytes(result.stdout)
    return path


def three_gp(path: Path) -> Path:
    _ffmpeg(
        *_video_source((128, 96), 1), "-f", "lavfi", "-i", "sine=duration=1",
        "-c:v", "h263", "-c:a", "aac", os.fspath(path),
    )
    return path


def audio_only(path: Path) -> Path:
    _ffmpeg("-f", "lavfi", "-i", "sine=duration=1", os.fspath(path))
    return path


def corrupt(path: Path) -> Path:
    """A valid MP4 cut off before its index, as left by an interrupted copy."""
    whole = no_audio(path.with_name(f"whole-{path.name}"))
    data = whole.read_bytes()
    path.write_bytes(data[: len(data) // 2])
    return path

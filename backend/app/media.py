"""ffmpeg / ffprobe access."""

import json
import re
import subprocess
from array import array
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


class MediaError(Exception):
    """The file cannot be used; the message is shown to the user."""


class ToolMissingError(Exception):
    """ffmpeg or ffprobe cannot be run; the message is shown to the user."""


@dataclass(frozen=True)
class VideoInfo:
    duration_sec: float
    width: int
    height: int
    has_audio: bool
    codec: str


UNSUPPORTED = "Only MP4, MOV or WebM video is supported"
# ffprobe format names for MP4/MOV and WebM. Anything else (playlists, concat
# scripts) is refused even when it carries an accepted extension.
_CONTAINERS = {"mov,mp4,m4a,3gp,3g2,mj2", "matroska,webm"}


def probe(ffprobe_bin: str, path: Path) -> VideoInfo:
    data = _ffprobe(ffprobe_bin, path, "-show_format", "-show_streams")
    if data["format"]["format_name"] not in _CONTAINERS:
        raise MediaError(UNSUPPORTED)
    streams = data.get("streams", [])
    video = next(
        (
            s for s in streams
            if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    if video is None:
        raise MediaError("The file has no video stream")
    width, height = video.get("width"), video.get("height")
    if not width or not height:
        raise MediaError("The video could not be read: its resolution is unknown")
    if _rotation(video) % 180 == 90:
        width, height = height, width
    codec = video.get("codec_name")
    if not codec:
        raise MediaError("The video uses a codec that ffmpeg does not recognise")
    duration = data["format"].get("duration")
    return VideoInfo(
        duration_sec=float(duration) if duration else _last_packet_time(ffprobe_bin, path),
        width=width,
        height=height,
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
        codec=codec,
    )


def extract_audio(ffmpeg_bin: str, source: Path, target: Path) -> None:
    """16 kHz mono mp3 at 32 kbps, on the same clock as the video."""
    result = _run(
        [
            ffmpeg_bin, "-v", "error", "-y", "-i", str(source), "-map", "0:a:0",
            # Pads a late-starting audio track so times still match the picture.
            "-af", "aresample=async=1:first_pts=0",
            "-ac", "1", "-ar", "16000", "-b:a", "32k", str(target),
        ],
        "FFMPEG_BIN",
    )
    if result.returncode != 0:
        raise MediaError("The audio track could not be extracted; the file may be damaged")


Silence = tuple[float, float]
Chunk = tuple[float, float]

CHUNK_LIMIT_SEC = 25.0
_CUT_WINDOW_SEC = 8.0
_SILENCE = "silencedetect=noise=-35dB:d=0.3"
_SAMPLE_RATE = 16000
_FRAME = _SAMPLE_RATE // 10
# ffprobe's mp3 duration is an estimate that can overshoot the decoded audio
# (ffmpeg 7 by ~0.1 s). A pause ending this close to the end ran to the end.
_END_SLACK_SEC = 0.25


def duration(ffprobe_bin: str, path: Path) -> float:
    return float(_ffprobe(ffprobe_bin, path, "-show_format")["format"]["duration"])


def detect_silences(ffmpeg_bin: str, audio: Path, length: float) -> list[Silence]:
    """Pauses of at least 0.3 s, in time order."""
    result = _run(
        [ffmpeg_bin, "-hide_banner", "-nostats", "-i", str(audio), "-af", _SILENCE, "-f", "null", "-"],
        "FFMPEG_BIN",
    )
    if result.returncode != 0:
        raise MediaError("The audio could not be analysed")
    silences: list[Silence] = []
    start = None
    for kind, value in re.findall(r"silence_(start|end): (-?[\d.]+)", result.stderr):
        if kind == "start":
            start = max(float(value), 0.0)
        elif start is not None:
            end = float(value)
            silences.append((start, length if end >= length - _END_SLACK_SEC else end))
            start = None
    if start is not None:
        silences.append((start, length))
    return silences


def plan_chunks(ffmpeg_bin: str, audio: Path, length: float, silences: list[Silence]) -> list[Chunk]:
    """Back-to-back (start, end) Chunks of at most 25 s, cut where nobody is speaking."""
    chunks = []
    start = 0.0
    while length - start > CHUNK_LIMIT_SEC:
        limit = start + CHUNK_LIMIT_SEC
        earliest = limit - _CUT_WINDOW_SEC
        pauses = [(max(a, earliest), min(b, limit)) for a, b in silences if a < limit and b > earliest]
        if pauses:
            longest = max(pauses, key=lambda pause: pause[1] - pause[0])
            cut = (longest[0] + longest[1]) / 2
        else:
            cut = _quietest(ffmpeg_bin, audio, earliest, limit)
        chunks.append((start, round(cut, 3)))
        start = chunks[-1][1]
    chunks.append((start, length))
    return chunks


def cut_audio(ffmpeg_bin: str, audio: Path, start: float, end: float, target: Path) -> None:
    result = _run(
        [
            ffmpeg_bin, "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}",
            "-i", str(audio), "-b:a", "32k", str(target),
        ],
        "FFMPEG_BIN",
    )
    if result.returncode != 0:
        raise MediaError("The audio could not be split into Chunks")


def _quietest(ffmpeg_bin: str, audio: Path, start: float, end: float) -> float:
    """Middle of the tenth of a second with the least energy between `start` and `end`."""
    command = [
        ffmpeg_bin, "-v", "error", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}",
        "-i", str(audio), "-f", "s16le", "-ac", "1", "-ar", str(_SAMPLE_RATE), "pipe:1",
    ]
    try:
        result = subprocess.run(command, capture_output=True)
    except OSError:
        raise ToolMissingError(f"Cannot run {ffmpeg_bin}; check FFMPEG_BIN in .env") from None
    samples = array("h", result.stdout[: len(result.stdout) // 2 * 2])
    frames = range(0, len(samples) - _FRAME + 1, _FRAME)
    if result.returncode != 0 or not frames:
        raise MediaError("The audio could not be analysed")
    quietest = min(frames, key=lambda at: sum(s * s for s in samples[at : at + _FRAME]))
    return start + (quietest + _FRAME / 2) / _SAMPLE_RATE


NO_LIBASS = "ffmpeg was built without libass, so it cannot burn in subtitles; install ffmpeg-full and set FFMPEG_BIN"


def has_subtitles_filter(ffmpeg_bin: str) -> bool:
    """True when this ffmpeg build includes libass."""
    result = _run([ffmpeg_bin, "-hide_banner", "-filters"], "FFMPEG_BIN")
    return any(line.split()[1:2] == ["subtitles"] for line in result.stdout.splitlines())


def _filter_value(value: str) -> str:
    """A filter option value escaped for both levels of ffmpeg's filtergraph syntax."""
    for special in "\\':":
        value = value.replace(special, "\\" + special)
    for special in "\\'[],;":
        value = value.replace(special, "\\" + special)
    return value


def burn_in(
    ffmpeg_bin: str,
    source: Path,
    subtitles: Path,
    fonts_dir: Path,
    target: Path,
    length: float,
    on_progress: Callable[[float], None],
) -> None:
    """H.264 + AAC MP4 at the source resolution with the ASS subtitles drawn in by
    libass using only the bundled fonts. Reports the share of `length` encoded."""
    graph = f"subtitles=filename={_filter_value(str(subtitles))}:fontsdir={_filter_value(str(fonts_dir))}"
    # Native ASS defaults to ASCII wrapping. Opt in when this build exposes
    # Unicode line breaking so unspaced CJK text can wrap like the preview.
    options = _run([ffmpeg_bin, "-hide_banner", "-h", "filter=subtitles"], "FFMPEG_BIN")
    if any(line.split()[:1] == ["wrap_unicode"] for line in options.stdout.splitlines()):
        graph += ":wrap_unicode=1"
    command = [
        ffmpeg_bin, "-v", "error", "-nostats", "-y", "-i", str(source),
        "-map", "0:v:0", "-map", "0:a:0?", "-vf", graph,
        "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        "-progress", "pipe:1", "-f", "mp4", str(target),
    ]
    log = target.with_suffix(".log")
    try:
        with log.open("w+", encoding="utf-8", errors="replace") as errors:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors, text=True)
            assert process.stdout is not None
            for line in process.stdout:
                key, _, value = line.strip().partition("=")
                # out_time_us is in microseconds; "N/A" before the first frame.
                if key == "out_time_us" and value.lstrip("-").isdigit() and length > 0:
                    on_progress(min(max(int(value) / 1e6 / length, 0.0), 1.0))
            process.wait()
            errors.seek(0)
            message = errors.read().strip()
    except OSError:
        raise ToolMissingError(f"Cannot run {ffmpeg_bin}; check FFMPEG_BIN in .env") from None
    finally:
        log.unlink(missing_ok=True)
    if process.returncode != 0:
        last = message.splitlines()[-1] if message else f"ffmpeg exited with code {process.returncode}"
        raise MediaError(f"The video could not be rendered: {last}")


def _rotation(stream: dict) -> int:
    for side_data in stream.get("side_data_list", []):
        if "rotation" in side_data:
            return int(side_data["rotation"])
    return 0


def _last_packet_time(ffprobe_bin: str, path: Path) -> float:
    """Duration for files whose header omits it, e.g. browser-recorded WebM."""
    data = _ffprobe(ffprobe_bin, path, "-show_entries", "packet=pts_time,duration_time")
    ends = [
        float(p["pts_time"]) + float(p.get("duration_time", 0))
        for p in data.get("packets", [])
        if "pts_time" in p
    ]
    if not ends:
        raise MediaError("The video could not be read: its duration is unknown")
    return max(ends)


def _ffprobe(ffprobe_bin: str, path: Path, *args: str) -> dict:
    command = [ffprobe_bin, "-v", "error", "-of", "json", *args, str(path)]
    result = _run(command, "FFPROBE_BIN")
    if result.returncode != 0:
        raise MediaError("The video could not be read; the file may be corrupt or incomplete")
    return json.loads(result.stdout)


def _run(command: list[str], setting: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(command, capture_output=True, text=True, errors="replace")
    except OSError:
        raise ToolMissingError(f"Cannot run {command[0]}; check {setting} in .env") from None

"""ffmpeg / ffprobe access."""

import json
import subprocess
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


def has_subtitles_filter(ffmpeg_bin: str) -> bool:
    """True when this ffmpeg build includes libass."""
    result = _run([ffmpeg_bin, "-hide_banner", "-filters"], "FFMPEG_BIN")
    return any(line.split()[1:2] == ["subtitles"] for line in result.stdout.splitlines())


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

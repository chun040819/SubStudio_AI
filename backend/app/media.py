"""ffmpeg / ffprobe access."""

import errno
import json
import math
import re
import subprocess
import threading
from tempfile import TemporaryFile
from array import array
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.config import DEFAULT_MAX_DURATION_SEC

MICROSECONDS = 1_000_000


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
CORRUPT = "The video could not be read; the file may be corrupt or incomplete"
# Disable demuxers that read playlists or other files referenced by an upload.
_SOURCE_INPUT = ("-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,webm")
_CONTAINERS = {
    ".mp4": "mov,mp4,m4a,3gp,3g2,mj2",
    ".mov": "mov,mp4,m4a,3gp,3g2,mj2",
    ".webm": "matroska,webm",
}


def probe(ffprobe_bin: str, path: Path, max_duration_sec: int) -> VideoInfo:
    data = _ffprobe(ffprobe_bin, path, *_SOURCE_INPUT, "-show_format", "-show_streams")
    container = data.get("format", {})
    if container.get("format_name") != _CONTAINERS.get(path.suffix):
        raise MediaError(UNSUPPORTED)
    if path.suffix == ".webm":
        if not _is_webm(path):
            raise MediaError(UNSUPPORTED)
    else:
        # The MOV demuxer also reports 3GPP, 3GPP2 and Motion JPEG 2000 as MOV.
        brand = container.get("tags", {}).get("major_brand", "").lower()
        if brand.startswith(("3g", "mj2", "mjp2")):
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
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if audio is None:
        raise MediaError("This video has no audio track. Choose a video with audio")
    if not audio.get("codec_name"):
        raise MediaError("The audio uses a codec that ffmpeg does not recognise")
    reported = [_seconds(item.get("duration")) or 0.0 for item in (container, *streams)]
    duration = max(reported)
    if duration > max_duration_sec:
        _check_duration(duration, max_duration_sec)
    # Container durations can be absent or understated.
    origin = _seconds(container.get("start_time"))
    duration = max(duration, _packet_duration(ffprobe_bin, path, origin, max_duration_sec))
    _check_duration(duration, max_duration_sec)
    return VideoInfo(duration, width, height, True, codec)


def _ebml_int(data: bytes, offset: int, *, keep_marker: bool = False) -> tuple[int, int]:
    """Read an EBML element ID or size and return the following offset."""
    marker = 1 << (data[offset].bit_length() - 1)
    end = offset + 9 - marker.bit_length()
    if end > len(data):
        raise ValueError("Truncated EBML integer")
    value = int.from_bytes(data[offset:end])
    if not keep_marker:
        value ^= 1 << (7 * (end - offset))
    return value, end


def _is_webm(path: Path) -> bool:
    with path.open("rb") as file:
        header = file.read(4096)
    if not header.startswith(b"\x1a\x45\xdf\xa3"):
        return False
    try:
        size, offset = _ebml_int(header, 4)
        end = offset + size
        if end > len(header):
            return False
        while offset < end:
            element, offset = _ebml_int(header, offset, keep_marker=True)
            size, offset = _ebml_int(header, offset)
            if offset + size > end:
                return False
            if element == 0x4282:  # DocType
                return header[offset:offset + size] == b"webm"
            offset += size
    except (IndexError, ValueError):
        return False
    return False


def _seconds(value: str | None) -> float | None:
    try:
        seconds = float(value) if value is not None else math.nan
    except (TypeError, ValueError):
        return None
    return seconds if math.isfinite(seconds) else None


def _check_duration(duration: float, limit: int) -> None:
    if duration > limit:
        label = "2 hour" if limit == DEFAULT_MAX_DURATION_SEC else f"{limit:,} seconds"
        raise MediaError(f"This video exceeds the {label} duration limit")
    if duration <= 0:
        raise MediaError("The video could not be read: its duration is unknown")


def extract_audio(ffmpeg_bin: str, source: Path, target: Path) -> None:
    """16 kHz mono mp3 at 32 kbps, on the same clock as the video."""
    result = _run(
        [
            ffmpeg_bin, "-v", "error", "-y", *_SOURCE_INPUT, "-i", str(source), "-map", "0:a:0",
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
_SILENCE_DB = -35
_SAMPLE_RATE = 16000
_FRAME = _SAMPLE_RATE // 10
# ffprobe's mp3 duration is an estimate that can overshoot the decoded audio
# (ffmpeg 7 by ~0.1 s). A pause ending this close to the end ran to the end.
_END_SLACK_SEC = 0.25


def duration(ffprobe_bin: str, path: Path) -> float:
    return float(_ffprobe(ffprobe_bin, path, "-show_format")["format"]["duration"])


def _silence_filter(min_sec: float) -> str:
    return f"silencedetect=noise={_SILENCE_DB}dB:d={min_sec:.6f}"


def detect_silences(
    ffmpeg_bin: str, audio: Path, length: float, *, min_sec: float = 0.3, source: bool = False,
) -> list[Silence]:
    """Pauses of at least `min_sec`, in time order. `source` reads a Project video on its own clock."""
    detector = _silence_filter(min_sec)
    command = [ffmpeg_bin, "-hide_banner", "-nostats"]
    if source:
        command += [*_SOURCE_INPUT, "-i", str(audio), "-map", "0:a:0", "-af", f"aresample=async=1:first_pts=0,{detector}"]
    else:
        command += ["-i", str(audio), "-af", detector]
    result = _run([*command, "-f", "null", "-"], "FFMPEG_BIN")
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


_LEVEL_RATE = 8000
_LEVEL_WINDOW_SEC = 120.0
SILENT_DB = -96.0


def silence_level_db(ffmpeg_bin: str, source: Path, start: float, end: float) -> float:
    """RMS level in dBFS of the start of [start, end) in the source audio; -96 for digital silence."""
    span = min(end - start, _LEVEL_WINDOW_SEC)
    command = [
        ffmpeg_bin, "-v", "error", *_SOURCE_INPUT, "-ss", f"{start:.3f}", "-t", f"{span:.3f}", "-i", str(source),
        "-map", "0:a:0", "-f", "s16le", "-ac", "1", "-ar", str(_LEVEL_RATE), "pipe:1",
    ]
    try:
        result = subprocess.run(command, capture_output=True)
    except OSError:
        raise ToolMissingError(f"Cannot run {ffmpeg_bin}; check FFMPEG_BIN in .env") from None
    if result.returncode != 0:
        raise MediaError("The audio could not be analysed")
    samples = array("h", result.stdout[: len(result.stdout) // 2 * 2])
    if not samples:
        return SILENT_DB
    energy = sum(sample * sample for sample in samples) / len(samples)
    return max(10 * math.log10(energy / 32768**2), SILENT_DB) if energy else SILENT_DB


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


_WAVEFORM_RATE = 4000
# Decoding a long source takes seconds, and the timeline asks again each time a Project opens.
_WAVEFORM_CACHE_SIZE = 8
_waveform_cache: OrderedDict[tuple, list[float]] = OrderedDict()
_waveform_lock = threading.Lock()


def waveform_peaks(ffmpeg_bin: str, source: Path, length: float, buckets: int) -> list[float]:
    """Loudest sample (0 to 1) in each of `buckets` equal slices of the source audio.

    Remembered per source file, keyed by its size and modification time, so a replaced file is read again.
    """
    try:
        stat = source.stat()
    except OSError:
        return _read_waveform_peaks(ffmpeg_bin, source, length, buckets)
    key = (ffmpeg_bin, str(source), stat.st_size, stat.st_mtime_ns, length, buckets)
    with _waveform_lock:
        cached = _waveform_cache.get(key)
        if cached is not None:
            _waveform_cache.move_to_end(key)
            return list(cached)
    peaks = _read_waveform_peaks(ffmpeg_bin, source, length, buckets)
    with _waveform_lock:
        _waveform_cache[key] = peaks
        _waveform_cache.move_to_end(key)
        while len(_waveform_cache) > _WAVEFORM_CACHE_SIZE:
            _waveform_cache.popitem(last=False)
    return list(peaks)


def _read_waveform_peaks(ffmpeg_bin: str, source: Path, length: float, buckets: int) -> list[float]:
    command = [
        ffmpeg_bin, "-v", "error", *_SOURCE_INPUT, "-i", str(source), "-map", "0:a:0",
        "-af", "aresample=async=1:first_pts=0", "-f", "s16le", "-ac", "1", "-ar", str(_WAVEFORM_RATE), "pipe:1",
    ]
    try:
        with TemporaryFile() as out:
            result = subprocess.run(command, stdout=out, stderr=subprocess.PIPE)
            out.seek(0)
            data = out.read()
    except OSError:
        raise ToolMissingError(f"Cannot run {ffmpeg_bin}; check FFMPEG_BIN in .env") from None
    if result.returncode != 0:
        raise MediaError("The audio could not be analysed")
    samples = array("h", data[: len(data) // 2 * 2])
    total = max(length * _WAVEFORM_RATE, 1)
    peaks = [0.0] * buckets
    for bucket in range(buckets):
        chunk = samples[int(bucket * total / buckets) : int((bucket + 1) * total / buckets)]
        if chunk:
            peaks[bucket] = round(max(max(chunk), -min(chunk)) / 32768, 4)
    return peaks


SCENE_THRESHOLD = 0.3
SIGNATURE_SIDE = 8


def scene_changes(ffmpeg_bin: str, source: Path, start: float, end: float) -> list[float]:
    """Times in `source` where the picture cuts to something else, within [start, end)."""
    result = _run(
        [
            ffmpeg_bin, "-hide_banner", "-nostats", *_SOURCE_INPUT, "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}",
            "-i", str(source), "-an", "-vf", f"select='gt(scene,{SCENE_THRESHOLD})',showinfo", "-f", "null", "-",
        ],
        "FFMPEG_BIN",
    )
    if result.returncode != 0:
        raise MediaError("The video could not be scanned for scene changes")
    return [start + float(value) for value in re.findall(r"pts_time:(-?[\d.]+)", result.stderr)]


def _frame_command(ffmpeg_bin: str, source: Path, at: float, *args: str) -> list[str]:
    return [
        ffmpeg_bin, "-v", "error", "-y", *_SOURCE_INPUT, "-ss", f"{at:.3f}", "-i", str(source),
        "-map", "0:v:0", "-frames:v", "1", *args,
    ]


def frame_signature(ffmpeg_bin: str, source: Path, at: float) -> bytes:
    """The frame at `at` shrunk to 8x8 RGB: a compact fingerprint for telling slides apart."""
    command = _frame_command(
        ffmpeg_bin, source, at, "-vf", f"scale={SIGNATURE_SIDE}:{SIGNATURE_SIDE}:flags=area,format=rgb24",
        "-f", "rawvideo", "pipe:1",
    )
    try:
        result = subprocess.run(command, capture_output=True)
    except OSError:
        raise ToolMissingError(f"Cannot run {ffmpeg_bin}; check FFMPEG_BIN in .env") from None
    if result.returncode != 0 or len(result.stdout) != SIGNATURE_SIDE * SIGNATURE_SIDE * 3:
        raise MediaError(f"The video frame at {at:.1f} s could not be read")
    return result.stdout


def save_frame(ffmpeg_bin: str, source: Path, at: float, target: Path) -> None:
    """The frame at `at` as a JPEG at most 640 px wide."""
    result = _run(
        _frame_command(ffmpeg_bin, source, at, "-vf", "scale='min(640,iw)':-2", "-q:v", "4", "-f", "image2", str(target)),
        "FFMPEG_BIN",
    )
    if result.returncode != 0 or not target.is_file() or target.stat().st_size == 0:
        raise MediaError(f"The video frame at {at:.1f} s could not be saved")


NO_LIBASS = "ffmpeg was built without libass, so it cannot burn in subtitles; install ffmpeg-full and set FFMPEG_BIN"


def has_subtitles_filter(ffmpeg_bin: str) -> bool:
    """True when this ffmpeg build includes libass."""
    return "subtitles" in (ffmpeg_filters(ffmpeg_bin) or ())


def ffmpeg_filters(ffmpeg_bin: str) -> set[str] | None:
    result = _run([ffmpeg_bin, "-hide_banner", "-filters"], "FFMPEG_BIN")
    if result.returncode:
        return None
    return {parts[1] for line in result.stdout.splitlines() if len(parts := line.split()) >= 2}


def _filter_value(value: str) -> str:
    """A filter option value escaped for both levels of ffmpeg's filtergraph syntax."""
    for special in "\\':":
        value = value.replace(special, "\\" + special)
    for special in "\\'[],;":
        value = value.replace(special, "\\" + special)
    return value


def _subtitles_graph(ffmpeg_bin: str, subtitles: Path, fonts_dir: Path) -> str:
    graph = f"subtitles=filename={_filter_value(str(subtitles))}:fontsdir={_filter_value(str(fonts_dir))}"
    # Native ASS defaults to ASCII wrapping. Opt in when this build exposes
    # Unicode line breaking so unspaced CJK text can wrap like the preview.
    options = _run([ffmpeg_bin, "-hide_banner", "-h", "filter=subtitles"], "FFMPEG_BIN")
    if any(line.split()[:1] == ["wrap_unicode"] for line in options.stdout.splitlines()):
        graph += ":wrap_unicode=1"
    return graph


def _encode(ffmpeg_bin: str, command: list[str], length: float, on_progress: Callable[[float], None]) -> None:
    """Run an ffmpeg encode that prints `-progress` on stdout, reporting the share of `length` done."""
    try:
        with TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as errors:
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors, text=True) as process:
                assert process.stdout is not None
                try:
                    for line in process.stdout:
                        key, _, value = line.strip().partition("=")
                        # out_time_us is in microseconds; "N/A" before the first frame.
                        if key == "out_time_us" and value.lstrip("-").isdigit() and length > 0:
                            on_progress(min(max(int(value) / 1e6 / length, 0.0), 1.0))
                except BaseException:
                    process.kill()
                    raise
            errors.seek(0)
            message = errors.read().strip()
    except OSError:
        raise ToolMissingError(f"Cannot run {ffmpeg_bin}; check FFMPEG_BIN in .env") from None
    if process.returncode != 0:
        last = message.splitlines()[-1] if message else f"ffmpeg exited with code {process.returncode}"
        raise MediaError(f"The video could not be rendered: {last}")


def burn_in(
    ffmpeg_bin: str,
    source: Path,
    subtitles: Path,
    fonts_dir: Path,
    target: Path,
    length: float,
    on_progress: Callable[[float], None],
    *, window: tuple[float, float] | None = None,
) -> None:
    """H.264 + AAC MP4 at the source resolution with the ASS subtitles drawn in by
    libass using only the bundled fonts. Reports the share of `length` encoded."""
    graph = _subtitles_graph(ffmpeg_bin, subtitles, fonts_dir)
    # Seek at the input to avoid decoding the preceding footage. Preserve source
    # timestamps through libass, then rebase the short clip with an output seek.
    seek = ["-copyts", "-start_at_zero", "-ss", str(window[0])] if window else []
    clip = ["-ss", str(window[0]), "-t", str(window[1])] if window else []
    command = [
        ffmpeg_bin, "-v", "error", "-nostats", "-y", *seek, *_SOURCE_INPUT, "-i", str(source),
        "-map", "0:v:0", "-map", "0:a:0?", "-vf", graph, *clip,
        "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        "-progress", "pipe:1", "-f", "mp4", str(target),
    ]
    _encode(ffmpeg_bin, command, length, on_progress)



@dataclass(frozen=True)
class Retained:
    """One retained stretch of the source, in microseconds, and whether a cut joins it to its neighbour."""

    start: int
    end: int
    join_before: bool
    join_after: bool


def _seconds_arg(microseconds: int) -> str:
    return f"{microseconds / MICROSECONDS:.6f}"


def edit_graph(retained: list[Retained], *, subtitles: str | None, has_audio: bool, fade_us: int, scale: int | None) -> str:
    """The filtergraph that hard-cuts the video at each join and concatenates the retained stretches.

    Captions are drawn on the whole source first, so they keep their Source Time
    anchors. Fades shape only the audio samples beside a join, so the edit keeps
    its duration and its Cue timing.
    """
    count = len(retained)
    video = ",".join(filter(None, [subtitles, f"scale=-2:{scale}" if scale else None])) or "null"
    parts = [f"[0:v:0]{video}[vs]"]

    def fan(label: str, kind: str) -> list[str]:
        if count == 1:
            return [label]
        outputs = [f"[{kind}{index}]" for index in range(count)]
        parts.append(f"{label}{'a' if kind == 'a' else ''}split={count}{''.join(outputs)}")
        return outputs

    video_in = fan("[vs]", "v")
    audio_in = fan("[0:a:0]", "a") if has_audio else []
    joined = []
    for index, stretch in enumerate(retained):
        span = f"start={_seconds_arg(stretch.start)}:end={_seconds_arg(stretch.end)}"
        parts.append(f"{video_in[index]}trim={span},setpts=PTS-STARTPTS[V{index}]")
        joined.append(f"[V{index}]")
        if has_audio:
            chain = [f"atrim={span}", "asetpts=PTS-STARTPTS"]
            length = stretch.end - stretch.start
            fade = min(fade_us, length // 2)
            if fade > 0 and stretch.join_before:
                chain.append(f"afade=t=in:st=0:d={_seconds_arg(fade)}")
            if fade > 0 and stretch.join_after:
                chain.append(f"afade=t=out:st={_seconds_arg(length - fade)}:d={_seconds_arg(fade)}")
            parts.append(f"{audio_in[index]}{','.join(chain)}[A{index}]")
            joined.append(f"[A{index}]")
    outputs = "[v][a]" if has_audio else "[v]"
    parts.append(f"{''.join(joined)}concat=n={count}:v=1:a={int(has_audio)}{outputs}")
    return ";".join(parts)


def render_edit(
    ffmpeg_bin: str,
    source: Path,
    subtitles: Path | None,
    fonts_dir: Path,
    target: Path,
    retained: list[Retained],
    length: float,
    on_progress: Callable[[float], None],
    *, has_audio: bool, fade_us: int = 0, proxy: bool = False,
) -> None:
    """MP4 of only the `retained` source stretches, hard-cut at each join.

    `proxy` makes a small, fast copy for reviewing a join; otherwise the quality
    matches `burn_in`. Reports the share of `length` (the edit's duration) encoded.
    """
    graph = _subtitles_graph(ffmpeg_bin, subtitles, fonts_dir) if subtitles else None
    filters = edit_graph(retained, subtitles=graph, has_audio=has_audio, fade_us=fade_us, scale=360 if proxy else None)
    quality = ["-crf", "30", "-preset", "ultrafast"] if proxy else ["-crf", "20", "-preset", "veryfast"]
    command = [
        ffmpeg_bin, "-v", "error", "-nostats", "-y", *_SOURCE_INPUT, "-i", str(source),
        "-filter_complex", filters, "-map", "[v]", *(["-map", "[a]"] if has_audio else []),
        "-c:v", "libx264", *quality, "-pix_fmt", "yuv420p",
        *(["-c:a", "aac", "-b:a", "96k" if proxy else "192k"] if has_audio else []),
        "-movflags", "+faststart", "-progress", "pipe:1", "-f", "mp4", str(target),
    ]
    _encode(ffmpeg_bin, command, length, on_progress)


def _rotation(stream: dict) -> int:
    for side_data in stream.get("side_data_list", []):
        if "rotation" in side_data:
            return int(side_data["rotation"])
    return 0


def _packet_duration(ffprobe_bin: str, path: Path, origin: float | None, limit: int) -> float:
    """Measure packet extent without retaining every packet in memory."""
    command = [
        ffprobe_bin, "-v", "error", *_SOURCE_INPUT, "-of", "compact",
        "-show_entries", "packet=pts_time,dts_time,duration_time", str(path),
    ]
    duration = 0.0
    try:
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as process:
            assert process.stdout is not None
            try:
                for line in process.stdout:
                    fields = dict(field.split("=", 1) for field in line.strip().split("|") if "=" in field)
                    start = _seconds(fields.get("pts_time"))
                    if start is None:
                        start = _seconds(fields.get("dts_time"))
                    if start is None:
                        continue
                    if origin is None:
                        origin = start
                    end = start - origin + (_seconds(fields.get("duration_time")) or 0.0)
                    duration = max(duration, end)
                    if duration > limit:
                        _check_duration(duration, limit)
            except BaseException:
                process.kill()
                raise
            if process.wait() != 0:
                raise MediaError(CORRUPT)
    except OSError as error:
        if error.errno != errno.ENOENT:
            raise
        raise ToolMissingError(f"Cannot run {ffprobe_bin}; check FFPROBE_BIN in .env") from None
    return duration


def _ffprobe(ffprobe_bin: str, path: Path, *args: str) -> dict:
    command = [ffprobe_bin, "-v", "error", "-of", "json", *args, str(path)]
    result = _run(command, "FFPROBE_BIN")
    if result.returncode != 0:
        raise MediaError(UNSUPPORTED if "not on whitelist" in result.stderr else CORRUPT)
    return json.loads(result.stdout)


def _run(command: list[str], setting: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(command, capture_output=True, text=True, errors="replace")
    except OSError:
        raise ToolMissingError(f"Cannot run {command[0]}; check {setting} in .env") from None

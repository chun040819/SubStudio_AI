"""Agent exports with a confirmation the user approves (p1-expansion #38).

Q48: an export the Agent proposes shows format, language, Display Mode, filename, duration, resolution,
style limits and what it would overwrite, then waits. Approval is bound to a digest of that card and
to the Project revision, so a card that went stale is refused. The output is always new: a filename
is a plain name (no directories) that may not be the source video, and nothing outside the Project's
own export or render slots is ever written.

SRT, VTT and ASS are built when approved and kept with the receipt, so the download is what was
confirmed even if the Project changes afterwards. MP4 starts the usual Render Job; the download is
offered only once that Job is done, and a failed render leaves the previous video as it was.
"""

import hashlib
import json
import re
from collections.abc import Callable
from pathlib import PurePosixPath
from typing import Any, Literal

from app import agent, agent_plan, ass, assistant, projectdb, render, timeline
from app import subtitles
from app.agent_plan import InvalidPlan
from app.config import Settings
from app.projects import ProjectStore
from app.subtitles import DisplayMode

Format = Literal["srt", "vtt", "ass", "mp4"]
_UNSAFE = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|]')
MAX_NAME = 120

STYLE_LIMITS = {
    "srt": ["Text and timing only: colors, fonts, highlights and effects are not included"],
    "vtt": ["Text and timing only: colors, fonts, highlights and effects are not included"],
    "ass": ["Styles and highlights are written; word effects depend on the player"],
    "mp4": ["Captions are burned into the picture and cannot be changed afterwards"],
}


class ExportRequest(agent._Strict):
    revisionId: str
    format: Format
    displayMode: DisplayMode | None = None
    filename: str | None = None
    """A plain name. Never a path; the extension follows the format."""


class ExportApproval(agent._Strict):
    messageId: str
    digest: str
    revisionId: str | None = None
    replacePrevious: bool = False
    """Must be true when the card says a previous render would be replaced."""


def _name(project: dict, request: ExportRequest, mode: DisplayMode) -> str:
    default = subtitles.filename(project, request.format, mode)
    if request.filename is None:
        return default
    name = request.filename.strip()
    if not name or len(name) > MAX_NAME or _UNSAFE.search(name) or name.startswith(".") or ".." in name:
        raise InvalidPlan("INVALID_PATH", "Use a plain filename, not a path")
    stem = name[: -len(request.format) - 1] if name.lower().endswith("." + request.format) else name
    final = f"{stem}.{request.format}"
    source = PurePosixPath(project["video"]["file"]).name
    if final.lower() == source.lower() or PurePosixPath(final).name != final:
        raise InvalidPlan("SOURCE_OVERWRITE", "That filename is the source video; choose another name")
    return final


def card(project: dict, request: ExportRequest) -> dict:
    """What the user confirms. Pure: reads the Project, writes nothing."""
    mode = request.displayMode or project.get("displayMode") or "original"
    cues = project.get("cues") or []
    language = {"original": project.get("sourceLang"), "translation": project.get("targetLang"), "bilingual": "bi"}[mode]
    blockers, warnings = [], []
    if not cues:
        blockers.append("NO_CUES")
    if mode != "original" and not any(cue.get("translation") for cue in cues):
        blockers.append("NO_TRANSLATION")
    if mode != "original" and any(cue.get("translationStale") for cue in cues):
        warnings.append("Some Translations are out of date and are exported as they are")
    edl = timeline.Timeline.from_project(project)
    video = project["video"]
    previous = project.get("render") if request.format == "mp4" else None
    style_limits = list(STYLE_LIMITS[request.format])
    if edl.cuts and request.format != "mp4":
        style_limits.append("Cue times stay in Source Time; the cuts are not applied to this file")
    return {
        "format": request.format, "language": language, "displayMode": mode, "filename": _name(project, request, mode),
        "durationSec": edl.preview_us / timeline.MICROSECONDS if request.format == "mp4" else
        max((cue["end"] for cue in cues), default=0.0),
        "resolution": {"width": video.get("width"), "height": video.get("height")} if request.format == "mp4" else None,
        "hasAudio": video.get("hasAudio") if request.format == "mp4" else None,
        "styleLimits": style_limits,
        "overwrite": {"output": "new", "replacesPreviousRender": bool(previous),
                      "previousDisplayMode": previous and previous.get("displayMode"), "sourceProtected": True},
        "warnings": warnings, "blockers": blockers,
    }


def _digest(project_id: str, revision: str, shown: dict) -> str:
    payload = json.dumps([project_id, revision, shown], sort_keys=True, ensure_ascii=False, default=str)
    return "sha256:" + hashlib.sha256(payload.encode()).hexdigest()


def propose(store: ProjectStore, project_id: str, conversation_id: str, request: ExportRequest) -> dict:
    """Record a confirmation card in the conversation. Nothing is exported."""
    project = store.read(project_id)
    if request.revisionId != project["revisionId"]:
        raise projectdb.RevisionConflict("The Project changed. Request the export again")
    shown = card(project, request)
    return assistant.append_result(
        store, project_id, conversation_id, revision_id=project["revisionId"], draft_id=None, kind="exportProposal",
        body=f"Export {shown['filename']}",
        data={"request": request.model_dump(mode="json"), "view": shown,
              "digest": _digest(project_id, project["revisionId"], shown)},
        operation_ids=[], refs=[], next_target=None,
    )


def _proposal(store: ProjectStore, project_id: str, conversation_id: str, message_id: str) -> dict:
    message = assistant.read_message(store, project_id, conversation_id, message_id)
    if message["kind"] != "exportProposal":
        raise agent.ApprovalConflict("Approve the exact export card shown in this conversation")
    return message


def _content(settings: Settings, store: ProjectStore, project_id: str, project: dict, shown: dict) -> tuple[str, str]:
    kind, mode = shown["format"], shown["displayMode"]
    if kind == "ass":
        return render.captions(settings, store, project_id, project, mode, render.CaptionOptions()), ass.MEDIA_TYPE
    return subtitles.render(project.get("cues") or [], kind, mode, project["style"]["order"]), subtitles.MEDIA_TYPES[kind]


def approve(
    store: ProjectStore, settings: Settings, project_id: str, conversation_id: str, approval: ExportApproval,
    start_render: Callable[[DisplayMode], str],
) -> dict:
    """Run the confirmed export. `start_render` starts the Render Job and returns its ID."""
    if receipt := assistant.find_message(store, project_id, conversation_id, "exportApproved", approval.messageId):
        return receipt
    proposal = _proposal(store, project_id, conversation_id, approval.messageId)
    data = proposal["data"]
    if data["digest"] != approval.digest:
        raise agent.ApprovalConflict("Approve the exact export card shown in this conversation")
    project = store.read(project_id)
    if project["revisionId"] != proposal["revisionId"] or approval.revisionId not in (None, project["revisionId"]):
        raise projectdb.RevisionConflict("The Project changed after this export was proposed. Request it again")
    shown = card(project, ExportRequest.model_validate(data["request"]))
    if _digest(project_id, project["revisionId"], shown) != data["digest"]:
        raise agent.ApprovalConflict("The export card is out of date. Request it again")
    if shown["blockers"]:
        raise InvalidPlan(shown["blockers"][0], "This export cannot be made as it is")
    if shown["overwrite"]["replacesPreviousRender"] and not approval.replacePrevious:
        raise agent.ApprovalConflict("Confirm that the previous rendered video is replaced")
    result: dict[str, Any] = {"callId": approval.messageId, "filename": shown["filename"], "format": shown["format"]}
    if shown["format"] == "mp4":
        result["jobId"] = start_render(shown["displayMode"])
    else:
        result["content"], result["mediaType"] = _content(settings, store, project_id, project, shown)
    return assistant.append_result(
        store, project_id, conversation_id, revision_id=project["revisionId"], draft_id=None, kind="exportApproved",
        body=f"Exporting {shown['filename']}", data=result, operation_ids=[], refs=[], next_target=None,
    )


def read(store: ProjectStore, project_id: str, conversation_id: str, message_id: str, job_status: Callable[[str], dict]) -> dict:
    """The card, whether it was approved, and a download only once the output exists."""
    proposal = _proposal(store, project_id, conversation_id, message_id)
    receipt = assistant.find_message(store, project_id, conversation_id, "exportApproved", message_id)
    out: dict[str, Any] = {"messageId": message_id, "view": proposal["data"]["view"], "digest": proposal["data"]["digest"],
                           "approved": receipt is not None, "job": None, "ready": False}
    if receipt is None:
        return out
    if jid := receipt["data"].get("jobId"):
        job = job_status(jid)
        out["job"] = {key: job.get(key) for key in ("id", "status", "progress", "message", "error")}
        out["ready"] = job.get("status") == "done"
    else:
        out["ready"] = True
    return out


def download(store: ProjectStore, project_id: str, conversation_id: str, message_id: str,
             job_status: Callable[[str], dict]) -> dict:
    """What to send for an approved export, or an error if it is not complete."""
    state = read(store, project_id, conversation_id, message_id, job_status)
    receipt = assistant.find_message(store, project_id, conversation_id, "exportApproved", message_id)
    if receipt is None or not state["ready"]:
        raise agent.ApprovalConflict("This export is not finished")
    if (jid := receipt["data"].get("jobId")) and job_status(jid).get("id") != jid:
        raise agent.ApprovalConflict("A later render replaced this export")
    return receipt["data"]

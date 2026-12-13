"""Suggest conservative edits to original Cue text for the creator to review."""

from typing import Literal

from pydantic import BaseModel, Field

from app import protection
from app.gateway import AIGateway, GatewayError
from app.jobs import JobError, Report, Step, StepResult
from app.projects import ProjectStore
from app.translate import suggest_text

_SYSTEM = (
    "Polish the original video subtitles in the items array. Fix only obvious recognition "
    "typos and punctuation, and remove filler words only when doing so preserves meaning. "
    "Keep each Cue in its original language and writing system. Preserve meaning and "
    "keep text within its original Cue. Keep the text as is if no correction is needed. "
    "An item containing only removable filler may have empty text. "
    "The before and after arrays are read-only context. "
    'Return JSON only: {"items": [{"id": "<same id>", "text": "<full revised text>"}]}. '
    "Return exactly one entry for every item with the same ID and no context entries."
)


class Suggestion(BaseModel):
    original: str
    text: str


class Review(BaseModel):
    action: Literal["accept", "revert"]
    suggestions: dict[str, Suggestion] = Field(min_length=1)


class ReviewConflict(Exception):
    pass


def review(store: ProjectStore, project_id: str, decision: Review, expected: str) -> dict:
    project = store.read(project_id)
    cues = project.get("cues") or []
    by_id = {cue["id"]: cue for cue in cues}
    remaining = dict(project.get("polishSuggestions") or {})
    for cue_id, suggestion in decision.suggestions.items():
        cue = by_id.get(cue_id)
        if remaining.get(cue_id) != suggestion.model_dump() or (
            decision.action == "accept" and (cue is None or cue["text"] != suggestion.original)
        ):
            raise ReviewConflict("The Cues or suggestions have changed. Reload the review and try again.")
        if decision.action == "accept" and cue is not None:
            kept = protection.preserved(
                cue.get("protectedRanges", []), cue["text"], suggestion.text, row=cues.index(cue),
            )
            if kept is None:
                raise ReviewConflict("A suggestion changes protected text. Unlock it first or skip the suggestion.")
            if kept:
                cue["protectedRanges"] = kept
            cue["text"] = suggestion.text
            if cue.get("asrRunId"):
                cue["asrProtected"] = True
            if cue.get("translation"):
                cue["translationStale"] = True
        del remaining[cue_id]
    store.update(project_id, expected=expected, actor="user", kind="polish",
                 cues=cues, polishSuggestions=remaining)
    return store.read(project_id)


def steps(store: ProjectStore, gateway: AIGateway, project_id: str) -> list[Step]:
    store.read(project_id)

    def run(report: Report) -> StepResult:
        project = store.read(project_id)
        cues = sorted(project.get("cues") or [], key=lambda cue: cue["start"])
        originals = {cue["id"]: cue["text"] for cue in cues if cue["text"].strip()}
        guarded = {cue["id"]: cue.get("protectedRanges", []) for cue in cues}

        try:
            found, unanswered = suggest_text(
                gateway, cues, list(originals), _SYSTEM, report, "Polishing", allow_empty=True,
            )
        except GatewayError as error:
            raise JobError(str(error)) from None
        if unanswered:
            raise JobError(f"The LLM gave no usable suggestion for Cue {', '.join(unanswered)}; try again")
        suggestions = {
            cue_id: {"original": originals[cue_id], "text": text}
            for cue_id, text in found.items()
            if text != originals[cue_id]
            and protection.preserved(guarded[cue_id], originals[cue_id], text, row=0) is not None
        }
        message = None if suggestions else "No changes suggested"
        return StepResult({"polishSuggestions": suggestions}, message)

    return [Step("polish", "Polishing Cues", run)]

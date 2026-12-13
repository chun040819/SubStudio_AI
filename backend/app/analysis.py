"""Dependency checks for derived analysis (ADR 0008).

A result derived from a Cue (a Translation, an alignment, a semantic annotation)
records what it was computed from. After an edit, each recorded dependency is
compared with the current one, so only results whose inputs changed are redone.
Restyling touches no dependency, so it never invalidates anything.
"""

import hashlib
import json
import unicodedata

# Neighbouring Cues on each side that a context-aware result read.
CONTEXT = 5

DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "source": ("source", "range"),
    "translation": ("text", "context", "model", "prompt", "settings"),
    "alignment": ("text", "source", "range", "model", "settings"),
    "semantic": ("text", "context", "source", "model", "prompt", "settings"),
}
_VERSION = 1
WORD_TOLERANCE = 0.05
"""Seconds an aligned word may overrun its audio or overlap its neighbour."""


def skippable(char: str) -> bool:
    """Whitespace and punctuation: aligners often leave them out of word text."""
    return unicodedata.category(char)[0] in "ZPC"


def digest(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def fingerprint(cues: list[dict], cue_id: str, kind: str, env: dict[str, str] | None = None) -> dict[str, str]:
    """What `kind` of result for this Cue would depend on right now.

    `env` names the model, prompt and settings in force; a dependency it omits
    hashes as empty.
    """
    ordered = sorted(cues, key=lambda cue: cue["start"])
    position = next(index for index, cue in enumerate(ordered) if cue["id"] == cue_id)
    cue = ordered[position]
    neighbours = ordered[max(0, position - CONTEXT) : position] + ordered[position + 1 : position + 1 + CONTEXT]
    available = {
        "text": digest(cue["text"]),
        "context": digest([(c["id"], c["text"]) for c in neighbours]),
        "source": digest(cue.get("asrRunId"), cue.get("parentCueIds", [])),
        "range": digest(cue["start"], cue["end"]),
        **{name: digest((env or {}).get(name, "")) for name in ("model", "prompt", "settings")},
    }
    return {name: available[name] for name in DEPENDENCIES[kind]}


def record(cue: dict, kind: str, deps: dict[str, str]) -> dict:
    """The Cue with a record of what `kind` of result it now holds depends on."""
    analysis = {**cue.get("analysis", {}), kind: {"version": _VERSION, "deps": deps}}
    return {**cue, "analysis": analysis}


def _readable(kind: str, stored: object) -> dict[str, str] | None:
    if kind not in DEPENDENCIES or not isinstance(stored, dict) or stored.get("version") != _VERSION:
        return None
    deps = stored.get("deps")
    names = DEPENDENCIES[kind]
    if not isinstance(deps, dict) or set(deps) != set(names) or not all(isinstance(v, str) for v in deps.values()):
        return None
    return deps


def timed_words(cue: dict) -> list | None:
    """The word times a projection across cuts may rely on, or None.

    A Cue's forced alignment counts only while the text, audio and time range it
    was computed from are unchanged; another model being configured since does
    not move the speech. A Cue that was never aligned offers whatever words it
    was stored with.
    """
    held = cue.get("alignment")
    if not isinstance(held, dict):
        return cue.get("words")
    records = cue.get("analysis")
    recorded = _readable("alignment", records.get("alignment")) if isinstance(records, dict) else None
    if held.get("status") != "aligned" or recorded is None:
        return None
    now = fingerprint([cue], cue["id"], "alignment")
    if any(recorded[name] != now[name] for name in ("text", "source", "range")):
        return None
    return held.get("words")


def assess(cues: list[dict], envs: dict[str, dict[str, str]] | None = None, *, present: dict[str, str] | None = None) -> dict:
    """Which recorded results are still valid.

    `present` names, per kind, the Cue field that holds a result a Cue should
    have a record for (e.g. {"translation": "translation"}); a Cue holding one
    without a record is stale as "unrecorded". The scope becomes "full" when a
    record cannot be read, since then no one can say what it still depends on.
    """
    envs = envs or {}
    found: dict[str, dict] = {}
    scope = "local"
    for cue in cues:
        entry: dict[str, dict] = {}
        analysis = cue.get("analysis", {})
        if not isinstance(analysis, dict):
            analysis, scope = {}, "full"
        for kind, stored in analysis.items():
            deps = _readable(kind, stored)
            if deps is None:
                scope = "full"
                entry[kind] = {"status": "unknown", "reasons": ["unreadable"]}
                continue
            now = fingerprint(cues, cue["id"], kind, envs.get(kind))
            reasons = [name for name in DEPENDENCIES[kind] if deps[name] != now[name]]
            if kind == "translation" and cue.get("translationStale"):
                reasons.append("flagged")
            entry[kind] = {"status": "stale" if reasons else "valid", "reasons": reasons}
        for kind, field in (present or {}).items():
            if kind not in analysis and cue.get(field):
                entry[kind] = {"status": "stale", "reasons": ["unrecorded"]}
        if entry:
            found[cue["id"]] = entry
    stale: dict[str, list[str]] = {}
    for cue_id, kinds in found.items():
        for kind, result in kinds.items():
            if result["status"] != "valid":
                stale.setdefault(kind, []).append(cue_id)
    return {"scope": scope, "cues": found, "staleIds": stale}

"""Projects as the MVP saved them: a folder with `project.json` and no database."""

import json
from pathlib import Path

from app import style
from app.config import Settings
from tests import media_fixtures as media


def legacy_project(settings: Settings, tmp_path: Path, number: int = 1, *, cues: bool = True) -> dict:
    project_id = f"p_20260101_{number:08x}"
    folder = settings.data_dir / "projects" / project_id
    folder.mkdir(parents=True)
    source = media.no_audio(tmp_path / f"legacy-{number}.mp4")
    (folder / "source.mp4").write_bytes(source.read_bytes())
    document: dict = {
        "id": project_id,
        "name": f"Legacy {number}",
        "createdAt": "2026-01-01T00:00:00+00:00",
        "updatedAt": f"2026-01-0{number}T00:00:00+00:00",
        "video": {"file": "source.mp4", "durationSec": 2.0, "width": 320, "height": 180,
                  "hasAudio": False, "codec": "h264"},
        "style": style.default(),
    }
    if cues:
        document |= {
            "sourceLang": "en",
            "targetLang": "zh-TW",
            "displayMode": "bilingual",
            "nextCueNumber": 4,
            "cues": [
                {"id": "c_0001", "start": 0.0, "end": 1.2, "text": "hello", "translation": "你好",
                 "translationStale": False, "translationEdited": True},
                {"id": "c_0003", "start": 1.25, "end": 2.0, "text": "world", "translation": None,
                 "translationStale": False, "translationEdited": False},
            ],
            "polishSuggestions": {"c_0003": {"original": "world", "text": "World"}},
        }
    (folder / "project.json").write_text(json.dumps(document, ensure_ascii=False), "utf-8")
    return document

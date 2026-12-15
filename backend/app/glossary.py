"""Portable Project Glossary (p1-expansion #19).

Each Project owns its terms in `project.db`. Importing replaces that Project's
glossary with copies of the incoming entries, so the Project it was exported
from is never touched. A glossary only informs later review; it never edits Cues.
"""

import csv
import io
import json
import re
import secrets
import sqlite3
import unicodedata
from contextlib import closing
from pathlib import Path
from typing import Any

from app import migration
from app.projects import HistoryUnavailable, ProjectStore
from app.project_paths import project_path

COLUMNS = ("canonical", "aliases", "variants", "language", "domain", "note")
LIST_COLUMNS = ("aliases", "variants")
MAX_ENTRIES = 5000
MAX_LIST = 50
MAX_BYTES = 2_000_000
_LIMITS = {"canonical": 200, "language": 35, "domain": 100, "note": 2000}
_ITEM_LIMIT = 200
_LANGUAGE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$")

_SCHEMA = (
    "create table if not exists glossary_term ("
    "id text primary key, ordinal integer not null, canonical text not null, aliases text not null, "
    "variants text not null, language text not null, domain text not null, note text not null)",
    "create table if not exists glossary_meta (id integer primary key check (id = 1), version integer not null)",
)


class InvalidGlossary(Exception):
    def __init__(self, errors: list[dict]) -> None:
        super().__init__("; ".join(f"{e['path']}: {e['message']}" for e in errors) or "Invalid glossary")
        self.errors = errors


class GlossaryConflict(Exception):
    pass


def _database(store: ProjectStore, project_id: str) -> Path:
    path = project_path(store.folder(project_id), migration.DATABASE)
    if not path.is_file():
        raise HistoryUnavailable("Open the Project before editing its glossary")
    return path


def _connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    for statement in _SCHEMA:
        db.execute(statement)
    db.execute("insert or ignore into glossary_meta values (1, 0)")
    return db


def _clean(value: Any, path: str, limit: int, errors: list[dict], *, required: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        errors.append({"path": path, "message": "Must be text"})
        return ""
    text = unicodedata.normalize("NFC", value.replace("\r\n", "\n").replace("\r", "\n")).strip()
    if required and not text:
        errors.append({"path": path, "message": "Required"})
    elif len(text) > limit:
        errors.append({"path": path, "message": f"At most {limit} characters"})
    elif any(unicodedata.category(c) == "Cc" and c not in "\n\t" for c in text):
        errors.append({"path": path, "message": "Control characters are not allowed"})
    return text


def _words(value: Any, path: str, errors: list[dict]) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        errors.append({"path": path, "message": "Must be a list of text"})
        return []
    if len(value) > MAX_LIST:
        errors.append({"path": path, "message": f"At most {MAX_LIST} items"})
        return []
    found: list[str] = []
    for index, item in enumerate(value):
        text = _clean(item, f"{path}[{index}]", _ITEM_LIMIT, errors, required=True)
        if "\n" in text:
            errors.append({"path": f"{path}[{index}]", "message": "Must be a single line"})
        elif text and text not in found:
            found.append(text)
    return found


def validate(entries: Any) -> list[dict]:
    """Normalised entries, or InvalidGlossary naming every offending field."""
    errors: list[dict] = []
    if not isinstance(entries, list):
        raise InvalidGlossary([{"path": "entries", "message": "Must be a list"}])
    if len(entries) > MAX_ENTRIES:
        raise InvalidGlossary([{"path": "entries", "message": f"At most {MAX_ENTRIES} entries"}])
    clean: list[dict] = []
    seen: dict[tuple[str, str], int] = {}
    for index, raw in enumerate(entries):
        where = f"entries[{index}]"
        if not isinstance(raw, dict):
            errors.append({"path": where, "message": "Must be an object"})
            continue
        for key in raw.keys() - {"id", *COLUMNS}:
            errors.append({"path": f"{where}.{key}", "message": "Unknown field"})
        entry = {
            "canonical": _clean(raw.get("canonical"), f"{where}.canonical", _LIMITS["canonical"], errors, required=True),
            "aliases": _words(raw.get("aliases"), f"{where}.aliases", errors),
            "variants": _words(raw.get("variants"), f"{where}.variants", errors),
            "language": _clean(raw.get("language"), f"{where}.language", _LIMITS["language"], errors),
            "domain": _clean(raw.get("domain"), f"{where}.domain", _LIMITS["domain"], errors),
            "note": _clean(raw.get("note"), f"{where}.note", _LIMITS["note"], errors),
        }
        if entry["language"] and not _LANGUAGE.match(entry["language"]):
            errors.append({"path": f"{where}.language", "message": "Use a language tag such as en or zh-TW"})
        if entry["canonical"]:
            key = (entry["canonical"].casefold(), entry["language"].casefold())
            if key in seen:
                errors.append({"path": f"{where}.canonical", "message": f"Same term as entries[{seen[key]}]"})
            seen.setdefault(key, index)
        clean.append(entry)
    if errors:
        raise InvalidGlossary(errors)
    return clean


def parse_csv(text: str) -> list[dict]:
    """Rows of a CSV export; a list cell holds one item per line."""
    if len(text.encode()) > MAX_BYTES:
        raise InvalidGlossary([{"path": "csv", "message": "Too large"}])
    reader = csv.reader(io.StringIO(text.lstrip("﻿"), newline=""))
    try:
        header = next(reader, None)
        if header is None:
            raise InvalidGlossary([{"path": "csv", "message": "Missing header row"}])
        names = [name.strip() for name in header]
        if bad := [n for n in names if n not in COLUMNS] or (["canonical"] if "canonical" not in names else []):
            raise InvalidGlossary([{"path": "csv", "message": f"Header must use columns {', '.join(COLUMNS)}; check {bad[0]}"}])
        if len(set(names)) != len(names):
            raise InvalidGlossary([{"path": "csv", "message": "Duplicate column"}])
        entries: list[dict] = []
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue
            if len(row) != len(names):
                raise InvalidGlossary([{"path": f"entries[{len(entries)}]", "message": f"Expected {len(names)} columns, got {len(row)}"}])
            cells: dict[str, Any] = dict(zip(names, row))
            for key in LIST_COLUMNS:
                if key in cells:
                    cells[key] = [item for item in cells[key].replace("\r\n", "\n").split("\n") if item.strip()]
            entries.append(cells)
        return entries
    except csv.Error as error:
        raise InvalidGlossary([{"path": "csv", "message": str(error)}]) from error


def to_csv(entries: list[dict]) -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for entry in entries:
        writer.writerow(
            ["\n".join(entry[c]) if c in LIST_COLUMNS else entry[c] for c in COLUMNS]
        )
    return out.getvalue()


def read(store: ProjectStore, project_id: str) -> dict:
    with closing(_connect(_database(store, project_id))) as db:
        return _read(db)


def _read(db: sqlite3.Connection) -> dict:
    version = db.execute("select version from glossary_meta").fetchone()[0]
    items = [
        {"id": row[0], "canonical": row[1], "aliases": json.loads(row[2]), "variants": json.loads(row[3]),
         "language": row[4], "domain": row[5], "note": row[6]}
        for row in db.execute(
            "select id, canonical, aliases, variants, language, domain, note from glossary_term order by ordinal"
        )
    ]
    return {"version": version, "items": items}


def replace(store: ProjectStore, project_id: str, entries: Any, expected_version: int | None = None) -> dict:
    """Swap in a fresh copy of `entries`. Ids of this Project's own terms are kept; any other id is replaced."""
    clean = validate(entries)
    with closing(_connect(_database(store, project_id))) as db:
        db.execute("begin immediate")
        try:
            version = db.execute("select version from glossary_meta").fetchone()[0]
            if expected_version is not None and expected_version != version:
                raise GlossaryConflict("The glossary changed. Reload it before saving")
            known = {row[0] for row in db.execute("select id from glossary_term")}
            db.execute("delete from glossary_term")
            for ordinal, (entry, given) in enumerate(zip(clean, entries)):
                # A term keeps its id across edits; ids from elsewhere are never adopted.
                term_id = given.get("id") if given.get("id") in known else f"g_{secrets.token_hex(6)}"
                known.discard(term_id)
                db.execute(
                    "insert into glossary_term values (?, ?, ?, ?, ?, ?, ?, ?)",
                    (term_id, ordinal, entry["canonical"], json.dumps(entry["aliases"], ensure_ascii=False),
                     json.dumps(entry["variants"], ensure_ascii=False), entry["language"], entry["domain"], entry["note"]),
                )
            db.execute("update glossary_meta set version = ?", (version + 1,))
            document = _read(db)
            db.execute("commit")
            return document
        except BaseException:
            if db.in_transaction:
                db.execute("rollback")
            raise

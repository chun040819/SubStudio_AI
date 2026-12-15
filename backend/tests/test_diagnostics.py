import os
import time

from app import review_cache
from app.gateway import GatewayError, KeyStatus
from tests import media_fixtures
from tests.project_api import update_project
from tests.test_evidence import evidence
from tests.test_frames import run
from tests.test_generate import finish, generate, retry, segments
from tests.test_projects import upload
from tests.test_render import needs_libass
from tests.test_revision_history import move, restart
from tests.test_timeline import apply, micros

DAY_NS = 86_400_000_000_000


def test_diagnostics_reports_components_and_exports_only_safe_fields(client, settings, gateway):
    gateway.key_status = KeyStatus(False, f"Rejected {settings.api_key}")
    assert client.post("/api/providers/vision/probe").status_code == 200

    report = client.get("/api/diagnostics")
    assert report.status_code == 200
    data = report.json()
    assert data["components"]["ffmpeg"] is True
    assert data["provider"]["ok"] is False
    assert data["provider"]["tasks"]["vision"]["images"] == "verified"
    assert data["schemaVersion"] > 0
    assert settings.api_key not in report.text

    logs = client.get("/api/diagnostics?export=true")
    assert logs.status_code == 200
    assert logs.headers["content-disposition"] == "attachment; filename=substudio-diagnostics.json"
    assert logs.json()["events"] == []
    assert settings.api_key not in logs.text


def test_cleanup_preview_and_apply_keep_fresh_and_project_owned_files(client, settings, tmp_path, monkeypatch):
    project = upload(client, media_fixtures.tones(tmp_path / "source.mp4", (1, 0.5))).json()
    folder = settings.data_dir / "projects" / project["id"]
    cache = folder / "review-cache"
    cache.mkdir()
    now = time.time_ns()
    monkeypatch.setattr(review_cache.time, "time_ns", lambda: now)
    expired = cache / ("a" * 64 + ".mp4")
    fresh = cache / ("b" * 64 + ".mp4")
    invalid = cache / ("c" * 64 + ".part")
    recent_invalid = cache / ("d" * 64 + ".part")
    protected = folder / ("e" * 64 + ".mp4")
    for path, elapsed in ((expired, 7 * DAY_NS), (fresh, 7 * DAY_NS - 1),
                          (invalid, 30 * DAY_NS), (recent_invalid, 30 * DAY_NS - 1),
                          (protected, 31 * DAY_NS)):
        path.write_bytes(b"test")
        os.utime(path, ns=(now - elapsed, now - elapsed))

    url = "/api/storage/cleanup"
    preview = client.post(url, json={"dryRun": True}).json()
    assert preview["proxies"] == {"files": 1, "bytes": 4}
    assert preview["invalidCaches"] == {"files": 1, "bytes": 4}
    assert expired.exists() and invalid.exists()

    assert client.post(url, json={"dryRun": False, "token": preview["token"], "typo": True}).status_code == 422
    assert client.post(url, json={"dryRun": False, "token": preview["token"], "categories": ["proxies"]}).status_code == 409
    cleaned = client.post(url, json={"dryRun": False, "token": preview["token"]})
    assert cleaned.status_code == 200
    assert cleaned.json()["removed"] == {"files": 2, "bytes": 8}
    assert not expired.exists() and not invalid.exists()
    assert fresh.exists() and recent_invalid.exists() and protected.exists()
    assert client.get(f"/api/projects/{project['id']}").status_code == 200


@needs_libass
def test_expiry_after_reopen_preserves_history_drafts_runs_evidence_and_checkpoints(
    client, settings, gateway, tmp_path,
):
    project = upload(client, media_fixtures.tones(tmp_path / "speech.mp4", (6, 0.5))).json()
    url = f"/api/projects/{project['id']}"
    gateway.transcript = segments((0, 2, "private transcript"))
    job, generated = generate(client, project)
    assert job["status"] == "done"
    run(client, url, observe=True)
    frame = evidence(client, url)[0]
    image = client.get(frame["imageUrl"]).content
    runs = client.get(f"{url}/runs").json()
    edited = update_project(client, url, json={"cues": [{**generated["cues"][0], "text": "Private edit"}]}).json()
    apply(client, url, "remove", [micros(3, 4)], timeBase="source")
    draft = client.post(f"{url}/drafts", json={"name": "Private draft"}).json()
    proxy = client.get(f"{url}/timeline/proxy")
    assert proxy.status_code == 200
    assert client.get(f"{url}/timeline/proxy").content == proxy.content

    gateway.error = GatewayError(f"Provider echoed {settings.api_key} and private transcript")
    failed, _ = generate(client, project)
    assert failed["status"] == "failed"
    gateway.error = None
    age = time.time() - 31 * 86400
    folder = settings.data_dir / "projects" / project["id"]
    [cached] = (folder / "review-cache").glob("*.mp4")
    orphan = folder / "job-j_000000000001" / "chunks" / "0-6000-auto-Asr.json"
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"{}")
    for item in folder.rglob("*"):
        if item.is_file():
            os.utime(item, (age, age))

    with restart(settings) as reopened:
        assert not cached.exists()
        assert not orphan.exists()
        logs = reopened.get("/api/diagnostics?export=true")
        [event] = logs.json()["events"]
        assert event == {"event": "job.failed", "type": "generate", "jobId": failed["id"], "at": event["at"]}
        for private in (settings.api_key, "private transcript", "Private draft", "Private edit", "source.mp4"):
            assert private not in logs.text
        current = reopened.post(f"{url}/open").json()
        assert reopened.get(f"{url}/drafts").json() == draft
        assert reopened.get(f"{url}/runs").json() == runs
        assert reopened.get(frame["imageUrl"]).content == image
        assert reopened.get(f"{url}/timeline/proxy").status_code == 200
        assert retry(reopened, failed["id"]).status_code == 202
        assert finish(reopened, failed["id"])["status"] == "done"
        assert move(reopened, url, "undo", current)["cues"] == edited["cues"]
        [rebuilt] = (folder / "review-cache").glob("*.mp4")
        assert reopened.delete(url).status_code == 204
        assert not rebuilt.exists()


def test_cleanup_rechecks_the_preview_and_never_follows_links(client, settings, tmp_path):
    project = upload(client, media_fixtures.tones(tmp_path / "clip.mp4", (1, 0.5))).json()
    cache = settings.data_dir / "projects" / project["id"] / "review-cache"
    cache.mkdir()
    target = tmp_path / "retained.mp4"
    target.write_bytes(b"protected")
    old = time.time() - 31 * 86400
    os.utime(target, (old, old))
    (cache / ("a" * 64 + ".mp4")).symlink_to(target)
    os.link(target, cache / ("b" * 64 + ".part"))

    url = "/api/storage/cleanup"
    preview = client.post(url, json={"dryRun": True}).json()
    assert preview["proxies"] == preview["invalidCaches"] == {"files": 0, "bytes": 0}
    newer_candidate = cache / ("c" * 64 + ".mp4")
    newer_candidate.write_bytes(b"proxy")
    os.utime(newer_candidate, (old, old))
    assert client.post(url, json={"dryRun": False, "token": preview["token"]}).status_code == 409
    assert newer_candidate.exists()
    assert target.read_bytes() == b"protected"

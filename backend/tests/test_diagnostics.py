import os
import time

from app.gateway import GatewayError, KeyStatus
from tests.project_api import update_project
from tests.test_evidence import evidence
from tests.test_frames import run
from tests.test_generate import finish, generate, retry, segments
from tests.test_projects import upload
from tests.test_render import needs_libass
from tests.test_revision_history import move, restart
from tests.test_timeline import apply, micros
from tests import media_fixtures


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

    logs = client.get("/api/diagnostics/logs")
    assert logs.status_code == 200
    assert logs.headers["content-disposition"] == "attachment; filename=substudio-diagnostics.json"
    assert logs.json()["events"] == []
    assert settings.api_key not in logs.text


def test_cleanup_preview_and_apply_keep_fresh_and_project_owned_files(client, settings, tmp_path):
    project = upload(client, media_fixtures.tones(tmp_path / "source.mp4", (1, 0.5))).json()
    folder = settings.data_dir / "projects" / project["id"]
    cache = settings.data_dir / "review-cache"
    cache.mkdir()
    now = time.time()
    expired = cache / ("a" * 64 + ".mp4")
    fresh = cache / ("b" * 64 + ".mp4")
    invalid = cache / ("c" * 64 + ".part")
    recent_invalid = cache / ("d" * 64 + ".part")
    protected = folder / ("e" * 64 + ".mp4")
    for path, seconds in ((expired, 7 * 86400 + 1), (fresh, 7 * 86400 - 60),
                          (invalid, 30 * 86400 + 1), (recent_invalid, 30 * 86400 - 60),
                          (protected, 31 * 86400)):
        path.write_bytes(b"test")
        os.utime(path, (now - seconds, now - seconds))

    url = "/api/diagnostics/cleanup"
    preview = client.get(url).json()
    assert preview["proxies"] == {"files": 1, "bytes": 4}
    assert preview["invalidCaches"] == {"files": 1, "bytes": 4}
    assert expired.exists() and invalid.exists()

    cleaned = client.post(url, json={"token": preview["token"]})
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
    [cached] = (settings.data_dir / "review-cache").glob("*.mp4")
    os.utime(cached, (age, age))
    for item in (settings.data_dir / "projects" / project["id"]).rglob("*"):
        if item.is_file():
            os.utime(item, (age, age))

    with restart(settings) as reopened:
        assert not cached.exists()
        logs = reopened.get("/api/diagnostics/logs")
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


def test_cleanup_rechecks_the_preview_and_never_follows_links(client, settings, tmp_path):
    cache = settings.data_dir / "review-cache"
    cache.mkdir(parents=True)
    target = tmp_path / "retained.mp4"
    target.write_bytes(b"protected")
    old = time.time() - 31 * 86400
    os.utime(target, (old, old))
    (cache / ("a" * 64 + ".mp4")).symlink_to(target)
    os.link(target, cache / ("b" * 64 + ".part"))

    url = "/api/diagnostics/cleanup"
    preview = client.get(url).json()
    assert preview["proxies"] == preview["invalidCaches"] == {"files": 0, "bytes": 0}
    newer_candidate = cache / ("c" * 64 + ".mp4")
    newer_candidate.write_bytes(b"proxy")
    os.utime(newer_candidate, (old, old))
    assert client.post(url, json={"token": preview["token"]}).status_code == 409
    assert newer_candidate.exists()
    assert target.read_bytes() == b"protected"

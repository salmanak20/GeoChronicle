"""AI generation with mocked providers.

These tests prove how GeoChronicle behaves for answers in each provider's documented format. They do not
prove that a real provider accepts the requests; docs/ai-provider-integration.md covers live validation.
"""
import base64
import json
import logging
import threading
import time

import httpx
import keyring
import pytest

from app.core.config import settings
from app.db import session as db_session
from app.models import GenerationJob, MediaAsset
from app.services import media
from app.services.generation import http, jobs
from app.services.generation.providers import PROVIDERS

HEADERS = {"X-Geo-Token": "test-only-token"}
KEY = "sk-test-0123456789abcdef"


@pytest.fixture(scope="session")
def samples(tmp_path_factory):
    """Small real files, so probing and decoding are tested for real."""
    folder = tmp_path_factory.mktemp("samples")

    def make(name, *args):
        result = media.run_tool("ffmpeg", ["-v", "error", "-y", *args, name], cwd=folder)
        assert result.returncode == 0, result.stderr
        return (folder / name).read_bytes()

    return {
        "png": make("a.png", "-f", "lavfi", "-i", "testsrc=s=64x36", "-frames:v", "1"),
        "jpg": make("a.jpg", "-f", "lavfi", "-i", "testsrc=s=64x36", "-frames:v", "1"),
        "mp4": make("a.mp4", "-f", "lavfi", "-i", "testsrc=s=64x36:r=10:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p"),
        "mp3": make("a.mp3", "-f", "lavfi", "-i", "sine=d=1", "-c:a", "libmp3lame"),
        "wav": make("a.wav", "-f", "lavfi", "-i", "sine=d=1:r=24000"),
    }


@pytest.fixture
def provider(monkeypatch):
    """Answers requests with `provider.handler` and records them."""

    class Mock:
        requests: list[httpx.Request] = []
        handler = staticmethod(lambda request: httpx.Response(500))

    mock = Mock()
    mock.requests = []

    def handle(request):
        request.read()
        mock.requests.append(request)
        return mock.handler(request)

    monkeypatch.setattr(http, "transport", httpx.MockTransport(handle))
    monkeypatch.setattr(http, "BACKOFF_SECONDS", 0)
    real_poll = http.poll
    monkeypatch.setattr(http, "poll", lambda name, check, *, interval, limit: real_poll(name, check, interval=0.01, limit=min(limit, 5)))
    return mock


@pytest.fixture
def project(client):
    for name in ("openai", "google", "runway", "elevenlabs"):
        keyring.set_password(settings.credential_service, name, KEY)
    return client.post("/api/v1/projects", headers=HEADERS, json={"name": "Silk Road", "topic": "Trade"}).json()["id"]


def b64(data):
    return base64.b64encode(data).decode()


def start(client, project, kind="image", provider="openai", model="gpt-image-2.6-flare", prompt="A caravan at dawn", **values):
    return client.post(f"/api/v1/projects/{project}/generation/jobs", headers=HEADERS, json={"kind": kind, "provider": provider, "model": model, "prompt": prompt, **values})


def get(client, project, job_id):
    return client.get(f"/api/v1/projects/{project}/generation/jobs/{job_id}", headers=HEADERS).json()


def settle(client, project, response):
    assert response.status_code == 202, response.text
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        job = get(client, project, response.json()["id"])
        if job["status"] not in jobs.ACTIVE:
            return job
        time.sleep(0.02)
    raise AssertionError(f"The job did not finish: {job}")


def generated_files(project):
    folder = jobs.folder_for(project)
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()) if folder.is_dir() else []


# ── Adapters ──────────────────────────────────────────────────────────────────

def test_openai_images_are_requested_checked_stored_and_imported_once(client, project, provider, samples):
    provider.handler = lambda request: httpx.Response(200, json={"data": [{"b64_json": b64(samples["png"])}, {"b64_json": b64(samples["png"])}]})
    job = settle(client, project, start(client, project, aspect="9:16", resolution="2K", quality="high", count=2))
    assert (job["status"], job["progress"], job["error"], len(job["files"])) == ("completed", 100, None, 2)
    assert job["created_at"].endswith("Z") and job["finished_at"].endswith("Z")  # Otherwise the app shows the wrong hour.
    request = provider.requests[0]
    assert str(request.url) == "https://api.openai.com/v1/images/generations" and request.headers["authorization"] == f"Bearer {KEY}"
    assert json.loads(request.content) == {"model": "gpt-image-2.6-flare", "prompt": "A caravan at dawn", "n": 2, "size": "1440x2560", "quality": "high", "output_format": "png"}
    file = job["files"][0]
    assert (file["kind"], file["width"], file["height"], file["asset_id"]) == ("image", 64, 36, None)
    base = f"/api/v1/projects/{project}/generation/files/{file['id']}"
    assert client.get(f"{base}/content", headers=HEADERS).content == samples["png"]
    assert client.get(f"{base}/thumbnail", headers=HEADERS).headers["content-type"] == "image/jpeg"

    asset = client.post(f"{base}/import", headers=HEADERS).json()
    assert (asset["name"], asset["kind"], asset["available"]) == ("A caravan at dawn (1).png", "image", True)
    assert asset["details"]["generated"]["model"] == "gpt-image-2.6-flare"
    assert client.post(f"{base}/import", headers=HEADERS).json()["id"] == asset["id"]
    assert len(client.get(f"/api/v1/projects/{project}/production/assets", headers=HEADERS).json()) == 1

    # Removing the generation keeps the imported copy.
    assert client.delete(f"/api/v1/projects/{project}/generation/jobs/{job['id']}", headers=HEADERS).status_code == 204
    assert generated_files(project) == []
    assert client.get(f"/api/v1/projects/{project}/production/assets/{asset['id']}/content", headers=HEADERS).content == samples["png"]


def test_every_openai_size_follows_the_published_limits():
    for sizes in PROVIDERS["openai"].sizes.values():
        for aspect, size in sizes.items():
            width, height = map(int, size.split("x"))
            a, b = map(int, aspect.split(":"))
            assert width % 16 == height % 16 == 0 and max(width, height) <= 3840 and 655_360 <= width * height <= 8_294_400
            assert abs(width / height - a / b) < 0.02, (aspect, size)


def test_google_images_keep_what_arrived_when_a_later_one_fails(client, project, provider, samples):
    def handler(request):
        if len(provider.requests) == 3:
            return httpx.Response(429, headers={"retry-after": "30"}, json={"error": {"code": 429, "message": "slow", "status": "RESOURCE_EXHAUSTED"}})
        return httpx.Response(200, json={"steps": [{"type": "thought"}, {"type": "model_output", "content": [{"type": "image", "data": b64(samples["jpg"]), "mime_type": "image/jpeg"}]}]})

    provider.handler = handler
    job = settle(client, project, start(client, project, provider="google", model="gemini-nano-banana-3", count=3, resolution="2K", aspect="16:9"))
    assert job["status"] == "completed" and len(job["files"]) == 2 and job["error_code"] == "partial_result"
    assert job["error"] == "2 of 3 pictures arrived. Google Gemini is limiting requests. Try again in 30 seconds."
    request = provider.requests[0]
    assert str(request.url) == "https://generativelanguage.googleapis.com/v1beta/interactions"
    assert request.headers["x-goog-api-key"] == KEY and request.headers["api-revision"] == "2026-05-20" and KEY not in str(request.url)
    assert json.loads(request.content)["response_format"] == {"type": "image", "mime_type": "image/jpeg", "aspect_ratio": "16:9", "image_size": "2K"}


def test_google_video_is_polled_and_downloaded_with_a_start_picture(client, project, provider, samples, tmp_path):
    picture = tmp_path / "start.png"
    picture.write_bytes(samples["png"])
    asset = client.post(f"/api/v1/projects/{project}/production/assets", headers=HEADERS, json={"path": str(picture)}).json()
    states = iter(["PROCESSING", "ACTIVE"])

    def handler(request):
        if request.url.path.endswith("/interactions"):
            return httpx.Response(200, json={"steps": [{"type": "model_output", "content": [{"type": "video", "uri": "https://generativelanguage.googleapis.com/v1beta/files/abc-123:download?alt=media"}]}]})
        if request.url.path.endswith(":download"):
            if request.url.host == "generativelanguage.googleapis.com":
                return httpx.Response(302, headers={"location": "https://storage.example.com/signed"})
        if request.url.host == "storage.example.com":
            return httpx.Response(200, content=samples["mp4"])
        return httpx.Response(200, json={"state": next(states)})

    provider.handler = handler
    job = settle(client, project, start(client, project, kind="video", provider="google", model="gemini-omni-1.2-flash", duration=5, aspect="9:16", resolution="1080p", image_asset_id=asset["id"]))
    assert job["status"] == "completed", job
    assert job["files"][0]["kind"] == "video" and 900 <= job["files"][0]["duration_ms"] <= 1100
    body = json.loads(provider.requests[0].content)
    assert body["input"][0]["data"] == b64(samples["png"]) and body["response_format"]["duration"] == "5s"
    # The key is not passed on to the storage host.
    assert "x-goog-api-key" in provider.requests[-2].headers and "x-goog-api-key" not in provider.requests[-1].headers


def test_google_speech_sends_the_style_apart_from_the_script(client, project, provider, samples):
    provider.handler = lambda request: httpx.Response(200, json={"steps": [{"type": "model_output", "content": [{"type": "audio", "data": b64(samples["wav"])}]}]})
    job = settle(client, project, start(client, project, kind="speech", provider="google", model="gemini-3.8-flash-tts", prompt="In 1453 the city fell.", voice="Charon", style="calm documentary narrator"))
    assert job["status"] == "completed" and job["files"][0]["kind"] == "audio" and job["files"][0]["duration_ms"] == 1000
    body = json.loads(provider.requests[0].content)
    text = body["input"][0]["content"][0]
    assert text["text"] == "In 1453 the city fell." and text["annotations"] == [{"type": "speech_metadata", "style": "calm documentary narrator"}]
    assert body["generation_config"] == {"speech_config": [{"voice": "Charon"}]}


def runway(samples, statuses, **extra):
    states = iter(statuses)

    def handler(request):
        if request.method == "POST":
            return httpx.Response(200, json={"id": "17f20503-6c24-4c16-946b-35dbbce2af2f"})
        if request.method == "DELETE":
            return httpx.Response(204)
        if request.url.host == "cdn.example.com":
            return httpx.Response(extra.get("download", 200), content=samples["mp4"])
        return httpx.Response(200, json=next(states))

    return handler


def test_runway_video_reports_real_progress_and_downloads_without_the_key(client, project, provider, samples, monkeypatch):
    seen = []
    update = jobs._update
    monkeypatch.setattr(jobs, "_update", lambda job_id, **values: (seen.append((values.get("stage"), values.get("progress"))), update(job_id, **values))[1])
    provider.handler = runway(samples, [{"status": "PENDING"}, {"status": "RUNNING", "progress": 0.42}, {"status": "SUCCEEDED", "output": ["https://cdn.example.com/out.mp4?sig=1"]}])
    job = settle(client, project, start(client, project, kind="video", provider="runway", model="veo3.1", duration=6, aspect="16:9", resolution="1080p", negative_prompt="text", audio=True))
    assert job["status"] == "completed"
    assert json.loads(provider.requests[0].content) == {"model": "veo3.1", "promptText": "A caravan at dawn", "ratio": "1920:1080", "duration": 6, "audio": True, "negativePrompt": "text"}
    assert provider.requests[0].url.path == "/v1/text_to_video" and provider.requests[0].headers["x-runway-version"] == "2024-11-06"
    assert ("Waiting in the Runway queue", None) in seen and ("Runway is creating the video", 42.0) in seen
    assert "authorization" not in provider.requests[-1].headers


def test_runway_failures_and_expired_results(client, project, provider, samples):
    provider.handler = runway(samples, [{"status": "FAILED", "failureCode": "SAFETY.INPUT.TEXT", "failure": "x"}])
    job = settle(client, project, start(client, project, kind="video", provider="runway", model="gen4.5", duration=5))
    assert (job["status"], job["error_code"], job["files"]) == ("failed", "content_refused", [])
    provider.handler = runway(samples, [{"status": "SUCCEEDED", "output": ["https://cdn.example.com/out.mp4"]}], download=403)
    job = settle(client, project, start(client, project, kind="video", provider="runway", model="gen4.5", duration=5))
    assert job["error_code"] == "result_expired" and generated_files(project) == []


def test_retry_after_a_lost_download_collects_the_paid_result(client, project, provider, samples):
    done = {"status": "SUCCEEDED", "output": ["https://cdn.example.com/out.mp4"]}

    def drops(request):
        if request.url.host == "cdn.example.com":
            raise httpx.ConnectError("lost")
        return runway(samples, [done])(request)

    provider.handler = drops
    job = settle(client, project, start(client, project, kind="video", provider="runway", model="gen4.5", duration=5))
    assert job["error_code"] == "download_failed"
    provider.requests.clear()
    provider.handler = runway(samples, [done])
    again = settle(client, project, client.post(f"/api/v1/projects/{project}/generation/jobs/{job['id']}/retry", headers=HEADERS))
    assert again["status"] == "completed" and again["id"] != job["id"]
    assert not [request for request in provider.requests if request.method == "POST"]


def test_elevenlabs_speech_and_voices(client, project, provider, samples):
    def handler(request):
        if request.url.path == "/v2/voices":
            page = request.url.params.get("next_page_token")
            voice = {"voice_id": "21m00Tcm4TlvDq8ikWAM" if page else "AZnzlk1XvdvUeBnXmlld", "name": "Rachel" if page else "Domi", "labels": {"accent": "american"}}
            return httpx.Response(200, json={"voices": [voice, {"voice_id": "../bad"}], "has_more": not page, "next_page_token": None if page else "two"})
        return httpx.Response(200, content=samples["mp3"])

    provider.handler = handler
    voices = client.get("/api/v1/ai/providers/elevenlabs/voices", headers=HEADERS).json()
    assert [voice["name"] for voice in voices] == ["Domi", "Rachel"] and voices[0]["description"] == "american"
    job = settle(client, project, start(client, project, kind="speech", provider="elevenlabs", model="eleven_flash_v2_5", prompt="The empire grew.", voice=voices[1]["id"], voice_name="Rachel", speed=0.9, language="en", voice_settings={"stability": 0.4}))
    assert job["status"] == "completed" and job["request"]["voice_name"] == "Rachel"
    request = provider.requests[-1]
    assert request.url.path == "/v1/text-to-speech/21m00Tcm4TlvDq8ikWAM" and request.headers["xi-api-key"] == KEY
    assert json.loads(request.content) == {"text": "The empire grew.", "model_id": "eleven_flash_v2_5", "voice_settings": {"stability": 0.4, "speed": 0.9}, "language_code": "en"}


# ── Errors ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("response", "code"), [
    (httpx.Response(401, json={"error": {"message": f"Incorrect API key provided: {KEY}", "code": "invalid_api_key"}}), "invalid_credentials"),
    (httpx.Response(429, json={"error": {"message": "quota", "code": "insufficient_quota"}}), "insufficient_credits"),
    (httpx.Response(429, json={"error": {"message": "slow down", "code": "rate_limit_exceeded"}}), "rate_limited"),
    (httpx.Response(400, json={"error": {"message": "blocked", "code": "moderation_blocked"}}), "content_refused"),
    (httpx.Response(400, json={"error": {"message": f"bad size for {KEY}", "code": "invalid_value"}}), "request_rejected"),
    (httpx.Response(503, text="<html>down</html>"), "provider_unavailable"),
    (httpx.Response(200, text="not json"), "invalid_response"),
    (httpx.Response(200, json={"data": []}), "invalid_response"),
    (httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(b"MZ not a picture").decode()}]}), "invalid_response"),
    (httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(b"\x89PNG\r\n\x1a\n broken").decode()}]}), "invalid_media"),
    (httpx.ReadTimeout("slow"), "timeout"),
    (httpx.ConnectError("offline"), "provider_unreachable"),
])
def test_provider_problems_become_clear_errors_without_a_second_paid_request(client, project, provider, response, code, caplog):
    def handler(request):
        if isinstance(response, Exception):
            raise response
        return response

    provider.handler = handler
    with caplog.at_level(logging.DEBUG):
        job = settle(client, project, start(client, project))
    assert (job["status"], job["error_code"]) == ("failed", code)
    assert job["error"] and KEY not in json.dumps(job) and KEY not in caplog.text
    assert len(provider.requests) == 1 and generated_files(project) == []


def test_unsafe_download_addresses_are_refused(client, project, provider, samples):
    for address in ("http://cdn.example.com/a.mp4", "https://127.0.0.1/a.mp4", "https://169.254.169.254/meta", "https://localhost/a", "file:///C:/Windows/win.ini"):
        provider.handler = runway(samples, [{"status": "SUCCEEDED", "output": [address]}])
        job = settle(client, project, start(client, project, kind="video", provider="runway", model="gen4.5", duration=5))
        assert job["error_code"] == "unsafe_download", address


def test_options_a_model_does_not_have_are_refused(client, project, provider):
    for values, words in (
        ({"negative_prompt": "text"}, "no negative prompt"), ({"aspect": "21:9"}, "aspect ratio 21:9"), ({"count": 9}, "at most 4"), ({"image_asset_id": 1}, "cannot start from a picture"), ({"duration": 5}, "no duration"), ({"audio": True}, "no sound setting"),
        ({"kind": "video", "provider": "runway", "model": "veo3.1", "duration": 5}, "duration 5 seconds"),
        ({"kind": "speech", "provider": "google", "model": "gemini-3.8-flash-tts"}, "Choose a Google Gemini voice"),
        ({"kind": "speech", "provider": "google", "model": "gemini-3.8-flash-tts", "voice": "Kore", "speed": 1.2}, "no speed setting"),
        ({"kind": "speech", "provider": "elevenlabs", "model": "eleven_flash_v2_5", "voice": "abc", "speed": 2}, "speed from 0.7 to 1.2"),
        ({"kind": "video"}, "not supported"), ({"voice": "../../etc"}, "Voice"), ({"prompt": "   "}, "Describe what to create"),
    ):
        response = start(client, project, **values)
        assert response.status_code == 422 and words in response.json()["detail"]["message"], (values, response.text)
    assert provider.requests == []


# ── Lifecycle ─────────────────────────────────────────────────────────────────

def test_cancel_stops_the_job_tells_the_provider_and_leaves_nothing(client, project, provider, samples):
    provider.handler = runway(samples, [{"status": "RUNNING", "progress": 0.1}] * 10_000)
    job = start(client, project, kind="video", provider="runway", model="gen4.5", duration=5).json()
    deadline = time.monotonic() + 10
    while get(client, project, job["id"])["stage"] != "Runway is creating the video" and time.monotonic() < deadline:
        time.sleep(0.01)
    cancelled = client.post(f"/api/v1/projects/{project}/generation/jobs/{job['id']}/cancel", headers=HEADERS).json()
    assert (cancelled["status"], cancelled["progress"]) == ("cancelled", None)
    while not any(request.method == "DELETE" for request in provider.requests) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert any(request.method == "DELETE" and request.url.path.endswith("46b-35dbbce2af2f") for request in provider.requests)
    count = len(provider.requests)
    time.sleep(0.1)
    assert len(provider.requests) == count and not jobs._work_folder(project, job["id"]).exists()
    assert get(client, project, job["id"])["status"] == "cancelled"


def test_a_cancelled_job_cannot_complete_while_its_file_is_being_checked(client, project, provider, samples, monkeypatch):
    checking, go = threading.Event(), threading.Event()
    describe = media.describe

    def slow(path, kind):
        checking.set()
        go.wait(5)
        return describe(path, kind)

    monkeypatch.setattr(media, "describe", slow)
    provider.handler = lambda request: httpx.Response(200, json={"data": [{"b64_json": b64(samples["png"])}]})
    job = start(client, project).json()
    assert checking.wait(10)
    threading.Timer(0.2, go.set).start()
    client.post(f"/api/v1/projects/{project}/generation/jobs/{job['id']}/cancel", headers=HEADERS)
    final = get(client, project, job["id"])
    assert (final["status"], final["files"]) == ("cancelled", []) and generated_files(project) == []


def test_restart_collects_provider_jobs_and_settles_the_rest(client, project, provider, samples):
    with db_session.SessionLocal() as db:
        request = {"prompt": "x", "count": 1, "image_asset_id": None, "resolution": "720p", "aspect": "16:9", "duration": 5, "negative_prompt": None, "audio": False}
        db.add_all([
            GenerationJob(project_id=project, kind="video", provider="runway", model="gen4.5", status="running", request=request, remote_id="17f20503-6c24-4c16-946b-35dbbce2af2f"),
            GenerationJob(project_id=project, kind="image", provider="openai", model="gpt-image-2.6-flare", status="running", request=request),
            GenerationJob(project_id=project, kind="image", provider="openai", model="gpt-image-2.6-flare", status="queued", request=request),
        ])
        db.commit()
        provider.handler = runway(samples, [{"status": "SUCCEEDED", "output": ["https://cdn.example.com/out.mp4"]}])
        jobs.recover(db)
    deadline = time.monotonic() + 10
    while get(client, project, 1)["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.02)
    first, second, third = (get(client, project, number) for number in (1, 2, 3))
    assert first["status"] == "completed" and not any(request.method == "POST" for request in provider.requests)
    assert second["error_code"] == third["error_code"] == "interrupted"
    assert "may still have charged" in second["error"] and "Nothing was charged" in third["error"]


def test_shutdown_leaves_collectable_jobs_for_the_next_start(client, project, provider, samples):
    provider.handler = runway(samples, [{"status": "RUNNING"}] * 10_000)
    job = start(client, project, kind="video", provider="runway", model="gen4.5", duration=5).json()
    deadline = time.monotonic() + 10
    while get(client, project, job["id"])["stage"] != "Runway is creating the video" and time.monotonic() < deadline:
        time.sleep(0.01)
    began = time.monotonic()
    jobs.manager.shutdown()
    assert time.monotonic() - began < 4 and not any(thread.name == "geochronicle-generation" for thread in threading.enumerate())
    assert get(client, project, job["id"])["status"] == "running" and not any(request.method == "DELETE" for request in provider.requests)


def test_limits_ownership_and_project_deletion(client, project, provider, samples):
    release = threading.Event()

    def handler(request):
        return httpx.Response(200, json={"id": "17f20503-6c24"}) if request.method == "POST" else httpx.Response(200, json={"status": "PENDING"}) if not release.is_set() else httpx.Response(404)

    provider.handler = handler
    started = [start(client, project, kind="video", provider="runway", model="gen4.5", duration=5) for _ in range(6)]
    assert [response.status_code for response in started] == [202] * 5 + [409]
    other = client.post("/api/v1/projects", headers=HEADERS, json={"name": "Other"}).json()["id"]
    job_id = started[0].json()["id"]
    assert client.get(f"/api/v1/projects/{other}/generation/jobs/{job_id}", headers=HEADERS).status_code == 404
    assert client.delete(f"/api/v1/projects/{project}/generation/jobs/{job_id}", headers=HEADERS).status_code == 409
    assert client.delete(f"/api/v1/projects/{project}", headers=HEADERS).status_code == 204
    assert not media.project_dir(project).exists()
    with db_session.SessionLocal() as db:
        assert db.query(GenerationJob).count() == 0 and db.query(MediaAsset).count() == 0


# ── Providers and keys ────────────────────────────────────────────────────────

def test_keys_go_only_to_the_credential_store(client, tmp_path, caplog, provider):
    provider.handler = lambda request: httpx.Response(200, json={"data": []})
    with caplog.at_level(logging.DEBUG):
        before = {row["id"]: row for row in client.get("/api/v1/ai/providers", headers=HEADERS).json()["providers"]}
        assert before["openai"]["status"] == "no_key"
        assert client.put("/api/v1/ai/credentials/openai", headers=HEADERS, json={"key": KEY}).status_code == 204
        checked = client.post("/api/v1/ai/providers/openai/check", headers=HEADERS)
        listing = client.get("/api/v1/ai/providers", headers=HEADERS)
        bad = client.put("/api/v1/ai/credentials/openai", headers=HEADERS, json={"key": KEY + " with spaces"})
        unknown = client.put("/api/v1/ai/credentials/openai", headers=HEADERS, json={"key": KEY, "extra": KEY})
    openai = next(row for row in listing.json()["providers"] if row["id"] == "openai")
    assert openai["status"] == "ready" and openai["last_check"]["ok"] and openai["has_key"]
    assert bad.status_code == unknown.status_code == 422
    for text in (checked.text, listing.text, bad.text, unknown.text, caplog.text):
        assert KEY not in text
    for file in tmp_path.rglob("*"):
        assert not file.is_file() or KEY.encode() not in file.read_bytes()
    assert keyring.get_password("GeoChronicle-tests", "openai") == KEY and keyring.get_password("GeoChronicle", "openai") is None
    assert client.delete("/api/v1/ai/credentials/openai", headers=HEADERS).status_code == 204
    assert client.delete("/api/v1/ai/credentials/openai", headers=HEADERS).status_code == 204
    assert client.put("/api/v1/ai/credentials/other", headers=HEADERS, json={"key": KEY}).status_code == 422
    assert client.get("/api/v1/ai/providers").status_code == 401


def test_a_rejected_key_a_switched_off_provider_and_defaults(client, project, provider):
    provider.handler = lambda request: httpx.Response(401, json={"detail": {"type": "authentication_error", "code": "invalid_api_key", "message": "no"}})
    rows = client.post("/api/v1/ai/providers/elevenlabs/check", headers=HEADERS).json()["providers"]
    assert next(row for row in rows if row["id"] == "elevenlabs")["status"] == "key_rejected"
    assert client.get("/api/v1/ai/providers/elevenlabs/voices", headers=HEADERS).status_code == 502
    client.put("/api/v1/ai/credentials/elevenlabs", headers=HEADERS, json={"key": KEY})
    rows = client.patch("/api/v1/ai/providers/openai", headers=HEADERS, json={"enabled": False}).json()["providers"]
    assert {row["id"]: row["status"] for row in rows} == {"openai": "disabled", "google": "ready", "runway": "ready", "elevenlabs": "ready"}
    assert start(client, project).json()["detail"]["code"] == "provider_disabled"
    choice = {"provider": "google", "model": "gemini-nano-banana-3"}
    assert client.put("/api/v1/ai/defaults", headers=HEADERS, json={"kind": "image", "choice": choice}).json()["defaults"] == {"image": choice, "video": None, "speech": None}
    assert client.put("/api/v1/ai/defaults", headers=HEADERS, json={"kind": "video", "choice": choice}).status_code == 422
    client.delete("/api/v1/ai/credentials/google", headers=HEADERS)
    assert start(client, project, provider="google", model="gemini-nano-banana-3").json()["detail"]["code"] == "credentials_missing"


def test_every_provider_checks_a_key_with_one_free_request(client, project, provider):
    provider.handler = lambda request: httpx.Response(200, json={"creditBalance": 1200})
    for name in PROVIDERS:
        provider.requests.clear()
        assert client.post(f"/api/v1/ai/providers/{name}/check", headers=HEADERS).status_code == 200
        assert [request.method for request in provider.requests] == ["GET"]
    runway_row = next(row for row in client.get("/api/v1/ai/providers", headers=HEADERS).json()["providers"] if row["id"] == "runway")
    assert runway_row["last_check"]["message"] == "1,200 credits left"


def test_database_status_and_manual_backup(client):
    created = client.post("/api/v1/system/backups", headers=HEADERS)
    assert created.status_code == 201 and created.json()["reason"] == "manual"
    status = client.get("/api/v1/system/database", headers=HEADERS).json()
    assert status["problems"] == [] and status["revision"] == "0012_ai_cameras_templates" and [row["name"] for row in status["backups"]] == [created.json()["name"]]

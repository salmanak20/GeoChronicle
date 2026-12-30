"""One adapter per AI provider.

Endpoints, fields, limits, and error formats follow each provider's published reference, checked on
2026-12-29. docs/ai-provider-integration.md lists the pages and explains what was left out on purpose.
"""
import base64
import binascii
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from app.services.generation import http
from app.services.generation.http import GenerationError

MAX_IMAGE_BYTES = 80 * 1024**2
MAX_AUDIO_BYTES = 200 * 1024**2
MAX_VIDEO_BYTES = 2 * 1024**3
LANDSCAPE_TO_SQUARE = ("16:9", "9:16", "1:1", "4:3", "3:4", "3:2", "2:3")


@dataclass(frozen=True)
class Model:
    """What a model can do. The app offers exactly these choices and the backend enforces them."""

    id: str
    label: str
    kind: str
    description: str = ""
    aspects: tuple[str, ...] = ()
    resolutions: tuple[str, ...] = ()
    durations: tuple[int, ...] = ()
    qualities: tuple[str, ...] = ()
    max_count: int = 1
    max_prompt: int = 4000
    negative_prompt: bool = False
    image_input: bool = False
    # Aspect ratios accepted together with a start picture, when they differ.
    image_aspects: tuple[str, ...] = ()
    audio_option: bool = False
    speed: tuple[float, float] | None = None
    style: bool = False
    voice_settings: bool = False
    language: bool = False


@dataclass
class Task:
    """One generation, with callbacks into the job that owns it."""

    model: Model
    request: dict[str, Any]
    key: str
    folder: Path
    picture: Path | None
    remote_id: str | None
    report: Callable[..., Awaitable[None]]  # (stage, progress=None)
    remember: Callable[[str], Awaitable[None]]  # Stores the provider's job ID.
    files: list[Path] = field(default_factory=list)

    def target(self, extension: str) -> Path:
        path = self.folder / f"result-{len(self.files) + 1}.{extension}"
        self.files.append(path)
        return path


def _picture_type(data: bytes) -> tuple[str, str] | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png", "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg", "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "image/webp"
    return None


def _decode(name: str, value: Any, limit: int) -> bytes:
    try:
        data = base64.b64decode(value, validate=True)
    except (binascii.Error, TypeError, ValueError) as exc:
        raise GenerationError("invalid_response", f"{name} returned a file that could not be read.") from exc
    if not data or len(data) > limit:
        raise GenerationError("invalid_response", f"{name} returned an empty or oversized file.")
    return data


def _save_picture(name: str, task: Task, value: Any) -> None:
    data = _decode(name, value, MAX_IMAGE_BYTES)
    kind = _picture_type(data)
    if kind is None:
        raise GenerationError("invalid_response", f"{name} did not return a PNG, JPEG, or WebP picture.")
    task.target(kind[0]).write_bytes(data)


def _read_picture(task: Task, limit: int) -> tuple[str, str]:
    """The start picture as (media type, base64)."""
    data = task.picture.read_bytes()
    kind = _picture_type(data)
    if kind is None:
        raise GenerationError("invalid_request", "The start picture must be a PNG, JPEG, or WebP image.")
    if len(data) > limit:
        raise GenerationError("invalid_request", f"The start picture is too large for this provider. Use one under {limit / 1024**2:.1f} MB.")
    return kind[1], base64.b64encode(data).decode("ascii")


class Provider:
    id = name = key_url = docs_url = ""
    # Name used in Windows Credential Manager.
    credential = ""
    models: tuple[Model, ...] = ()

    def headers(self, key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {key}"}

    async def validate(self, key: str) -> str | None:
        """Prove that the key works with a free request. May return a short account note."""
        raise NotImplementedError

    async def generate(self, task: Task) -> None:
        raise NotImplementedError

    async def cancel(self, key: str, remote_id: str) -> None:
        """Ask the provider to stop. Most cannot, so by default nothing is sent."""

    async def voices(self, key: str) -> list[dict]:
        return []

    def can_resume(self, kind: str) -> bool:
        return False

    def out(self) -> dict:
        return {"id": self.id, "name": self.name, "key_url": self.key_url, "docs_url": self.docs_url, "models": [asdict(model) for model in self.models]}


# ── OpenAI ────────────────────────────────────────────────────────────────────

class OpenAI(Provider):
    id, name, credential = "openai", "OpenAI", "openai"
    key_url, docs_url = "https://platform.openai.com/api-keys", "https://developers.openai.com/api/docs/guides/image-generation"
    base = "https://api.openai.com/v1"
    # Both edges are multiples of 16, at most 3840, with 655,360 to 8,294,400 pixels in total.
    sizes = {
        "1K": {"16:9": "1536x864", "9:16": "864x1536", "1:1": "1024x1024", "4:3": "1280x960", "3:4": "960x1280", "3:2": "1536x1024", "2:3": "1024x1536"},
        "2K": {"16:9": "2560x1440", "9:16": "1440x2560", "1:1": "2048x2048", "4:3": "2048x1536", "3:4": "1536x2048", "3:2": "2304x1536", "2:3": "1536x2304"},
        "4K": {"16:9": "3840x2160", "9:16": "2160x3840", "1:1": "2880x2880", "4:3": "3200x2400", "3:4": "2400x3200", "3:2": "3456x2304", "2:3": "2304x3456"},
    }
    models = tuple(
        Model(model, label, "image", description, aspects=LANDSCAPE_TO_SQUARE, resolutions=("1K", "2K", "4K"), qualities=("auto", "low", "medium", "high"), max_count=4, max_prompt=32000)
        for model, label, description in (
            ("gpt-image-2.6-flare", "GPT Image 2.6 Flare", "Quick iterations"),
            ("gpt-image-2.6-sunburst", "GPT Image 2.6 Sunburst", "Fine detail"),
        )
    )

    async def validate(self, key: str) -> None:
        await http.request_json(self.name, key, "GET", f"{self.base}/models", headers=self.headers(key), timeout=20)

    async def generate(self, task: Task) -> None:
        request = task.request
        await task.report(f"{self.name} is creating the picture" if request["count"] == 1 else f"{self.name} is creating {request['count']} pictures")
        data = await http.request_json(self.name, task.key, "POST", f"{self.base}/images/generations", headers=self.headers(task.key), timeout=600, json={
            "model": task.model.id, "prompt": request["prompt"], "n": request["count"], "size": self.sizes[request["resolution"]][request["aspect"]],
            "quality": request["quality"] or "auto", "output_format": "png",
        })
        pictures = data.get("data")
        if not isinstance(pictures, list) or not pictures:
            raise GenerationError("invalid_response", f"{self.name} returned no picture.")
        for picture in pictures[:request["count"]]:
            _save_picture(self.name, task, picture.get("b64_json") if isinstance(picture, dict) else None)


# ── Google Gemini ─────────────────────────────────────────────────────────────

GEMINI_VOICES = (
    "Zephyr Bright", "Puck Upbeat", "Charon Informative", "Kore Firm", "Fenrir Excitable", "Leda Youthful", "Orus Firm", "Aoede Breezy", "Callirrhoe Easy-going", "Autonoe Bright",
    "Enceladus Breathy", "Iapetus Clear", "Umbriel Easy-going", "Algieba Smooth", "Despina Smooth", "Erinome Clear", "Algenib Gravelly", "Rasalgethi Informative", "Laomedeia Upbeat",
    "Achernar Soft", "Alnilam Firm", "Schedar Even", "Gacrux Mature", "Pulcherrima Forward", "Achird Friendly", "Zubenelgenubi Casual", "Vindemiatrix Gentle", "Sadachbia Lively",
    "Sadaltager Knowledgeable", "Sulafat Warm",
)


class Google(Provider):
    id, name, credential = "google", "Google Gemini", "google"
    key_url, docs_url = "https://aistudio.google.com/apikey", "https://aistudio.google.com/docs/interactions"
    host = "generativelanguage.googleapis.com"
    base = f"https://{host}/v1beta"
    models = (
        Model("gemini-nano-banana-3", "Nano Banana 3", "image", "Detailed pictures up to 4K", aspects=LANDSCAPE_TO_SQUARE, resolutions=("1K", "2K", "4K"), max_count=4, max_prompt=20000),
        Model("gemini-3.1-flash-lite-image", "Nano Banana 2 Lite", "image", "Fastest and cheapest, 1K only", aspects=LANDSCAPE_TO_SQUARE, resolutions=("1K",), max_count=4, max_prompt=20000),
        Model("gemini-omni-1.2-flash", "Gemini Omni 1.2 Flash", "video", "Video with sound, 3 to 15 seconds", aspects=("16:9", "9:16"), resolutions=("720p", "1080p"), durations=tuple(range(3, 16)), max_prompt=8000, image_input=True),
        Model("gemini-3.8-flash-tts", "Gemini 3.8 Flash TTS", "speech", "Best quality. Detects the language from the text", max_prompt=10000, style=True),
        Model("gemini-3.8-flash-lite-tts", "Gemini 3.8 Flash-Lite TTS", "speech", "Faster and cheaper. Detects the language from the text", max_prompt=10000, style=True),
    )

    def headers(self, key: str) -> dict[str, str]:
        return {"x-goog-api-key": key, "Api-Revision": "2026-05-20"}

    def can_resume(self, kind: str) -> bool:
        return kind == "video"

    async def validate(self, key: str) -> None:
        await http.request_json(self.name, key, "GET", f"{self.base}/models?pageSize=1", headers=self.headers(key), timeout=20)

    async def voices(self, key: str) -> list[dict]:
        return [{"id": name, "name": name, "description": tone, "language": None} for name, tone in (voice.split(" ", 1) for voice in GEMINI_VOICES)]

    async def _interact(self, task: Task, content: Any, response_format: dict, kind: str, **extra) -> dict:
        """Run one interaction and return its last output block of the wanted kind."""
        data = await http.request_json(self.name, task.key, "POST", f"{self.base}/interactions", headers=self.headers(task.key), timeout=900, json={"model": task.model.id, "input": content, "response_format": response_format, **extra})
        blocks = [block for step in data.get("steps") or [] if isinstance(step, dict) and step.get("type") == "model_output" for block in step.get("content") or [] if isinstance(block, dict) and block.get("type") == kind]
        if not blocks:
            raise GenerationError("no_result", f"{self.name} returned no {kind}. It may have declined the prompt; change the wording and try again.")
        return blocks[-1]

    async def generate(self, task: Task) -> None:
        await {"image": self._images, "video": self._video, "speech": self._speech}[task.model.kind](task)

    async def _images(self, task: Task) -> None:
        request, count = task.request, task.request["count"]
        for number in range(count):
            await task.report(f"{self.name} is creating the picture" if count == 1 else f"{self.name} is creating picture {number + 1} of {count}", None if count == 1 else number * 100 / count)
            block = await self._interact(task, request["prompt"], {"type": "image", "mime_type": "image/jpeg", "aspect_ratio": request["aspect"], "image_size": request["resolution"]}, "image")
            _save_picture(self.name, task, block.get("data"))

    async def _video(self, task: Task) -> None:
        request, name = task.request, task.remote_id
        if name is None:
            content: Any = request["prompt"]
            if task.picture:
                mime, data = _read_picture(task, 14 * 1024**2)
                content = [{"type": "image", "data": data, "mime_type": mime}, {"type": "text", "text": f"Use this picture as the first frame. {request['prompt']}"}]
            await task.report(f"{self.name} is creating the video")
            block = await self._interact(task, content, {"type": "video", "aspect_ratio": request["aspect"], "resolution": request["resolution"], "duration": f"{request['duration']}s", "delivery": "uri"}, "video")
            if block.get("data"):  # Short clips may come back directly.
                task.target("mp4").write_bytes(_decode(self.name, block["data"], MAX_VIDEO_BYTES))
                return
            name = str(block.get("uri", "")).split("/files/")[-1].split(":")[0].split("?")[0]
            if not name.replace("-", "").replace("_", "").isalnum():
                raise GenerationError("invalid_response", f"{self.name} returned no usable video address.")
            await task.remember(name)

        async def ready() -> dict | None:
            state = (await http.request_json(self.name, task.key, "GET", f"{self.base}/files/{name}", headers=self.headers(task.key))).get("state")
            if state == "FAILED":
                raise GenerationError("generation_failed", f"{self.name} could not finish this video. Try again or change the prompt.")
            return {} if state == "ACTIVE" else None

        await task.report(f"{self.name} is preparing the video file")
        await http.poll(self.name, ready, interval=5, limit=20 * 60)
        await task.report("Downloading the video")
        await http.download(self.name, f"{self.base}/files/{name}:download?alt=media", task.target("mp4"), limit=MAX_VIDEO_BYTES, key=task.key, key_header=self.headers(task.key), key_host=self.host)

    async def _speech(self, task: Task) -> None:
        request = task.request
        text: dict[str, Any] = {"type": "text", "text": request["prompt"]}
        if request["style"]:
            text["annotations"] = [{"type": "speech_metadata", "style": request["style"]}]
        await task.report(f"{self.name} is recording the narration")
        block = await self._interact(task, [{"type": "user_input", "content": [text]}], {"type": "audio", "mime_type": "audio/wav"}, "audio", generation_config={"speech_config": [{"voice": request["voice"]}]})
        data = _decode(self.name, block.get("data"), MAX_AUDIO_BYTES)
        if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
            raise GenerationError("invalid_response", f"{self.name} did not return a WAV recording.")
        task.target("wav").write_bytes(data)


# ── Runway ────────────────────────────────────────────────────────────────────

class Runway(Provider):
    id, name, credential = "runway", "Runway", "runway"
    key_url, docs_url = "https://dev.runwayml.com/", "https://docs.dev.runwayml.com/api"
    base = "https://api.dev.runwayml.com/v1"
    ratios = {
        "720p": {"16:9": "1280:720", "9:16": "720:1280", "4:3": "1104:832", "3:4": "832:1104", "1:1": "960:960", "21:9": "1584:672"},
        "1080p": {"16:9": "1920:1080", "9:16": "1080:1920"},
    }
    models = (
        Model("gen4.5", "Gen-4.5", "video", "2 to 10 seconds, without sound", aspects=("16:9", "9:16"), image_aspects=("16:9", "9:16", "4:3", "3:4", "1:1", "21:9"), resolutions=("720p",), durations=tuple(range(2, 11)), max_prompt=1000, image_input=True),
        Model("veo3.1", "Veo 3.1", "video", "4, 6, or 8 seconds, with optional sound", aspects=("16:9", "9:16"), resolutions=("720p", "1080p"), durations=(4, 6, 8), max_prompt=1000, image_input=True, negative_prompt=True, audio_option=True),
        Model("veo3.1_fast", "Veo 3.1 Fast", "video", "Quicker and cheaper Veo 3.1", aspects=("16:9", "9:16"), resolutions=("720p", "1080p"), durations=(4, 6, 8), max_prompt=1000, image_input=True, negative_prompt=True, audio_option=True),
    )

    def headers(self, key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {key}", "X-Runway-Version": "2024-11-06"}

    def can_resume(self, kind: str) -> bool:
        return True

    async def validate(self, key: str) -> str | None:
        data = await http.request_json(self.name, key, "GET", f"{self.base}/organization", headers=self.headers(key), timeout=20)
        credits = data.get("creditBalance")
        return f"{credits:,} credits left" if isinstance(credits, int) else None

    async def cancel(self, key: str, remote_id: str) -> None:
        await http.request(self.name, key, "DELETE", f"{self.base}/tasks/{remote_id}", headers=self.headers(key), timeout=15)

    async def generate(self, task: Task) -> None:
        request, remote = task.request, task.remote_id
        if remote is None:
            body = {"model": task.model.id, "promptText": request["prompt"], "ratio": self.ratios[request["resolution"]][request["aspect"]], "duration": request["duration"]}
            if task.model.audio_option:
                body["audio"] = request["audio"]
            if request["negative_prompt"]:
                body["negativePrompt"] = request["negative_prompt"]
            if task.picture:
                # The encoded picture may be at most 5 MB, which is 3.3 MB before encoding.
                mime, data = _read_picture(task, int(3.3 * 1024**2))
                body["promptImage"] = f"data:{mime};base64,{data}"
            await task.report(f"Sending the request to {self.name}")
            created = await http.request_json(self.name, task.key, "POST", f"{self.base}/{'image_to_video' if task.picture else 'text_to_video'}", headers=self.headers(task.key), timeout=120, json=body)
            remote = str(created.get("id", ""))
            if not remote.replace("-", "").isalnum():
                raise GenerationError("invalid_response", f"{self.name} did not accept the request.")
            await task.remember(remote)

        async def check() -> dict | None:
            data = await http.request_json(self.name, task.key, "GET", f"{self.base}/tasks/{remote}", headers=self.headers(task.key))
            status, progress = data.get("status"), data.get("progress")
            if status == "SUCCEEDED":
                return data
            if status == "CANCELLED":
                raise GenerationError("generation_failed", f"This task was cancelled at {self.name}.")
            if status == "FAILED":
                raise self._failure(str(data.get("failureCode") or ""))
            waiting = status in ("PENDING", "THROTTLED")
            await task.report(f"Waiting in the {self.name} queue" if waiting else f"{self.name} is creating the video", progress * 100 if not waiting and isinstance(progress, (int, float)) else None)
            return None

        # The provider asks for at most one status request every five seconds.
        done = await http.poll(self.name, check, interval=6, limit=40 * 60)
        output = done.get("output")
        if not isinstance(output, list) or not output or not isinstance(output[0], str):
            raise GenerationError("invalid_response", f"{self.name} finished without a video.")
        await task.report("Downloading the video")
        await http.download(self.name, output[0], task.target("mp4"), limit=MAX_VIDEO_BYTES)

    def _failure(self, code: str) -> GenerationError:
        if "SAFETY" in code:
            return GenerationError("content_refused", f"{self.name} refused this request under its content rules. Change the prompt or picture and try again.")
        if code.startswith("ASSET.INVALID"):
            return GenerationError("request_rejected", f"{self.name} could not use the start picture. Try another one.")
        if code.startswith("THIRD_PARTY"):
            return GenerationError("provider_unavailable", "This model is not available right now. Try again later or choose another model.")
        return GenerationError("generation_failed", f"{self.name} could not finish this video. Try again or change the prompt.")


# ── ElevenLabs ────────────────────────────────────────────────────────────────

class ElevenLabs(Provider):
    id, name, credential = "elevenlabs", "ElevenLabs", "elevenlabs"
    key_url, docs_url = "https://elevenlabs.io/app/settings/api-keys", "https://elevenlabs.io/docs/api-reference/text-to-speech/convert"
    base = "https://api.elevenlabs.io"
    models = (
        Model("eleven_multilingual_v2", "Multilingual v2", "speech", "Steady, natural narration in many languages", max_prompt=10000, speed=(0.7, 1.2), voice_settings=True),
        Model("eleven_v4", "Eleven v4", "speech", "Most expressive. Does not support a speed setting", max_prompt=20000, voice_settings=True, language=True),
        Model("eleven_flash_v2_5", "Flash v2.5", "speech", "Fast and inexpensive", max_prompt=20000, speed=(0.7, 1.2), voice_settings=True, language=True),
    )

    def headers(self, key: str) -> dict[str, str]:
        return {"xi-api-key": key}

    async def validate(self, key: str) -> None:
        await http.request_json(self.name, key, "GET", f"{self.base}/v2/voices?page_size=1", headers=self.headers(key), timeout=20)

    async def voices(self, key: str) -> list[dict]:
        rows: list[dict] = []
        token = ""
        for _ in range(5):
            data = await http.request_json(self.name, key, "GET", f"{self.base}/v2/voices", headers=self.headers(key), timeout=30, params={"page_size": 100, "sort": "name", "sort_direction": "asc", **({"next_page_token": token} if token else {})})
            for voice in data.get("voices") or []:
                if isinstance(voice, dict) and isinstance(voice.get("voice_id"), str) and voice["voice_id"].isalnum():
                    labels = voice.get("labels") if isinstance(voice.get("labels"), dict) else {}
                    about = [str(labels[label]) for label in ("gender", "age", "accent", "use_case") if labels.get(label)]
                    rows.append({"id": voice["voice_id"], "name": str(voice.get("name") or "Unnamed voice")[:120], "description": ", ".join(about)[:200], "language": labels.get("language")})
            token = data.get("next_page_token") if data.get("has_more") else ""
            if not token:
                break
        return rows

    async def generate(self, task: Task) -> None:
        request, settings = task.request, task.request["voice_settings"] or {}
        voice_settings = {key: settings[key] for key in ("stability", "similarity_boost", "style") if settings.get(key) is not None}
        if task.model.speed and request["speed"] != 1:
            voice_settings["speed"] = request["speed"]
        body: dict[str, Any] = {"text": request["prompt"], "model_id": task.model.id}
        if voice_settings:
            body["voice_settings"] = voice_settings
        if task.model.language and request["language"]:
            body["language_code"] = request["language"]
        await task.report(f"{self.name} is recording the narration")
        audio = await http.request(self.name, task.key, "POST", f"{self.base}/v1/text-to-speech/{request['voice']}?output_format=mp3_44100_128", headers=self.headers(task.key), timeout=600, limit=MAX_AUDIO_BYTES, json=body)
        if not audio.startswith((b"ID3", b"\xff")):
            raise GenerationError("invalid_response", f"{self.name} did not return an MP3 recording.")
        task.target("mp3").write_bytes(audio)


PROVIDERS: dict[str, Provider] = {provider.id: provider for provider in (OpenAI(), Google(), Runway(), ElevenLabs())}
KINDS = ("image", "video", "speech")


def find_model(provider_id: str, model_id: str, kind: str) -> tuple[Provider, Model]:
    provider = PROVIDERS.get(provider_id)
    model = next((model for model in provider.models if model.id == model_id and model.kind == kind), None) if provider else None
    if model is None:
        raise GenerationError("unknown_model", f"This {kind} model is not supported.")
    return provider, model

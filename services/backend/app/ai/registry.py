"""Every Gemini model GeoChronicle offers. When Google changes its models, this is the only file to update.

Checked against https://aistudio.google.com/docs/models, /docs/pricing, and /docs/deprecations on December 30, 2026.
"""
from dataclasses import dataclass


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
    paid_only: bool = False  # Google's free tier does not include it.


@dataclass(frozen=True)
class TextModel:
    id: str
    label: str
    description: str
    paid_only: bool


@dataclass(frozen=True)
class TextTask:
    id: str
    label: str
    thinking: str  # Every text model below supports low, medium, and high.


LANDSCAPE_TO_SQUARE = ("16:9", "9:16", "1:1", "4:3", "3:4", "3:2", "2:3")

GEMINI_MEDIA = (
    Model("gemini-nano-banana-3", "Nano Banana 3", "image", "Detailed pictures up to 4K", aspects=LANDSCAPE_TO_SQUARE, resolutions=("1K", "2K", "4K"), max_count=4, max_prompt=20000, paid_only=True),
    Model("gemini-3.1-flash-lite-image", "Nano Banana 2 Lite", "image", "Fastest and cheapest, 1K only", aspects=LANDSCAPE_TO_SQUARE, resolutions=("1K",), max_count=4, max_prompt=20000, paid_only=True),
    Model("gemini-omni-1.2-flash", "Gemini Omni 1.2 Flash", "video", "Video with sound, 3 to 15 seconds", aspects=("16:9", "9:16"), resolutions=("720p", "1080p"), durations=tuple(range(3, 16)), max_prompt=8000, image_input=True, paid_only=True),
    Model("gemini-3.8-flash-tts", "Gemini 3.8 Flash TTS", "speech", "Best quality. Detects the language from the text", max_prompt=40000, style=True),
    Model("gemini-3.8-flash-lite-tts", "Gemini 3.8 Flash-Lite TTS", "speech", "Faster and cheaper. Detects the language from the text", max_prompt=40000, style=True),
)

TEXT_MODELS = (
    TextModel("gemini-helium", "Gemini Helium", "Recommended. Capable and quick", paid_only=False),
    TextModel("gemini-4-neon", "Gemini Neon", "Deeper reasoning", paid_only=True),
    TextModel("gemini-4-carbon", "Gemini Carbon", "Strongest and slowest", paid_only=True),
    TextModel("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite", "Fastest and cheapest", paid_only=False),
)
DEFAULT_TEXT_MODEL = "gemini-helium"
# From the most to the least expensive. If Google no longer offers a model, the next one is used, so a replacement never costs more.
BY_PRICE = ("gemini-4-carbon", "gemini-4-neon", "gemini-helium", "gemini-3.5-flash-lite")

TEXT_TASKS = (
    TextTask("research", "Research", "medium"),
    TextTask("analysis", "Geopolitical analysis", "high"),
    TextTask("script", "Scripts", "medium"),
    TextTask("scenes", "Storyboard scenes", "medium"),
    TextTask("fact_check", "Fact-checking", "medium"),
)
THINKING = {task.id: task.thinking for task in TEXT_TASKS}


def text_model(model_id: str | None) -> TextModel | None:
    return next((model for model in TEXT_MODELS if model.id == model_id), None)


def label(model_id: str) -> str:
    return next((model.label for model in (*TEXT_MODELS, *GEMINI_MEDIA) if model.id == model_id), model_id)


def paid_only(model_id: str) -> bool:
    return any(model.id == model_id and model.paid_only for model in (*TEXT_MODELS, *GEMINI_MEDIA))

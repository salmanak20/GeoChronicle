"""Long narration: split it where a speaker would pause, and join the recordings again."""
import io
import re
import wave

from app.services.generation.http import GenerationError

PART_CHARACTERS = 4000  # About four and a half minutes, well inside the limit of eleven.
PAUSE_SECONDS = 0.35


def split(text: str, limit: int = PART_CHARACTERS) -> list[str]:
    """Parts of at most `limit` characters, cut between paragraphs, else sentences, else words. No word is lost."""
    parts: list[str] = []
    current = ""
    for piece in _pieces(text.strip(), limit):
        if current and len(current) + len(piece) > limit:
            parts.append(current.strip())
            current = ""
        current += piece
    return [*parts, current.strip()] if current.strip() else parts


def _pieces(text: str, limit: int) -> list[str]:
    result = []
    for paragraph in re.findall(r"[^\n]+\n*|\n+", text):
        if len(paragraph) <= limit:
            result.append(paragraph)
            continue
        # Sentences may end with Latin, Arabic, Urdu, Hindi, Chinese, or Japanese punctuation.
        for sentence in re.findall(r".+?(?:[.!?؟۔।。！？]+[\"'’”)\]]*\s*|$)", paragraph, re.S):
            while len(sentence) > limit:
                cut = sentence.rfind(" ", 1, limit) + 1 or limit
                result.append(sentence[:cut])
                sentence = sentence[cut:]
            result.append(sentence)
    return result


def join(recordings: list[bytes]) -> bytes:
    if len(recordings) == 1:
        return recordings[0]
    target, layout = io.BytesIO(), None
    try:
        with wave.open(target, "wb") as out:
            for recording in recordings:
                with wave.open(io.BytesIO(recording), "rb") as part:
                    found = (part.getnchannels(), part.getsampwidth(), part.getframerate())
                    if layout is None:
                        layout = found
                        out.setnchannels(found[0])
                        out.setsampwidth(found[1])
                        out.setframerate(found[2])
                    elif found != layout:
                        raise GenerationError("invalid_response", "The parts of this narration came back in different sound formats, so they could not be joined.")
                    else:
                        out.writeframes(bytes(round(PAUSE_SECONDS * found[2]) * found[0] * found[1]))
                    out.writeframes(part.readframes(part.getnframes()))
    except (wave.Error, EOFError) as exc:
        raise GenerationError("invalid_response", "A part of this narration could not be read.") from exc
    return target.getvalue()

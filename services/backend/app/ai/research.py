"""Historical research: from the user's own links, from a search provider, or from general knowledge.

Google Search is deliberately not used. Its terms do not allow the results to be stored, and research here is a
saved record: https://aistudio.google.com/docs/terms#grounding-with-google-search
"""
import asyncio
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import update

from app.ai import prompts
from app.ai.engine import Answer, ask
from app.db import session as db_session
from app.models import ResearchSession
from app.services.content import persist_research
from app.services.generation.http import GenerationError
from app.services.generation.jobs import manager
from app.services.providers import NotConfigured, ProviderUnavailable

logger = logging.getLogger("geochronicle.ai")
ACTIVE = ("pending", "running")
READ, UNREAD = "success", {"paywall": "It is behind a paywall", "unsafe": "Google considers it unsafe"}


def _canonical(url: str) -> str:
    return url.split("#", 1)[0].rstrip("/")


def _key(url: str) -> str:
    """Addresses that differ only in ways that do not matter count as the same page."""
    return re.sub(r"^https?://(www\.)?", "", _canonical(url), flags=re.I).lower()


def _strings(value: Any, limit: int, length: int) -> list[str]:
    return [str(item)[:length] for item in value[:limit] if isinstance(item, (str, int, float))] if isinstance(value, list) else []


def gather(topic: str, configuration: dict[str, Any], search: Any) -> list[dict[str, Any]]:
    """Search results, each address once, with their provenance."""
    seen, sources = set(), []
    for result in search.search(topic, limit=configuration.get("source_limit", 8)):
        url = _canonical(result["url"])
        if url and _key(url) not in seen:
            seen.add(_key(url))
            sources.append({**result, "url": url})
    if not sources:
        raise ProviderUnavailable("The search found no usable sources, so no research was saved. Change the topic or add your own links.")
    return sources


def understand(answer: Answer, found: list[dict[str, Any]], links: list[str]) -> dict[str, Any]:
    """Keep only what can be traced. A page that could not be read is never a source, whatever the answer says."""
    data, status = answer.data, {_key(url): state for url, state in answer.links.items()}
    notes = {_key(str(note.get("url", ""))): note for note in data.get("sources") or [] if isinstance(note, dict)}
    sources, unread, known = list(found), [], {_key(source["url"]): source["url"] for source in found}
    for link in links:
        if _key(link) in known:
            continue
        state = status.get(_key(link), "error")
        if state != READ:
            unread.append({"url": link, "reason": UNREAD.get(state, "It could not be opened")})
            continue
        note = notes.get(_key(link), {})
        known[_key(link)] = link
        sources.append({
            "url": link, "title": str(note.get("title") or urlsplit(link).hostname)[:500], "publisher": str(note.get("publisher") or "")[:300] or None, "published_date": str(note.get("published") or "")[:40] or None,
            "summary": str(note.get("summary") or "")[:12000] or None, "source_type": "other", "provenance": {"provider": "gemini_url_context", "added_by": "user"},
        })
    if links and not sources:
        raise GenerationError("sources_unreadable", "None of the links could be read, so no research was saved. Check that the pages open without a login, or use other ones.")

    def urls(item: dict, name: str) -> list[str]:
        value = item.get(name)
        return list(dict.fromkeys(known[_key(url)] for url in value if isinstance(url, str) and _key(url) in known)) if isinstance(value, list) else []

    claims = [
        {"text": str(item["text"]).strip()[:4000], "category": item.get("category", "fact"), "source_urls": urls(item, "source_urls"), "supporting_source_urls": urls(item, "supporting_source_urls"),
         "contradicting_source_urls": urls(item, "contradicting_source_urls"), "evidence": str(item.get("evidence") or "")[:4000], "uncertainty": str(item.get("uncertainty") or "").strip()[:500] or None}
        for item in data.get("claims") or [] if isinstance(item, dict) and str(item.get("text") or "").strip()
    ]
    events = [
        {"date": str(item.get("date") or "")[:80], "title": str(item["title"])[:300], "description": str(item.get("description") or "")[:2000], "uncertain": bool(item.get("uncertain")) or not urls(item, "source_urls"), "source_urls": urls(item, "source_urls")}
        for item in (data.get("events") or [])[:100] if isinstance(item, dict) and item.get("title")
    ]
    return {
        "sources": sources, "claims": claims, "events": events, "overview": str(data.get("overview") or "")[:12000], "perspectives": _strings(data.get("perspectives"), 30, 2000),
        "basis": "sources" if sources else "general_knowledge", "unread_links": unread, "model": answer.model, "note": answer.note,
    }


async def research(topic: str, configuration: dict[str, Any], search: Any, ai: Any, project_id: int | None = None) -> dict[str, Any]:
    links = list(dict.fromkeys(_canonical(link) for link in configuration.get("source_urls") or []))
    if links and not hasattr(ai, "answer"):
        raise ProviderUnavailable("Only Google Gemini can read links. Choose it as the text provider, or remove the links.")
    if search is None and not links and not hasattr(ai, "answer"):
        raise ProviderUnavailable("This text provider needs a search provider for research. Turn on Tavily, or use Google Gemini.")
    found = await asyncio.to_thread(gather, topic, configuration, search) if search is not None else []
    excerpts = [{"url": row["url"], "title": row["title"], "publisher": row.get("publisher"), "content": (row.get("content") or "")[:6000]} for row in found]
    settings = {name: value for name, value in configuration.items() if name not in ("source_urls", "topic", "source_limit") and value}
    return understand(await ask(ai, prompts.research(topic, settings, excerpts, links), project_id), found, links)


# ── Running it ────────────────────────────────────────────────────────────────

def _change(session_id: int, **values) -> bool:
    """Only an unfinished session changes, so a cancelled one stays cancelled."""
    with db_session.SessionLocal() as db:
        changed = db.execute(update(ResearchSession).where(ResearchSession.id == session_id, ResearchSession.status.in_(ACTIVE)).values(**values)).rowcount
        db.commit()
        return bool(changed)


def _save(session_id: int, output: dict[str, Any]) -> None:
    kept = {name: output[name] for name in ("overview", "perspectives", "events", "basis", "unread_links", "model", "note")}
    with db_session.SessionLocal() as db:
        done = {"status": "completed", "progress": "Research ready for review", "error": None, "results": kept, "completed_at": datetime.now(UTC)}
        if db.execute(update(ResearchSession).where(ResearchSession.id == session_id, ResearchSession.status.in_(ACTIVE)).values(**done)).rowcount:
            persist_research(db.get(ResearchSession, session_id), output)
            db.commit()


def _fail(session_id: int, message: str) -> None:
    _change(session_id, status="failed", progress=None, error=message[:500], completed_at=datetime.now(UTC))


def start(session_id: int, project_id: int, topic: str, configuration: dict[str, Any], search: Callable[[], Any], ai: Callable[[], Any]) -> None:
    manager.start(("research", session_id), lambda: _run(session_id, project_id, topic, configuration, search, ai))


def cancel(session_id: int) -> None:
    if _change(session_id, status="failed", progress=None, error="You cancelled this research. The provider may still charge for what it had done.", completed_at=datetime.now(UTC)):
        manager.halt(("research", session_id))


async def _run(session_id: int, project_id: int, topic: str, configuration: dict[str, Any], search: Callable[[], Any], ai: Callable[[], Any]) -> None:
    try:
        async with manager.text_slots:
            try:
                finder = search()
            except NotConfigured:
                finder = None
            engine = ai()
            stage = "Searching configured sources" if finder else "Reading your links" if configuration.get("source_urls") else "Writing from general knowledge, without sources"
            if await asyncio.to_thread(_change, session_id, status="running", progress=stage):
                output = await research(topic, configuration, finder, engine, project_id)
                await asyncio.to_thread(_save, session_id, output)
    except (ProviderUnavailable, GenerationError) as exc:
        await asyncio.to_thread(_fail, session_id, str(exc))
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.error("Research %s stopped unexpectedly: %s", session_id, type(exc).__name__)
        await asyncio.to_thread(_fail, session_id, "Research could not be completed. Check provider settings and retry.")

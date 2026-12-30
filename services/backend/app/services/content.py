from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Claim, ClaimSource, ResearchSession, ResearchSource, ScriptDocument, ScriptVersion


def persist_research(session: ResearchSession, output: dict[str, Any]) -> None:
    by_url: dict[str, ResearchSource] = {}
    for item in output["sources"]:
        url = item["url"]
        if url in by_url:
            continue
        source = ResearchSource(session_id=session.id, title=item["title"], url=url, publisher=item.get("publisher"), author=item.get("author"),
            publication_date=item.get("published_date"), source_type=item.get("source_type", "other"), content=item.get("content"),
            summary=item.get("summary") or item.get("content"), provenance=item.get("provenance", {}))
        session.sources.append(source)
        by_url[url] = source
    for item in output["claims"]:
        category = item.get("category")
        if category not in {"fact", "interpretation", "estimate", "opinion"}:
            category = "fact"
        claim = Claim(session_id=session.id, text=item["text"], category=category, verification_status="unverified", uncertainty=item.get("uncertainty"))
        session.claims.append(claim)
        relevant_urls = item.get("source_urls", []) if isinstance(item.get("source_urls", []), list) else []
        supporting_urls = item.get("supporting_source_urls", []) if isinstance(item.get("supporting_source_urls", []), list) else []
        contradicting_urls = item.get("contradicting_source_urls", []) if isinstance(item.get("contradicting_source_urls", []), list) else []
        source_urls = set(relevant_urls) | set(supporting_urls) | set(contradicting_urls)
        for url in source_urls:
            source = by_url.get(url)
            if source:
                relation = "contradicting" if url in contradicting_urls else "supporting" if url in supporting_urls else "relevant"
                claim.source_links.append(ClaimSource(source=source, relationship_type=relation, evidence=item.get("evidence") or None))


SECTION_ORDER = [
    ("hook", "Hook"), ("introduction", "Introduction"), ("historical_background", "Historical background"),
    ("main_developments", "Main developments"), ("turning_points", "Key turning points"),
    ("geopolitical_implications", "Geopolitical implications"), ("conclusion", "Conclusion"),
]


def clean_script_sections(data: dict[str, Any]) -> list[dict[str, Any]]:
    raw = data.get("sections", {})
    output = []
    for position, (key, title) in enumerate(SECTION_ORDER):
        content = raw.get(key, "") if isinstance(raw, dict) else ""
        if isinstance(content, str):
            output.append({"section_key": key, "title": title, "content": content[:12000], "position": position})
    return output


def snapshot(db: Session, script: ScriptDocument, note: str) -> None:
    """Keep the script as it is now in its version history."""
    db.flush()
    current = db.scalar(select(func.max(ScriptVersion.version_number)).where(ScriptVersion.script_id == script.id)) or 0
    sections = [{"section_key": x.section_key, "title": x.title, "content": x.content, "approved": x.approved, "position": x.position} for x in sorted(script.sections, key=lambda item: item.position)]
    db.add(ScriptVersion(script_id=script.id, version_number=current + 1, sections_snapshot=sections, change_note=note))


def segment_narration(text: str) -> list[dict[str, str | int]]:
    """Return sentence text and its paragraph index, retaining punctuation and order."""
    output = []
    for paragraph_number, paragraph in enumerate(re.split(r"\n+", text), start=1):
        sentences = re.findall(r"[^.!?]+(?:[.!?]+[\"'’”)]*)?", paragraph)
        output.extend({"paragraph_number": paragraph_number, "text": sentence.strip()} for sentence in sentences if sentence.strip())
    return output

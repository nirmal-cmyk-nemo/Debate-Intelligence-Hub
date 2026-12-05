"""
Event Timeline Generator & Event Linking Service for Debate Intelligence Hub.

Groups related articles using:
- Keyword / TF-IDF similarity
- Named Entity Recognition (NER)
- Topic clustering

Builds a chronological, interactive timeline ("Show timeline leading to this event")
with Date, Event Title, Summary, Sources, and expandable article details.
"""

from collections import defaultdict
from typing import Any, Dict, List, Optional

from database.db import list_timelines, save_timeline_event
from services.comparison_engine import find_related_articles
from services.logging_utils import log_call
from services.nlp_utils import extract_entities, extractive_summarize


@log_call
def generate_event_timeline(
    article_id: Optional[int] = None,
    topic: Optional[str] = None,
    query: Optional[str] = None,
    sort_order: str = "asc",
    source_filter: str = "",
    persist: bool = False,
) -> Dict[str, Any]:
    """
    Generate an interactive chronological timeline leading up to and covering
    a selected article or topic.
    """
    anchor, related = find_related_articles(
        article_id=article_id,
        topic=topic,
        query=query,
        max_articles=20,
    )

    if source_filter:
        related = [a for a in related if a["source"].lower() == source_filter.strip().lower()]

    if not related:
        return {
            "status": "empty",
            "topic": topic or "General",
            "anchor": None,
            "events": [],
            "available_sources": [],
        }

    # Group related articles by publish_date into milestone events
    date_buckets: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for art in related:
        date_key = (art.get("publish_date") or "Unknown")[:10]
        date_buckets[date_key].append(art)

    events: List[Dict[str, Any]] = []
    all_sources = set()

    for date_key, bucket in date_buckets.items():
        sources = sorted({a["source"] for a in bucket})
        all_sources.update(sources)

        # Select primary event title (prefer anchor if in this date bucket, else first article)
        lead_article = next((a for a in bucket if anchor and a["id"] == anchor["id"]), bucket[0])
        event_title = lead_article["title"]

        combined_text = " ".join(a["summary"] or a["content"] for a in bucket)
        summary = (
            lead_article["summary"]
            if len(bucket) == 1
            else extractive_summarize(combined_text, title=event_title, max_sentences=2)
        )

        entities = sorted(
            {
                ent
                for a in bucket
                for ent in (a.get("entities") or extract_entities(f"{a['title']} {a['content']}", max_entities=5))
            }
        )[:6]

        events.append(
            {
                "date": date_key,
                "event_name": event_title,
                "summary": summary,
                "sources": sources,
                "topic": lead_article["topic"],
                "entities": entities,
                "is_anchor_event": bool(anchor and any(a["id"] == anchor["id"] for a in bucket)),
                "articles": [
                    {
                        "id": a["id"],
                        "title": a["title"],
                        "source": a["source"],
                        "publish_date": a["publish_date"],
                        "summary": a["summary"],
                        "url": a.get("url", ""),
                    }
                    for a in bucket
                ],
            }
        )

    reverse = sort_order.lower() == "desc"
    events.sort(key=lambda e: e["date"], reverse=reverse)

    if persist:
        existing = {(t["event_name"], t["date"]) for t in list_timelines()}
        for ev in events:
            if (ev["event_name"], ev["date"]) not in existing:
                save_timeline_event(
                    event_name=ev["event_name"],
                    date=ev["date"],
                    summary=ev["summary"],
                    topic=ev["topic"],
                    sources=ev["sources"],
                )

    return {
        "status": "ok",
        "topic": anchor["topic"] if anchor else (topic or events[0]["topic"]),
        "anchor": {
            "id": anchor["id"],
            "title": anchor["title"],
            "source": anchor["source"],
            "publish_date": anchor["publish_date"],
        } if anchor else None,
        "event_count": len(events),
        "available_sources": sorted(all_sources),
        "events": events,
    }

"""
Morning Brief Service for Debate Intelligence Hub.

Uses the Editorial Decision-Making Bot (`services/editorial_bot.py`) to:
- Deduplicate & cluster overlapping coverage so headlines never repeat
- Provide structured Key Details, Why & How It Happened, and Implications
- Surface Cross-Source Consensus & Verification Watchlist items
- Suggest Debate-Ready Motions
"""

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from database.db import list_articles, list_topics
from services.comparison_engine import compare_sources
from services.editorial_bot import curate_brief_stories
from services.logging_utils import log_call
from services.nlp_utils import extract_entities


def _build_debate_angles(topic_groups: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, str]]:
    """Generate timely policy debate motion prompts based on today's top unique storylines."""
    templates = {
        "AI Governance": "THW mandate binding international pre-deployment safety audits for frontier AI systems",
        "Climate & Energy": "THBT governments should prioritize public clean-grid infrastructure over fossil fuel subsidies",
        "Education Policy": "THBT governments should end charitable tax exemptions for private schools to fund public education",
        "Geopolitics & Security": "THW establish multilateral maritime security coalitions to safeguard critical global shipping chokepoints",
        "Economy & Markets": "THBT central banks should prioritize employment stability over strict inflation targeting",
        "Healthcare & Bioethics": "THW mandate open licensing of publicly funded medical research during health emergencies",
    }

    angles: List[Dict[str, str]] = []
    for topic, stories in sorted(topic_groups.items(), key=lambda kv: len(kv[1]), reverse=True)[:4]:
        motion = templates.get(
            topic,
            f"THBT international institutions should adopt stronger multilateral regulations on {topic}",
        )
        angles.append(
            {
                "topic": topic,
                "motion": motion,
                "context": f"Sparked by \"{stories[0]['headline']}\" ({', '.join(stories[0]['sources'][:3])}).",
            }
        )
    return angles


@log_call
def generate_morning_brief(
    days: int = 1,
    only_active_topics: bool = False,
) -> Dict[str, Any]:
    """
    Build a deduplicated, decision-bot curated Morning Brief covering all new news.
    """
    now = datetime.now(timezone.utc)
    date_from = ""
    if days and days > 0:
        date_from = (now - timedelta(days=days)).strftime("%Y-%m-%d")

    articles = list_articles(
        date_from=date_from,
        sort_by="date_desc",
        active_sources_only=True,
        limit=150,
    )

    fallback_used = False
    if not articles:
        articles = list_articles(sort_by="date_desc", active_sources_only=True, limit=40)
        fallback_used = True

    if only_active_topics:
        active_topic_names = {t["name"] for t in list_topics(active_only=True)}
        filtered = [a for a in articles if a["topic"] in active_topic_names]
        if filtered:
            articles = filtered

    if not articles:
        return {
            "status": "empty",
            "generated_at": now.strftime("%Y-%m-%d %H:%M UTC"),
            "message": "No articles available in your local database yet. Click 'Collect Live RSS' or run a Deep Search first.",
        }

    # Run Editorial Decision-Making Bot to deduplicate & build Why/How briefs
    curation = curate_brief_stories(articles, max_per_topic=4)
    curated_stories = curation["stories"]

    topic_groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    entity_counter: Counter = Counter()
    sources_seen = set()
    dates = []

    for art in articles:
        sources_seen.add(art["source"])
        if art.get("publish_date"):
            dates.append(art["publish_date"][:10])
        for ent in art.get("entities") or extract_entities(art["title"], max_entities=4):
            entity_counter[ent] += 1

    for st in curated_stories:
        topic_groups[st["topic"]].append(st)

    sections: List[Dict[str, Any]] = []
    for topic, stories in sorted(topic_groups.items(), key=lambda kv: sum(s["merged_count"] for s in kv[1]), reverse=True):
        topic_sources = sorted({src for s in stories for src in s["sources"]})
        sections.append(
            {
                "topic": topic,
                "story_count": len(stories),
                "article_count": sum(s["merged_count"] for s in stories),
                "sources": topic_sources,
                "stories": stories,
            }
        )

    # Cross-source consensus & verification watchlist for top multi-outlet topics
    consensus_highlights: List[Dict[str, Any]] = []
    verification_watchlist: List[Dict[str, Any]] = []

    for sec in sections[:3]:
        if len(sec["sources"]) >= 2:
            comp = compare_sources(topic=sec["topic"], preloaded_articles=articles)
            if comp.get("consensus_across_sources"):
                top_c = comp["consensus_across_sources"][0]
                consensus_highlights.append(
                    {
                        "topic": sec["topic"],
                        "fact": top_c["fact"],
                        "sources": top_c["sources"],
                        "classification": top_c.get("classification", "Broad agreement"),
                    }
                )
            for claim in comp.get("claims_requiring_verification", [])[:2]:
                verification_watchlist.append(
                    {
                        "topic": sec["topic"],
                        "category": claim["category"],
                        "claim": claim["claim"],
                        "classification": claim["classification"],
                    }
                )

    date_span = f"{min(dates)} to {max(dates)}" if dates else "Recent"

    return {
        "status": "ok",
        "generated_at": now.strftime("%Y-%m-%d %H:%M UTC"),
        "window_days": days,
        "fallback_used": fallback_used,
        "date_span": date_span,
        "editorial_engine": curation["engine_mode"],
        "stats": {
            "total_articles": curation["raw_article_count"],
            "unique_stories": curation["unique_story_count"],
            "duplicates_merged": curation["duplicates_merged"],
            "unique_sources": len(sources_seen),
            "topic_count": len(sections),
            "trending_entities": [e for e, _ in entity_counter.most_common(8)],
        },
        "sections": sections,
        "consensus_highlights": consensus_highlights,
        "verification_watchlist": verification_watchlist[:6],
        "debate_angles": _build_debate_angles(topic_groups),
    }

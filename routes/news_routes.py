"""
News Intelligence REST API Routes for Debate Intelligence Hub.

Feature Overview:
    Exposes Flask JSON endpoints powering Tab 1 (News Intelligence):
    article listing/filtering, concurrent RSS collection, Google-linked
    multi-window historical search, single-URL scraping, custom source and
    topic management, Multi-Source Comparison Engine, Event Timeline Generator,
    Editorial Decision Bot Morning Brief, and Investigative Q&A Search Engine.

Use Cases:
    1. Multi-Perspective News Feed: Filter, search, sort, and pull live or
       historical coverage across outlets into local SQLite.
    2. Comparison & Timeline Intelligence: Compare consensus facts vs.
       disputed claims and trace chronological milestones leading to an event.
    3. Investigative Q&A & Daily Briefing: Ask how an event started with
       linked past articles, or generate a deduplicated Morning Brief.
"""

import sqlite3
from flask import Blueprint, jsonify, request

from database.db import (
    add_source,
    add_topic,
    delete_source,
    delete_topic,
    list_articles,
    list_distinct_article_topics,
    list_sources,
    list_timelines,
    list_topics,
    update_source,
    update_topic,
)
from services.comparison_engine import compare_sources
from services.morning_brief import generate_morning_brief
from services.news_collector import (
    collect_from_active_sources,
    deep_search_news,
    reclassify_all_articles,
    scrape_article_url,
)
from services.qa_search_engine import answer_investigative_question
from services.timeline_engine import generate_event_timeline

news_bp = Blueprint("news", __name__, url_prefix="/api/news")


@news_bp.route("/articles", methods=["GET"])
def api_list_articles():
    search = request.args.get("search", "")
    source = request.args.get("source", "")
    topic = request.args.get("topic", "")
    date_from = request.args.get("date_from", "")
    date_to = request.args.get("date_to", "")
    sort_by = request.args.get("sort_by", "date_desc")
    active_only = request.args.get("active_only", "true").lower() != "false"

    articles = list_articles(
        search=search,
        source=source,
        topic=topic,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        active_sources_only=active_only,
    )
    article_topics = set(list_distinct_article_topics())
    custom_topics = {t["name"] for t in list_topics(active_only=True)}
    topics = sorted(article_topics | custom_topics)
    return jsonify({"articles": articles, "count": len(articles), "topics": topics})


@news_bp.route("/deep-search", methods=["POST"])
def api_deep_search():
    payload = request.get_json(silent=True) or {}
    query = (payload.get("query") or "").strip()
    date_from = (payload.get("date_from") or "").strip()
    date_to = (payload.get("date_to") or "").strip()
    topic_override = (payload.get("topic") or "").strip() or None
    max_articles = int(payload.get("max_articles", 120))

    if not query:
        return jsonify({"error": "Please enter a search query for Google Headline Search."}), 400

    result = deep_search_news(
        query=query,
        date_from=date_from,
        date_to=date_to,
        max_articles=max(10, min(max_articles, 150)),
        topic_override=topic_override,
    )
    return jsonify(result)


@news_bp.route("/morning-brief", methods=["GET"])
def api_morning_brief():
    days = int(request.args.get("days", 1))
    only_active_topics = request.args.get("active_topics_only", "false").lower() == "true"
    brief = generate_morning_brief(days=max(0, min(days, 30)), only_active_topics=only_active_topics)
    return jsonify(brief)


@news_bp.route("/topics", methods=["GET"])
def api_list_topics():
    return jsonify({"topics": list_topics()})


@news_bp.route("/topics", methods=["POST"])
def api_add_topic():
    payload = request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    keywords = (payload.get("keywords") or "").strip()
    active = 1 if payload.get("active", True) else 0

    if not name:
        return jsonify({"error": "Topic name is required."}), 400
    try:
        created = add_topic(name=name, keywords=keywords, active=active)
        retagged = reclassify_all_articles()
        return jsonify({"topic": created, "reclassified_articles": retagged}), 201
    except sqlite3.IntegrityError:
        return jsonify({"error": f"A topic named '{name}' already exists."}), 409


@news_bp.route("/topics/<int:topic_id>", methods=["PATCH"])
def api_update_topic(topic_id: int):
    payload = request.get_json(silent=True) or {}
    try:
        updated = update_topic(
            topic_id=topic_id,
            name=payload.get("name"),
            keywords=payload.get("keywords"),
            active=payload.get("active"),
        )
    except sqlite3.IntegrityError:
        return jsonify({"error": "Another topic with that name already exists."}), 409

    if not updated:
        return jsonify({"error": "Topic not found."}), 404
    retagged = reclassify_all_articles()
    return jsonify({"topic": updated, "reclassified_articles": retagged})


@news_bp.route("/topics/<int:topic_id>", methods=["DELETE"])
def api_delete_topic(topic_id: int):
    deleted = delete_topic(topic_id)
    if not deleted:
        return jsonify({"error": "Topic not found."}), 404
    return jsonify({"deleted": True, "id": topic_id})


@news_bp.route("/collect", methods=["POST"])
def api_collect_news():
    payload = request.get_json(silent=True) or {}
    max_per_source = int(payload.get("max_per_source", 6))
    result = collect_from_active_sources(max_per_source=max(1, min(max_per_source, 20)))
    return jsonify(result)


@news_bp.route("/scrape-url", methods=["POST"])
def api_scrape_url():
    payload = request.get_json(silent=True) or {}
    url = (payload.get("url") or "").strip()
    source_name = (payload.get("source") or "").strip() or None
    if not url or not (url.startswith("http://") or url.startswith("https://")):
        return jsonify({"error": "Please provide a valid http(s) article URL."}), 400
    try:
        article = scrape_article_url(url, source_name=source_name)
        return jsonify({"status": "ok", "article": article}), 201
    except Exception as exc:
        return jsonify({"error": f"Unable to extract article from URL: {exc}"}), 502


@news_bp.route("/sources", methods=["GET"])
def api_list_sources():
    return jsonify({"sources": list_sources()})


@news_bp.route("/sources", methods=["POST"])
def api_add_source():
    payload = request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    url = (payload.get("url") or "").strip()
    active = 1 if payload.get("active", True) else 0

    if not name or not url:
        return jsonify({"error": "Both source name and feed/website URL are required."}), 400

    try:
        created = add_source(name=name, url=url, active=active)
        return jsonify({"source": created}), 201
    except sqlite3.IntegrityError:
        return jsonify({"error": f"A source named '{name}' already exists."}), 409


@news_bp.route("/sources/<int:source_id>", methods=["PATCH"])
def api_update_source(source_id: int):
    payload = request.get_json(silent=True) or {}
    updated = update_source(
        source_id=source_id,
        name=payload.get("name"),
        url=payload.get("url"),
        active=payload.get("active"),
    )
    if not updated:
        return jsonify({"error": "Source not found."}), 404
    return jsonify({"source": updated})


@news_bp.route("/sources/<int:source_id>", methods=["DELETE"])
def api_delete_source(source_id: int):
    deleted = delete_source(source_id)
    if not deleted:
        return jsonify({"error": "Source not found."}), 404
    return jsonify({"deleted": True, "id": source_id})


@news_bp.route("/sources/export", methods=["GET"])
def api_export_sources():
    sources = list_sources()
    return jsonify({"sources": sources, "exported_count": len(sources)})


@news_bp.route("/sources/import", methods=["POST"])
def api_import_sources():
    payload = request.get_json(silent=True) or {}
    incoming = payload.get("sources")
    if not isinstance(incoming, list):
        return jsonify({"error": "Expected a JSON object with a 'sources' list."}), 400

    added = 0
    skipped = 0
    for item in incoming:
        if not isinstance(item, dict):
            skipped += 1
            continue
        name = (item.get("name") or "").strip()
        url = (item.get("url") or "").strip()
        active = 1 if item.get("active", 1) else 0
        if not name or not url:
            skipped += 1
            continue
        try:
            add_source(name=name, url=url, active=active)
            added += 1
        except sqlite3.IntegrityError:
            skipped += 1

    return jsonify({"added": added, "skipped": skipped, "sources": list_sources()})


@news_bp.route("/compare", methods=["POST"])
def api_compare_sources():
    payload = request.get_json(silent=True) or {}
    article_id = payload.get("article_id")
    topic = payload.get("topic")
    query = payload.get("query")
    if article_id is not None:
        try:
            article_id = int(article_id)
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid article_id."}), 400
    result = compare_sources(article_id=article_id, topic=topic, query=query)
    return jsonify(result)


@news_bp.route("/timeline", methods=["POST"])
def api_generate_timeline():
    payload = request.get_json(silent=True) or {}
    article_id = payload.get("article_id")
    topic = payload.get("topic")
    query = payload.get("query")
    sort_order = payload.get("sort_order", "asc")
    source_filter = payload.get("source_filter", "")
    persist = bool(payload.get("persist", True))

    if article_id is not None:
        try:
            article_id = int(article_id)
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid article_id."}), 400

    result = generate_event_timeline(
        article_id=article_id,
        topic=topic,
        query=query,
        sort_order=sort_order,
        source_filter=source_filter,
        persist=persist,
    )
    return jsonify(result)


@news_bp.route("/timelines/saved", methods=["GET"])
def api_saved_timelines():
    topic = request.args.get("topic", "")
    return jsonify({"timelines": list_timelines(topic=topic)})


@news_bp.route("/ask", methods=["POST"])
def api_ask_question():
    payload = request.get_json(silent=True) or {}
    question = (payload.get("question") or "").strip()
    article_id = payload.get("article_id")
    auto_fetch_history = bool(payload.get("auto_fetch_history", False))

    if not question:
        return jsonify({"error": "Please enter a question (e.g. 'How did this event start?')."}), 400

    if article_id is not None and article_id != "":
        try:
            article_id = int(article_id)
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid article_id."}), 400
    else:
        article_id = None

    result = answer_investigative_question(
        question=question,
        article_id=article_id,
        auto_fetch_history=auto_fetch_history,
    )
    if result.get("status") == "error":
        return jsonify({"error": result.get("error")}), 400
    return jsonify(result)

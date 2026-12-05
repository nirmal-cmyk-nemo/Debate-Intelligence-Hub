"""
News Collection Service for Debate Intelligence Hub.

Collects articles from:
- RSS feeds (using feedparser)
- Public news websites & user-added URLs (using newspaper3k with BeautifulSoup fallback)
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
import logging
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus, urlparse

import requests

import config
from database.db import bulk_upsert_articles, get_connection, list_sources, list_topics, upsert_article
from services.http_client import get_http_session
from services.logging_utils import log_call
from services.nlp_utils import (
    classify_topic,
    extract_entities,
    extract_tags,
    extractive_summarize,
)

try:
    import feedparser

    HAS_FEEDPARSER = True
except ImportError:
    HAS_FEEDPARSER = False

try:
    from bs4 import BeautifulSoup

    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False

try:
    from newspaper import Article as NewspaperArticle

    HAS_NEWSPAPER = True
except ImportError:
    HAS_NEWSPAPER = False

logger = logging.getLogger(__name__)


def _clean_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    if HAS_BS4:
        soup = BeautifulSoup(raw_html, "html.parser")
        for tag in soup(["script", "style", "noscript", "nav", "footer", "header"]):
            tag.decompose()
        return re.sub(r"\s+", " ", soup.get_text(" ")).strip()
    return re.sub(r"<[^>]+>", " ", raw_html).strip()


def _parse_date(date_str: Optional[str]) -> str:
    if not date_str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        dt = parsedate_to_datetime(date_str)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        pass
    match = re.search(r"(\d{4}-\d{2}-\d{2})", str(date_str))
    if match:
        return match.group(1)
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


@log_call
def scrape_article_url(url: str, source_name: Optional[str] = None) -> Dict[str, Any]:
    """
    Extract headline, full text, publish date, and metadata from a public news URL.
    Uses newspaper3k first when available, falling back to requests + BeautifulSoup.
    """
    title = ""
    content = ""
    publish_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if not source_name:
        parsed = urlparse(url)
        source_name = parsed.netloc.replace("www.", "").split(".")[0].capitalize() or "Web Source"

    # 1. Try newspaper3k
    if HAS_NEWSPAPER:
        try:
            article = NewspaperArticle(url)
            article.download()
            article.parse()
            if article.title:
                title = article.title.strip()
            if article.text and len(article.text.strip()) > 120:
                content = article.text.strip()
            if article.publish_date:
                publish_date = article.publish_date.strftime("%Y-%m-%d")
        except Exception as exc:
            logger.debug("newspaper3k fallback triggered for %s: %s", url, exc)

    # 2. BeautifulSoup fallback
    if not content or not title:
        resp = get_http_session().get(
            url,
            timeout=config.REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        if HAS_BS4:
            soup = BeautifulSoup(resp.text, "html.parser")
            if not title:
                og_title = soup.find("meta", property="og:title")
                if og_title and og_title.get("content"):
                    title = og_title["content"].strip()
                elif soup.title and soup.title.string:
                    title = soup.title.string.strip()

            if not content:
                article_el = soup.find("article") or soup.find("main") or soup.body
                if article_el:
                    paragraphs = [
                        p.get_text(" ", strip=True)
                        for p in article_el.find_all("p")
                        if len(p.get_text(" ", strip=True)) > 40
                    ]
                    content = " ".join(paragraphs)
            if not content:
                content = _clean_html(resp.text)[:2500]
        else:
            content = _clean_html(resp.text)[:2500]
            if not title:
                title = f"Article from {source_name}"

    if not title:
        title = f"Article from {source_name}"
    if not content:
        content = title

    topic = classify_topic(title, content)
    summary = extractive_summarize(content, title=title, max_sentences=2)
    tags = extract_tags(title, content, topic=topic)
    entities = extract_entities(f"{title}. {content}")

    saved = upsert_article(
        title=title,
        content=content,
        summary=summary,
        source=source_name,
        publish_date=publish_date,
        topic=topic,
        url=url,
        tags=tags,
        entities=entities,
    )
    return saved


def fetch_rss_source(source: Dict[str, Any], max_items: int = 8) -> Dict[str, Any]:
    """Fetch articles from a single RSS source and save them to SQLite."""
    name = source["name"]
    url = source["url"]
    result = {"source": name, "fetched": 0, "status": "ok", "error": None}

    if not HAS_FEEDPARSER:
        result["status"] = "error"
        result["error"] = "feedparser is not installed. Run: pip install -r requirements.txt"
        return result

    try:
        resp = get_http_session().get(
            url,
            timeout=config.REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        feed = feedparser.parse(resp.content)
        entries = getattr(feed, "entries", [])[:max_items]

        for entry in entries:
            title = (entry.get("title") or "").strip()
            if not title:
                continue

            link = (entry.get("link") or "").strip()
            raw_desc = (
                entry.get("summary")
                or entry.get("description")
                or ""
            )
            content_blocks = entry.get("content") or []
            if content_blocks and isinstance(content_blocks, list):
                raw_content = " ".join(b.get("value", "") for b in content_blocks)
            else:
                raw_content = raw_desc

            clean_content = _clean_html(raw_content) or _clean_html(raw_desc) or title
            pub_date = _parse_date(entry.get("published") or entry.get("updated"))

            topic = classify_topic(title, clean_content)
            summary = extractive_summarize(clean_content, title=title, max_sentences=2)
            tags = extract_tags(title, clean_content, topic=topic)
            entities = extract_entities(f"{title}. {clean_content}")

            upsert_article(
                title=title,
                content=clean_content,
                summary=summary,
                source=name,
                publish_date=pub_date,
                topic=topic,
                url=link,
                tags=tags,
                entities=entities,
            )
            result["fetched"] += 1

    except Exception as exc:
        logger.warning("Failed to fetch RSS from %s (%s): %s", name, url, exc)
        result["status"] = "error"
        result["error"] = str(exc)

    return result


@log_call
def collect_from_active_sources(max_per_source: int = 6) -> Dict[str, Any]:
    """Collect latest articles from all active RSS sources concurrently."""
    sources = list_sources(active_only=True)
    if not sources:
        return {"sources_checked": 0, "total_fetched": 0, "errors": 0, "details": []}

    details: List[Dict[str, Any]] = []
    total_fetched = 0
    errors = 0

    workers = min(6, len(sources))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fetch_rss_source, src, max_per_source) for src in sources]
        for fut in as_completed(futures):
            res = fut.result()
            details.append(res)
            total_fetched += res["fetched"]
            if res["status"] != "ok":
                errors += 1

    return {
        "sources_checked": len(sources),
        "total_fetched": total_fetched,
        "errors": errors,
        "details": details,
    }


def _normalize_publisher(raw_name: str) -> str:
    """Normalize common publisher names so they align with default sources."""
    name = (raw_name or "").strip()
    lower = name.lower()
    aliases = {
        "reuters": "Reuters",
        "associated press": "Associated Press",
        "ap news": "Associated Press",
        "bbc": "BBC",
        "bbc news": "BBC",
        "al jazeera": "Al Jazeera",
        "npr": "NPR",
        "cnbc": "CNBC",
        "the guardian": "The Guardian",
        "guardian": "The Guardian",
        "financial times": "Financial Times",
        "dw": "DW News",
        "dw news": "DW News",
        "deutsche welle": "DW News",
    }
    for key, canonical in aliases.items():
        if key in lower:
            return canonical
    return name or "News Archive"


def _build_date_windows(date_from: str, date_to: str, max_windows: int = 8) -> List[Tuple[str, str]]:
    """
    Split a multi-month or multi-year date range into chronological slices so
    archive RSS search retrieves articles across the entire historical range
    (e.g., 2024, 2025, 2026) instead of only the latest week.
    """
    today = datetime.now(timezone.utc).date()
    try:
        end_d = datetime.strptime(date_to[:10], "%Y-%m-%d").date() if date_to else today
    except ValueError:
        end_d = today

    if not date_from:
        return [("", end_d.strftime("%Y-%m-%d"))]

    try:
        start_d = datetime.strptime(date_from[:10], "%Y-%m-%d").date()
    except ValueError:
        return [("", end_d.strftime("%Y-%m-%d"))]

    if start_d > end_d:
        start_d, end_d = end_d, start_d

    total_days = (end_d - start_d).days
    if total_days <= 120:
        return [(start_d.strftime("%Y-%m-%d"), end_d.strftime("%Y-%m-%d"))]

    step_days = max(90, total_days // max_windows)
    windows: List[Tuple[str, str]] = []
    cur = start_d
    while cur < end_d and len(windows) < max_windows:
        nxt = min(end_d, cur + timedelta(days=step_days))
        windows.append((cur.strftime("%Y-%m-%d"), nxt.strftime("%Y-%m-%d")))
        cur = nxt + timedelta(days=1)

    return windows


def _search_google_news_rss(
    query: str,
    date_from: str = "",
    date_to: str = "",
    limit: int = 12,
) -> List[Dict[str, Any]]:
    """Query Google News RSS search (free, open RSS) for a specific query and date window."""
    if not HAS_FEEDPARSER:
        return []

    q_parts = [query.strip()]
    if date_from:
        q_parts.append(f"after:{date_from}")
    if date_to:
        q_parts.append(f"before:{date_to}")
    encoded = quote_plus(" ".join(q_parts))
    rss_url = f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en"

    items: List[Dict[str, Any]] = []
    try:
        resp = get_http_session().get(
            rss_url,
            timeout=config.REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        feed = feedparser.parse(resp.content)
        for entry in getattr(feed, "entries", [])[:limit]:
            raw_title = (entry.get("title") or "").strip()
            if not raw_title:
                continue

            # Google News titles typically end with " - Publisher Name"
            source_obj = entry.get("source")
            raw_source = ""
            if isinstance(source_obj, dict):
                raw_source = source_obj.get("title") or ""
            elif hasattr(source_obj, "title"):
                raw_source = getattr(source_obj, "title", "") or ""

            title = raw_title
            if " - " in raw_title:
                parts = raw_title.rsplit(" - ", 1)
                if len(parts[0]) > 12:
                    title = parts[0].strip()
                    if not raw_source:
                        raw_source = parts[1].strip()

            source_name = _normalize_publisher(raw_source)
            link = (entry.get("link") or "").strip()
            desc = _clean_html(entry.get("summary") or entry.get("description") or "")
            content = desc if len(desc) > len(title) + 20 else f"{title}. {desc}".strip()
            pub_date = _parse_date(entry.get("published") or entry.get("updated"))

            items.append(
                {
                    "title": title,
                    "content": content,
                    "source": source_name,
                    "publish_date": pub_date,
                    "url": link,
                }
            )
    except Exception as exc:
        logger.warning("Google News RSS search failed (%s..%s): %s", date_from, date_to, exc)

    return items


def _search_gdelt_archive(
    query: str,
    date_from: str = "",
    date_to: str = "",
    limit: int = 15,
) -> List[Dict[str, Any]]:
    """Query free, open-source GDELT 2.0 Doc API for additional historical global coverage."""
    params: Dict[str, Any] = {
        "query": f'"{query.strip()}" sourcelang:eng' if " " in query.strip() else f"{query.strip()} sourcelang:eng",
        "mode": "ArtList",
        "format": "json",
        "maxrecords": max(1, min(limit, 50)),
        "sort": "DateDesc",
    }
    if date_from:
        params["startdatetime"] = date_from.replace("-", "") + "000000"
    if date_to:
        params["enddatetime"] = date_to.replace("-", "") + "235959"

    items: List[Dict[str, Any]] = []
    try:
        resp = get_http_session().get(
            "https://api.gdeltproject.org/api/v2/doc/doc",
            params=params,
            timeout=config.REQUEST_TIMEOUT,
        )
        if resp.status_code != 200:
            return []
        data = resp.json()
        for art in data.get("articles", [])[:limit]:
            title = (art.get("title") or "").strip()
            if not title:
                continue
            domain = (art.get("domain") or "").replace("www.", "")
            source_name = _normalize_publisher(domain.split(".")[0].capitalize() if domain else "GDELT News")
            seendate = str(art.get("seendate") or "")
            if len(seendate) >= 8 and seendate[:8].isdigit():
                pub_date = f"{seendate[:4]}-{seendate[4:6]}-{seendate[6:8]}"
            else:
                pub_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

            items.append(
                {
                    "title": title,
                    "content": f"{title}. Reported by {source_name} ({domain}) on {pub_date}.",
                    "source": source_name,
                    "publish_date": pub_date,
                    "url": (art.get("url") or "").strip(),
                }
            )
    except Exception as exc:
        logger.debug("GDELT archive query skipped/failed: %s", exc)

    return items


@log_call
def deep_search_news(
    query: str,
    date_from: str = "",
    date_to: str = "",
    max_articles: int = 120,
    topic_override: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Google-linked in-depth headline search across multiple chronological windows,
    outlet-targeted Google News queries, and the open GDELT 2.0 archive.
    Pulls all available matching articles into SQLite and returns a direct
    Google News search URL.
    """
    q = (query or "").strip()
    if not q:
        return {"status": "error", "error": "Search query is required.", "collected": 0}

    windows = _build_date_windows(date_from, date_to, max_windows=10)
    per_window = max(25, min(60, max_articles // max(1, len(windows)) + 15))

    major_sites = (
        f'{q} (site:reuters.com OR site:bbc.com OR site:apnews.com OR '
        f'site:aljazeera.com OR site:theguardian.com OR site:npr.org OR '
        f'site:cnbc.com OR site:ft.com OR site:dw.com)'
    )

    # Execute all Google News windows + exact phrase + major sites + GDELT concurrently
    tasks: List[Tuple[str, Any, Tuple[Any, ...]]] = []
    for idx, (w_start, w_end) in enumerate(windows):
        tasks.append((f"win_{idx}", _search_google_news_rss, (q, w_start, w_end, per_window)))
    if " " in q:
        tasks.append(("exact", _search_google_news_rss, (f'"{q}"', date_from, date_to, 50)))
    tasks.append(("major", _search_google_news_rss, (major_sites, date_from, date_to, 40)))
    tasks.append(("gdelt", _search_gdelt_archive, (q, date_from, date_to, 40)))

    results_by_key: Dict[str, List[Dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=min(6, len(tasks))) as pool:
        fut_map = {pool.submit(fn, *args): key for key, fn, args in tasks}
        for fut in as_completed(fut_map):
            key = fut_map[fut]
            try:
                results_by_key[key] = fut.result()
            except Exception:
                results_by_key[key] = []

    raw_items: List[Dict[str, Any]] = []
    for key, _, _ in tasks:
        raw_items.extend(results_by_key.get(key, []))

    # Cache custom topics once for the whole batch instead of querying SQLite per article
    cached_topics = list_topics(active_only=True)

    seen = set()
    batch_to_save: List[Dict[str, Any]] = []
    sources_found = set()
    dates_found = []

    for item in raw_items:
        dedup_key = (item["title"].lower()[:90], item["source"].lower())
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        pdate = item["publish_date"][:10]
        if date_from and pdate < date_from[:10]:
            continue
        if date_to and pdate > date_to[:10]:
            continue

        topic = (
            topic_override.strip()
            if (topic_override and topic_override.strip())
            else classify_topic(item["title"], item["content"], custom_topics=cached_topics)
        )
        summary = extractive_summarize(item["content"], title=item["title"], max_sentences=2)
        tags = extract_tags(item["title"], item["content"], topic=topic)
        if q.title() not in tags and len(q) <= 28:
            tags = [q.title()] + tags[:4]
        entities = extract_entities(f"{item['title']}. {item['content']}")

        batch_to_save.append(
            {
                "title": item["title"],
                "content": item["content"],
                "summary": summary,
                "source": item["source"],
                "publish_date": pdate,
                "topic": topic,
                "url": item["url"],
                "tags": tags,
                "entities": entities,
            }
        )
        sources_found.add(item["source"])
        dates_found.append(pdate)

        if len(batch_to_save) >= max_articles:
            break

    saved_count = bulk_upsert_articles(batch_to_save)

    google_q_parts = [q]
    if date_from:
        google_q_parts.append(f"after:{date_from}")
    if date_to:
        google_q_parts.append(f"before:{date_to}")
    google_news_url = f"https://news.google.com/search?q={quote_plus(' '.join(google_q_parts))}&hl=en-US&gl=US&ceid=US:en"

    return {
        "status": "ok",
        "query": q,
        "windows_searched": len(windows),
        "collected": saved_count,
        "sources_found": sorted(sources_found),
        "date_span": f"{min(dates_found)} to {max(dates_found)}" if dates_found else "No new articles found",
        "google_news_url": google_news_url,
    }


def reclassify_all_articles() -> int:
    """Re-run topic classification on stored articles after custom topics are added or edited."""
    conn = get_connection()
    updated = 0
    try:
        cached_topics = list_topics(active_only=True)
        rows = conn.execute("SELECT id, title, content, topic FROM Articles").fetchall()
        for row in rows:
            new_topic = classify_topic(row["title"], row["content"], custom_topics=cached_topics)
            if new_topic and new_topic != "World Affairs" and new_topic != row["topic"]:
                conn.execute("UPDATE Articles SET topic = ? WHERE id = ?", (new_topic, row["id"]))
                updated += 1
        conn.commit()
    finally:
        conn.close()
    return updated


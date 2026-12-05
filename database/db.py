"""
SQLite Persistence Layer for Debate Intelligence Hub.

Feature Overview:
    Provides thread-safe, WAL-enabled SQLite connection management, schema
    initialization, and CRUD operations for all five local tables:
    `Sources`, `Articles`, `Timelines`, `DebateAnalyses`, and `Topics`.

Use Cases:
    1. News Source & Topic Preferences: Persist user-configured RSS outlets
       and custom topic keyword profiles locally across restarts.
    2. High-Throughput Article Ingestion: Batch-upsert up to hundreds of
       articles from RSS feeds, Google News Search, and GDELT in a single
       SQLite transaction via `bulk_upsert_articles()`.
    3. Debate Coaching History: Save and retrieve past single-speaker and
       full-round AP/BP coaching reports with scores and feedback JSON.
"""

import json
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import config
from services.logging_utils import log_call


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """Return a SQLite connection configured with WAL mode, memory temp_store, and page cache."""
    path = db_path or config.DB_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path, timeout=config.SQLITE_BUSY_TIMEOUT_SEC)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA temp_store = MEMORY;")
    conn.execute(f"PRAGMA cache_size = -{config.SQLITE_CACHE_SIZE_KB};")
    return conn


def init_schema(db_path: Optional[str] = None) -> None:
    """Create the SQLite tables required by Debate Intelligence Hub."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS Sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                url TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS Articles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                summary TEXT NOT NULL,
                source TEXT NOT NULL,
                publish_date TEXT NOT NULL,
                topic TEXT NOT NULL DEFAULT 'General',
                url TEXT DEFAULT '',
                tags TEXT DEFAULT '[]',
                entities TEXT DEFAULT '[]',
                UNIQUE(title, source)
            );

            CREATE TABLE IF NOT EXISTS Timelines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_name TEXT NOT NULL,
                date TEXT NOT NULL,
                summary TEXT NOT NULL,
                topic TEXT DEFAULT 'General',
                sources TEXT DEFAULT '[]'
            );

            CREATE TABLE IF NOT EXISTS DebateAnalyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                motion TEXT NOT NULL,
                argument TEXT NOT NULL,
                feedback TEXT NOT NULL,
                score REAL NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS Topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                keywords TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1
            );

            CREATE INDEX IF NOT EXISTS idx_articles_topic ON Articles(topic);
            CREATE INDEX IF NOT EXISTS idx_articles_source ON Articles(source);
            CREATE INDEX IF NOT EXISTS idx_articles_date ON Articles(publish_date);
            CREATE INDEX IF NOT EXISTS idx_articles_date_id ON Articles(publish_date DESC, id DESC);
            CREATE INDEX IF NOT EXISTS idx_timelines_date ON Timelines(date);

            CREATE VIRTUAL TABLE IF NOT EXISTS Articles_fts USING fts5(
                title,
                summary,
                content,
                topic,
                tags,
                content='Articles',
                content_rowid='id'
            );

            CREATE TRIGGER IF NOT EXISTS trg_articles_ai AFTER INSERT ON Articles BEGIN
                INSERT INTO Articles_fts(rowid, title, summary, content, topic, tags)
                VALUES (new.id, new.title, new.summary, new.content, new.topic, new.tags);
            END;

            CREATE TRIGGER IF NOT EXISTS trg_articles_ad AFTER DELETE ON Articles BEGIN
                INSERT INTO Articles_fts(Articles_fts, rowid, title, summary, content, topic, tags)
                VALUES ('delete', old.id, old.title, old.summary, old.content, old.topic, old.tags);
            END;

            CREATE TRIGGER IF NOT EXISTS trg_articles_au AFTER UPDATE ON Articles BEGIN
                INSERT INTO Articles_fts(Articles_fts, rowid, title, summary, content, topic, tags)
                VALUES ('delete', old.id, old.title, old.summary, old.content, old.topic, old.tags);
                INSERT INTO Articles_fts(rowid, title, summary, content, topic, tags)
                VALUES (new.id, new.title, new.summary, new.content, new.topic, new.tags);
            END;
            """
        )
        # Ensure external-content FTS5 inverted index is built for any pre-existing Articles rows
        art_cnt = conn.execute("SELECT COUNT(*) FROM Articles").fetchone()[0]
        fts_cnt = conn.execute("SELECT COUNT(*) FROM Articles_fts_docsize").fetchone()[0]
        if art_cnt != fts_cnt:
            conn.execute("INSERT INTO Articles_fts(Articles_fts) VALUES ('rebuild');")
        conn.commit()
        # Upgrade any retired legacy RSS feed URLs in existing databases to active endpoints
        legacy_feed_migrations = {
            "https://feeds.reuters.com/reuters/topNews": "https://news.google.com/rss/search?q=site:reuters.com+when:2d&hl=en-US&gl=US&ceid=US:en",
            "https://feeds.apnews.com/rss/apf-topnews": "https://news.google.com/rss/search?q=site:apnews.com+when:2d&hl=en-US&gl=US&ceid=US:en",
            "https://www.ft.com/rss/home": "https://www.ft.com/world?format=rss",
        }
        for old_url, new_url in legacy_feed_migrations.items():
            conn.execute("UPDATE Sources SET url = ? WHERE url = ?", (new_url, old_url))

        # Ensure default topics exist on fresh or upgraded databases
        t_count = conn.execute("SELECT COUNT(*) FROM Topics").fetchone()[0]
        if t_count == 0:
            for t in config.DEFAULT_TOPICS:
                conn.execute(
                    "INSERT OR IGNORE INTO Topics (name, keywords, active) VALUES (?, ?, ?)",
                    (t["name"], t["keywords"], t["active"]),
                )
            conn.commit()
        else:
            conn.execute(
                "UPDATE Topics SET keywords = ? WHERE name = 'Geopolitics & Security'",
                (next(t["keywords"] for t in config.DEFAULT_TOPICS if t["name"] == "Geopolitics & Security"),),
            )
            conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Sources CRUD
# ---------------------------------------------------------------------------

def list_sources(active_only: bool = False, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        query = "SELECT id, name, url, active FROM Sources"
        if active_only:
            query += " WHERE active = 1"
        query += " ORDER BY name ASC"
        rows = conn.execute(query).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def add_source(name: str, url: str, active: int = 1, db_path: Optional[str] = None) -> Dict[str, Any]:
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "INSERT INTO Sources (name, url, active) VALUES (?, ?, ?)",
            (name.strip(), url.strip(), 1 if active else 0),
        )
        conn.commit()
        row = conn.execute(
            "SELECT id, name, url, active FROM Sources WHERE id = ?",
            (cur.lastrowid,),
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


def update_source(
    source_id: int,
    name: Optional[str] = None,
    url: Optional[str] = None,
    active: Optional[int] = None,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT id, name, url, active FROM Sources WHERE id = ?",
            (source_id,),
        ).fetchone()
        if not existing:
            return None

        new_name = name.strip() if name is not None else existing["name"]
        new_url = url.strip() if url is not None else existing["url"]
        new_active = (1 if active else 0) if active is not None else existing["active"]

        conn.execute(
            "UPDATE Sources SET name = ?, url = ?, active = ? WHERE id = ?",
            (new_name, new_url, new_active, source_id),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT id, name, url, active FROM Sources WHERE id = ?",
            (source_id,),
        ).fetchone()
        return dict(updated)
    finally:
        conn.close()


def delete_source(source_id: int, db_path: Optional[str] = None) -> bool:
    conn = get_connection(db_path)
    try:
        cur = conn.execute("DELETE FROM Sources WHERE id = ?", (source_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Articles CRUD
# ---------------------------------------------------------------------------

def _deserialize_article(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    try:
        d["tags"] = json.loads(d.get("tags") or "[]")
    except (ValueError, TypeError):
        d["tags"] = []
    try:
        d["entities"] = json.loads(d.get("entities") or "[]")
    except (ValueError, TypeError):
        d["entities"] = []
    return d


def upsert_article(
    title: str,
    content: str,
    summary: str,
    source: str,
    publish_date: str,
    topic: str = "General",
    url: str = "",
    tags: Optional[List[str]] = None,
    entities: Optional[List[str]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    conn = get_connection(db_path)
    try:
        tags_json = json.dumps(tags or [])
        entities_json = json.dumps(entities or [])
        conn.execute(
            """
            INSERT INTO Articles (title, content, summary, source, publish_date, topic, url, tags, entities)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(title, source) DO UPDATE SET
                content = excluded.content,
                summary = excluded.summary,
                publish_date = excluded.publish_date,
                topic = excluded.topic,
                url = CASE WHEN excluded.url != '' THEN excluded.url ELSE Articles.url END,
                tags = excluded.tags,
                entities = excluded.entities
            """,
            (
                title.strip(),
                content.strip(),
                summary.strip(),
                source.strip(),
                publish_date.strip(),
                topic.strip() or "General",
                url.strip(),
                tags_json,
                entities_json,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM Articles WHERE title = ? AND source = ?",
            (title.strip(), source.strip()),
        ).fetchone()
        return _deserialize_article(row)
    finally:
        conn.close()


def bulk_upsert_articles(records: List[Dict[str, Any]], db_path: Optional[str] = None) -> int:
    """Batch-upsert articles inside a single SQLite transaction for 10x faster ingestion."""
    if not records:
        return 0
    conn = get_connection(db_path)
    try:
        rows = [
            (
                (r.get("title") or "").strip(),
                (r.get("content") or "").strip(),
                (r.get("summary") or "").strip(),
                (r.get("source") or "News Archive").strip(),
                (r.get("publish_date") or "").strip(),
                (r.get("topic") or "General").strip() or "General",
                (r.get("url") or "").strip(),
                json.dumps(r.get("tags") or []),
                json.dumps(r.get("entities") or []),
            )
            for r in records
            if (r.get("title") or "").strip()
        ]
        conn.executemany(
            """
            INSERT INTO Articles (title, content, summary, source, publish_date, topic, url, tags, entities)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(title, source) DO UPDATE SET
                content = excluded.content,
                summary = excluded.summary,
                publish_date = excluded.publish_date,
                topic = excluded.topic,
                url = CASE WHEN excluded.url != '' THEN excluded.url ELSE Articles.url END,
                tags = excluded.tags,
                entities = excluded.entities
            """,
            rows,
        )
        conn.commit()
        return len(rows)
    finally:
        conn.close()


def list_distinct_article_topics(db_path: Optional[str] = None) -> List[str]:
    """Fast indexed lookup of distinct article topics without loading full rows."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT DISTINCT topic FROM Articles ORDER BY topic ASC").fetchall()
        return [r[0] for r in rows if r[0]]
    finally:
        conn.close()


def get_article(article_id: int, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM Articles WHERE id = ?", (article_id,)).fetchone()
        return _deserialize_article(row) if row else None
    finally:
        conn.close()


def list_articles(
    search: str = "",
    source: str = "",
    topic: str = "",
    date_from: str = "",
    date_to: str = "",
    sort_by: str = "date_desc",
    active_sources_only: bool = True,
    limit: int = 200,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        clauses: List[str] = []
        params: List[Any] = []

        if active_sources_only:
            active_rows = conn.execute("SELECT name FROM Sources WHERE active = 1").fetchall()
            active_names = [r["name"] for r in active_rows]
            if active_names:
                placeholders = ",".join("?" for _ in active_names)
                if search.strip():
                    # When actively searching, include both active configured sources and searched archive outlets
                    clauses.append(
                        f"(source IN ({placeholders}) OR source NOT IN (SELECT name FROM Sources))"
                    )
                else:
                    # Default first-page view: strictly show newest headlines from active configured sources
                    clauses.append(f"source IN ({placeholders})")
                params.extend(active_names)

        if search:
            raw_s = search.strip()
            fts_terms = [t for t in json.dumps(raw_s)[1:-1].replace('"', " ").split() if len(t) >= 2 and t.isalnum()]
            used_fts = False
            if fts_terms:
                fts_query = " AND ".join(f'"{t}"*' for t in fts_terms[:8])
                try:
                    conn.execute("SELECT rowid FROM Articles_fts WHERE Articles_fts MATCH ? LIMIT 1", (fts_query,))
                    clauses.append("id IN (SELECT rowid FROM Articles_fts WHERE Articles_fts MATCH ?)")
                    params.append(fts_query)
                    used_fts = True
                except sqlite3.OperationalError:
                    used_fts = False
            if not used_fts:
                like = f"%{raw_s}%"
                clauses.append("(title LIKE ? OR summary LIKE ? OR content LIKE ? OR topic LIKE ? OR tags LIKE ?)")
                params.extend([like, like, like, like, like])

        if source:
            clauses.append("source = ?")
            params.append(source.strip())

        if topic:
            clauses.append("topic = ?")
            params.append(topic.strip())

        if date_from:
            clauses.append("publish_date >= ?")
            params.append(date_from.strip())

        if date_to:
            clauses.append("publish_date <= ?")
            params.append(date_to.strip() + "T23:59:59")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        order_map = {
            "date_desc": "publish_date DESC, id DESC",
            "date_asc": "publish_date ASC, id ASC",
            "source_asc": "source ASC, publish_date DESC",
            "title_asc": "title ASC",
        }
        order_sql = order_map.get(sort_by, "publish_date DESC, id DESC")

        query = f"SELECT * FROM Articles {where_sql} ORDER BY {order_sql} LIMIT ?"
        params.append(limit)
        rows = conn.execute(query, params).fetchall()
        return [_deserialize_article(r) for r in rows]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Timelines CRUD
# ---------------------------------------------------------------------------

def save_timeline_event(
    event_name: str,
    date: str,
    summary: str,
    topic: str = "General",
    sources: Optional[List[str]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "INSERT INTO Timelines (event_name, date, summary, topic, sources) VALUES (?, ?, ?, ?, ?)",
            (event_name.strip(), date.strip(), summary.strip(), topic.strip(), json.dumps(sources or [])),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM Timelines WHERE id = ?", (cur.lastrowid,)).fetchone()
        d = dict(row)
        d["sources"] = json.loads(d.get("sources") or "[]")
        return d
    finally:
        conn.close()


def list_timelines(topic: str = "", db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        if topic:
            rows = conn.execute(
                "SELECT * FROM Timelines WHERE topic = ? ORDER BY date ASC, id ASC",
                (topic,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM Timelines ORDER BY date ASC, id ASC").fetchall()
        results = []
        for r in rows:
            d = dict(r)
            try:
                d["sources"] = json.loads(d.get("sources") or "[]")
            except (ValueError, TypeError):
                d["sources"] = []
            results.append(d)
        return results
    finally:
        conn.close()


def clear_timelines(db_path: Optional[str] = None) -> None:
    conn = get_connection(db_path)
    try:
        conn.execute("DELETE FROM Timelines")
        conn.commit()
        # Upgrade any retired legacy RSS feed URLs in existing databases to active endpoints
        legacy_feed_migrations = {
            "https://feeds.reuters.com/reuters/topNews": "https://news.google.com/rss/search?q=site:reuters.com+when:2d&hl=en-US&gl=US&ceid=US:en",
            "https://feeds.apnews.com/rss/apf-topnews": "https://news.google.com/rss/search?q=site:apnews.com+when:2d&hl=en-US&gl=US&ceid=US:en",
            "https://www.ft.com/rss/home": "https://www.ft.com/world?format=rss",
        }
        for old_url, new_url in legacy_feed_migrations.items():
            conn.execute("UPDATE Sources SET url = ? WHERE url = ?", (new_url, old_url))

        # Ensure default topics exist on fresh or upgraded databases
        t_count = conn.execute("SELECT COUNT(*) FROM Topics").fetchone()[0]
        if t_count == 0:
            for t in config.DEFAULT_TOPICS:
                conn.execute(
                    "INSERT OR IGNORE INTO Topics (name, keywords, active) VALUES (?, ?, ?)",
                    (t["name"], t["keywords"], t["active"]),
                )
            conn.commit()
        else:
            conn.execute(
                "UPDATE Topics SET keywords = ? WHERE name = 'Geopolitics & Security'",
                (next(t["keywords"] for t in config.DEFAULT_TOPICS if t["name"] == "Geopolitics & Security"),),
            )
            conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# DebateAnalyses CRUD
# ---------------------------------------------------------------------------

def save_debate_analysis(
    motion: str,
    argument: str,
    feedback: Dict[str, Any],
    score: float,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    conn = get_connection(db_path)
    try:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        cur = conn.execute(
            """
            INSERT INTO DebateAnalyses (motion, argument, feedback, score, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (motion.strip(), argument.strip(), json.dumps(feedback), float(score), now),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM DebateAnalyses WHERE id = ?",
            (cur.lastrowid,),
        ).fetchone()
        d = dict(row)
        d["feedback"] = json.loads(d["feedback"])
        return d
    finally:
        conn.close()


def list_debate_analyses(limit: int = 30, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM DebateAnalyses ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        results = []
        for r in rows:
            d = dict(r)
            try:
                d["feedback"] = json.loads(d["feedback"])
            except (ValueError, TypeError):
                d["feedback"] = {}
            results.append(d)
        return results
    finally:
        conn.close()


def delete_debate_analysis(analysis_id: int, db_path: Optional[str] = None) -> bool:
    conn = get_connection(db_path)
    try:
        cur = conn.execute("DELETE FROM DebateAnalyses WHERE id = ?", (analysis_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def get_db_stats(db_path: Optional[str] = None) -> Dict[str, Any]:
    conn = get_connection(db_path)
    try:
        sources_total = conn.execute("SELECT COUNT(*) FROM Sources").fetchone()[0]
        sources_active = conn.execute("SELECT COUNT(*) FROM Sources WHERE active = 1").fetchone()[0]
        articles_total = conn.execute("SELECT COUNT(*) FROM Articles").fetchone()[0]
        timelines_total = conn.execute("SELECT COUNT(*) FROM Timelines").fetchone()[0]
        analyses_total = conn.execute("SELECT COUNT(*) FROM DebateAnalyses").fetchone()[0]
        topics_total = conn.execute("SELECT COUNT(*) FROM Topics").fetchone()[0]
        topics = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT topic FROM Articles ORDER BY topic ASC"
            ).fetchall()
        ]
        return {
            "sources_total": sources_total,
            "sources_active": sources_active,
            "articles_total": articles_total,
            "timelines_total": timelines_total,
            "analyses_total": analyses_total,
            "topics_total": topics_total,
            "topics": topics,
            "db_path": db_path or config.DB_PATH,
        }
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Topics CRUD
# ---------------------------------------------------------------------------

def list_topics(active_only: bool = False, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        query = "SELECT id, name, keywords, active FROM Topics"
        if active_only:
            query += " WHERE active = 1"
        query += " ORDER BY name ASC"
        rows = conn.execute(query).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def add_topic(name: str, keywords: str = "", active: int = 1, db_path: Optional[str] = None) -> Dict[str, Any]:
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "INSERT INTO Topics (name, keywords, active) VALUES (?, ?, ?)",
            (name.strip(), keywords.strip(), 1 if active else 0),
        )
        conn.commit()
        row = conn.execute(
            "SELECT id, name, keywords, active FROM Topics WHERE id = ?",
            (cur.lastrowid,),
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


def update_topic(
    topic_id: int,
    name: Optional[str] = None,
    keywords: Optional[str] = None,
    active: Optional[int] = None,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT id, name, keywords, active FROM Topics WHERE id = ?",
            (topic_id,),
        ).fetchone()
        if not existing:
            return None

        old_name = existing["name"]
        new_name = name.strip() if name is not None else old_name
        new_keywords = keywords.strip() if keywords is not None else existing["keywords"]
        new_active = (1 if active else 0) if active is not None else existing["active"]

        conn.execute(
            "UPDATE Topics SET name = ?, keywords = ?, active = ? WHERE id = ?",
            (new_name, new_keywords, new_active, topic_id),
        )
        if new_name != old_name:
            conn.execute("UPDATE Articles SET topic = ? WHERE topic = ?", (new_name, old_name))
            conn.execute("UPDATE Timelines SET topic = ? WHERE topic = ?", (new_name, old_name))
        conn.commit()
        updated = conn.execute(
            "SELECT id, name, keywords, active FROM Topics WHERE id = ?",
            (topic_id,),
        ).fetchone()
        return dict(updated)
    finally:
        conn.close()


def delete_topic(topic_id: int, db_path: Optional[str] = None) -> bool:
    conn = get_connection(db_path)
    try:
        cur = conn.execute("DELETE FROM Topics WHERE id = ?", (topic_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


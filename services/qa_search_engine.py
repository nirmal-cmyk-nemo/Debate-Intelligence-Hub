"""
Investigative Q&A Search Engine ("Ask How It Started & Link Past Articles").

Allows users reading an article—or researching any event—to ask natural-language
questions such as:
- "How did this event start?"
- "What led up to this agreement and when did talks begin?"
- "Why did inflation or energy prices shift across regions?"
- "Who opposed this policy and what numbers are disputed?"

Pipeline:
1. Resolves anchor article context (entities, topic, date) when asked in context.
2. Detects investigative intent (origins/history, causal why/how, actors, disputes).
3. Optionally backfills historical past articles into SQLite when older coverage
   is sparse so answers genuinely link back to earlier reports in the past.
4. Ranks passages across all past & current articles using Hybrid BM25 + TF-IDF
   + Entity Overlap + Chronological Precursor Boosting.
5. Synthesizes a structured answer with numbered inline citations `[1]`, `[2]`
   linked directly to past articles in the Hub (with optional local Ollama LLM
   polishing if `DIH_OLLAMA_MODEL` is set).
"""

from collections import Counter
from datetime import datetime, timedelta, timezone
import math
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import requests

from database.db import get_article, list_articles
from services.logging_utils import log_call
from services.news_collector import deep_search_news
from services.nlp_utils import (
    compute_tfidf_similarity_matrix,
    extract_entities,
    split_sentences,
    tokenize,
)

QUESTION_STOPWORDS = {
    "how", "did", "does", "do", "what", "when", "where", "why", "who", "whom",
    "which", "this", "that", "these", "those", "event", "story", "article",
    "happen", "happened", "start", "started", "begin", "began", "lead", "led",
    "tell", "explain", "about", "the", "and", "for", "with", "from",
}

ORIGIN_CUES = [
    r"\bbegan\b", r"\bstarted\b", r"\boriginated\b", r"\bsparked\b",
    r"\btriggered\b", r"\blaunched\b", r"\bdraft\b", r"\bahead\s+of\b",
    r"\blaying\s+the\s+groundwork\b", r"\bearlier\b", r"\bfirst\b",
    r"\binitial(?:ly)?\b", r"\bpreliminary\b", r"\bprior\s+to\b",
    r"\bwarned\b", r"\bfollowing\b", r"\bsince\b", r"\broots?\b",
]

CAUSAL_CUES = [
    r"\bbecause\b", r"\bamid\b", r"\baiming\s+to\b", r"\bdriven\s+by\b",
    r"\bin\s+response\s+to\b", r"\bafter\b", r"\bdue\s+to\b",
    r"\bto\s+(?:reduce|cut|address|fund|prevent|curb|stabilize)\b",
    r"\bforced\b", r"\burged\b",
]

DISPUTE_CUES = [
    r"\bhowever\b", r"\byet\b", r"\bcritics\b", r"\bcountered\b",
    r"\bdisagree\b", r"\bsplit\b", r"\bdivided\b", r"\banonym(?:ous|ity)\b",
    r"\bunnamed\b", r"\bunconfirmed\b", r"\bestimated\b", r"\bprojected\b",
]


def _detect_intent(question: str) -> str:
    q = (question or "").lower()
    if re.search(r"\b(start|started|begin|began|origin|origins|led\s+to|lead\s+to|before|history|background|prior|timeline|sparked|triggered|first)\b", q):
        return "origins"
    if re.search(r"\b(why|cause|caused|reason|reasons|how\s+come|driver|drivers|motive)\b", q):
        return "causes_why"
    if re.search(r"\b(dispute|disputed|conflict|conflicting|disagree|critics|oppose|opposed|numbers|unverified)\b", q):
        return "disputes"
    if re.search(r"\b(who|which\s+countries|which\s+nations|actors|organizations|leaders|stakeholders)\b", q):
        return "actors_who"
    return "general"


def _extract_query_focus(question: str, anchor: Optional[Dict[str, Any]]) -> Tuple[List[str], List[str], str]:
    """
    Combine explicit question keywords with anchor article entities/title terms
    so contextual questions like 'How did this event start?' resolve accurately.
    """
    q_tokens = [t for t in tokenize(question) if t not in QUESTION_STOPWORDS]
    q_entities = extract_entities(question, max_entities=6)

    anchor_entities: List[str] = []
    anchor_tokens: List[str] = []
    search_phrase = ""

    if anchor:
        anchor_entities = list(anchor.get("entities") or extract_entities(f"{anchor['title']} {anchor['summary']}", max_entities=6))
        anchor_tokens = [t for t in tokenize(anchor["title"]) if t not in QUESTION_STOPWORDS]

    focus_entities = list(dict.fromkeys(q_entities + anchor_entities))[:8]
    focus_tokens = list(dict.fromkeys(q_tokens + anchor_tokens))[:14]

    if q_tokens:
        # Combine user's specific subject words + top anchor entity if question is short
        if anchor and len(q_tokens) <= 2 and anchor_entities:
            search_phrase = " ".join(q_tokens + anchor_entities[:2])
        else:
            search_phrase = " ".join(q_tokens[:6])
    elif anchor:
        search_phrase = " ".join(anchor_entities[:3]) if anchor_entities else anchor["title"][:60]

    return focus_tokens, focus_entities, search_phrase.strip()


def _bm25_scores(query_terms: List[str], docs_tokens: List[List[str]], k1: float = 1.5, b: float = 0.75) -> List[float]:
    n = len(docs_tokens)
    if n == 0 or not query_terms:
        return [0.0] * n

    avgdl = (sum(len(d) for d in docs_tokens) / float(n)) or 1.0
    df: Counter = Counter()
    for d in docs_tokens:
        for t in set(d):
            df[t] += 1

    scores: List[float] = []
    q_unique = list(dict.fromkeys(query_terms))
    for d in docs_tokens:
        tf = Counter(d)
        dl = len(d)
        sc = 0.0
        for term in q_unique:
            if tf[term] == 0:
                continue
            idf = math.log(1.0 + (n - df[term] + 0.5) / (df[term] + 0.5))
            denom = tf[term] + k1 * (1.0 - b + b * (dl / avgdl))
            sc += idf * ((tf[term] * (k1 + 1.0)) / (denom or 1.0))
        scores.append(sc)
    return scores


def _select_best_excerpt(
    art: Dict[str, Any],
    focus_tokens: List[str],
    focus_entities: List[str],
    intent: str,
) -> Tuple[str, float]:
    """Pick the single most informative, intent-aligned sentence from an article."""
    sents = split_sentences(art.get("content") or art.get("summary") or "")
    if not sents:
        fallback = (art.get("summary") or art.get("title") or "").strip()
        return fallback, 0.1

    f_set = set(focus_tokens)
    ent_low = [e.lower() for e in focus_entities]
    best_sent = sents[0]
    best_sc = -1.0

    for idx, s in enumerate(sents):
        s_low = s.lower()
        s_toks = set(tokenize(s))
        overlap = len(s_toks & f_set) * 1.4
        ent_hits = sum(1.6 for e in ent_low if e and e in s_low)

        cue_bonus = 0.0
        if intent == "origins" and any(re.search(p, s_low) for p in ORIGIN_CUES):
            cue_bonus += 2.8
        elif intent == "causes_why" and any(re.search(p, s_low) for p in CAUSAL_CUES):
            cue_bonus += 2.6
        elif intent == "disputes" and any(re.search(p, s_low) for p in DISPUTE_CUES):
            cue_bonus += 2.6
        elif any(re.search(p, s_low) for p in (ORIGIN_CUES + CAUSAL_CUES)):
            cue_bonus += 1.0

        date_num_bonus = 0.8 if re.search(r"\b(?:19|20)\d{2}\b|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2}\b", s) else 0.0
        pos_bonus = 0.3 if idx == 0 else 0.0

        total = overlap + ent_hits + cue_bonus + date_num_bonus + pos_bonus
        if total > best_sc:
            best_sc = total
            best_sent = s

    return best_sent, max(0.0, best_sc)


def _synthesize_cited_answer(
    question: str,
    intent: str,
    anchor: Optional[Dict[str, Any]],
    citations: List[Dict[str, Any]],
) -> Tuple[str, List[Dict[str, Any]], str]:
    """
    Build a structured, citation-linked answer (`[1]`, `[2]`, ...) ordered
    chronologically so users see how the story started and evolved across
    past articles. Optionally polishes via local Ollama if configured.
    """
    if not citations:
        return (
            "No matching past articles were found in your local database yet. Try enabling 'Search Historical Archive' or pulling articles via Google Search first.",
            [],
            "Local Hybrid Q&A Engine",
        )

    # Sort citations chronologically (oldest -> newest) for narrative clarity on origins/timelines
    chronological = sorted(citations, key=lambda c: (c["publish_date"], c["id"]))
    for idx, c in enumerate(chronological, start=1):
        c["citation_num"] = idx

    earliest = chronological[0]
    middle = chronological[1:-1] if len(chronological) > 2 else []
    latest = chronological[-1] if len(chronological) > 1 else None

    blocks: List[Dict[str, Any]] = []

    if intent == "origins":
        blocks.append(
            {
                "heading": "Earliest Reported Origin / Precursor",
                "text": (
                    f"Based on archived reporting from {earliest['publish_date']} ({earliest['source']}), "
                    f"{earliest['matched_excerpt']} [{earliest['citation_num']}]"
                ),
                "refs": [earliest["citation_num"]],
            }
        )
        if middle:
            mid_parts = [
                f"On {m['publish_date']}, {m['source']} reported: {m['matched_excerpt']} [{m['citation_num']}]"
                for m in middle[:3]
            ]
            blocks.append(
                {
                    "heading": "How the Story Evolved",
                    "text": " ".join(mid_parts),
                    "refs": [m["citation_num"] for m in middle[:3]],
                }
            )
        if latest:
            blocks.append(
                {
                    "heading": "Subsequent / Recent Outcome",
                    "text": (
                        f"By {latest['publish_date']} ({latest['source']}), coverage reached: "
                        f"{latest['matched_excerpt']} [{latest['citation_num']}]"
                    ),
                    "refs": [latest["citation_num"]],
                }
            )
    else:
        lead_items = sorted(chronological, key=lambda c: c["relevance_score"], reverse=True)
        top = lead_items[0]
        blocks.append(
            {
                "heading": "Direct Evidence from Collected Coverage",
                "text": f"{top['matched_excerpt']} ({top['source']}, {top['publish_date']}) [{top['citation_num']}]",
                "refs": [top["citation_num"]],
            }
        )
        others = [c for c in chronological if c["citation_num"] != top["citation_num"]]
        if others:
            supp_parts = [
                f"{o['matched_excerpt']} ({o['source']}, {o['publish_date']}) [{o['citation_num']}]"
                for o in others[:4]
            ]
            blocks.append(
                {
                    "heading": "Supporting & Historical Context Across Past Articles",
                    "text": " ".join(supp_parts),
                    "refs": [o["citation_num"] for o in others[:4]],
                }
            )

    summary_text = "\n\n".join(f"{b['heading']}: {b['text']}" for b in blocks)
    engine_label = "Local Hybrid Q&A Engine (BM25 + TF-IDF + Temporal Linking)"

    # Optional local Ollama refinement strictly preserving [1]..[k] markers
    import config
    from services.logging_utils import log_genai_call

    ollama_model = config.OLLAMA_MODEL
    if ollama_model:
        ctx_lines = [
            f"[{c['citation_num']}] ({c['publish_date']} - {c['source']}) {c['title']}: {c['matched_excerpt']}"
            for c in chronological
        ]
        prompt = (
            "Answer the user's question concisely using ONLY the numbered past articles below. "
            "Cite every claim inline with bracketed numbers like [1] or [2]. Do not invent facts.\n\n"
            f"Question: {question}\n"
            + (f"Anchor Article: {anchor['title']} ({anchor['publish_date']})\n" if anchor else "")
            + "Sources:\n"
            + "\n".join(ctx_lines)
        )
        genai_cfg = {
            "endpoint": f"{config.OLLAMA_BASE_URL}/api/generate",
            "temperature": config.OLLAMA_TEMPERATURE,
            "timeout": config.OLLAMA_TIMEOUT_SEC,
            "stream": False,
        }
        try:
            resp = requests.post(
                genai_cfg["endpoint"],
                json={
                    "model": ollama_model,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"temperature": config.OLLAMA_TEMPERATURE},
                },
                timeout=config.OLLAMA_TIMEOUT_SEC,
            )
            if resp.status_code == 200:
                ai_ans = (resp.json().get("response") or "").strip()
                log_genai_call("ollama", ollama_model, prompt, genai_cfg, output=ai_ans, status="ok")
                if ai_ans and "[" in ai_ans:
                    summary_text = ai_ans
                    blocks = [{"heading": "Synthesized Historical Answer", "text": ai_ans, "refs": [c["citation_num"] for c in chronological]}]
                    engine_label = f"Local AI Q&A Engine (Ollama: {ollama_model})"
            else:
                log_genai_call("ollama", ollama_model, prompt, genai_cfg, output=None, status="error", error=f"HTTP {resp.status_code}")
        except Exception as exc:
            log_genai_call("ollama", ollama_model, prompt, genai_cfg, output=None, status="error", error=str(exc))

    return summary_text, blocks, engine_label


@log_call
def answer_investigative_question(
    question: str,
    article_id: Optional[int] = None,
    auto_fetch_history: bool = False,
    max_citations: int = 6,
) -> Dict[str, Any]:
    """
    Answer a user's question about an article or topic and link every part of
    the answer to relevant past articles stored in SQLite.
    """
    q_clean = (question or "").strip()
    if not q_clean:
        return {"status": "error", "error": "Please enter a question (e.g., 'How did this event start?')."}

    anchor = get_article(article_id) if article_id is not None else None
    intent = _detect_intent(q_clean)
    focus_tokens, focus_entities, search_phrase = _extract_query_focus(q_clean, anchor)

    archive_fetched = 0
    # Optional historical archive backfill when user wants deeper past context
    if auto_fetch_history and search_phrase:
        three_years_ago = (datetime.now(timezone.utc) - timedelta(days=1095)).strftime("%Y-%m-%d")
        end_bound = anchor["publish_date"][:10] if anchor and anchor.get("publish_date") else ""
        hist_query = f"{search_phrase} background OR began OR timeline" if intent == "origins" else search_phrase
        fetch_res = deep_search_news(
            query=hist_query,
            date_from=three_years_ago,
            date_to=end_bound,
            max_articles=35,
            topic_override=anchor["topic"] if anchor else None,
        )
        archive_fetched = int(fetch_res.get("collected", 0))

    pool = list_articles(active_sources_only=False, limit=400)
    if not pool:
        return {
            "status": "empty",
            "intent": intent,
            "answer": "Your local article database is currently empty.",
            "blocks": [],
            "citations": [],
        }

    # Build query document for TF-IDF + BM25 scoring
    query_doc = " ".join(focus_tokens + focus_entities + tokenize(q_clean))
    docs = [query_doc] + [f"{a['title']} {a['summary']} {a['content']}" for a in pool]
    sim_matrix = compute_tfidf_similarity_matrix(docs)

    docs_toks = [tokenize(f"{a['title']} {a['summary']} {a['content']}") for a in pool]
    bm25 = _bm25_scores(focus_tokens + tokenize(" ".join(focus_entities)), docs_toks)
    max_bm25 = max(bm25) if bm25 and max(bm25) > 0 else 1.0

    anchor_date = (anchor.get("publish_date") or "")[:10] if anchor else ""
    anchor_topic = anchor.get("topic") if anchor else ""
    focus_ent_set = {e.lower() for e in focus_entities}

    scored_candidates: List[Dict[str, Any]] = []

    for i, art in enumerate(pool):
        tfidf_sc = sim_matrix[0][i + 1]
        bm25_norm = bm25[i] / max_bm25

        art_ents = {e.lower() for e in (art.get("entities") or [])}
        ent_overlap = len(focus_ent_set & art_ents) / float(len(focus_ent_set) or 1) if focus_ent_set else 0.0
        topic_bonus = 0.14 if (anchor_topic and art["topic"] == anchor_topic) else 0.0

        base_rel = (0.42 * bm25_norm) + (0.36 * tfidf_sc) + (0.22 * ent_overlap) + topic_bonus
        min_threshold = 0.13 if (anchor_topic and art["topic"] == anchor_topic) else 0.20
        if base_rel < min_threshold and (not anchor or art["id"] != anchor["id"]):
            continue

        excerpt, excerpt_sc = _select_best_excerpt(art, focus_tokens, focus_entities, intent)

        art_date = (art.get("publish_date") or "")[:10]
        is_earlier = bool(anchor_date and art_date and art_date < anchor_date)

        # Boost chronologically earlier precursor articles when asking how an event started
        temporal_bonus = 0.0
        if intent == "origins":
            if is_earlier:
                temporal_bonus += 0.28
            if any(re.search(p, excerpt.lower()) for p in ORIGIN_CUES):
                temporal_bonus += 0.18

        final_score = base_rel + min(0.25, excerpt_sc * 0.04) + temporal_bonus

        scored_candidates.append(
            {
                "id": art["id"],
                "title": art["title"],
                "source": art["source"],
                "publish_date": art_date,
                "topic": art["topic"],
                "url": art.get("url", ""),
                "summary": art["summary"],
                "matched_excerpt": excerpt,
                "is_earlier_than_anchor": is_earlier,
                "is_anchor": bool(anchor and art["id"] == anchor["id"]),
                "relevance_score": round(final_score, 3),
            }
        )

    # Deduplicate near-identical headlines across outlets while keeping distinct dates/angles
    scored_candidates.sort(key=lambda x: x["relevance_score"], reverse=True)
    selected: List[Dict[str, Any]] = []
    seen_title_sets: List[set] = []

    for cand in scored_candidates:
        t_set = set(tokenize(cand["title"]))
        if any(
            (len(t_set & prev) / float(len(t_set | prev) or 1)) >= 0.72
            and cand["publish_date"] == prev_date
            for prev, prev_date in seen_title_sets
        ):
            continue
        seen_title_sets.append((t_set, cand["publish_date"]))
        selected.append(cand)
        if len(selected) >= max_citations:
            break

    answer_text, blocks, engine_label = _synthesize_cited_answer(
        question=q_clean,
        intent=intent,
        anchor=anchor,
        citations=selected,
    )

    # Return citations ordered by citation_num ([1], [2], ...)
    selected.sort(key=lambda c: c.get("citation_num", 999))

    return {
        "status": "ok",
        "question": q_clean,
        "intent": intent,
        "engine": engine_label,
        "archive_articles_pulled": archive_fetched,
        "anchor": {
            "id": anchor["id"],
            "title": anchor["title"],
            "source": anchor["source"],
            "publish_date": anchor["publish_date"],
            "topic": anchor["topic"],
        } if anchor else None,
        "answer": answer_text,
        "blocks": blocks,
        "citations": selected,
    }

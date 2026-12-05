"""
Editorial Decision-Making Bot for Debate Intelligence Hub.

Responsibilities:
1. Deduplicates & clusters overlapping articles covering the same story across
   multiple outlets so the Morning Brief never repeats the same headline/story.
2. Builds structured, high-value analytical briefs for each unique story:
   - What Happened (Key Details)
   - Why & How It Happened (causal & mechanism extraction)
   - Key Implications / Next Steps
3. Runs a quality gate to eliminate headline-echo summaries and rank stories
   by editorial significance (multi-outlet coverage, entity density, recency).
4. Optional local AI enhancement: if Ollama is running on localhost:11434
   (or DIH_OLLAMA_MODEL is configured), refines each clustered story brief
   locally without any paid APIs, falling back seamlessly to deterministic NLP.
"""

import os
import re
from typing import Any, Dict, List, Optional, Tuple

import requests

from services.logging_utils import log_call
from services.nlp_utils import (
    compute_tfidf_similarity_matrix,
    extract_entities,
    split_sentences,
    tokenize,
)

WHY_HOW_PATTERNS = [
    r"\bbecause\b",
    r"\bamid\b",
    r"\bfollowing\b",
    r"\bafter\b",
    r"\baiming to\b",
    r"\bdesigned to\b",
    r"\bin response to\b",
    r"\bdriven by\b",
    r"\bsparked by\b",
    r"\btriggered by\b",
    r"\bto address\b",
    r"\bto reduce\b",
    r"\bto fund\b",
    r"\bto cut\b",
    r"\bthrough\b",
    r"\bby\s+[a-z]+ing\b",
    r"\bwarned that\b",
    r"\bbehind the\b",
]

IMPLICATION_PATTERNS = [
    r"\bhowever\b",
    r"\byet\b",
    r"\bwill\b",
    r"\bcould\b",
    r"\bprojected\b",
    r"\bestimated\b",
    r"\bwarned\b",
    r"\bcautioned\b",
    r"\bnext\b",
    r"\bby\s+20\d{2}\b",
    r"\bwithin\s+\d+\b",
]


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _is_headline_echo(sentence: str, title: str) -> bool:
    """Detect if a sentence merely repeats the headline without adding details."""
    s_toks = set(tokenize(sentence))
    t_toks = set(tokenize(title))
    if not s_toks or not t_toks:
        return False
    return _jaccard(s_toks, t_toks) >= 0.72 and len(s_toks) <= len(t_toks) + 4


def cluster_unique_stories(articles: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """
    Editorial Decision Step 1:
    Group duplicate or same-event articles from different outlets into unified
    story clusters using TF-IDF similarity, title overlap, and named entities.
    """
    if not articles:
        return []
    if len(articles) == 1:
        return [articles]

    docs = [f"{a['title']} {a['summary']} {a['content'][:600]}" for a in articles]
    sim_matrix = compute_tfidf_similarity_matrix(docs)

    title_tokens = [set(tokenize(a["title"])) for a in articles]
    ent_sets = [
        set(a.get("entities") or extract_entities(f"{a['title']} {a['summary']}", max_entities=6))
        for a in articles
    ]

    visited = set()
    clusters: List[List[Dict[str, Any]]] = []

    for i in range(len(articles)):
        if i in visited:
            continue
        visited.add(i)
        group = [articles[i]]

        for j in range(i + 1, len(articles)):
            if j in visited:
                continue
            tfidf_sim = sim_matrix[i][j]
            title_sim = _jaccard(title_tokens[i], title_tokens[j])
            ent_sim = _jaccard(ent_sets[i], ent_sets[j])
            same_topic = articles[i]["topic"] == articles[j]["topic"]

            # Strong merge signal: same story reported by different outlets or paraphrased headlines
            is_same_story = (
                title_sim >= 0.25
                or tfidf_sim >= 0.24
                or (ent_sim >= 0.45 and (title_sim >= 0.15 or tfidf_sim >= 0.16))
                or (same_topic and tfidf_sim >= 0.18 and ent_sim >= 0.30)
            )
            if is_same_story:
                visited.add(j)
                group.append(articles[j])

        clusters.append(group)

    return clusters


def _extract_structured_brief(cluster: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Editorial Decision Step 2:
    Synthesize a non-repetitive, high-utility brief from all articles in a story cluster:
    - Key Details (What happened)
    - Why & How It Happened (causal/mechanism context)
    - Implications / Takeaways
    """
    # Pick clearest headline (prefer multi-source lead or most informative mid-length title)
    lead = max(
        cluster,
        key=lambda a: (len(a.get("content") or ""), a.get("publish_date") or ""),
    )
    headline = lead["title"]

    # Collect unique sentences across all outlets in the cluster
    all_sentences: List[Tuple[str, str]] = []
    seen_sent_tokens: List[set] = []

    for art in cluster:
        for sent in split_sentences(art.get("content") or art.get("summary") or ""):
            if _is_headline_echo(sent, headline):
                continue
            toks = set(tokenize(sent))
            if len(toks) < 5:
                continue
            if any(_jaccard(toks, prev) >= 0.58 for prev in seen_sent_tokens):
                continue
            seen_sent_tokens.append(toks)
            all_sentences.append((art["source"], sent))

    # 1. Key Details (What happened) — prioritize sentences with concrete actors, dates, numbers
    def detail_score(item: Tuple[str, str]) -> float:
        _, s = item
        score = 0.0
        if re.search(r"\b\d+(?:[.,]\d+)?\s?(?:%|percent|billion|million|bn|nations|countries|jobs|students)\b", s, re.I):
            score += 3.0
        if re.search(r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2}\b", s):
            score += 2.0
        score += min(2.0, len(extract_entities(s, max_entities=4)) * 0.5)
        if 70 <= len(s) <= 240:
            score += 1.0
        return score

    ranked_details = sorted(all_sentences, key=detail_score, reverse=True)
    key_details = ranked_details[0][1] if ranked_details else (lead.get("summary") or headline)

    # 2. Why & How It Happened — look for causal/mechanism markers not identical to key_details
    why_how_candidates = [
        s for _, s in all_sentences
        if s != key_details and any(re.search(pat, s, re.I) for pat in WHY_HOW_PATTERNS)
    ]
    if why_how_candidates:
        why_and_how = why_how_candidates[0]
    else:
        # Check if key_details itself already contains causal phrasing
        if any(re.search(pat, key_details, re.I) for pat in WHY_HOW_PATTERNS):
            why_and_how = "Causal context is integrated in the primary report above; additional background mechanisms were not separately detailed."
        else:
            why_and_how = "Underlying cause or mechanism was not explicitly detailed in the collected reports."

    # 3. Implications / Takeaways — distinct sentence describing impact, reaction, or next step
    implication_candidates = [
        s for _, s in all_sentences
        if s not in {key_details, why_and_how}
        and any(re.search(pat, s, re.I) for pat in IMPLICATION_PATTERNS)
    ]
    implications = implication_candidates[0] if implication_candidates else ""

    sources = sorted({a["source"] for a in cluster})
    dates = sorted({(a.get("publish_date") or "")[:10] for a in cluster if a.get("publish_date")})
    date_label = dates[-1] if len(dates) == 1 else (f"{dates[0]} – {dates[-1]}" if dates else "")

    # Editorial Significance Score (multi-outlet coverage + causal depth + recency)
    significance = (
        len(sources) * 3.0
        + (2.0 if why_how_candidates else 0.0)
        + (1.5 if implications else 0.0)
        + min(2.0, len(cluster) * 0.5)
    )

    return {
        "id": lead["id"],
        "headline": headline,
        "topic": lead["topic"],
        "date": date_label,
        "sources": sources,
        "merged_count": len(cluster),
        "key_details": key_details,
        "why_and_how": why_and_how,
        "implications": implications,
        "significance_score": round(significance, 1),
        "links": [
            {"source": a["source"], "title": a["title"], "url": a.get("url", "")}
            for a in cluster
            if a.get("url")
        ][:4],
    }


def _try_ollama_refine(story: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
    """
    Optional local AI refinement via Ollama (100% local, zero paid APIs).
    Reads model/endpoint settings from centralized `config.py` and logs all
    GenAI call parameters and outputs at INFO level via `log_genai_call()`.
    """
    import config
    from services.logging_utils import log_genai_call

    model = config.OLLAMA_MODEL
    if not model:
        return story, False

    prompt = (
        "You are an editorial briefing bot. Using ONLY the facts below, produce two concise, "
        "non-repetitive sentences:\n"
        "DETAILS: <key facts, actors, numbers>\n"
        "WHY_HOW: <why and how it happened, or state 'Not specified in source reports'>\n\n"
        f"Headline: {story['headline']}\n"
        f"Fact 1: {story['key_details']}\n"
        f"Fact 2: {story['why_and_how']}\n"
        f"Fact 3: {story['implications']}\n"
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
                "model": model,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": config.OLLAMA_TEMPERATURE},
            },
            timeout=config.OLLAMA_TIMEOUT_SEC,
        )
        if resp.status_code != 200:
            log_genai_call("ollama", model, prompt, genai_cfg, output=None, status="error", error=f"HTTP {resp.status_code}")
            return story, False
        text = (resp.json().get("response") or "").strip()
        log_genai_call("ollama", model, prompt, genai_cfg, output=text, status="ok")
        det_m = re.search(r"DETAILS:\s*(.+)", text)
        why_m = re.search(r"WHY_HOW:\s*(.+)", text)
        if det_m:
            story["key_details"] = det_m.group(1).strip()
        if why_m:
            story["why_and_how"] = why_m.group(1).strip()
        return story, bool(det_m or why_m)
    except Exception as exc:
        log_genai_call("ollama", model, prompt, genai_cfg, output=None, status="error", error=str(exc))
        return story, False


@log_call
def curate_brief_stories(articles: List[Dict[str, Any]], max_per_topic: int = 4) -> Dict[str, Any]:
    """
    Run the full Editorial Decision-Making Bot pipeline:
    1. Cluster & deduplicate overlapping articles
    2. Extract structured Key Details + Why/How + Implications
    3. Rank by editorial significance and enforce zero-repetition quality gate
    """
    clusters = cluster_unique_stories(articles)
    curated: List[Dict[str, Any]] = []
    ai_enhanced = False

    for cluster in clusters:
        story = _extract_structured_brief(cluster)
        story, used_ai = _try_ollama_refine(story)
        if used_ai:
            ai_enhanced = True
        curated.append(story)

    # Sort by editorial significance descending, then date descending
    curated.sort(key=lambda s: (s["significance_score"], s["date"]), reverse=True)

    # Enforce per-topic cap and final headline deduplication guard
    final_stories: List[Dict[str, Any]] = []
    topic_counts: Dict[str, int] = {}
    seen_headlines: List[set] = []

    for st in curated:
        h_toks = set(tokenize(f"{st['headline']} {st['key_details'][:120]}"))
        if any(_jaccard(h_toks, prev) >= 0.32 for prev in seen_headlines):
            continue
        t = st["topic"]
        if topic_counts.get(t, 0) >= max_per_topic:
            continue
        topic_counts[t] = topic_counts.get(t, 0) + 1
        seen_headlines.append(h_toks)
        final_stories.append(st)

    duplicates_removed = max(0, len(articles) - len(final_stories))

    return {
        "stories": final_stories,
        "raw_article_count": len(articles),
        "unique_story_count": len(final_stories),
        "duplicates_merged": duplicates_removed,
        "engine_mode": (
            f"Local AI Editorial Bot (Ollama: {os.environ.get('DIH_OLLAMA_MODEL')})"
            if ai_enhanced
            else "Local Editorial Decision Bot (Cluster + Causal Extraction)"
        ),
    }

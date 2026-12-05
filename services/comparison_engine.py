"""
Multi-Source Comparison Engine for Debate Intelligence Hub.

Compares related news coverage across multiple outlets to generate:
1. "Consensus Across Sources"
2. "Reporting Differences"
3. "Claims Requiring Additional Verification"

Strict epistemic rule: NEVER labels a claim as "false".
Classifies claims strictly as:
- Broad agreement
- Mixed reporting
- Conflicting reports
- Not yet confirmed
"""

import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

from database.db import get_article, list_articles
from services.logging_utils import log_call
from services.nlp_utils import (
    compute_tfidf_similarity_matrix,
    extract_entities,
    extract_numbers_with_context,
    split_sentences,
    tokenize,
)

ANONYMOUS_PATTERNS = [
    r"\banonym(?:ous|ity|ously)\b",
    r"\bunnamed\b",
    r"\bsources?\s+familiar\b",
    r"\bofficials?\s+speaking\s+on\s+condition\b",
    r"\bclosed[- ]door\b",
    r"\bunconfirmed\b",
    r"\ballegedly\b",
    r"\breportedly\b",
]

INTERPRETATION_CUES = {
    "Market & Financial Framing": [
        "stocks", "investors", "wall street", "markets", "equities", "venture",
        "competitiveness", "manufacturers", "fiscal", "revenue", "budgetary",
    ],
    "Regulatory & Policy Framing": [
        "accord", "framework", "regulator", "penalties", "enforceable",
        "legislation", "ministers", "commission", "parliamentary", "tax",
    ],
    "Equity & Social Impact Framing": [
        "global south", "developing", "inequality", "segregation", "consumer",
        "household", "civil society", "underfunded", "low-income", "neurodivergent",
    ],
    "Industry & Operational Framing": [
        "compliance", "permitting", "bottlenecks", "utility", "startups",
        "developers", "red-teaming", "curtailment", "infrastructure",
    ],
}


def find_related_articles(
    article_id: Optional[int] = None,
    topic: Optional[str] = None,
    query: Optional[str] = None,
    max_articles: int = 8,
    preloaded_articles: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Retrieve related articles across multiple sources using:
    - TF-IDF keyword similarity
    - Named entity overlap
    - Topic clustering
    """
    all_articles = preloaded_articles if preloaded_articles is not None else list_articles(active_sources_only=False, limit=250)
    if not all_articles:
        return None, []

    anchor: Optional[Dict[str, Any]] = None
    if article_id is not None:
        anchor = get_article(article_id)

    if anchor:
        docs = [f"{a['title']} {a['summary']} {a['content']}" for a in all_articles]
        sim_matrix = compute_tfidf_similarity_matrix(docs)
        anchor_idx = next((i for i, a in enumerate(all_articles) if a["id"] == anchor["id"]), None)
        if anchor_idx is None:
            return anchor, [anchor]

        anchor_entities = set(anchor.get("entities") or extract_entities(docs[anchor_idx]))
        scored: List[Tuple[float, Dict[str, Any]]] = []

        for idx, art in enumerate(all_articles):
            text_sim = sim_matrix[anchor_idx][idx]
            art_entities = set(art.get("entities") or extract_entities(docs[idx]))
            ent_union = len(anchor_entities | art_entities) or 1
            ent_sim = len(anchor_entities & art_entities) / ent_union
            topic_bonus = 0.22 if art["topic"] == anchor["topic"] else 0.0
            combined = (0.58 * text_sim) + (0.20 * ent_sim) + topic_bonus
            if art["id"] == anchor["id"] or combined >= 0.24:
                scored.append((combined, art))

        scored.sort(key=lambda x: x[0], reverse=True)
        return anchor, [a for _, a in scored[:max_articles]]

    # Topic or free-text query mode
    if topic:
        matched = [a for a in all_articles if a["topic"].lower() == topic.strip().lower()]
        if matched:
            return matched[0], matched[:max_articles]

    if query:
        q_tokens = set(tokenize(query))
        scored_q: List[Tuple[float, Dict[str, Any]]] = []
        for art in all_articles:
            a_tokens = set(tokenize(f"{art['title']} {art['summary']} {art['topic']} {art['content']}"))
            overlap = len(q_tokens & a_tokens) / (len(q_tokens) or 1)
            if overlap > 0:
                scored_q.append((overlap, art))
        scored_q.sort(key=lambda x: x[0], reverse=True)
        selected = [a for _, a in scored_q[:max_articles]]
        return (selected[0] if selected else None), selected

    return all_articles[0], all_articles[:max_articles]


def _sentence_similarity(sent_a: str, sent_b: str) -> float:
    ta = set(tokenize(sent_a))
    tb = set(tokenize(sent_b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _extract_consensus(articles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Identify facts, events, dates, and organizational statements reported across
    most or all outlets.
    """
    consensus: List[Dict[str, Any]] = []
    if len(articles) < 2:
        if articles:
            consensus.append(
                {
                    "fact": articles[0]["summary"],
                    "sources": [articles[0]["source"]],
                    "classification": "Not yet confirmed",
                    "note": "Only one outlet is currently available for this story. Add or collect more sources to cross-verify.",
                }
            )
        return consensus

    # 1. Cross-source sentence clustering for shared factual statements
    sentence_pool: List[Tuple[str, str]] = []
    for art in articles:
        for sent in split_sentences(art["content"]):
            sentence_pool.append((art["source"], sent))

    used = set()
    for i, (src_i, sent_i) in enumerate(sentence_pool):
        if i in used:
            continue
        supporting_sources = {src_i}
        cluster_sents = [sent_i]
        for j in range(i + 1, len(sentence_pool)):
            src_j, sent_j = sentence_pool[j]
            if src_j in supporting_sources:
                continue
            if _sentence_similarity(sent_i, sent_j) >= 0.24:
                supporting_sources.add(src_j)
                cluster_sents.append(sent_j)
                used.add(j)

        if len(supporting_sources) >= 2:
            # Prefer the clearest mid-length representative sentence
            rep = min(cluster_sents, key=lambda s: abs(len(s) - 140))
            ratio = len(supporting_sources) / len(articles)
            classification = "Broad agreement" if ratio >= 0.5 or len(supporting_sources) >= 3 else "Mixed reporting"
            consensus.append(
                {
                    "fact": rep,
                    "sources": sorted(supporting_sources),
                    "coverage_ratio": f"{len(supporting_sources)}/{len(articles)} outlets",
                    "classification": classification,
                }
            )

    # 2. Shared key entities & dates reported across outlets
    entity_sources: Dict[str, set] = defaultdict(set)
    for art in articles:
        ents = art.get("entities") or extract_entities(f"{art['title']} {art['content']}")
        for e in ents:
            entity_sources[e].add(art["source"])

    shared_entities = [
        (ent, sorted(srcs))
        for ent, srcs in entity_sources.items()
        if len(srcs) >= max(2, len(articles) // 2)
    ]
    shared_entities.sort(key=lambda x: len(x[1]), reverse=True)

    if shared_entities:
        top_names = ", ".join(ent for ent, _ in shared_entities[:5])
        all_involved = sorted({s for _, srcs in shared_entities[:5] for s in srcs})
        consensus.append(
            {
                "fact": f"Multiple outlets consistently reference key actors and institutions: {top_names}.",
                "sources": all_involved,
                "coverage_ratio": f"{len(all_involved)}/{len(articles)} outlets",
                "classification": "Broad agreement",
            }
        )

    # Deduplicate similar facts and return top 6
    deduped: List[Dict[str, Any]] = []
    for item in sorted(consensus, key=lambda x: len(x["sources"]), reverse=True):
        if not any(_sentence_similarity(item["fact"], d["fact"]) > 0.55 for d in deduped):
            deduped.append(item)
    return deduped[:6]


def _extract_reporting_differences(articles: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """
    Identify:
    - Different interpretations / framing
    - Different evidence used
    - Different emphasis
    - Missing information in some reports
    """
    interpretations: List[Dict[str, Any]] = []
    evidence_differences: List[Dict[str, Any]] = []
    emphasis_differences: List[Dict[str, Any]] = []
    missing_info: List[Dict[str, Any]] = []

    if len(articles) < 2:
        return {
            "interpretations": interpretations,
            "evidence_used": evidence_differences,
            "emphasis": emphasis_differences,
            "missing_information": missing_info,
        }

    # 1. Different interpretations / framing per outlet
    for art in articles:
        lower_text = f"{art['title']} {art['content']}".lower()
        scores = {
            frame: sum(lower_text.count(kw) for kw in kws)
            for frame, kws in INTERPRETATION_CUES.items()
        }
        best_frame = max(scores, key=scores.get)
        if scores[best_frame] > 0:
            interpretations.append(
                {
                    "source": art["source"],
                    "framing": best_frame,
                    "detail": f"{art['source']} frames the story primarily through a {best_frame.lower()} lens (Headline: \"{art['title']}\").",
                }
            )

    # 2. Different emphasis (headline + opening lead focus)
    for art in articles:
        first_sent = split_sentences(art["content"])
        lead = first_sent[0] if first_sent else art["summary"]
        emphasis_differences.append(
            {
                "source": art["source"],
                "headline": art["title"],
                "lead_focus": lead,
            }
        )

    # 3. Different evidence / data / attributed groups cited
    attribution_regex = re.compile(
        r"([A-Z][a-zA-Z\s]{2,35}(?:groups?|analysts?|economists?|researchers?|delegates?|executives?|coalition|advocates?|officials?|partners?))\s+"
        r"(?:said|warned|estimated|projected|argued|countered|noted|cautioned|emphasized|pressed)[^.]*\.",
        re.IGNORECASE,
    )
    for art in articles:
        matches = list(attribution_regex.finditer(art["content"]))
        if matches:
            evidence_differences.append(
                {
                    "source": art["source"],
                    "evidence_cited": matches[0].group(0).strip(),
                }
            )

    # 4. Missing information across outlets (unique substantive sentences/entities present in 1 outlet but omitted elsewhere)
    all_sources = [a["source"] for a in articles]
    entity_map: Dict[str, List[str]] = defaultdict(list)
    for art in articles:
        for ent in art.get("entities") or extract_entities(art["content"]):
            if art["source"] not in entity_map[ent]:
                entity_map[ent].append(art["source"])

    for ent, present_in in entity_map.items():
        if len(present_in) == 1 and len(all_sources) >= 2:
            omitted_by = [s for s in all_sources if s != present_in[0]]
            missing_info.append(
                {
                    "reported_by": present_in[0],
                    "omitted_by": omitted_by,
                    "detail": f"Only {present_in[0]} explicitly highlights '{ent}'; this perspective/entity is not mentioned in {', '.join(omitted_by[:3])}.",
                }
            )

    return {
        "interpretations": interpretations[:6],
        "evidence_used": evidence_differences[:6],
        "emphasis": emphasis_differences[:6],
        "missing_information": missing_info[:5],
    }


def _extract_verification_claims(articles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Identify:
    - Conflicting numbers
    - Contradictory claims
    - Unverified statements
    - Anonymous-source reporting

    NEVER claims something is false. Uses strictly:
    - Broad agreement
    - Mixed reporting
    - Conflicting reports
    - Not yet confirmed
    """
    claims: List[Dict[str, Any]] = []

    # 1. Anonymous-source or unconfirmed reporting
    for art in articles:
        for sent in split_sentences(art["content"]):
            if any(re.search(pat, sent, re.IGNORECASE) for pat in ANONYMOUS_PATTERNS):
                claims.append(
                    {
                        "category": "Anonymous-Source / Unconfirmed Statement",
                        "claim": sent,
                        "sources": [art["source"]],
                        "classification": "Not yet confirmed",
                        "guidance": "Relies on unnamed or unconfirmed sources; await on-the-record confirmation or primary documentation.",
                    }
                )

    # 2. Conflicting numbers across outlets (same unit/metric context, different values)
    number_records: List[Dict[str, Any]] = []
    for art in articles:
        for rec in extract_numbers_with_context(art["content"]):
            val_lower = rec["value"].lower()
            unit_key = "currency" if any(c in val_lower for c in ["$", "€", "£", "billion", "million", "bn"]) else (
                "percent" if ("%" in val_lower or "percent" in val_lower) else "count"
            )
            number_records.append(
                {
                    "source": art["source"],
                    "value": rec["value"],
                    "unit": unit_key,
                    "sentence": rec["sentence"],
                    "tokens": set(tokenize(rec["sentence"])),
                }
            )

    seen_pairs = set()
    for i in range(len(number_records)):
        for j in range(i + 1, len(number_records)):
            r1, r2 = number_records[i], number_records[j]
            if r1["source"] == r2["source"] or r1["unit"] != r2["unit"]:
                continue
            if r1["value"].lower() == r2["value"].lower():
                continue
            # Check topical overlap between sentences citing different figures
            overlap = len(r1["tokens"] & r2["tokens"])
            if overlap >= 2:
                pair_key = tuple(sorted([r1["value"], r2["value"]]))
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)
                claims.append(
                    {
                        "category": "Conflicting Numbers / Estimates",
                        "claim": (
                            f"{r1['source']} cites '{r1['value']}', whereas {r2['source']} cites '{r2['value']}' "
                            f"on a related figure."
                        ),
                        "details": [
                            f"{r1['source']}: {r1['sentence']}",
                            f"{r2['source']}: {r2['sentence']}",
                        ],
                        "sources": [r1["source"], r2["source"]],
                        "classification": "Conflicting reports",
                        "guidance": "Compare methodology, baseline assumptions, and whether figures represent gross vs. net estimates.",
                    }
                )

    # 3. Mixed/contrasting evaluative claims (e.g., "however", "yet", "countered", "disagree")
    contrast_re = re.compile(
        r"\b(however|yet|countered|disagree|warned|critics|question|divided|split)\b",
        re.IGNORECASE,
    )
    for art in articles:
        for sent in split_sentences(art["content"]):
            if contrast_re.search(sent) and not any(sent == c.get("claim") for c in claims):
                claims.append(
                    {
                        "category": "Contrasting Interpretation / Disputed Impact",
                        "claim": sent,
                        "sources": [art["source"]],
                        "classification": "Mixed reporting",
                        "guidance": "Multiple stakeholder perspectives exist; inspect primary policy documents and independent evaluations.",
                    }
                )
                break  # At most one contrasting claim per source to keep panel crisp

    # Deduplicate and return
    return claims[:8]


@log_call
def compare_sources(
    article_id: Optional[int] = None,
    topic: Optional[str] = None,
    query: Optional[str] = None,
    preloaded_articles: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Run the full Multi-Source Comparison Engine."""
    anchor, related = find_related_articles(
        article_id=article_id,
        topic=topic,
        query=query,
        preloaded_articles=preloaded_articles,
    )

    if not related:
        return {
            "status": "empty",
            "message": "No matching articles found to compare.",
            "anchor": None,
            "articles_compared": [],
            "consensus_across_sources": [],
            "reporting_differences": {
                "interpretations": [],
                "evidence_used": [],
                "emphasis": [],
                "missing_information": [],
            },
            "claims_requiring_verification": [],
        }

    consensus = _extract_consensus(related)
    differences = _extract_reporting_differences(related)
    verification = _extract_verification_claims(related)

    unique_sources = sorted({a["source"] for a in related})
    overall_status = "Broad agreement"
    if any(c["classification"] == "Conflicting reports" for c in verification):
        overall_status = "Conflicting reports"
    elif any(c["classification"] == "Not yet confirmed" for c in verification):
        overall_status = "Mixed reporting"
    elif len(unique_sources) < 2:
        overall_status = "Not yet confirmed"

    return {
        "status": "ok",
        "topic": anchor["topic"] if anchor else (topic or "General"),
        "anchor": {
            "id": anchor["id"],
            "title": anchor["title"],
            "source": anchor["source"],
            "publish_date": anchor["publish_date"],
        } if anchor else None,
        "sources_included": unique_sources,
        "overall_classification": overall_status,
        "articles_compared": [
            {
                "id": a["id"],
                "title": a["title"],
                "source": a["source"],
                "publish_date": a["publish_date"],
                "url": a.get("url", ""),
                "summary": a["summary"],
            }
            for a in related
        ],
        "consensus_across_sources": consensus,
        "reporting_differences": differences,
        "claims_requiring_verification": verification,
    }

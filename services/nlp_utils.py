"""
Local, open-source NLP utilities (no paid APIs required).

Provides:
- Sentence segmentation & tokenization
- TF-IDF cosine similarity (uses scikit-learn when available, pure-Python fallback otherwise)
- Named entity recognition (rule + pattern based)
- Extractive summarization
- Automatic topic classification & keyword tagging
"""

from collections import Counter, defaultdict
import functools
import math
import re
from typing import Dict, List, Set, Tuple

import config

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity as sk_cosine_similarity

    HAS_SKLEARN = True
except ImportError:
    HAS_SKLEARN = False

STOPWORDS: Set[str] = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can", "cannot", "could", "did", "do",
    "does", "doing", "down", "during", "each", "few", "for", "from", "further",
    "had", "has", "have", "having", "he", "her", "here", "hers", "herself", "him",
    "himself", "his", "how", "i", "if", "in", "into", "is", "it", "its", "itself",
    "just", "me", "more", "most", "my", "myself", "no", "nor", "not", "now", "of",
    "off", "on", "once", "only", "or", "other", "our", "ours", "ourselves", "out",
    "over", "own", "same", "she", "should", "so", "some", "such", "than", "that",
    "the", "their", "theirs", "them", "themselves", "then", "there", "these",
    "they", "this", "those", "through", "to", "too", "under", "until", "up",
    "very", "was", "we", "were", "what", "when", "where", "which", "while", "who",
    "whom", "why", "will", "with", "would", "you", "your", "yours", "yourself",
    "said", "says", "told", "also", "according", "new", "year", "years", "one",
    "two", "three", "may", "might", "must", "still", "even", "many", "much",
    "thbt", "thw", "ths", "thr", "house", "believes", "that", "government",
    "governments",
}

ENTITY_IGNORE: Set[str] = {
    "The", "A", "An", "In", "On", "At", "To", "For", "Of", "By", "With", "From",
    "As", "However", "Meanwhile", "Yet", "While", "Although", "Because", "Since",
    "Following", "According", "Monday", "Tuesday", "Wednesday", "Thursday",
    "Friday", "Saturday", "Sunday", "January", "February", "March", "April",
    "May", "June", "July", "August", "September", "October", "November",
    "December", "Several", "Some", "Many", "Major", "Senior", "Independent",
    "Consumer", "Environmental", "Delegates", "Representatives", "Negotiators",
    "Economists", "Supporters", "Critics", "Unconfirmed", "Official", "Officials",
}

TOPIC_KEYWORDS: Dict[str, List[str]] = {
    "AI Governance": [
        "ai", "artificial intelligence", "algorithm", "frontier model", "red-teaming",
        "compute", "open-weight", "automation", "tech", "digital", "cyber",
    ],
    "Climate & Energy": [
        "climate", "energy", "grid", "renewable", "solar", "wind", "carbon",
        "emissions", "fossil", "electricity", "power", "net zero", "environment",
    ],
    "Education Policy": [
        "school", "schools", "education", "student", "students", "teacher",
        "teachers", "tuition", "university", "curriculum", "classroom", "private school",
    ],
    "Economy & Markets": [
        "economy", "inflation", "central bank", "interest rate", "gdp", "tariff",
        "trade", "market", "stocks", "fiscal", "recession", "treasury", "bond",
    ],
    "Geopolitics & Security": [
        "diplomacy", "treaty", "sanctions", "military", "defense", "border",
        "summit", "security", "conflict", "nato", "un", "foreign policy",
    ],
    "Healthcare & Bioethics": [
        "health", "hospital", "vaccine", "medicine", "pharmaceutical", "clinic",
        "disease", "mental health", "public health", "who",
    ],
}


_WHITESPACE_RE = re.compile(r"\s+")
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'“])")
_TOKEN_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9'-]{1,}")
_ACRONYM_RE = re.compile(r"\b[A-Z]{2,6}\b")
_MULTIWORD_ENT_RE = re.compile(r"\b(?:[A-Z][a-z]+(?:\s+(?:of|for|and|the))?(?:\s+[A-Z][a-zA-Z]+)+)\b")
_MIDSENT_ENT_RE = re.compile(r"(?<=[a-z,]\s)([A-Z][a-z]{3,})\b")
_NUMBER_CLAIM_RE = re.compile(
    r"((?:[$€£]\s?\d+(?:[.,]\d+)?\s?(?:billion|million|trillion|bn|m|k)?)"
    r"|(?:\d+(?:[.,]\d+)?\s?(?:percent|%|billion|million|thousand|nations|countries|students|jobs|months|years)))",
    re.IGNORECASE,
)


@functools.lru_cache(maxsize=config.NLP_LRU_CACHE_SIZE)
def _cached_split_sentences(text: str) -> Tuple[str, ...]:
    """LRU-cached sentence splitter using pre-compiled regexes."""
    cleaned = _WHITESPACE_RE.sub(" ", text).strip()
    parts = _SENT_SPLIT_RE.split(cleaned)
    return tuple(p.strip() for p in parts if len(p.strip()) > 15)


def split_sentences(text: str) -> List[str]:
    """Split text into clean sentences."""
    if not text:
        return []
    return list(_cached_split_sentences(text))


@functools.lru_cache(maxsize=config.NLP_LRU_CACHE_SIZE)
def _cached_tokenize(text: str, remove_stopwords: bool) -> Tuple[str, ...]:
    """LRU-cached tokenizer avoiding repeated regex passes on identical strings."""
    tokens = _TOKEN_RE.findall(text.lower())
    if remove_stopwords:
        return tuple(t for t in tokens if t not in STOPWORDS and len(t) > 2)
    return tuple(tokens)


def tokenize(text: str, remove_stopwords: bool = True) -> List[str]:
    """Lowercase alphanumeric tokenization."""
    if not text:
        return []
    return list(_cached_tokenize(text, remove_stopwords))


def extract_entities(text: str, max_entities: int = 12) -> List[str]:
    """
    Lightweight Named Entity Recognition using pre-compiled capitalized
    multi-word phrase and organizational acronym patterns.
    """
    if not text:
        return []

    candidates: Counter = Counter()

    for acro in _ACRONYM_RE.findall(text):
        if acro not in {"THBT", "THW", "THS", "THR", "RSS", "URL", "HTTP", "HTTPS"}:
            candidates[acro] += 2

    for match in _MULTIWORD_ENT_RE.findall(text):
        phrase = match.strip()
        first_word = phrase.split()[0]
        if first_word in ENTITY_IGNORE and len(phrase.split()) <= 2:
            continue
        if len(phrase) > 3:
            candidates[phrase] += 2

    for match in _MIDSENT_ENT_RE.findall(text):
        if match not in ENTITY_IGNORE:
            candidates[match] += 1

    return [ent for ent, _ in candidates.most_common(max_entities)]


def classify_topic(title: str, content: str, custom_topics: List[Dict[str, str]] = None) -> str:
    """Assign the best-matching policy/news topic from custom SQLite topics or defaults."""
    combined = f"{title} {content}".lower()
    profiles: Dict[str, List[str]] = {}

    if custom_topics is None:
        try:
            from database.db import list_topics
            db_topics = list_topics(active_only=True)
            for t in db_topics:
                kws = [k.strip().lower() for k in (t.get("keywords") or "").split(",") if k.strip()]
                if not kws:
                    kws = [t["name"].lower()]
                profiles[t["name"]] = kws
        except Exception:
            profiles = TOPIC_KEYWORDS
    else:
        for t in custom_topics:
            kws = [k.strip().lower() for k in (t.get("keywords") or "").split(",") if k.strip()]
            profiles[t["name"]] = kws or [t["name"].lower()]

    if not profiles:
        profiles = TOPIC_KEYWORDS

    best_topic = "World Affairs"
    best_score = 0
    for topic, keywords in profiles.items():
        score = sum(combined.count(kw) * (2 if " " in kw else 1) for kw in keywords)
        if topic.lower() in combined:
            score += 3
        if score > best_score:
            best_score = score
            best_topic = topic
    return best_topic


def extract_tags(title: str, content: str, topic: str = "", max_tags: int = 5) -> List[str]:
    """Generate concise topic & keyword tags for an article."""
    tags: List[str] = []
    if topic and topic != "General":
        tags.append(topic)

    entities = extract_entities(f"{title}. {content}", max_entities=4)
    for ent in entities:
        if ent not in tags and len(ent) <= 28:
            tags.append(ent)
        if len(tags) >= max_tags:
            return tags

    freq = Counter(tokenize(f"{title} {title} {content}"))
    for word, _ in freq.most_common(8):
        label = word.capitalize()
        if label not in tags:
            tags.append(label)
        if len(tags) >= max_tags:
            break
    return tags[:max_tags]


def extractive_summarize(text: str, title: str = "", max_sentences: int = 2) -> str:
    """
    Generate an extractive summary locally without paid APIs.
    Scores each sentence by keyword frequency, title overlap, and position.
    """
    sentences = split_sentences(text)
    if not sentences:
        return (text or title or "").strip()[:280]
    if len(sentences) <= max_sentences:
        return " ".join(sentences)

    all_tokens = tokenize(text)
    if not all_tokens:
        return " ".join(sentences[:max_sentences])

    freq = Counter(all_tokens)
    max_f = max(freq.values()) or 1
    title_tokens = set(tokenize(title))

    scored: List[Tuple[float, int, str]] = []
    for idx, sent in enumerate(sentences):
        s_tokens = tokenize(sent)
        if not s_tokens:
            continue
        tf_score = sum(freq[t] / max_f for t in s_tokens) / (len(s_tokens) ** 0.7)
        title_overlap = len(set(s_tokens) & title_tokens) * 0.35
        position_bonus = 0.45 if idx == 0 else (0.2 if idx == 1 else 0.0)
        scored.append((tf_score + title_overlap + position_bonus, idx, sent))

    top = sorted(scored, key=lambda x: x[0], reverse=True)[:max_sentences]
    top_ordered = sorted(top, key=lambda x: x[1])
    return " ".join(s for _, _, s in top_ordered)


def compute_tfidf_similarity_matrix(documents: List[str]) -> List[List[float]]:
    """
    Compute pairwise cosine similarity matrix across documents.
    Uses scikit-learn when available, or an exact pure-Python TF-IDF implementation.
    """
    n = len(documents)
    if n == 0:
        return []
    if n == 1:
        return [[1.0]]

    if HAS_SKLEARN:
        try:
            vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), max_features=3000)
            matrix = vec.fit_transform(documents)
            sim = sk_cosine_similarity(matrix)
            return [[float(sim[i][j]) for j in range(n)] for i in range(n)]
        except ValueError:
            pass

    # Inverted-index TF-IDF cosine similarity fallback (only visits non-zero term overlaps)
    tokenized_docs = [tokenize(doc) for doc in documents]
    df: Counter = Counter()
    for tokens in tokenized_docs:
        for term in set(tokens):
            df[term] += 1

    postings: Dict[str, List[Tuple[int, float]]] = defaultdict(list)
    for doc_idx, tokens in enumerate(tokenized_docs):
        if not tokens:
            continue
        tf = Counter(tokens)
        vec: Dict[str, float] = {}
        for term, count in tf.items():
            idf = math.log((1 + n) / (1 + df[term])) + 1.0
            vec[term] = (1.0 + math.log(count)) * idf
        inv_norm = 1.0 / (math.sqrt(sum(v * v for v in vec.values())) or 1.0)
        for term, val in vec.items():
            postings[term].append((doc_idx, val * inv_norm))

    matrix: List[List[float]] = [[0.0] * n for _ in range(n)]
    for i in range(n):
        matrix[i][i] = 1.0
    for plist in postings.values():
        m = len(plist)
        for a in range(m):
            idx_a, w_a = plist[a]
            row_a = matrix[idx_a]
            for b in range(a + 1, m):
                idx_b, w_b = plist[b]
                prod = w_a * w_b
                row_a[idx_b] += prod
                matrix[idx_b][idx_a] += prod
    return matrix


def extract_numbers_with_context(text: str) -> List[Dict[str, str]]:
    """Extract numeric claims (currency, percentages, counts) with their containing sentence."""
    results: List[Dict[str, str]] = []
    for sent in split_sentences(text):
        for m in _NUMBER_CLAIM_RE.findall(sent):
            results.append({"value": m.strip(), "sentence": sent})
    return results

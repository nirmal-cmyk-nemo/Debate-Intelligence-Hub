"""
Debate Argument Analyzer Service (Coach-Only Mode).

Feature Overview:
    Evaluates a user's debate argument or full speech against a motion across:
    1. Link to Motion & Chosen Side Alignment (Proposition / Opposition)
    2. Main Arguments & Rebuttals Dissection (`argument_dissector.py`)
    3. Deep Mechanisation & Causal Chain Analysis (`mechanisation_analyzer.py`)
    4. Claim Quality (Clarity, Specificity, Relevance)
    5. Deep Evidence Evaluation & Coverage Profiling (`evidence_profiler.py`)
    6. Logical Structure & Fallacy Diagnostics
    7. Impact Analysis & Stakeholder Mapping
    8. Point of Information (POI) Handling
    9. Multi-Dimensional Strength Scores (Relevance, Logic, Mechanisation,
       Evidence, Impact: 1-10)

    All lexicon and fallacy patterns are pre-compiled into single-pass DFAs at
    import time for sub-millisecond CPU execution.

Use Cases:
    1. Single-Speaker Coaching ("Analyze Yourself"): Deep structural and
       causal coaching on typed, dictated, uploaded, or YouTube speeches.
    2. Core Speech Engine for Full AP/BP Rounds: Powers individual speaker
       diagnostics inside `full_debate_analyzer.py`.

CRITICAL RESTRICTION:
    This service acts strictly as a coach. It NEVER generates speeches,
    rebuttals, rewritten arguments, or complete debate cases.
"""

import re
from typing import Any, Dict, Iterable, List, Set, Tuple

from services.argument_dissector import dissect_arguments_and_rebuttals
from services.evidence_profiler import profile_speech_evidence
from services.logging_utils import log_call
from services.mechanisation_analyzer import analyze_mechanisation
from services.nlp_utils import split_sentences, tokenize

POLICY_ACTIONS = {
    "ban", "prohibit", "abolish", "outlaw", "restrict", "limit", "tax",
    "regulate", "mandate", "require", "subsidize", "fund", "legalize",
    "decriminalize", "replace", "reform", "privatize", "nationalize",
    "adopt", "implement", "enforce", "allow", "permit", "eliminate",
}

NEGATIVE_HARM_WORDS = {
    "unfair", "unequal", "inequality", "harm", "harms", "harmful", "damage",
    "worse", "worsens", "undermines", "erodes", "segregation", "disparity",
    "disparities", "exploitation", "discriminatory", "corrupt", "risk",
    "danger", "threat", "crisis", "burden", "costly", "inefficient",
    "violates", "failing", "weakens", "destroys", "exacerbates", "reduces",
}

POSITIVE_BENEFIT_WORDS = {
    "benefit", "benefits", "improves", "enhances", "protects", "promotes",
    "encourages", "innovation", "freedom", "choice", "autonomy", "growth",
    "efficiency", "excellence", "opportunity", "supports", "strengthens",
    "saves", "reduces poverty", "equity", "fairness", "prosperity",
}

OPPOSITION_CUES = {
    "however", "instead", "wrong", "counterproductive", "backfire",
    "violates rights", "infringes", "fails to", "would not", "should not",
    "cannot solve", "unintended", "worse off", "hurt", "preserve", "keep",
}

VAGUE_TERMS = {
    "unfair", "better", "worse", "good", "bad", "things", "stuff", "people",
    "society", "important", "significant", "many", "some", "various",
    "issues", "problems", "outcomes", "resources", "nice", "great",
}

OVERGENERALIZATION_PATTERNS = [
    r"\balways\b",
    r"\bnever\b",
    r"\bevery(?:one|body|thing)?\b",
    r"\ball\s+(?:private|public|wealthy|poor|students|governments|companies|people|citizens)\b",
    r"\bno\s+one\b",
    r"\bnone\s+of\b",
    r"\binevitably\b",
    r"\bguarantees?\b",
    r"\bonly\s+way\b",
    r"\bproves?\s+beyond\b",
    r"\b100%\b",
]

CAUSAL_CONNECTORS = [
    r"\bbecause\b", r"\btherefore\b", r"\bthus\b", r"\bhence\b",
    r"\bconsequently\b", r"\bas a result\b", r"\bleads? to\b",
    r"\bcauses?\b", r"\bresults? in\b", r"\bdue to\b", r"\bsince\b",
    r"\bwhich means\b", r"\bso that\b",
]

EVIDENCE_STRONG_PATTERNS = [
    r"\b\d+(?:\.\d+)?%\b",
    r"\b\d+(?:\.\d+)?\s*(?:percent|million|billion|thousand)\b",
    r"\b(?:19|20)\d{2}\b",
    r"\b(?:study|studies|report|survey|meta-analysis|data|statistics|empirical|research|index|census)\b",
    r"\b(?:oecd|un|united nations|world bank|imf|who|unesco|pew|brookings|harvard|oxford|stanford|ministry|department)\b",
    r"\b(?:for example|for instance|such as|in countries like|case study|historically)\b",
]

EVIDENCE_WEAK_PATTERNS = [
    r"\b(?:researchers|experts|studies|reports|many|some)\s+(?:say|show|suggest|claim|argue)\b",
    r"\b(?:generally|typically|often|commonly|widely)\b",
    r"\b(?:tend to|are more likely)\b",
]

STAKEHOLDER_TERMS = {
    "students", "pupils", "children", "youth", "parents", "families",
    "wealthy families", "low-income families", "working-class", "teachers",
    "educators", "taxpayers", "citizens", "voters", "workers", "employees",
    "consumers", "patients", "minorities", "marginalized", "rural",
    "small businesses", "corporations", "startups", "governments",
    "regulators", "future generations", "developing countries", "public schools",
    "private schools", "universities", "communities", "vulnerable",
}

IMPACT_MAGNITUDE_TERMS = {
    "long-term", "short-term", "generational", "irreversible", "systemic",
    "widespread", "structural", "severe", "measurable", "lifetime",
    "national", "global", "economic", "social mobility", "mental health",
    "mortality", "income", "wages", "unemployment", "poverty", "rights",
}

FORBIDDEN_SPEECH_PHRASES = [
    "here is a stronger argument",
    "here is a better argument",
    "rewritten argument:",
    "you should say:",
    "sample speech:",
    "rebuttal speech:",
]

POI_DECLINE_PATTERNS = [
    r"\bno\s*,?\s*thank\s+you\b",
    r"\bno\s+thanks\b",
    r"\bsit\s+down\b",
    r"\bnot\s+right\s+now\b",
    r"\bnot\s+at\s+(?:the|this)\s+moment\b",
    r"\blet\s+me\s+finish\b",
    r"\bi['’]?ll\s+finish\s+my\s+point\b",
    r"\bdecline(?:d)?\s+(?:the\s+)?poi\b",
]

POI_ACCEPT_PATTERNS = [
    r"\byes\s*,?\s*go\s+ahead\b",
    r"\bi['’]?ll\s+take\s+(?:that|your\s+point|the\s+poi)\b",
    r"\bi\s+will\s+take\s+(?:that|your\s+point|the\s+poi)\b",
    r"\byes\s*,?\s*your\s+point\b",
    r"\bto\s+(?:answer|respond\s+to)\s+(?:that|your)\s+(?:point|poi|question)\b",
    r"\bregarding\s+(?:that|your)\s+(?:point|poi)\b",
    r"\bthat['’]?s\s+a\s+fair\s+point\b",
]

POI_INTERJECTION_PATTERNS = [
    r"\bpoint\s+of\s+information\b",
    r"\bpoint\s+of\s+inquiry\b",
    r"\[poi\]",
    r"\bpoi\s*:",
    r"\bon\s+that\s+point\b",
]


def _compile_word_set(words: Iterable[str]) -> re.Pattern:
    """Compile a set of words/phrases into a single pre-compiled word-boundary regex."""
    escaped = sorted((re.escape(w) for w in words), key=len, reverse=True)
    return re.compile(rf"\b(?:{'|'.join(escaped)})\b", re.IGNORECASE)


def _compile_pattern_union(patterns: List[str]) -> re.Pattern:
    """Compile a list of regex pattern strings into one combined pre-compiled regex."""
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE)


_HARM_RE = _compile_word_set(NEGATIVE_HARM_WORDS)
_BENEFIT_RE = _compile_word_set(POSITIVE_BENEFIT_WORDS)
_HARM_OR_BENEFIT_RE = _compile_word_set(NEGATIVE_HARM_WORDS | POSITIVE_BENEFIT_WORDS)
_VAGUE_RE = _compile_word_set(VAGUE_TERMS)
_STAKEHOLDER_RE = _compile_word_set(STAKEHOLDER_TERMS)
_MAGNITUDE_RE = _compile_word_set(IMPACT_MAGNITUDE_TERMS)
_OVERGEN_RE = _compile_pattern_union(OVERGENERALIZATION_PATTERNS)
_CAUSAL_RE = _compile_pattern_union(CAUSAL_CONNECTORS)
_EVIDENCE_STRONG_RE = _compile_pattern_union(EVIDENCE_STRONG_PATTERNS)
_EVIDENCE_WEAK_RE = _compile_pattern_union(EVIDENCE_WEAK_PATTERNS)
_POI_DECLINE_RE = _compile_pattern_union(POI_DECLINE_PATTERNS)
_POI_ACCEPT_RE = _compile_pattern_union(POI_ACCEPT_PATTERNS)
_POI_INTERJ_RE = _compile_pattern_union(POI_INTERJECTION_PATTERNS)
_POI_STRIP_RE = _compile_pattern_union(POI_DECLINE_PATTERNS + POI_INTERJECTION_PATTERNS)
_MOTION_PREFIX_RE = re.compile(
    r"^(?:THBT|THW|THS|THR|THP|This House Believes That|This House Would|This House Supports|This House Regrets|This House Prefers)\s+",
    re.IGNORECASE,
)
_WORD_RE = re.compile(r"[a-zA-Z0-9'-]+")
_ALPHA_RE = re.compile(r"[a-zA-Z]+")


def _clamp(val: float, low: int = 1, high: int = 10) -> int:
    return max(low, min(high, int(round(val))))


def _extract_motion_core(motion: str) -> Dict[str, Any]:
    """Parse motion into action verbs, polarity (ban/restrict vs allow/support), and subject tokens."""
    clean = _MOTION_PREFIX_RE.sub("", motion.strip())
    tokens = tokenize(clean)
    lower = clean.lower()

    restrictive_actions = {
        "ban", "prohibit", "abolish", "outlaw", "restrict", "limit",
        "eliminate", "tax", "regulate", "mandate", "require", "end",
    }
    action_verbs = [w for w in _ALPHA_RE.findall(lower) if w in POLICY_ACTIONS]
    is_restrictive = any(v in restrictive_actions for v in action_verbs)

    return {
        "clean_motion": clean,
        "tokens": set(tokens),
        "action_verbs": action_verbs,
        "is_restrictive": is_restrictive,
    }


def _evaluate_link_to_motion(
    motion_info: Dict[str, Any],
    argument: str,
    desired_stance: str = "auto",
) -> Tuple[Dict[str, Any], int]:
    """Evaluate stance direction, side alignment, and missing links to the motion."""
    arg_tokens = set(tokenize(argument))
    arg_lower = argument.lower()
    motion_tokens = motion_info["tokens"]

    overlap = motion_tokens & arg_tokens
    overlap_ratio = len(overlap) / (len(motion_tokens) or 1)

    harm_hits = len({m.group(0).lower() for m in _HARM_RE.finditer(arg_lower)})
    benefit_hits = len({m.group(0).lower() for m in _BENEFIT_RE.finditer(arg_lower)})
    opp_hits = sum(1 for w in OPPOSITION_CUES if w in arg_lower)

    # Determine detected stance relative to motion polarity
    if overlap_ratio < 0.12:
        detected_stance = "Unclear / Weakly Linked to Motion"
        detected_side = "unclear"
    elif motion_info["is_restrictive"]:
        if harm_hits > benefit_hits and opp_hits == 0:
            detected_stance = "Supports Motion (Proposition)"
            detected_side = "propose"
        elif benefit_hits > harm_hits or opp_hits > 0:
            detected_stance = "Opposes Motion (Opposition)"
            detected_side = "oppose"
        else:
            detected_stance = "Nuanced / Stance Needs Clarification"
            detected_side = "unclear"
    else:
        if benefit_hits >= harm_hits and opp_hits == 0:
            detected_stance = "Supports Motion (Proposition)"
            detected_side = "propose"
        elif harm_hits > benefit_hits or opp_hits > 0:
            detected_stance = "Opposes Motion (Opposition)"
            detected_side = "oppose"
        else:
            detected_stance = "Nuanced / Stance Needs Clarification"
            detected_side = "unclear"

    desired_clean = (desired_stance or "auto").strip().lower()
    if desired_clean not in {"propose", "oppose", "auto"}:
        desired_clean = "auto"

    desired_label = (
        "Proposition (Propose)" if desired_clean == "propose"
        else ("Opposition (Oppose)" if desired_clean == "oppose" else "Auto-Detect")
    )

    stance_match = True
    missing_links: List[str] = []

    if desired_clean in {"propose", "oppose"}:
        if detected_side != "unclear" and detected_side != desired_clean:
            stance_match = False
            missing_links.append(
                f"Stance mismatch: you selected {desired_label}, but your phrasing currently reads closer to {detected_stance}. "
                f"Clarify explicitly how your reasoning advances the {desired_label} burden of proof."
            )
        elif detected_side == "unclear":
            missing_links.append(
                f"You selected {desired_label}, but your argument does not yet signal clearly why this proves the {desired_label} side of the motion."
            )

    action_verbs = motion_info["action_verbs"]
    mentions_action = any(re.search(rf"\b{re.escape(v)}(?:s|ed|ing)?\b", arg_lower) for v in action_verbs)

    if overlap_ratio < 0.2:
        missing_links.append(
            "Your argument shares very few key concepts with the motion. Explicitly connect your premise back to the exact subject of the motion."
        )
    if action_verbs and not mentions_action:
        verb_list = ", ".join(action_verbs[:2])
        if desired_clean == "oppose":
            missing_links.append(
                f"As Opposition, consider explicitly showing why the motion's proposed action ('{verb_list}') causes worse tradeoffs or why an alternative/status quo is preferable."
            )
        else:
            missing_links.append(
                f"Your reasoning discusses the topic, but does not directly justify why the specific action in the motion ('{verb_list}') is necessary or superior to milder alternatives."
            )
    if not _CAUSAL_RE.search(arg_lower):
        missing_links.append(
            "There is no explicit causal bridge linking your premise to the motion's burden of proof. Consider clarifying the 'why' or 'how' step."
        )

    alignment = "Direct" if (overlap_ratio >= 0.35 and not missing_links and stance_match) else (
        "Partial" if (overlap_ratio >= 0.2 and stance_match) else "Weak"
    )

    if not stance_match:
        summary = f"Your argument appears to lean against your chosen side ({desired_label}). Re-check your framing so every premise supports {desired_label}."
    elif alignment == "Direct":
        summary = f"Your reasoning connects directly to the core terms and burden of proof for {desired_label if desired_clean != 'auto' else detected_stance}."
    elif alignment == "Partial":
        summary = "Your argument engages the right topic, but leaves at least one intermediate link to the motion's specific proposal unstated."
    else:
        summary = "The connection between your argument and the motion is currently indirect or unclear."

    rel_score = (
        3.0
        + (overlap_ratio * 5.5)
        + (1.5 if mentions_action else 0.0)
        - (0.7 * len(missing_links))
        - (2.0 if not stance_match else 0.0)
    )
    return (
        {
            "desired_stance": desired_clean,
            "desired_stance_label": desired_label,
            "stance": detected_stance,
            "stance_match": stance_match,
            "alignment": alignment,
            "shared_concepts": sorted(overlap)[:8],
            "summary": summary,
            "missing_links": missing_links,
        },
        _clamp(rel_score),
    )


def _evaluate_claim_quality(argument: str, motion_info: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluate clarity, specificity, and lexical vagueness of the claim."""
    words = _WORD_RE.findall(argument)
    word_count = len(words)
    sentences = split_sentences(argument) or [argument.strip()]
    arg_lower = argument.lower()

    vague_found = sorted({m.group(0).lower() for m in _VAGUE_RE.finditer(arg_lower)})

    # Clarity
    if word_count < 8:
        clarity = "Too brief — the claim is underdeveloped and needs a clear premise and warrant."
    elif word_count > 160 and len(sentences) <= 2:
        clarity = "Run-on structure — breaking your reasoning into distinct premise, warrant, and impact sentences would improve clarity."
    else:
        clarity = "Clear and readable structure."

    # Specificity
    if len(vague_found) >= 3 or word_count < 15:
        specificity = f"Low — broad terms ({', '.join(vague_found[:4]) or 'general phrasing'}) leave the mechanism under-defined."
    elif vague_found:
        specificity = f"Moderate — terms like {', '.join(vague_found[:3])} could be sharpened into concrete, measurable concepts."
    else:
        specificity = "High — uses concrete, well-defined phrasing."

    # Relevance
    overlap = len(motion_info["tokens"] & set(tokenize(argument)))
    relevance = "High" if overlap >= 2 else ("Moderate" if overlap == 1 else "Low")

    coaching: List[str] = []
    if vague_found:
        coaching.append(
            f"Define what you mean by broad terms such as {', '.join(vague_found[:3])} so judges cannot interpret them narrowly against you."
        )
    if word_count < 20:
        coaching.append(
            "Expand your claim by articulating the exact mechanism (how the cause produces the effect) rather than stating a single-sentence assertion."
        )
    if len(sentences) == 1:
        coaching.append(
            "Consider separating your core thesis from your supporting reasoning so each analytical step is easy to track."
        )
    if not coaching:
        coaching.append(
            "Your claim is well-scoped. Double-check whether an opponent could contest your framing by offering a narrower definition."
        )

    return {
        "clarity": clarity,
        "specificity": specificity,
        "relevance": relevance,
        "word_count": word_count,
        "vague_terms_flagged": vague_found[:5],
        "coaching": coaching,
    }


def _evaluate_evidence(argument: str) -> Tuple[Dict[str, Any], int]:
    """Evaluate empirical, statistical, institutional, or precedent evidence strength."""
    arg_lower = argument.lower()
    strong_matches = [m.group(0) for m in _EVIDENCE_STRONG_RE.finditer(arg_lower)]
    weak_matches = [m.group(0) for m in _EVIDENCE_WEAK_RE.finditer(arg_lower)]
    has_causal = bool(_CAUSAL_RE.search(arg_lower))

    if len(strong_matches) >= 2:
        status = "supported"
        badge = "✅ Evidence supports claim"
        summary = "Your argument incorporates concrete empirical, institutional, or case-based support."
        score = 8 if len(strong_matches) == 2 else 9
        coaching = [
            "Verify that your cited figures or examples generalize to the full scope of the motion rather than representing an outlier.",
            "Explicitly tie each piece of evidence back to the causal link it is meant to prove.",
        ]
    elif len(strong_matches) == 1 or weak_matches:
        status = "weak"
        badge = "⚠ Evidence weakly supports claim"
        summary = "Your argument hints at supporting reasoning or a single reference, but lacks sufficient corroboration or depth."
        score = 5 if len(strong_matches) == 1 else 4
        coaching = [
            "Your claim relies on limited or generalized support. Consider adding a concrete statistic, comparative policy outcome, or named empirical study.",
            "Explain why your evidence directly proves the causal claim rather than merely illustrating a correlation.",
        ]
    else:
        status = "missing"
        badge = "❌ Evidence missing"
        summary = "Your argument is currently an assertion without cited data, empirical studies, historical precedents, or concrete examples."
        score = 2 if has_causal else 1
        coaching = [
            "Your claim lacks evidence showing why your premise leads to the stated outcome. Consider providing empirical data, an institutional report, or a real-world policy precedent.",
            "Ask yourself: what measurable indicator would look different if your claim were true?",
        ]

    return (
        {
            "status": status,
            "badge": badge,
            "indicators_found": sorted(set(strong_matches))[:6],
            "summary": summary,
            "coaching": coaching,
        },
        _clamp(score),
    )


def _evaluate_logical_structure(motion_info: Dict[str, Any], argument: str) -> Tuple[Dict[str, Any], int]:
    """Diagnose formal and informal fallacies (Overgeneralization, Circularity, False Causation, Leaps, Non Sequitur, Counterfactual Gaps)."""
    arg_lower = argument.lower()
    sentences = split_sentences(argument) or [argument.strip()]
    issues: List[Dict[str, str]] = []

    # 1. Overgeneralization
    overgen_hits = [m.group(0) for m in _OVERGEN_RE.finditer(arg_lower)]
    if overgen_hits:
        issues.append(
            {
                "type": "Overgeneralization",
                "explanation": f"Uses absolutist language ({', '.join(sorted(set(overgen_hits))[:3])}) that can be disproved by a single counterexample.",
            }
        )

    # 2. Circular reasoning (high lexical overlap before and after 'because' / 'since' / 'therefore')
    circ_match = re.search(r"(.+?)\b(?:because|since|therefore)\b(.+)", arg_lower)
    if circ_match:
        left_toks = set(tokenize(circ_match.group(1)))
        right_toks = set(tokenize(circ_match.group(2)))
        if left_toks and right_toks:
            jaccard = len(left_toks & right_toks) / len(left_toks | right_toks)
            if jaccard >= 0.45:
                issues.append(
                    {
                        "type": "Circular Reasoning",
                        "explanation": "The supporting clause closely restates the claim instead of introducing an independent warrant.",
                    }
                )

    # 3. False causation (asserting strong causal verb without explaining mechanism)
    causal_verbs = re.findall(r"\b(causes?|creates?|leads? to|forces?|guarantees?|results? in)\b", arg_lower)
    if causal_verbs and len(argument.split()) < 32:
        issues.append(
            {
                "type": "False Causation / Unproven Causal Link",
                "explanation": f"Asserts a direct causal effect ('{causal_verbs[0]}') without demonstrating why alternative confounding factors do not explain the outcome.",
            }
        )

    # 4. Logical leap (problem -> policy gap)
    action_verbs = motion_info["action_verbs"]
    if action_verbs and not any(re.search(rf"\b{re.escape(v)}(?:s|ed|ing)?\b", arg_lower) for v in action_verbs):
        issues.append(
            {
                "type": "Logical Leap",
                "explanation": "Identifies a problem or benefit without bridging to why the motion's specific policy action will reliably resolve it.",
            }
        )

    # 5. Non sequitur (low topical coherence with motion or disconnected sentences)
    motion_overlap = len(motion_info["tokens"] & set(tokenize(argument)))
    if motion_overlap == 0:
        issues.append(
            {
                "type": "Non Sequitur",
                "explanation": "The premise does not logically connect to the subject of the motion as written.",
            }
        )
    elif len(sentences) >= 2:
        s1_toks = set(tokenize(sentences[0]))
        s2_toks = set(tokenize(sentences[-1]))
        if s1_toks and s2_toks and len(s1_toks & s2_toks) == 0 and not _CAUSAL_RE.search(sentences[-1].lower()):
            issues.append(
                {
                    "type": "Non Sequitur",
                    "explanation": "The transition between your opening premise and closing sentence lacks a clear logical connector.",
                }
            )

    # 6. Weak assumptions (no counterfactual / comparative framing)
    comparative_cues = ["compared to", "counterfactual", "even if", "alternatively", "status quo", "without", "whereas", "instead"]
    if not any(c in arg_lower for c in comparative_cues):
        issues.append(
            {
                "type": "Weak Assumption (Unexamined Counterfactual)",
                "explanation": "Assumes the outcome occurs automatically without comparing it against what happens in the status quo or under alternative policies.",
            }
        )

    coaching: List[str] = []
    if issues:
        coaching.append(
            "Stress-test each link in your chain by asking: 'Even if my premise is true, could the conclusion still fail to follow?'"
        )
        if any(i["type"].startswith("Weak Assumption") for i in issues):
            coaching.append(
                "Consider addressing the strongest counter-assumption (e.g., how actors might adapt or circumvent the policy)."
            )
    else:
        coaching.append(
            "Your reasoning avoids common formal fallacies and uses comparative structure effectively."
        )

    has_causal = bool(_CAUSAL_RE.search(arg_lower))
    base_logic = 8.5 if has_causal else 6.0
    logic_score = base_logic - (1.15 * len(issues)) + (0.6 if len(argument.split()) >= 35 else 0.0)

    return (
        {
            "issues": issues,
            "has_causal_structure": has_causal,
            "coaching": coaching,
        },
        _clamp(logic_score),
    )


def _evaluate_impact(argument: str) -> Tuple[Dict[str, Any], int]:
    """Evaluate clarity of harms/benefits, stakeholder identification, and impact-chain completeness."""
    arg_lower = argument.lower()

    stakeholders = sorted({m.group(0).title() for m in _STAKEHOLDER_RE.finditer(arg_lower)})
    magnitude_hits = sorted({m.group(0).lower() for m in _MAGNITUDE_RE.finditer(arg_lower)})
    has_harm_or_benefit = bool(_HARM_OR_BENEFIT_RE.search(arg_lower))
    has_chain = (
        bool(_CAUSAL_RE.search(arg_lower))
        and len(argument.split()) >= 28
        and bool(magnitude_hits)
    )

    coaching: List[str] = []
    if not stakeholders:
        coaching.append(
            "Identify the specific stakeholders affected (e.g., low-income students, workers, taxpayers, or vulnerable groups) and explain why their interests matter."
        )
    elif len(stakeholders) == 1:
        coaching.append(
            f"You mention {stakeholders[0]}, but consider how other affected groups experience the tradeoffs."
        )

    if not has_harm_or_benefit:
        coaching.append(
            "Clarify the concrete harm prevented or benefit created—why should a judge weigh this impact heavily?"
        )

    if not has_chain:
        coaching.append(
            "Complete your impact chain by explaining scale, timeframe, or reversibility (mechanism -> immediate effect -> long-term consequence)."
        )

    if not coaching:
        coaching.append(
            "Your impact analysis clearly identifies stakeholders and explains magnitude. Consider adding a weighing metric (e.g., probability vs. severity)."
        )

    score = (
        2.5
        + (2.0 if has_harm_or_benefit else 0.0)
        + min(2.5, len(stakeholders) * 1.25)
        + min(2.0, len(magnitude_hits) * 1.0)
        + (1.0 if has_chain else 0.0)
    )

    return (
        {
            "harms_benefits_clear": has_harm_or_benefit,
            "impact_chain_complete": has_chain,
            "stakeholders_identified": stakeholders,
            "magnitude_indicators": magnitude_hits,
            "coaching": coaching,
        },
        _clamp(score),
    )


def _analyze_and_filter_pois(argument: str) -> Tuple[str, Dict[str, Any]]:
    """
    Detect Point of Information (POI) interjections, acceptances, and declines
    in parliamentary debate speeches (especially MP3/MP4 uploads).

    Returns:
    - cleaned_argument: speaker's substantive text with brief POI rejection
      interjections stripped so they do not distort stance or fallacy scoring.
    - poi_analysis: structured coaching summary of POI handling.
    """
    sentences = split_sentences(argument) or [argument.strip()]
    events: List[Dict[str, str]] = []
    accepted = 0
    declined = 0
    interjections = 0
    kept_sentences: List[str] = []

    for sent in sentences:
        low = sent.lower()
        is_decline = bool(_POI_DECLINE_RE.search(low))
        is_accept = bool(_POI_ACCEPT_RE.search(low))
        is_interj = bool(_POI_INTERJ_RE.search(low))

        if is_decline:
            declined += 1
            events.append({"type": "Declined / Ignored POI", "excerpt": sent[:160]})
            cleaned_sent = _POI_STRIP_RE.sub("", sent)
            cleaned_sent = re.sub(r"\s+", " ", cleaned_sent).strip(" ,.;:-")
            if len(cleaned_sent.split()) >= 6:
                kept_sentences.append(cleaned_sent)
        elif is_accept:
            accepted += 1
            events.append({"type": "Accepted & Engaged POI", "excerpt": sent[:160]})
            kept_sentences.append(sent)
        elif is_interj:
            interjections += 1
            events.append({"type": "Opposing POI Interjection", "excerpt": sent[:160]})
            # Keep if speaker continues substantive speech in same sentence
            if len(sent.split()) >= 14:
                kept_sentences.append(sent)
        else:
            kept_sentences.append(sent)

    cleaned_arg = " ".join(kept_sentences).strip() or argument.strip()

    coaching: List[str] = []
    detected = (accepted + declined + interjections) > 0

    if not detected:
        coaching.append(
            "No explicit Points of Information (POIs) were detected in this transcript. "
            "If an opposing team interjects during a live or recorded speech, briefly signaling acceptance or decline helps judges track engagement."
        )
    else:
        if declined > 0 and accepted == 0:
            coaching.append(
                f"You declined or ignored {declined} POI(s) without accepting one. In standard parliamentary debate, accepting 1–2 POIs during unprotected time (1:00–6:00) demonstrates strong engagement."
            )
        elif accepted > 0:
            coaching.append(
                f"You engaged with {accepted} POI(s). Check that your response directly addresses the opposing premise and pivots cleanly back to your main comparative impact."
            )
        if interjections > 0 and accepted == 0 and declined == 0:
            coaching.append(
                "An opposing POI interjection was detected in the recording. Make sure you either verbally waive it off concisely or directly dismantle its assumption before resuming your line of argument."
            )
        if declined > 0:
            coaching.append(
                "Procedural POI declines were filtered out before scoring your stance and logic so opposing interjections did not penalize your argument."
            )

    return cleaned_arg, {
        "detected": detected,
        "accepted_count": accepted,
        "declined_count": declined,
        "interjections_detected": interjections,
        "events": events[:6],
        "coaching": coaching,
    }


def _enforce_coach_only_guardrail(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Safety verification ensuring no output contains generated speeches,
    rebuttals, or rewritten arguments.
    """
    serialized = str(payload).lower()
    for phrase in FORBIDDEN_SPEECH_PHRASES:
        if phrase in serialized:
            raise ValueError(f"Coach-only policy violation detected: '{phrase}'")
    return payload


@log_call
def analyze_debate_argument(
    motion: str,
    argument: str,
    desired_stance: str = "auto",
) -> Dict[str, Any]:
    """
    Analyze a user's argument against a debate motion and return structured
    coaching feedback + 1-10 scores. Never generates speeches or arguments.
    """
    motion_clean = (motion or "").strip()
    argument_clean = (argument or "").strip()

    motion_info = _extract_motion_core(motion_clean)

    # Detect and isolate opposing POIs so declined interjections don't skew scoring
    substantive_argument, poi_feedback = _analyze_and_filter_pois(argument_clean)

    link_feedback, relevance_score = _evaluate_link_to_motion(
        motion_info, substantive_argument, desired_stance=desired_stance
    )
    claim_feedback = _evaluate_claim_quality(substantive_argument, motion_info)
    evidence_feedback, evidence_score = _evaluate_evidence(substantive_argument)
    logic_feedback, logic_score = _evaluate_logical_structure(motion_info, substantive_argument)
    impact_feedback, impact_score = _evaluate_impact(substantive_argument)

    # Deep structural dissection: Main Arguments, Rebuttals, Mechanisation & Evidence Profile
    dissection = dissect_arguments_and_rebuttals(substantive_argument)
    mechanisation_feedback = analyze_mechanisation(substantive_argument)
    evidence_profile = profile_speech_evidence(
        substantive_argument,
        main_arguments=dissection.get("main_arguments") or [],
    )
    mechanisation_score = mechanisation_feedback["score"]

    overall = round(
        (relevance_score * 0.20)
        + (logic_score * 0.20)
        + (mechanisation_score * 0.20)
        + (evidence_score * 0.20)
        + (impact_score * 0.20),
        1,
    )

    result = {
        "coach_mode_notice": "Coaching feedback only — this tool evaluates your reasoning and never writes speeches, rebuttals, or complete arguments.",
        "motion": motion_clean,
        "argument": argument_clean,
        "link_to_motion": link_feedback,
        "argument_breakdown": dissection,
        "mechanisation": mechanisation_feedback,
        "claim_quality": claim_feedback,
        "evidence_evaluation": {**evidence_feedback, "profile": evidence_profile},
        "logical_structure": logic_feedback,
        "impact_analysis": impact_feedback,
        "poi_analysis": poi_feedback,
        "scores": {
            "relevance": relevance_score,
            "logic": logic_score,
            "mechanisation": mechanisation_score,
            "evidence": evidence_score,
            "impact": impact_score,
            "overall": overall,
        },
    }

    return _enforce_coach_only_guardrail(result)

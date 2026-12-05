"""
Deep Evidence & Substantiation Profiler Service for Debate Intelligence Hub.

Feature Overview:
    Provides granular, itemized analysis of all empirical, institutional,
    historical, and illustrative evidence inside a debate speech, and cross-maps
    that evidence against the speaker's Main Arguments (`argument_dissector.py`)
    so debaters immediately see:
    1. Every concrete piece of evidence they used, classified by type
       (Quantitative/Statistical, Institutional/Academic Study, Historical or
       Geographic Precedent, Concrete Analogy/Example).
    2. Whether each piece of evidence is **Integrated with a Warrant** (explained
       why it proves the claim) or **Dropped Standalone** (cited without analytical
       application).
    3. Per-Argument Evidence Coverage: which of their main constructive points
       are empirically backed vs. left as unbacked assertions, with coach-only
       guidance on what category of proof would substantiate each gap.

Use Cases:
    1. Pre-Tournament Case Audits: Identify which constructive arguments lack
       empirical backing or comparative policy precedents.
    2. Post-Round Speech Review: Spot "stat-dropping" where numbers or studies
       were mentioned without connecting them to the causal warrant.

Domain Constraint:
    Strictly coach-only. Catalogues user-supplied evidence and diagnoses gaps;
    never fabricates statistics or writes arguments.
"""

import re
from typing import Any, Dict, List

from services.logging_utils import log_call
from services.nlp_utils import split_sentences

_STAT_RE = re.compile(
    r"(?:[$€£]\s?\d+(?:[.,]\d+)?\s*(?:billion|million|trillion|bn|m|k)?|"
    r"\b\d+(?:[.,]\d+)?\s*(?:%|percent|million|billion|thousand|times|fold|points)\b)",
    re.IGNORECASE,
)

_INSTITUTION_STUDY_RE = re.compile(
    r"\b(?:oecd|united\s+nations|un\b|world\s+bank|imf|who\b|unesco|ipcc|wto|ilo|"
    r"pew|brookings|harvard|oxford|stanford|cambridge|mit\b|lancet|nber|"
    r"meta[- ]analysis|empirical\s+study|peer[- ]reviewed|longitudinal\s+study|"
    r"census|ministry\s+of|department\s+of|parliamentary\s+(?:review|brief|report)|"
    r"(?:19|20)\d{2}\s+(?:study|report|review|survey))\b",
    re.IGNORECASE,
)

_PRECEDENT_RE = re.compile(
    r"\b(?:in\s+(?:finland|singapore|germany|france|sweden|norway|canada|japan|south\s+korea|"
    r"australia|uk|britain|united\s+states|china|india|brazil|estonia|denmark)|"
    r"historically|case\s+study|precedent|when\s+[A-Z][a-z]+\s+(?:implemented|banned|adopted|abolished|reformed))\b",
    re.IGNORECASE,
)

_EXAMPLE_RE = re.compile(
    r"\b(?:for\s+example|for\s+instance|such\s+as|consider\s+the\s+case\s+of|specifically\s+when)\b",
    re.IGNORECASE,
)

_APPLICATION_LINK_RE = re.compile(
    r"\b(?:which\s+(?:shows|demonstrates|proves|means|illustrates)|"
    r"showing\s+that|demonstrating\s+that|proving\s+that|because|therefore|thus|confirming\s+that)\b",
    re.IGNORECASE,
)


@log_call
def profile_speech_evidence(
    speech_text: str,
    main_arguments: List[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Extract and classify every evidence item in `speech_text`, check warrant
    integration, and map coverage across `main_arguments`.
    """
    clean = (speech_text or "").strip()
    sents = split_sentences(clean) or ([clean] if clean else [])

    items: List[Dict[str, Any]] = []
    for idx, sent in enumerate(sents):
        matched_types: List[str] = []
        triggers: List[str] = []

        for m in _STAT_RE.findall(sent):
            if "Quantitative / Statistical" not in matched_types:
                matched_types.append("Quantitative / Statistical")
            triggers.append(m.strip())

        for m in _INSTITUTION_STUDY_RE.findall(sent):
            if "Institutional / Empirical Study" not in matched_types:
                matched_types.append("Institutional / Empirical Study")
            triggers.append(m.strip())

        for m in _PRECEDENT_RE.findall(sent):
            if "Historical / Policy Precedent" not in matched_types:
                matched_types.append("Historical / Policy Precedent")
            triggers.append(m.strip())

        for m in _EXAMPLE_RE.findall(sent):
            if "Concrete Example / Illustration" not in matched_types:
                matched_types.append("Concrete Example / Illustration")
            triggers.append(m.strip())

        if not matched_types:
            continue

        # Check whether the speaker links this evidence to a claim in the same or adjacent sentence
        integrated = bool(_APPLICATION_LINK_RE.search(sent)) or (
            idx + 1 < len(sents) and bool(_APPLICATION_LINK_RE.search(sents[idx + 1]))
        )

        items.append(
            {
                "index": len(items) + 1,
                "types": matched_types,
                "markers": list(dict.fromkeys(triggers))[:4],
                "sentence": sent[:220] + ("..." if len(sent) > 220 else ""),
                "integrated_with_warrant": integrated,
                "integration_label": "Integrated with Warrant" if integrated else "Standalone Citation (Needs Link)",
                "coaching": (
                    "Well-integrated: you connect this evidence to an analytical conclusion."
                    if integrated
                    else "Explain explicitly *why* this figure/example proves your mechanism rather than letting the citation stand alone."
                ),
            }
        )

    # Map evidence coverage across each identified Main Argument
    coverage_map: List[Dict[str, Any]] = []
    for arg in main_arguments or []:
        excerpt = arg.get("verbatim_excerpt") or arg.get("core_claim") or ""
        has_stat = bool(_STAT_RE.search(excerpt))
        has_inst = bool(_INSTITUTION_STUDY_RE.search(excerpt))
        has_prec = bool(_PRECEDENT_RE.search(excerpt) or _EXAMPLE_RE.search(excerpt))

        if has_stat or has_inst:
            cov_status = "Empirically Backed"
            badge = "✅ Empirically Backed"
            suggestion = "Ensure you explain why this empirical proof applies across the typical case of the motion."
        elif has_prec:
            cov_status = "Example-Backed"
            badge = "⚠ Illustrative Example Only"
            suggestion = "Pair your example with broader comparative data or structural incentives to show it isn't a cherry-picked outlier."
        else:
            cov_status = "Unbacked"
            badge = "❌ No Evidence Attached"
            suggestion = "This point currently relies on pure assertion or theory—consider adding a real-world policy precedent, institutional study, or measurable indicator."

        coverage_map.append(
            {
                "argument_index": arg.get("index"),
                "core_claim": arg.get("core_claim"),
                "status": cov_status,
                "badge": badge,
                "coaching": suggestion,
            }
        )

    diversity_types = sorted({t for it in items for t in it["types"]})

    return {
        "evidence_count": len(items),
        "evidence_types_used": diversity_types,
        "integrated_count": sum(1 for it in items if it["integrated_with_warrant"]),
        "items": items[:8],
        "argument_coverage": coverage_map,
    }

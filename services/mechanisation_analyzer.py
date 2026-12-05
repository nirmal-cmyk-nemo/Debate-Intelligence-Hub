"""
Deep Mechanisation & Causal Chain Analyzer Service for Debate Intelligence Hub.

Feature Overview:
    In competitive parliamentary debate (AP & BP), winning clashes depends on
    *mechanisation*—explaining step-by-step *how* and *why* an outcome occurs
    rather than merely asserting that it does. This module evaluates a speech
    across five core mechanisation dimensions:
    1. Actor Incentives & Behavioral Logic (why stakeholders choose X)
    2. Institutional / Market / Structural Transmission (budgets, laws, supply)
    3. Multi-Step Causal Chaining (sequential `A -> B -> C` warrants)
    4. Implementation & Circumvention Friction (enforcement, adaptation)
    5. Comparative / Counterfactual Framing (delta vs. status quo/alternative)

    It also pinpoints specific **Unmechanised Assertions** inside the speaker's
    text so debaters know the exact sentences where a warrant gap exists.

Use Cases:
    1. Coaching Developing Debaters: Highlights assertion-only leaps and asks
       targeted questions about incentives and institutional mechanisms.
    2. Advanced Extension & Whip Prep: Verifies that Closing/Extension speeches
       supply structural mechanisms rather than repeating Opening's headlines.

Domain Constraint:
    Strictly coach-only. Diagnoses causal depth and asks probing questions;
    never writes mechanisms or arguments for the user.
"""

import re
from typing import Any, Dict, List

from services.logging_utils import log_call
from services.nlp_utils import split_sentences

# Pre-compiled dimension detectors for fast single-pass evaluation
_DIMENSIONS = [
    {
        "id": "actor_incentives",
        "name": "Actor Incentives & Behavioral Logic",
        "pattern": re.compile(
            r"\b(?:incentiv(?:e|es|ize|izes|ised)|motivat(?:e|es|ed)|profit|self[- ]interest|"
            r"voters?|electoral|political\s+will|opt\s+out|exit|fear|reputation|pressure|"
            r"rational(?:ly)?|choose\s+to|prefer\s+to|willing\s+to|deter(?:s|red)?)\b",
            re.IGNORECASE,
        ),
        "missing_tip": "Explain actor incentives: why would key actors (voters, parents, firms, politicians, or states) rationally choose to act the way your argument predicts?",
    },
    {
        "id": "institutional_process",
        "name": "Institutional & Structural Transmission",
        "pattern": re.compile(
            r"\b(?:budget(?:s|ary)?|tax(?:ation|es)?|funding|revenue|subsid(?:y|ies)|"
            r"regulat(?:ion|ory|ors)|enforc(?:e|ement|ing)|audit(?:s|ing)?|compliance|"
            r"capacity|supply|demand|monopol(?:y|ies)|curriculum|admissions?|allocation|"
            r"oversight|penalt(?:y|ies)|infrastructure)\b",
            re.IGNORECASE,
        ),
        "missing_tip": "Specify the institutional or structural channel (e.g., budget allocation, regulatory enforcement, market competition, or capacity limits) that transmits your cause into your effect.",
    },
    {
        "id": "causal_chaining",
        "name": "Multi-Step Causal Chaining (A → B → C)",
        "pattern": re.compile(
            r"\b(?:because|since|therefore|thus|consequently|as\s+a\s+result|"
            r"which\s+(?:means|leads\s+to|forces|allows|causes|ensures|reduces|increases)|"
            r"in\s+turn|this\s+(?:leads\s+to|creates|means|ensures))\b",
            re.IGNORECASE,
        ),
        "missing_tip": "Connect your premises with explicit step-by-step causal links ('because A happens -> B changes -> which in turn causes C') so adjudicators don't have to fill in logical steps.",
    },
    {
        "id": "feasibility_friction",
        "name": "Implementation & Circumvention Check",
        "pattern": re.compile(
            r"\b(?:circumvent(?:ion)?|loophole(?:s)?|black\s+market|capital\s+flight|"
            r"evasion|tutoring|adaptation|backlash|transition|phase[- ]in|bottleneck|"
            r"administratively|feasible|practical(?:ly)?|enforceability)\b",
            re.IGNORECASE,
        ),
        "missing_tip": "Anticipate implementation friction or circumvention: how might wealthy or powerful actors try to bypass this policy, and why does your mechanism still hold?",
    },
    {
        "id": "counterfactual_delta",
        "name": "Comparative / Counterfactual Delta",
        "pattern": re.compile(
            r"\b(?:compared\s+to|in\s+contrast\s+to|status\s+quo|counterfactual(?:ly)?|"
            r"alternatively|without\s+this|under\s+their\s+world|on\s+either\s+side|"
            r"uniquely|even\s+if|whereas)\b",
            re.IGNORECASE,
        ),
        "missing_tip": "Clarify the counterfactual delta: prove why this harm or benefit changes *uniquely* under the motion compared to the status quo or milder alternatives.",
    },
]

_BOLD_CAUSAL_VERB_RE = re.compile(
    r"\b(creates?|causes?|destroys?|solves?|eliminates?|guarantees?|forces?|ruins?|fixes?|ensures?|leads?\s+to)\b",
    re.IGNORECASE,
)
_LOCAL_WARRANT_RE = re.compile(
    r"\b(because|since|by\s+[a-z]+ing|through|when|as\s+a\s+result|which\s+means|due\s+to|via)\b",
    re.IGNORECASE,
)


def _clamp(val: float, low: int = 1, high: int = 10) -> int:
    """Clamp a numeric score into [low, high]."""
    return max(low, min(high, int(round(val))))


@log_call
def analyze_mechanisation(speech_text: str) -> Dict[str, Any]:
    """
    Evaluate mechanisation depth across 5 structural dimensions, extract quoted
    evidence of present mechanisms, and flag unmechanised assertions.
    """
    clean = (speech_text or "").strip()
    sents = split_sentences(clean) or ([clean] if clean else [])
    if not sents:
        return {
            "score": 1,
            "tier": "No Input",
            "dimensions": [],
            "unmechanised_assertions": [],
            "causal_link_count": 0,
            "coaching": ["Enter a speech or argument to evaluate its causal mechanisation."],
        }

    dimensions_out: List[Dict[str, Any]] = []
    present_count = 0
    total_causal_links = 0

    for dim in _DIMENSIONS:
        pat = dim["pattern"]
        matched_sents = [s for s in sents if pat.search(s)]
        hits = len(pat.findall(clean))
        if dim["id"] == "causal_chaining":
            total_causal_links = hits
            is_present = hits >= 2
        else:
            is_present = hits >= 1

        if is_present:
            present_count += 1

        dimensions_out.append(
            {
                "id": dim["id"],
                "name": dim["name"],
                "present": is_present,
                "signal_count": hits,
                "example_quote": (matched_sents[0][:185] + ("..." if len(matched_sents[0]) > 185 else "")) if matched_sents else "",
                "coaching_tip": "" if is_present else dim["missing_tip"],
            }
        )

    # Pinpoint specific unmechanised assertions (bold causal claim with no warrant in same or next sentence)
    unmechanised: List[Dict[str, str]] = []
    for idx, sent in enumerate(sents):
        verb_m = _BOLD_CAUSAL_VERB_RE.search(sent)
        if not verb_m:
            continue
        has_local = bool(_LOCAL_WARRANT_RE.search(sent))
        next_has_warrant = idx + 1 < len(sents) and bool(_LOCAL_WARRANT_RE.search(sents[idx + 1]))
        if not has_local and not next_has_warrant:
            unmechanised.append(
                {
                    "sentence": sent[:200] + ("..." if len(sent) > 200 else ""),
                    "trigger_verb": verb_m.group(1),
                    "diagnostic_question": (
                        f"You assert that this '{verb_m.group(1)}' the outcome—what specific actor incentive or institutional rule makes that happen step-by-step?"
                    ),
                }
            )

    raw_score = (
        2.0
        + (present_count * 1.45)
        + min(1.5, total_causal_links * 0.3)
        - min(2.0, len(unmechanised) * 0.65)
    )
    mech_score = _clamp(raw_score)

    if mech_score >= 8:
        tier = "Deep Multi-Layered Mechanisation"
    elif mech_score >= 5:
        tier = "Partial / Single-Step Mechanisation"
    else:
        tier = "Thin / Assertion-Heavy"

    coaching = [d["coaching_tip"] for d in dimensions_out if not d["present"]][:3]
    if not coaching:
        coaching.append(
            "Strong multi-layered mechanisation across incentives, institutions, and counterfactuals. Focus on comparative weighing to lock in the clash."
        )

    return {
        "score": mech_score,
        "tier": tier,
        "dimensions_present": present_count,
        "dimensions_total": len(_DIMENSIONS),
        "causal_link_count": total_causal_links,
        "dimensions": dimensions_out,
        "unmechanised_assertions": unmechanised[:4],
        "coaching": coaching,
    }

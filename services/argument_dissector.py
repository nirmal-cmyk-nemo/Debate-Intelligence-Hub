"""
Main Arguments & Rebuttals Dissector Service for Debate Intelligence Hub.

Feature Overview:
    Segments a debater's speech transcript into distinct analytical blocks and
    explicitly identifies:
    1. Main Constructive Arguments (pointing out the speaker's core claim,
       which structural layers—Claim, Mechanisation, Evidence, Impact—are
       present or missing in each point, and targeted coaching prompts).
    2. Rebuttals & Counter-Moves (pointing out every refutation, mitigation,
       assumption critique, counter-harm turn, or 'even-if' comparative
       takeout made by the speaker, and whether it includes comparative
       weighing).

Use Cases:
    1. Single-Speaker Deep Breakdown: Shows debaters a clear map of the exact
       constructive points and rebuttals judges will flow from their speech,
       highlighting assertion-only points that need fuller development.
    2. Full AP/BP Round Speech Dissection: Gives Whips, Member speakers, and
       Opening speakers an itemized breakdown of their own constructive vs.
       rebuttal allocation alongside the round clash matrix.

Domain Constraint:
    Strictly coach-only. Extracts and evaluates ONLY what the user wrote or
    spoke; never writes new arguments, speeches, or rebuttal scripts.
"""

import re
from typing import Any, Dict, List, Tuple

from services.logging_utils import log_call
from services.nlp_utils import split_sentences, tokenize

# Pre-compiled discourse boundary & classification patterns
_NEW_POINT_SPLIT_RE = re.compile(
    r"\b(?:first(?:ly)?|second(?:ly)?|third(?:ly)?|fourth(?:ly)?|"
    r"my\s+(?:first|second|third|next|final)\s+(?:point|argument|clash|issue)|"
    r"on\s+(?:the\s+)?(?:first|second|third)\s+(?:clash|point|issue)|"
    r"moving\s+on\s+to|turning\s+now\s+to|next\s*,\s*let\s+us\s+look\s+at)\b",
    re.IGNORECASE,
)

_REBUTTAL_START_RE = re.compile(
    r"\b(?:they\s+(?:argued|claimed|said|asserted|assumed|told\s+you)|"
    r"(?:opening|closing)?\s*(?:opposition|government|side\s+opp|side\s+gov)\s+(?:argued|claimed|said|misses|fails|ignores|told\s+us)|"
    r"in\s+response\s+to|responding\s+to|contrary\s+to\s+their|"
    r"their\s+(?:case|argument|claim|point|model)\s+(?:fails|ignores|assumes|is\s+flawed)|"
    r"even\s+if\s+(?:we\s+accept|their|private|governments|they)|"
    r"to\s+answer\s+(?:that|their)\s+(?:point|poi|argument))\b",
    re.IGNORECASE,
)

_EVEN_IF_RE = re.compile(r"\beven\s+if\b|\beven\s+at\s+their\s+best\b", re.IGNORECASE)
_TURN_RE = re.compile(r"\bbackfire(?:s|d)?\b|\bactually\s+worsens?\b|\bcauses?\s+the\s+exact\s+opposite\b|\bperverse\s+incentive\b", re.IGNORECASE)
_ASSUMPTION_RE = re.compile(r"\bassume(?:s|d)?\b|\bunrealistic\b|\bfalse\s+premise\b|\bno\s+reason\s+to\s+believe\b", re.IGNORECASE)
_WEIGHING_RE = re.compile(
    r"\boutweigh(?:s|ed|ing)?\b|\bmore\s+important(?:ly)?\b|\bscale\b|\bseverity\b|"
    r"\bprobability\b|\birreversible\b|\bon\s+the\s+comparative\b|\blong[- ]term\b",
    re.IGNORECASE,
)

_MECH_CUE_RE = re.compile(
    r"\bbecause\b|\bsince\b|\bas\s+a\s+result\b|\bleads?\s+to\b|\btherefore\b|"
    r"\bincentiv(?:e|es|ize|izes|ised)\b|\bforce(?:s|d)?\b|\bthrough\b|\bmechanism\b|\bconsequently\b",
    re.IGNORECASE,
)
_EVIDENCE_CUE_RE = re.compile(
    r"\b\d+(?:\.\d+)?%|\b\d+(?:\.\d+)?\s*(?:percent|million|billion|thousand)\b|"
    r"\b(?:19|20)\d{2}\b|\b(?:study|studies|report|data|empirical|oecd|un|world\s+bank|imf|who|unesco|for\s+example|for\s+instance|such\s+as)\b",
    re.IGNORECASE,
)
_IMPACT_CUE_RE = re.compile(
    r"\bharm(?:s|ed|ful)?\b|\bbenefit(?:s|ed)?\b|\binequality\b|\bsegregation\b|\bpoverty\b|"
    r"\bwelfare\b|\brights?\b|\blives\b|\bmortality\b|\bmobility\b|\bvulnerable\b|\blow[- ]income\b|"
    r"\bsystemic\b|\blong[- ]term\b|\birreversible\b",
    re.IGNORECASE,
)


def _group_sentences_into_blocks(text: str) -> List[List[str]]:
    """Group speech sentences into coherent analytical blocks along signposts and topic shifts."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", (text or "").strip()) if p.strip()]
    blocks: List[List[str]] = []

    for para in paragraphs:
        sents = split_sentences(para) or [para]
        current: List[str] = []
        for idx, s in enumerate(sents):
            starts_new = idx > 0 and (
                bool(_NEW_POINT_SPLIT_RE.search(s[:65]))
                or bool(_REBUTTAL_START_RE.search(s[:85]))
            )
            if starts_new and current:
                blocks.append(current)
                current = [s]
            else:
                current.append(s)
        if current:
            blocks.append(current)

    return blocks


def _classify_rebuttal_tactic(block_text: str) -> str:
    """Identify the parliamentary rebuttal tactic used in a rebuttal block."""
    if _EVEN_IF_RE.search(block_text):
        return "Even-If Comparative Takeout"
    if _TURN_RE.search(block_text):
        return "Turn / Counter-Harm"
    if _ASSUMPTION_RE.search(block_text):
        return "Underlying Assumption Challenge"
    if re.search(r"\b(?:only|marginal|small|limited|already|still)\b", block_text, re.I):
        return "Impact / Scope Mitigation"
    return "Direct Refutation"


def _extract_rebuttal_target(lead_sentence: str) -> str:
    """Summarize the opposing claim or bench referenced at the start of a rebuttal block."""
    m = re.search(
        r"(?:they|opposition|government|side\s+opp|side\s+gov)\s+(?:argued|claimed|said|assumed|told\s+(?:us|you))\s+(?:that\s+)?([^.,;]+)",
        lead_sentence,
        re.IGNORECASE,
    )
    if m:
        return m.group(1).strip()[:120]
    m2 = re.search(r"(?:in\s+response\s+to|responding\s+to|even\s+if)\s+([^.,;]+)", lead_sentence, re.IGNORECASE)
    if m2:
        return m2.group(1).strip()[:120]
    return "Opposing bench premise"


@log_call
def dissect_arguments_and_rebuttals(speech_text: str) -> Dict[str, Any]:
    """
    Dissect a speech into itemized Main Constructive Arguments and Rebuttals,
    reporting structural completeness and coach-only improvement prompts for each.
    """
    clean = (speech_text or "").strip()
    if not clean:
        return {
            "main_arguments": [],
            "rebuttals": [],
            "argument_count": 0,
            "rebuttal_count": 0,
            "balance_summary": "No speech text provided.",
        }

    blocks = _group_sentences_into_blocks(clean)
    main_arguments: List[Dict[str, Any]] = []
    rebuttals: List[Dict[str, Any]] = []

    for block_sents in blocks:
        block_text = " ".join(block_sents).strip()
        if len(tokenize(block_text, remove_stopwords=False)) < 5:
            continue

        lead = block_sents[0]
        is_rebuttal = bool(_REBUTTAL_START_RE.search(lead)) or (
            bool(_EVEN_IF_RE.search(lead[:45])) and len(main_arguments) >= 1
        )

        if is_rebuttal:
            tactic = _classify_rebuttal_tactic(block_text)
            target = _extract_rebuttal_target(lead)
            has_mech = bool(_MECH_CUE_RE.search(block_text))
            has_weighing = bool(_WEIGHING_RE.search(block_text))

            if has_mech and has_weighing:
                strength = "Strong Clash Takeout"
                coach = "Effective structure: you both engage the opposing mechanism and weigh comparatively."
            elif has_mech:
                strength = "Mechanised Refutation (Needs Weighing)"
                coach = "You explain why their point is weaker, but add an 'even if' weighing step showing why your side still wins if part of their claim stands."
            else:
                strength = "Direct Pushback (Needs Counter-Warrant)"
                coach = "Avoid merely asserting the opposing claim is wrong—explain the structural or behavioral reason their link fails."

            rebuttals.append(
                {
                    "index": len(rebuttals) + 1,
                    "tactic": tactic,
                    "target": target,
                    "verbatim_excerpt": block_text[:280] + ("..." if len(block_text) > 280 else ""),
                    "has_counter_mechanism": has_mech,
                    "has_weighing": has_weighing,
                    "strength": strength,
                    "coaching": coach,
                }
            )
        else:
            has_mech = bool(_MECH_CUE_RE.search(block_text)) and len(block_text.split()) >= 20
            has_ev = bool(_EVIDENCE_CUE_RE.search(block_text))
            has_imp = bool(_IMPACT_CUE_RE.search(block_text))

            layers = {
                "Claim": True,
                "Mechanisation": has_mech,
                "Evidence": has_ev,
                "Impact": has_imp,
            }
            missing = [k for k, present in layers.items() if not present]

            if not missing:
                status = "Complete (Claim + Mech + Evidence + Impact)"
                coach = "All four structural layers are present. Check whether you can weigh this impact's scale or reversibility against the opposing bench's best case."
            elif has_mech and has_imp:
                status = "Solid Warrant & Impact (Missing Concrete Evidence)"
                coach = "Your causal reasoning and impact are clear, but grounding this point with a concrete statistic, study, or real-world precedent would make it harder to dismiss."
            elif has_mech:
                status = "Mechanised Premise (Missing Terminal Impact)"
                coach = "You explain how the process works, but explicitly spell out the human or societal harm/benefit at the end of the chain so judges weigh it."
            else:
                status = "Assertion-Heavy (Missing Mechanisation)"
                coach = f"Currently missing {', '.join(missing)}. Walk the judge step-by-step through the incentives or institutional rules that make this claim true."

            main_arguments.append(
                {
                    "index": len(main_arguments) + 1,
                    "core_claim": lead[:190] + ("..." if len(lead) > 190 else ""),
                    "verbatim_excerpt": block_text[:300] + ("..." if len(block_text) > 300 else ""),
                    "word_count": len(block_text.split()),
                    "layers_present": [k for k, v in layers.items() if v],
                    "missing_layers": missing,
                    "status": status,
                    "coaching": coach,
                }
            )

    arg_n = len(main_arguments)
    reb_n = len(rebuttals)
    if arg_n > 0 and reb_n > 0:
        balance = f"Balanced structure: {arg_n} constructive argument(s) and {reb_n} distinct rebuttal move(s) identified."
    elif arg_n > 0:
        balance = f"Constructive-focused: {arg_n} main argument(s) identified, with 0 explicit rebuttal blocks signposted."
    elif reb_n > 0:
        balance = f"Rebuttal-focused: {reb_n} rebuttal block(s) identified, with 0 standalone constructive blocks."
    else:
        balance = "Brief single-clause input — add signposts and warrants to build distinct argument blocks."

    return {
        "main_arguments": main_arguments,
        "rebuttals": rebuttals,
        "argument_count": arg_n,
        "rebuttal_count": reb_n,
        "balance_summary": balance,
    }

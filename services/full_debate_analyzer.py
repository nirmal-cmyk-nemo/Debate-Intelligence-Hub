"""
Full Debate Round Analyzer (AP & BP Formats — Coach-Only Mode).

Supports:
- British Parliamentary (BP): OG, OO, CG, CO (Speaker 1 & Speaker 2 each = 8 speeches)
- Asian Parliamentary (AP): Government & Opposition (Speakers 1, 2, 3, Reply)

Capabilities:
1. Segments a full-debate transcript (from uploaded MP3/MP4/WAV or pasted text)
   into individual parliamentary speeches.
2. Evaluates the user's selected speech (e.g., Closing Government, Speaker 2)
   in the context of the entire round:
   - Role Fulfillment (Whip / Extension / Opening / Reply duties)
   - Head-to-Head Opposition Clash Matrix (Directly Engaged / Partially Addressed / Dropped)
   - BP Bench Differentiation (Closing vs. Opening extension novelty)
   - Core Coaching Diagnostics (Link to Motion, Claim, Evidence, Logic, Impact, POIs)
   - 1-10 Round Scores (Relevance, Logic, Evidence, Impact, Clash Engagement, Role Fulfillment)

CRITICAL RESTRICTION:
Strictly coach-only — never writes speeches, rebuttals, or complete cases.
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from services.debate_analyzer import analyze_debate_argument
from services.logging_utils import log_call
from services.nlp_utils import (
    compute_tfidf_similarity_matrix,
    split_sentences,
    tokenize,
)

DEBATE_FORMATS: Dict[str, Dict[str, Any]] = {
    "BP": {
        "name": "British Parliamentary (BP)",
        "speaking_order": [
            {"id": "OG1", "team": "Opening Government", "speaker": "Speaker 1", "role": "Prime Minister", "side": "propose"},
            {"id": "OO1", "team": "Opening Opposition", "speaker": "Speaker 1", "role": "Leader of Opposition", "side": "oppose"},
            {"id": "OG2", "team": "Opening Government", "speaker": "Speaker 2", "role": "Deputy Prime Minister", "side": "propose"},
            {"id": "OO2", "team": "Opening Opposition", "speaker": "Speaker 2", "role": "Deputy Leader of Opposition", "side": "oppose"},
            {"id": "CG1", "team": "Closing Government", "speaker": "Speaker 1", "role": "Member of Government", "side": "propose"},
            {"id": "CO1", "team": "Closing Opposition", "speaker": "Speaker 1", "role": "Member of Opposition", "side": "oppose"},
            {"id": "CG2", "team": "Closing Government", "speaker": "Speaker 2", "role": "Government Whip", "side": "propose"},
            {"id": "CO2", "team": "Closing Opposition", "speaker": "Speaker 2", "role": "Opposition Whip", "side": "oppose"},
        ],
    },
    "AP": {
        "name": "Asian Parliamentary (AP)",
        "speaking_order": [
            {"id": "GOV1", "team": "Government", "speaker": "Speaker 1", "role": "Prime Minister", "side": "propose"},
            {"id": "OPP1", "team": "Opposition", "speaker": "Speaker 1", "role": "Leader of Opposition", "side": "oppose"},
            {"id": "GOV2", "team": "Government", "speaker": "Speaker 2", "role": "Deputy Prime Minister", "side": "propose"},
            {"id": "OPP2", "team": "Opposition", "speaker": "Speaker 2", "role": "Deputy Leader of Opposition", "side": "oppose"},
            {"id": "GOV3", "team": "Government", "speaker": "Speaker 3", "role": "Government Whip", "side": "propose"},
            {"id": "OPP3", "team": "Opposition", "speaker": "Speaker 3", "role": "Opposition Whip", "side": "oppose"},
            {"id": "OPPR", "team": "Opposition", "speaker": "Reply", "role": "Opposition Reply", "side": "oppose"},
            {"id": "GOVR", "team": "Government", "speaker": "Reply", "role": "Government Reply", "side": "propose"},
        ],
    },
}

REBUTTAL_CUES = [
    r"\bthey\s+(?:argued|claimed|said|asserted|assumed)\b",
    r"\b(?:opening|closing)?\s*(?:opposition|government)\s+(?:argued|claimed|said|misses|fails|ignores)\b",
    r"\beven\s+if\b",
    r"\bhowever\b",
    r"\bcontrary\s+to\b",
    r"\bin\s+response\b",
    r"\bresponse\s+to\b",
    r"\brebut(?:tal|s|ting)?\b",
    r"\boutweigh(?:s|ed|ing)?\b",
    r"\bclash\b",
    r"\bmitigat(?:e|es|ed|ing)\b",
    r"\bcomparative(?:ly)?\b",
    r"\btheir\s+(?:case|argument|claim|point|model)\b",
    r"\bfails?\s+because\b",
]

WEIGHING_CUES = [
    r"\boutweigh(?:s|ed|ing)?\b",
    r"\bmore\s+important(?:ly)?\b",
    r"\bscale\b",
    r"\bseverity\b",
    r"\bprobability\b",
    r"\birreversible\b",
    r"\blong[- ]term\b",
    r"\bcomparative\b",
    r"\beven\s+at\s+their\s+best\b",
    r"\bmost\s+vulnerable\b",
]

NEW_MATTER_CUES = [
    r"\bmy\s+new\s+argument\b",
    r"\ba\s+brand\s+new\s+point\b",
    r"\bfirst\s+independent\s+argument\b",
    r"\bnew\s+constructive\s+case\b",
]

SPOKEN_SPEECH_START_CUES = [
    r"\b(?:thank\s+you\s+)?(?:mister|mr|madam|madame)\s+(?:speaker|chair|chairperson)\b",
    r"\b(?:distinguished|honourable|honorable)?\s*panel\b",
    r"\bproud\s+to\s+(?:propose|oppose|stand)\b",
    r"\bin\s+my\s+speech\s+today\b",
    r"\bas\s+(?:prime\s+minister|leader\s+of\s+(?:the\s+)?opposition|deputy|member\s+of\s+(?:government|opposition)|(?:government|opposition)\s+whip)\b",
    r"\bi\s+(?:now\s+)?call\s+upon\b",
    r"\bopening\s+(?:government|opposition)\s+has\s+just\b",
]


def _clamp(val: float, low: int = 1, high: int = 10) -> int:
    return max(low, min(high, int(round(val))))


def _match_speaker_header(line: str, slots: List[Dict[str, str]]) -> Optional[str]:
    """Match a transcript header line to a BP or AP speech slot ID."""
    clean = line.strip().strip("[]():-").lower()
    if not clean or len(clean) > 70:
        return None

    for slot in slots:
        sid = slot["id"].lower()
        role = slot["role"].lower()
        team = slot["team"].lower()
        spk = slot["speaker"].lower()
        aliases = {
            sid,
            role,
            f"{team} {spk}",
            f"{team} - {spk}",
            f"{team}, {spk}",
            f"{team} ({role})",
        }
        if role == "prime minister":
            aliases.add("pm")
        elif role == "deputy prime minister":
            aliases.add("dpm")
        elif role == "leader of opposition":
            aliases.update({"lo", "leader of the opposition"})
        elif role == "deputy leader of opposition":
            aliases.update({"dlo", "deputy leader of the opposition"})
        elif role == "member of government":
            aliases.update({"mg", "cg1", "cg speaker 1"})
        elif role == "government whip":
            aliases.update({"gw", "gov whip", "cg2", "cg speaker 2"})
        elif role == "member of opposition":
            aliases.update({"mo", "co1", "co speaker 1"})
        elif role == "opposition whip":
            aliases.update({"ow", "opp whip", "co2", "co speaker 2"})

        for al in aliases:
            if clean == al or clean.startswith(al + ":") or clean.startswith(al + " -") or clean.startswith(al + " ("):
                return slot["id"]
    return None


@log_call
def segment_full_debate_transcript(
    transcript: str,
    debate_format: str = "BP",
) -> List[Dict[str, Any]]:
    """
    Split a full-debate transcript into structured speeches for AP or BP.
    1. First checks for explicit speaker headers (e.g., 'Prime Minister:', 'CG2:', 'Government Whip:').
    2. If no speaker headers exist (e.g., raw single-file MP3/MP4 recording), evenly
       partitions the transcript across the parliamentary speaking order so the user
       can review or reassign before running analysis.
    """
    fmt = "AP" if (debate_format or "").upper() == "AP" else "BP"
    slots = DEBATE_FORMATS[fmt]["speaking_order"]
    raw = (transcript or "").strip()

    if not raw:
        return [{**s, "text": ""} for s in slots]

    # Pass 1: Explicit header detection
    lines = raw.splitlines()
    buckets: Dict[str, List[str]] = {s["id"]: [] for s in slots}
    current_id: Optional[str] = None
    headers_found = 0

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        # Check prefix before colon if single-line "PM: Ladies and gentlemen..."
        matched = _match_speaker_header(stripped, slots)
        remainder = ""
        if not matched and ":" in stripped:
            prefix, rest = stripped.split(":", 1)
            matched = _match_speaker_header(prefix, slots)
            if matched:
                remainder = rest.strip()

        if matched:
            current_id = matched
            headers_found += 1
            if remainder:
                buckets[current_id].append(remainder)
        elif current_id:
            buckets[current_id].append(stripped)

    if headers_found >= 2:
        return [
            {**s, "text": "\n".join(buckets[s["id"]]).strip()}
            for s in slots
        ]

    # Pass 2: Equal chronological partitioning across speaking order (6 substantive for AP, 8 for BP)
    active_slots = slots[:6] if fmt == "AP" else slots
    sentences = split_sentences(raw)
    if len(sentences) < len(active_slots):
        words = raw.split()
        chunk_size = max(1, len(words) // len(active_slots))
        out = []
        for idx, s in enumerate(slots):
            if idx < len(active_slots):
                start = idx * chunk_size
                end = (idx + 1) * chunk_size if idx < len(active_slots) - 1 else len(words)
                out.append({**s, "text": " ".join(words[start:end]).strip()})
            else:
                out.append({**s, "text": ""})
        return out

    per_slot = max(1, len(sentences) // len(active_slots))
    out = []
    for idx, s in enumerate(slots):
        if idx < len(active_slots):
            start = idx * per_slot
            end = (idx + 1) * per_slot if idx < len(active_slots) - 1 else len(sentences)
            out.append({**s, "text": " ".join(sentences[start:end]).strip()})
        else:
            out.append({**s, "text": ""})
    return out


@log_call
def segment_timestamped_audio_speeches(
    segments: List[Dict[str, Any]],
    total_duration_sec: float,
    acoustic_pauses: Optional[List[float]] = None,
    debate_format: str = "BP",
    full_transcript: str = "",
) -> List[Dict[str, Any]]:
    """
    Fast, acoustic-and-discourse-aware speaker turn segmentation for uploaded
    MP3/MP4/WAV full debates:
    1. Checks if explicit speaker headers exist in `full_transcript` first.
    2. Otherwise scores candidate boundary timestamps using:
       - Acoustic silence/applause valleys (`acoustic_pauses`)
       - Spoken speech-opening / chair-handoff phrases at segment starts
       - Expected parliamentary speech cadence (~7 min per speech, +4 min AP replies)
    """
    fmt = "AP" if (debate_format or "").upper() == "AP" else "BP"
    slots = DEBATE_FORMATS[fmt]["speaking_order"]

    if not segments:
        return segment_full_debate_transcript(full_transcript, debate_format=fmt)

    # Determine how many speeches fit reasonably in the uploaded recording duration
    if fmt == "BP":
        n_Expected = 8 if total_duration_sec >= 2400 else max(2, min(8, int(round(total_duration_sec / 420.0)) or 2))
        active_slots = slots[:n_Expected]
        ideal_weights = [1.0] * len(active_slots)
    else:
        # AP: 6 substantive (~7m) + 2 reply (~4m) if recording >= 46 min
        if total_duration_sec >= 2760:
            active_slots = slots
            ideal_weights = [7.0, 7.0, 7.0, 7.0, 7.0, 7.0, 4.0, 4.0]
        else:
            n_sub = max(2, min(6, int(round(total_duration_sec / 420.0)) or 2))
            active_slots = slots[:n_sub]
            ideal_weights = [1.0] * len(active_slots)

    n_turns = len(active_slots)
    if n_turns <= 1 or len(segments) < n_turns:
        return segment_full_debate_transcript(full_transcript, debate_format=fmt)

    weight_sum = sum(ideal_weights)
    cum = 0.0
    ideal_boundaries: List[float] = []
    for w in ideal_weights[:-1]:
        cum += w
        ideal_boundaries.append((cum / weight_sum) * total_duration_sec)

    pauses = acoustic_pauses or []

    # Score every segment start index (1..len-1) as a potential speaker transition
    chosen_indices: List[int] = []
    prev_idx = 0

    for b_idx, ideal_t in enumerate(ideal_boundaries):
        remaining_turns = (n_turns - 1) - b_idx
        max_allowed_idx = len(segments) - remaining_turns
        min_allowed_idx = prev_idx + 1
        if min_allowed_idx > max_allowed_idx:
            break

        best_i = min_allowed_idx
        best_score = -1e9

        for i in range(min_allowed_idx, max_allowed_idx + 1):
            seg_start = float(segments[i].get("start_sec", 0.0))
            dist_penalty = abs(seg_start - ideal_t) / 45.0  # penalize drifting far from expected cadence

            # Bonus 1: Proximity to a detected sustained acoustic pause/applause gap
            near_pause = any(abs(seg_start - p) <= 22.0 for p in pauses)
            pause_bonus = 2.4 if near_pause else 0.0

            # Bonus 2: Spoken parliamentary opening / chair transition phrase
            head_text = (segments[i].get("text") or "")[:180]
            cue_bonus = 2.8 if any(re.search(pat, head_text, re.I) for pat in SPOKEN_SPEECH_START_CUES) else 0.0

            score = pause_bonus + cue_bonus - dist_penalty
            if score > best_score:
                best_score = score
                best_i = i

        chosen_indices.append(best_i)
        prev_idx = best_i

    bounds = [0] + chosen_indices + [len(segments)]
    out: List[Dict[str, Any]] = []
    for idx, slot in enumerate(slots):
        if idx < len(bounds) - 1:
            s_lo, s_hi = bounds[idx], bounds[idx + 1]
            sub_segs = segments[s_lo:s_hi]
            text = " ".join((sg.get("text") or "").strip() for sg in sub_segs if sg.get("text")).strip()
            time_range = ""
            start_sec_val: Optional[float] = None
            end_sec_val: Optional[float] = None
            start_fmt = ""
            end_fmt = ""
            if sub_segs:
                t0 = int(sub_segs[0].get("start_sec", 0))
                t1 = int(sub_segs[-1].get("end_sec", 0))
                start_sec_val = float(t0)
                end_sec_val = float(t1)
                start_fmt = f"{t0 // 60:02d}:{t0 % 60:02d}"
                end_fmt = f"{t1 // 60:02d}:{t1 % 60:02d}"
                time_range = f"{start_fmt}–{end_fmt}"
            out.append(
                {
                    **slot,
                    "text": text,
                    "start_sec": start_sec_val,
                    "end_sec": end_sec_val,
                    "start_formatted": start_fmt,
                    "end_formatted": end_fmt,
                    "time_range": time_range,
                }
            )
        else:
            out.append(
                {
                    **slot,
                    "text": "",
                    "start_sec": None,
                    "end_sec": None,
                    "start_formatted": "",
                    "end_formatted": "",
                    "time_range": "",
                }
            )

    return out


def _extract_team_claims(speeches: List[Dict[str, Any]], max_claims: int = 4) -> List[Dict[str, str]]:
    """Extract the top substantive arguments made by an opposing team."""
    claims: List[Dict[str, str]] = []
    for sp in speeches:
        text = (sp.get("text") or "").strip()
        if not text:
            continue
        sents = split_sentences(text) or [text]
        # Score sentences by substantive length and causal/claim indicators
        scored = []
        for s in sents:
            toks = tokenize(s)
            if len(toks) < 5:
                continue
            bonus = 2 if re.search(r"\b(because|therefore|creates?|causes?|harms?|benefits?|reduces?|increases?|violates?|protects?|shows?)\b", s, re.I) else 0
            scored.append((len(toks) + bonus * 3, s))
        scored.sort(key=lambda x: x[0], reverse=True)
        for _, sent in scored[:2]:
            claims.append(
                {
                    "speaker_role": f"{sp['team']} — {sp['speaker']} ({sp['role']})",
                    "claim": sent,
                }
            )
    return claims[:max_claims]


def _evaluate_opposition_clashes(
    target_text: str,
    opposing_by_team: Dict[str, List[Dict[str, Any]]],
) -> Tuple[List[Dict[str, Any]], int, List[str]]:
    """
    Compare how the user's speech opposed each opposing team's arguments.
    Classifies each opposing argument as Directly Engaged, Partially Addressed, or Dropped.
    """
    target_sents = split_sentences(target_text) or [target_text]
    target_lower = target_text.lower()
    has_rebuttal_language = any(re.search(p, target_lower, re.I) for p in REBUTTAL_CUES)
    has_weighing_language = any(re.search(p, target_lower, re.I) for p in WEIGHING_CUES)

    team_reports: List[Dict[str, Any]] = []
    total_claims = 0
    engaged_points = 0.0

    for opp_team, opp_speeches in opposing_by_team.items():
        claims = _extract_team_claims(opp_speeches, max_claims=4)
        if not claims:
            continue

        claim_results: List[Dict[str, Any]] = []
        for c in claims:
            total_claims += 1
            docs = [c["claim"]] + target_sents
            sim_matrix = compute_tfidf_similarity_matrix(docs)
            best_sim = 0.0
            best_sent = ""
            for idx in range(1, len(docs)):
                if sim_matrix[0][idx] > best_sim:
                    best_sim = sim_matrix[0][idx]
                    best_sent = docs[idx]

            c_toks = set(tokenize(c["claim"]))
            t_toks = set(tokenize(target_text))
            overlap_ratio = len(c_toks & t_toks) / (len(c_toks) or 1)

            sent_has_rebuttal = bool(best_sent and any(re.search(p, best_sent.lower(), re.I) for p in REBUTTAL_CUES))
            sent_has_weighing = bool(best_sent and any(re.search(p, best_sent.lower(), re.I) for p in WEIGHING_CUES))

            if (best_sim >= 0.22 or overlap_ratio >= 0.35) and (sent_has_rebuttal or has_rebuttal_language):
                status = "engaged"
                badge = "✅ Directly Engaged"
                engaged_points += 1.0
                note = (
                    "Your speech engages this opposing claim with rebuttal framing"
                    + (" and comparative weighing." if sent_has_weighing else "; consider adding explicit weighing (magnitude/probability) to show why your impact still wins even if their point holds.")
                )
            elif best_sim >= 0.14 or overlap_ratio >= 0.24:
                status = "partial"
                badge = "⚠ Partially Addressed"
                engaged_points += 0.5
                note = "You touch on related concepts from this opposing claim, but do not explicitly signpost and dismantle its core causal link."
            else:
                status = "dropped"
                badge = "❌ Unaddressed / Dropped"
                note = f"This argument from {opp_team} appears unaddressed in your speech. Consider diagnosing its core assumption or explaining why your framing outweighs it."

            claim_results.append(
                {
                    "speaker_role": c["speaker_role"],
                    "opposing_claim": c["claim"],
                    "status": status,
                    "badge": badge,
                    "matched_excerpt": best_sent[:170] if status != "dropped" else "",
                    "coaching_note": note,
                }
            )

        team_reports.append(
            {
                "opposing_team": opp_team,
                "claims_evaluated": len(claim_results),
                "engaged_count": sum(1 for r in claim_results if r["status"] == "engaged"),
                "partial_count": sum(1 for r in claim_results if r["status"] == "partial"),
                "dropped_count": sum(1 for r in claim_results if r["status"] == "dropped"),
                "clashes": claim_results,
            }
        )

    coaching: List[str] = []
    if total_claims == 0:
        clash_score = 5
        coaching.append(
            "No opposing team speeches were provided in the round transcript. Add opposing speeches to evaluate head-to-head clash engagement."
        )
    else:
        ratio = engaged_points / total_claims
        clash_score = _clamp(2.5 + ratio * 6.0 + (1.0 if has_weighing_language else 0.0) + (0.5 if has_rebuttal_language else 0.0))
        if not has_weighing_language:
            coaching.append(
                "Add explicit comparative weighing (e.g., scale, reversibility, or 'even at their best') rather than relying solely on line-by-line mitigation."
            )
        if ratio < 0.5:
            coaching.append(
                "Several opposing claims were left unaddressed. Prioritize taking down the opposing bench's strongest material first."
            )
        else:
            coaching.append(
                "You actively engaged opposing material across the round. Ensure each rebuttal clearly links back to why your team wins the central clash."
            )

    return team_reports, clash_score, coaching


def _evaluate_role_fulfillment(
    debate_format: str,
    target_slot: Dict[str, str],
    target_text: str,
    partner_opening_texts: List[str],
) -> Tuple[Dict[str, Any], int]:
    """Coach-only evaluation of parliamentary role duties (BP/AP)."""
    role = target_slot["role"]
    team = target_slot["team"]
    low = target_text.lower()
    checks: List[str] = []
    warnings: List[str] = []
    score = 7.5

    has_rebuttal = any(re.search(p, low, re.I) for p in REBUTTAL_CUES)
    has_weighing = any(re.search(p, low, re.I) for p in WEIGHING_CUES)
    has_new_matter = any(re.search(p, low, re.I) for p in NEW_MATTER_CUES)

    if "Whip" in role:
        if has_weighing:
            checks.append("Uses comparative weighing language appropriate for a Whip speech.")
            score += 1.0
        else:
            warnings.append("As Whip, organize your speech around 2–3 major clashes and explicitly weigh why your team's impacts beat every opposing team.")
            score -= 1.5
        if has_rebuttal:
            checks.append("Engages opposing arguments directly.")
        else:
            warnings.append("Whip speeches must synthesize and rebut opposing material rather than reading an isolated constructive script.")
            score -= 1.5
        if has_new_matter:
            warnings.append("Possible new constructive matter detected: Whip speakers should avoid introducing brand-new independent arguments and focus on summarizing clashes and defending their partner's extension.")
            score -= 1.0
    elif "Member" in role:
        checks.append("Member speech role requires a distinct extension beyond Opening plus engagement with the top half.")
        if not has_rebuttal:
            warnings.append("As a Closing Member speaker, explicitly engage the top half so judges see why your extension changes the outcome of the debate.")
            score -= 1.0
    elif "Prime Minister" in role:
        if re.search(r"\b(model|define|definition|mechanism|status quo|propose|policy)\b", low, re.I):
            checks.append("Establishes framing/model context expected from Prime Minister.")
            score += 0.5
        else:
            warnings.append("As Prime Minister, ensure you clearly set up the framing, key definitions, and policy mechanism early.")
            score -= 1.0
    elif "Reply" in role:
        if has_weighing:
            checks.append("Uses biased-adjudication weighing appropriate for a Reply speech.")
            score += 0.5
        else:
            warnings.append("Reply speeches should step back and explain why your side won the key clashes without introducing new substantive arguments.")
            score -= 1.5
    else:
        if has_rebuttal:
            checks.append(f"Balances rebuttal and constructive case building for {role}.")
        else:
            warnings.append(f"As {role}, pair your constructive material with direct rebuttal against the prior opposing speaker.")
            score -= 1.0

    # BP Closing vs. Opening bench differentiation check
    bench_diff: Optional[Dict[str, Any]] = None
    if debate_format == "BP" and team.startswith("Closing") and partner_opening_texts:
        opening_combined = " ".join(partner_opening_texts).strip()
        if opening_combined:
            sim = compute_tfidf_similarity_matrix([opening_combined, target_text])[0][1]
            novelty_pct = max(0, min(100, int(round((1.0 - sim) * 100))))
            if sim >= 0.45:
                warnings.append(
                    f"High overlap with your Opening bench ({100 - novelty_pct}% similarity). Explicitly explain how your Closing team adds a distinct mechanism, stakeholder, or weighing metric beyond Opening."
                )
                score -= 1.2
            else:
                checks.append(
                    f"Strong bench differentiation ({novelty_pct}% novelty vs. Opening bench)."
                )
            bench_diff = {
                "opening_bench": "Opening Government" if "Government" in team else "Opening Opposition",
                "novelty_percent": novelty_pct,
                "status": "Distinct Extension" if novelty_pct >= 55 else "Needs Stronger Differentiation",
            }

    return (
        {
            "format": debate_format,
            "team": team,
            "speaker": target_slot["speaker"],
            "role": role,
            "strengths": checks,
            "coaching": warnings or [f"Strong alignment with the strategic duties of {role} in {debate_format}."],
            "bench_differentiation": bench_diff,
        },
        _clamp(score),
    )


@log_call
def analyze_full_debate_round(
    motion: str,
    debate_format: str,
    target_speech_id: str,
    speeches: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Analyze a user's specific speech inside a full AP or BP debate round.
    Compares how they opposed opposing teams' arguments + evaluates role duties,
    core argument strength, POIs, and 1-10 scores (strictly coach-only).
    """
    fmt = "AP" if (debate_format or "").upper() == "AP" else "BP"
    slots = DEBATE_FORMATS[fmt]["speaking_order"]
    slot_map = {s["id"]: s for s in slots}

    if target_speech_id not in slot_map:
        raise ValueError(f"Invalid target speech '{target_speech_id}' for {fmt} format.")

    target_slot = slot_map[target_speech_id]

    # Map provided speeches by slot id
    speech_by_id: Dict[str, Dict[str, Any]] = {}
    for sp in speeches:
        sid = sp.get("id")
        if sid in slot_map:
            speech_by_id[sid] = {**slot_map[sid], "text": (sp.get("text") or "").strip()}

    target_speech = speech_by_id.get(target_speech_id, {**target_slot, "text": ""})
    target_text = target_speech["text"]
    if not target_text:
        raise ValueError(
            f"The selected speech ({target_slot['team']}, {target_slot['speaker']} — {target_slot['role']}) is empty. "
            "Please upload the debate or paste text into that speaker's slot."
        )

    # Core single-speech coaching (Link to Motion, Claim, Evidence, Logic, Impact, POIs)
    core = analyze_debate_argument(
        motion=motion,
        argument=target_text,
        desired_stance=target_slot["side"],
    )

    # Group opposing speeches by opposing team
    opposing_by_team: Dict[str, List[Dict[str, Any]]] = {}
    partner_opening_texts: List[str] = []

    for sp in speech_by_id.values():
        if not sp["text"] or sp["id"] == target_speech_id:
            continue
        if sp["side"] != target_slot["side"]:
            opposing_by_team.setdefault(sp["team"], []).append(sp)
        elif fmt == "BP" and target_slot["team"].startswith("Closing") and sp["team"].startswith("Opening"):
            partner_opening_texts.append(sp["text"])

    clash_reports, clash_score, clash_coaching = _evaluate_opposition_clashes(
        target_text=target_text,
        opposing_by_team=opposing_by_team,
    )

    role_feedback, role_score = _evaluate_role_fulfillment(
        debate_format=fmt,
        target_slot=target_slot,
        target_text=target_text,
        partner_opening_texts=partner_opening_texts,
    )

    scores = dict(core["scores"])
    scores["clash_engagement"] = clash_score
    scores["role_fulfillment"] = role_score
    scores["overall"] = round(
        (scores["relevance"] * 0.15)
        + (scores["logic"] * 0.20)
        + (scores["evidence"] * 0.15)
        + (scores["impact"] * 0.15)
        + (clash_score * 0.20)
        + (role_score * 0.15),
        1,
    )

    return {
        "coach_mode_notice": core["coach_mode_notice"],
        "debate_format": fmt,
        "motion": motion.strip(),
        "target_speaker": target_slot,
        "opposing_teams_analyzed": sorted(opposing_by_team.keys()),
        "role_fulfillment": role_feedback,
        "opposition_clash_matrix": clash_reports,
        "clash_coaching": clash_coaching,
        "core_analysis": core,
        "scores": scores,
    }

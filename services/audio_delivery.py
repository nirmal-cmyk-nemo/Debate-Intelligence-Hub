"""
Speech Acoustic & Vocal Delivery Analysis Service for Debate Intelligence Hub.

Feature Overview:
    Evaluates *how* a debate speech was delivered—complementing substantive
    argument coaching with measurable vocal, pacing, pause, fluency, and
    signposting diagnostics. Operates purely on local timestamped transcript
    segments and optional 0.5-second PCM RMS energy profiles (no paid APIs).

Use Cases:
    1. Single-Speaker Delivery Coaching: After uploading an MP3/MP4/WAV speech
       or pasting a YouTube link, debaters see their speaking pace (WPM),
       minute-by-minute rush detection, pause balance, vocal dynamic range,
       filler-word density, and judge-friendly signposting rate.
    2. Editable Time-Window Re-Evaluation: Whenever a user adjusts a speaker's
       start/end time (e.g., `07:15` to `14:30`), `analyze_speech_delivery()`
       recomputes exact delivery metrics strictly for that edited time window.
    3. Full-Debate Whip & Extension Pacing: Helps AP/BP speakers spot whether
       they rushed their final minute of weighing or spoke without sufficient
       signposting pauses for adjudicators to flow.

Domain Constraint:
    Strictly coach-only. Produces numeric diagnostics and constructive delivery
    suggestions—never rewrites speeches or generates arguments.
"""

import math
import re
from typing import Any, Dict, List, Optional

import config
from services.logging_utils import log_call

FILLER_PATTERNS = [
    r"\bum+\b",
    r"\buh+\b",
    r"\berm?\b",
    r"\byou\s+know\b",
    r"\bkind\s+of\b",
    r"\bsort\s+of\b",
    r"\bbasically\b",
    r"\bliterally\b",
    r"\bactually\b",
]

SIGNPOST_PATTERNS = [
    r"\bfirst(?:ly)?\b",
    r"\bsecond(?:ly)?\b",
    r"\bthird(?:ly)?\b",
    r"\bfinally\b",
    r"\bturning\s+to\b",
    r"\bmoving\s+on\b",
    r"\bon\s+the\s+comparative\b",
    r"\btwo\s+(?:reasons|points|clashes|impacts)\b",
    r"\bthree\s+(?:reasons|points|clashes|impacts)\b",
    r"\bpanel\b",
    r"\beven\s+if\b",
    r"\bin\s+summary\b",
]


def _clamp_score(val: float, low: int = 1, high: int = 10) -> int:
    """Clamp a floating-point score into the integer range [low, high]."""
    return max(low, min(high, int(round(val))))


def _compute_pace_curve(
    segments: List[Dict[str, Any]],
    start_sec: float,
    end_sec: float,
) -> List[Dict[str, Any]]:
    """Compute minute-by-minute speaking pace (WPM) across timestamped segments."""
    duration = max(1.0, end_sec - start_sec)
    n_buckets = max(1, min(10, int(math.ceil(duration / 60.0))))
    bucket_words = [0] * n_buckets

    for seg in segments:
        s0 = float(seg.get("start_sec", 0.0))
        s1 = float(seg.get("end_sec", s0))
        if s1 < start_sec or s0 > end_sec:
            continue
        mid = max(start_sec, min(end_sec - 0.01, (s0 + s1) / 2.0))
        b_idx = min(n_buckets - 1, max(0, int((mid - start_sec) // 60.0)))
        words = len((seg.get("text") or "").split())
        bucket_words[b_idx] += words

    curve: List[Dict[str, Any]] = []
    for idx, wcount in enumerate(bucket_words):
        b_start = start_sec + idx * 60.0
        b_end = min(end_sec, b_start + 60.0)
        b_dur = max(10.0, b_end - b_start)
        wpm = round((wcount / (b_dur / 60.0)), 1) if wcount > 0 else 0.0
        curve.append(
            {
                "minute": idx + 1,
                "label": f"Min {idx + 1}",
                "words": wcount,
                "wpm": wpm,
            }
        )
    return curve


def _analyze_rms_dynamics(
    rms_profile: Optional[List[float]],
    win_sec: float,
    start_sec: float,
    end_sec: float,
) -> Dict[str, Any]:
    """Evaluate vocal energy dynamics and acoustic pause counts inside [start_sec, end_sec]."""
    if not rms_profile or win_sec <= 0:
        return {
            "has_acoustic_data": False,
            "dynamic_range_label": "Transcript-only (no waveform)",
            "strategic_pauses": 0,
            "hesitation_pauses": 0,
            "energy_variation_ratio": 0.0,
        }

    lo = max(0, int(start_sec / win_sec))
    hi = min(len(rms_profile), int(math.ceil(end_sec / win_sec)))
    window = rms_profile[lo:hi]
    if len(window) < 4:
        return {
            "has_acoustic_data": False,
            "dynamic_range_label": "Clip too short for acoustic profile",
            "strategic_pauses": 0,
            "hesitation_pauses": 0,
            "energy_variation_ratio": 0.0,
        }

    sorted_w = sorted(window)
    median_rms = sorted_w[len(sorted_w) // 2] or 1.0
    p90_rms = sorted_w[int(len(sorted_w) * 0.9)]
    voiced = [v for v in window if v > max(config.STT_SILENCE_RMS_THRESHOLD, median_rms * 0.28)]
    if len(voiced) >= 3:
        mean_v = sum(voiced) / len(voiced)
        std_v = math.sqrt(sum((v - mean_v) ** 2 for v in voiced) / len(voiced))
        variation_ratio = round(std_v / (mean_v or 1.0), 2)
    else:
        variation_ratio = 0.0

    pause_thresh = max(config.STT_SILENCE_RMS_THRESHOLD, min(420.0, median_rms * 0.28))
    strategic_pauses = 0
    hesitation_pauses = 0
    run_len = 0
    for val in window:
        if val <= pause_thresh:
            run_len += 1
        else:
            if run_len > 0:
                p_sec = run_len * win_sec
                if p_sec >= config.DELIVERY_HESITATION_PAUSE_MIN_SEC:
                    hesitation_pauses += 1
                elif p_sec >= config.DELIVERY_STRATEGIC_PAUSE_MIN_SEC:
                    strategic_pauses += 1
                run_len = 0

    if variation_ratio < 0.18:
        dyn_label = "Flat / Monotone"
    elif variation_ratio <= 0.55:
        dyn_label = "Balanced & Expressive"
    else:
        dyn_label = "Highly Dynamic / High Contrast"

    return {
        "has_acoustic_data": True,
        "dynamic_range_label": dyn_label,
        "strategic_pauses": strategic_pauses,
        "hesitation_pauses": hesitation_pauses,
        "energy_variation_ratio": variation_ratio,
        "peak_rms": round(p90_rms, 1),
    }


@log_call
def analyze_speech_delivery(
    transcript: str,
    duration_seconds: float,
    segments: Optional[List[Dict[str, Any]]] = None,
    rms_profile: Optional[List[float]] = None,
    rms_win_sec: float = 0.5,
    start_sec: float = 0.0,
    end_sec: Optional[float] = None,
) -> Dict[str, Any]:
    """Analyze pacing, pauses, vocal dynamics, fillers, and signposting for a speech window."""
    text = (transcript or "").strip()
    words = text.split()
    word_count = len(words)
    dur = max(1.0, float(duration_seconds or 0.0))
    effective_end = end_sec if end_sec is not None else (start_sec + dur)

    wpm = round((word_count / (dur / 60.0)), 1) if word_count > 0 and dur >= 3.0 else 0.0

    # Pace classification
    if wpm == 0:
        pace_label = "No speech detected"
    elif wpm > config.DELIVERY_FAST_WPM_THRESHOLD:
        pace_label = "Too Fast (Risk of Spreading)"
    elif wpm < config.DELIVERY_SLOW_WPM_THRESHOLD:
        pace_label = "Slow / Deliberate"
    else:
        pace_label = "Optimal Debate Pace"

    # Minute-by-minute pace curve & end-of-speech rush detection
    pace_curve = _compute_pace_curve(segments or [], start_sec, effective_end) if segments else []
    end_rush_detected = False
    if len(pace_curve) >= 3:
        early_avg = sum(p["wpm"] for p in pace_curve[:-1]) / max(1, len(pace_curve) - 1)
        last_wpm = pace_curve[-1]["wpm"]
        if early_avg > 60 and last_wpm >= early_avg + 30:
            end_rush_detected = True

    # Filler words & judge-friendly signposting
    low = text.lower()
    filler_count = sum(len(re.findall(pat, low, re.I)) for pat in FILLER_PATTERNS)
    filler_per_100 = round((filler_count / max(1, word_count)) * 100.0, 1) if word_count else 0.0

    signpost_count = sum(len(re.findall(pat, low, re.I)) for pat in SIGNPOST_PATTERNS)

    # Acoustic RMS dynamics & pause profile
    acoustics = _analyze_rms_dynamics(rms_profile, rms_win_sec, start_sec, effective_end)

    # Delivery Score (1-10) + Coach-only suggestions
    score = 8.0
    coaching: List[str] = []

    if wpm > config.DELIVERY_FAST_WPM_THRESHOLD:
        score -= 1.8
        coaching.append(
            f"Your average pace ({wpm} WPM) is quite fast for judges to flow comfortably. Aim for {int(config.DELIVERY_OPTIMAL_WPM_MIN)}–{int(config.DELIVERY_OPTIMAL_WPM_MAX)} WPM and pause briefly between claims."
        )
    elif 0 < wpm < config.DELIVERY_SLOW_WPM_THRESHOLD:
        score -= 1.2
        coaching.append(
            f"Your pace ({wpm} WPM) is relatively slow—tightening transitions could give you more time for comparative weighing."
        )
    elif wpm > 0:
        coaching.append(f"Strong overall speaking pace ({wpm} WPM), well within the ideal parliamentary range.")

    if end_rush_detected:
        score -= 1.0
        coaching.append(
            "End-of-speech rush detected: your speaking speed spiked in the final minute. Try reserving the last 90 seconds specifically for calm, structured weighing."
        )

    if filler_per_100 >= 3.5:
        score -= 1.3
        coaching.append(
            f"High filler-word density ({filler_count} fillers, {filler_per_100}/100 words). Replace 'um/uh/like' with a deliberate half-second silent pause."
        )
    elif filler_per_100 >= 1.8:
        score -= 0.5
        coaching.append(
            f"Moderate filler usage ({filler_count} fillers). Shortening pauses between sentences can further polish fluency."
        )

    if word_count >= 120 and signpost_count < 2:
        score -= 1.0
        coaching.append(
            "Few structural signposts detected (e.g., 'firstly', 'turning to', 'on the comparative'). Explicit signposting helps adjudicators track your clashes cleanly."
        )
    elif signpost_count >= 3:
        score += 0.5

    if acoustics["has_acoustic_data"]:
        if acoustics["hesitation_pauses"] >= 3:
            score -= 1.0
            coaching.append(
                f"Detected {acoustics['hesitation_pauses']} long hesitation pause(s) (>2.8s). Check whether these were POI interruptions or transitions that could be smoother."
            )
        if acoustics["dynamic_range_label"] == "Flat / Monotone":
            score -= 0.8
            coaching.append(
                "Vocal energy stayed relatively flat across this window. Emphasizing key impact phrases with modest vocal contrast improves judge retention."
            )

    return {
        "word_count": word_count,
        "duration_seconds": round(dur, 1),
        "wpm": wpm,
        "pace_label": pace_label,
        "end_rush_detected": end_rush_detected,
        "pace_curve": pace_curve,
        "filler_count": filler_count,
        "filler_per_100_words": filler_per_100,
        "signpost_count": signpost_count,
        "acoustics": acoustics,
        "delivery_score": _clamp_score(score),
        "coaching": coaching,
    }

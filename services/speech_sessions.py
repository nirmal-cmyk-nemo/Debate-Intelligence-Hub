"""
Speech Session Cache & Editable Time-Window STT Re-Evaluation Service.

Feature Overview:
    Maintains a lightweight, thread-safe in-memory cache of recently ingested
    speeches and full debate rounds (from uploaded MP3/MP4/WAV files or YouTube
    links). Storing fine-grained timestamped STT/caption segments, optional raw
    16kHz PCM audio, and the 0.5-second RMS energy profile enables users to
    edit any speaker's start and end times (`MM:SS` or `HH:MM:SS`) and
    immediately re-evaluate that speaker's STT output and vocal delivery metrics
    without re-uploading the source media.

Use Cases:
    1. Adjusting Auto-Segmented Full Debate Timestamps: If a chair introduction
       or applause shifted Speaker 2's boundary by 30 seconds, editing their
       start/end time immediately re-slices the STT transcript and updates
       their delivery & clash metrics.
    2. Trimming a Single-Speaker Upload or YouTube Video: In "Analyze Yourself
       (1 Speaker)" mode, users can trim out moderator intros or Q&A at the
       start/end of a recording and re-evaluate only their actual speech window.
    3. Exact-Window Audio Re-Transcription: When PCM audio is cached in the
       session and `rerun_stt=True`, the service slices the exact `[start_sec,
       end_sec]` audio window and runs parallel Google STT on just that slice
       for maximum boundary accuracy.
"""

import re
import threading
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

import config
from services.audio_delivery import analyze_speech_delivery
from services.logging_utils import log_call

_SESSION_LOCK = threading.Lock()
_SPEECH_SESSIONS: Dict[str, Dict[str, Any]] = {}


def parse_timestamp_seconds(value: Any) -> Optional[float]:
    """Parse a timestamp string (`MM:SS`, `HH:MM:SS`, or numeric seconds) into float seconds."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return max(0.0, float(value))
    text = str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return max(0.0, float(text))
    parts = text.split(":")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        return None
    if len(nums) == 2:
        return max(0.0, nums[0] * 60.0 + nums[1])
    if len(nums) == 3:
        return max(0.0, nums[0] * 3600.0 + nums[1] * 60.0 + nums[2])
    return None


def format_seconds_mmss(seconds: Optional[float]) -> str:
    """Format a number of seconds into `MM:SS` (or `H:MM:SS` if >= 1 hour)."""
    if seconds is None:
        return "00:00"
    total = max(0, int(round(float(seconds))))
    hrs, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def _prune_sessions_locked() -> None:
    """Remove expired sessions and enforce maximum in-memory session count."""
    now = time.time()
    expired = [
        sid
        for sid, data in _SPEECH_SESSIONS.items()
        if now - data.get("created_at", 0) > config.SPEECH_SESSION_TTL_SECONDS
    ]
    for sid in expired:
        _SPEECH_SESSIONS.pop(sid, None)

    while len(_SPEECH_SESSIONS) > config.SPEECH_SESSION_MAX_ITEMS:
        oldest_sid = min(
            _SPEECH_SESSIONS.keys(),
            key=lambda k: _SPEECH_SESSIONS[k].get("created_at", 0),
        )
        _SPEECH_SESSIONS.pop(oldest_sid, None)


@log_call
def create_speech_session(
    segments: List[Dict[str, Any]],
    duration_seconds: float,
    source_type: str = "upload",
    source_label: str = "",
    rms_profile: Optional[List[float]] = None,
    rms_win_sec: float = 0.5,
    pcm_bytes: Optional[bytes] = None,
    framerate: int = 16000,
    sampwidth: int = 2,
    n_channels: int = 1,
    metadata: Optional[Dict[str, Any]] = None,
) -> str:
    """Store a transcribed speech/round session in memory and return its unique `session_id`."""
    session_id = f"sess_{uuid.uuid4().hex[:12]}"
    with _SESSION_LOCK:
        _prune_sessions_locked()
        _SPEECH_SESSIONS[session_id] = {
            "session_id": session_id,
            "created_at": time.time(),
            "source_type": source_type,
            "source_label": source_label,
            "duration_seconds": float(duration_seconds or 0.0),
            "segments": segments or [],
            "rms_profile": rms_profile,
            "rms_win_sec": rms_win_sec,
            "pcm_bytes": pcm_bytes,
            "framerate": framerate,
            "sampwidth": sampwidth,
            "n_channels": n_channels,
            "metadata": metadata or {},
        }
    return session_id


def get_speech_session(session_id: str) -> Optional[Dict[str, Any]]:
    """Retrieve a cached speech session by ID, or None if expired/missing."""
    if not session_id:
        return None
    with _SESSION_LOCK:
        _prune_sessions_locked()
        return _SPEECH_SESSIONS.get(session_id)


def _slice_segments_proportional(
    segments: List[Dict[str, Any]],
    start_sec: float,
    end_sec: float,
) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Extract transcript text for `[start_sec, end_sec]` from timestamped segments.
    For segments that straddle a boundary, proportionally slices words based on
    time overlap so editing boundaries by even a few seconds updates accurately.
    """
    parts: List[str] = []
    matched: List[Dict[str, Any]] = []

    for seg in segments:
        s0 = float(seg.get("start_sec", 0.0))
        s1 = float(seg.get("end_sec", s0 + 1.0))
        txt = (seg.get("text") or "").strip()
        if not txt or s1 <= start_sec or s0 >= end_sec:
            continue

        seg_dur = max(0.1, s1 - s0)
        ov_start = max(start_sec, s0)
        ov_end = min(end_sec, s1)
        if ov_end <= ov_start:
            continue

        if s0 >= start_sec and s1 <= end_sec:
            chosen = txt
        else:
            words = txt.split()
            if len(words) <= 2:
                chosen = txt if (ov_end - ov_start) >= (seg_dur * 0.45) else ""
            else:
                frac_lo = max(0.0, (ov_start - s0) / seg_dur)
                frac_hi = min(1.0, (ov_end - s0) / seg_dur)
                w_lo = int(round(frac_lo * len(words)))
                w_hi = max(w_lo, int(round(frac_hi * len(words))))
                chosen = " ".join(words[w_lo:w_hi]).strip()

        if chosen:
            parts.append(chosen)
            matched.append({"start_sec": round(ov_start, 2), "end_sec": round(ov_end, 2), "text": chosen})

    return " ".join(parts).strip(), matched


@log_call
def reslice_session_window(
    session_id: str,
    start_time: Any,
    end_time: Any,
    rerun_stt: bool = False,
    language: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Re-evaluate STT output and vocal delivery metrics for a user-edited
    `[start_time, end_time]` window inside a cached speech session.
    """
    session = get_speech_session(session_id)
    if not session:
        return {
            "status": "error",
            "error": "Speech session expired or not found. Please re-upload the audio or re-load the YouTube URL.",
        }

    total_dur = float(session.get("duration_seconds") or 0.0)
    start_sec = parse_timestamp_seconds(start_time)
    end_sec = parse_timestamp_seconds(end_time)

    if start_sec is None:
        start_sec = 0.0
    if end_sec is None:
        end_sec = total_dur

    if total_dur > 0:
        start_sec = max(0.0, min(start_sec, total_dur))
        end_sec = max(0.0, min(end_sec, total_dur))

    if end_sec <= start_sec:
        return {
            "status": "error",
            "error": f"End time ({format_seconds_mmss(end_sec)}) must be greater than start time ({format_seconds_mmss(start_sec)}).",
        }

    window_dur = end_sec - start_sec
    transcript = ""
    matched_segments: List[Dict[str, Any]] = []
    method = "segment_reslice"

    # Optional exact-window audio re-transcription if raw PCM bytes are cached
    if rerun_stt and session.get("pcm_bytes"):
        from services.speech_transcriber import transcribe_pcm_window

        stt_res = transcribe_pcm_window(
            pcm_bytes=session["pcm_bytes"],
            framerate=int(session.get("framerate") or 16000),
            sampwidth=int(session.get("sampwidth") or 2),
            n_channels=int(session.get("n_channels") or 1),
            start_sec=start_sec,
            end_sec=end_sec,
            language=language or config.STT_DEFAULT_LANGUAGE,
        )
        if stt_res.get("status") == "ok":
            transcript = stt_res.get("transcript") or ""
            matched_segments = stt_res.get("segments") or []
            method = "exact_audio_stt"

    if not transcript and method != "exact_audio_stt":
        transcript, matched_segments = _slice_segments_proportional(
            session.get("segments") or [],
            start_sec=start_sec,
            end_sec=end_sec,
        )

    delivery = analyze_speech_delivery(
        transcript=transcript,
        duration_seconds=window_dur,
        segments=matched_segments,
        rms_profile=session.get("rms_profile"),
        rms_win_sec=float(session.get("rms_win_sec") or 0.5),
        start_sec=start_sec,
        end_sec=end_sec,
    )

    return {
        "status": "ok",
        "session_id": session_id,
        "method": method,
        "start_sec": round(start_sec, 2),
        "end_sec": round(end_sec, 2),
        "start_formatted": format_seconds_mmss(start_sec),
        "end_formatted": format_seconds_mmss(end_sec),
        "time_range": f"{format_seconds_mmss(start_sec)}–{format_seconds_mmss(end_sec)}",
        "duration_seconds": round(window_dur, 1),
        "in_overrun_buffer": window_dur > config.STANDARD_SPEECH_SECONDS,
        "transcript": transcript,
        "word_count": delivery["word_count"],
        "wpm": delivery["wpm"],
        "delivery": delivery,
    }

"""
YouTube Debate Ingestion & Caption/Chapter Timestamp Parser Service.

Feature Overview:
    Enables debaters and coaches to paste any YouTube debate URL (WUDC, EUDC,
    ABP, Australs, Oxford Union, or practice recordings) directly into both
    "Analyze Yourself (1 Speaker)" and "Full Debate (AP / BP)" modes.

    The module performs three coordinated steps without paid APIs:
    1. URL Validation & Metadata Extraction (`yt-dlp`): Pulls video title,
       duration, description, and native YouTube chapters.
    2. Caption/Description Intelligence:
       - Extracts debate motions automatically from the title or description
         (e.g., `THBT ...`, `THW ...`, `Motion: ...`).
       - Parses speaker timestamps from YouTube chapters and description lines
         (e.g., `00:00 Prime Minister`, `07:22 Leader of Opposition`,
         `44:10 Closing Government Speaker 2`) and maps them onto AP/BP slots.
    3. Fast Transcript Acquisition:
       - First fetches fine-grained timestamped captions via
         `youtube-transcript-api` (completes a 60-minute debate in ~2 seconds!).
       - Automatically falls back to downloading the lightweight audio stream
         via `yt-dlp` and running parallel Google Speech-to-Text when captions
         are unavailable or disabled.

Use Cases:
    1. Full Debate (AP / BP) YouTube Import: User pastes a championship round
       URL -> app auto-fills the Motion, maps description timestamps to all
       AP/BP speaker slots, loads every speaker's transcript, and stores a
       cached `session_id` so the user can still tweak any speaker's start/end
       time and instantly re-evaluate STT output.
    2. Single-Speaker YouTube Import: User pastes a speech video URL -> app
       loads the transcript, auto-detects the motion, computes vocal pacing
       metrics, and lets the user edit start/end timestamps to isolate their
       exact speech window.
"""

import os
import re
import tempfile
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

import config
from services.audio_delivery import analyze_speech_delivery
from services.logging_utils import get_app_logger, log_call
from services.speech_sessions import create_speech_session, format_seconds_mmss, parse_timestamp_seconds

try:
    import yt_dlp

    HAS_YT_DLP = True
except ImportError:
    HAS_YT_DLP = False

try:
    from youtube_transcript_api import YouTubeTranscriptApi

    HAS_YT_TRANSCRIPT_API = True
except ImportError:
    HAS_YT_TRANSCRIPT_API = False

logger = get_app_logger(__name__)

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "www.youtu.be",
    "music.youtube.com",
}

TIMESTAMP_LINE_RE = re.compile(
    r"(?:^|\s)[\[\(]?(\d{1,2}:\d{2}(?::\d{2})?)[\]\)]?\s*[-–—:|]?\s*(.+)$"
)

MOTION_LINE_RE = re.compile(
    r"(?:^|\n)\s*(?:motion\s*[:\-]\s*)?((?:THBT|THW|THS|THR|THP|This\s+House\s+(?:Believes\s+That|Would|Supports|Regrets|Prefers))[^\n]{8,220})",
    re.IGNORECASE,
)


@log_call
def extract_youtube_video_id(url: str) -> Optional[str]:
    """Validate a YouTube URL and return its 11-character video ID, or None if invalid."""
    raw = (url or "").strip()
    if not raw:
        return None
    if not (raw.startswith("http://") or raw.startswith("https://")):
        return None

    parsed = urlparse(raw)
    host = (parsed.netloc or "").lower()
    if host not in YOUTUBE_HOSTS:
        return None

    vid = ""
    if "youtu.be" in host:
        vid = parsed.path.lstrip("/").split("/")[0]
    elif parsed.path.startswith("/shorts/") or parsed.path.startswith("/embed/") or parsed.path.startswith("/live/"):
        parts = [p for p in parsed.path.split("/") if p]
        vid = parts[1] if len(parts) >= 2 else ""
    else:
        qs = parse_qs(parsed.query)
        vid = (qs.get("v") or [""])[0]

    vid = vid.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
        return vid
    return None


@log_call
def extract_motion_from_metadata(title: str, description: str) -> str:
    """Detect a parliamentary debate motion (e.g., THBT / THW / This House...) from video metadata."""
    for text in (description or "", title or ""):
        m = MOTION_LINE_RE.search(text)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip(" .\"'")
    return ""


@log_call
def parse_timestamps_from_metadata(
    description: str = "",
    chapters: Optional[List[Dict[str, Any]]] = None,
    duration_seconds: float = 0.0,
) -> List[Dict[str, Any]]:
    """
    Extract ordered speech/chapter timestamps from native YouTube chapters or
    description lines (e.g. `07:22 Leader of Opposition`).
    """
    raw_entries: List[Tuple[float, str]] = []

    if chapters:
        for ch in chapters:
            t_start = ch.get("start_time")
            label = (ch.get("title") or "").strip()
            if t_start is not None and label:
                raw_entries.append((float(t_start), label))

    if not raw_entries and description:
        for line in description.splitlines():
            clean_line = line.strip()
            if not clean_line or len(clean_line) > 160:
                continue
            m = TIMESTAMP_LINE_RE.search(clean_line)
            if not m:
                continue
            sec = parse_timestamp_seconds(m.group(1))
            label = m.group(2).strip(" -–—:|")
            if sec is not None and label and len(label) >= 2:
                raw_entries.append((sec, label))

    if not raw_entries:
        return []

    # Sort and deduplicate timestamps within 2 seconds of each other
    raw_entries.sort(key=lambda x: x[0])
    deduped: List[Tuple[float, str]] = []
    for sec, label in raw_entries:
        if deduped and abs(sec - deduped[-1][0]) < 2.0:
            continue
        deduped.append((sec, label))

    result: List[Dict[str, Any]] = []
    for idx, (start_sec, label) in enumerate(deduped):
        if idx + 1 < len(deduped):
            end_sec = deduped[idx + 1][0]
        elif duration_seconds > start_sec:
            end_sec = duration_seconds
        else:
            end_sec = start_sec + config.STANDARD_SPEECH_SECONDS

        result.append(
            {
                "label": label,
                "start_sec": round(start_sec, 1),
                "end_sec": round(max(start_sec + 1.0, end_sec), 1),
                "start_formatted": format_seconds_mmss(start_sec),
                "end_formatted": format_seconds_mmss(max(start_sec + 1.0, end_sec)),
            }
        )
    return result


def _match_label_to_slot_id(label: str, slots: List[Dict[str, str]]) -> Optional[str]:
    """Match a YouTube chapter/description timestamp label to a BP or AP speech slot ID."""
    low = re.sub(r"[^a-z0-9\s]", " ", (label or "").lower())
    low = re.sub(r"\s+", " ", low).strip()
    if not low:
        return None

    # Ignore non-speech administrative chapters
    if any(skip in low for skip in ("intro", "introduction", "adjudication", "result", "deliberation", "motion release", "outro")):
        return None

    role_patterns = [
        ("OG1", [r"\bprime\s+minister\b", r"\bpm\b", r"\bog\s*1\b", r"\bopening\s+gov(?:ernment)?\s*(?:1|speaker\s*1)\b", r"\b1st\s+prop"]),
        ("OO1", [r"\bleader\s+of\s+(?:the\s+)?opp(?:osition)?\b", r"\blo\b", r"\boo\s*1\b", r"\bopening\s+opp(?:osition)?\s*(?:1|speaker\s*1)\b"]),
        ("OG2", [r"\bdeputy\s+prime\s+minister\b", r"\bdpm\b", r"\bog\s*2\b", r"\bopening\s+gov(?:ernment)?\s*(?:2|speaker\s*2)\b"]),
        ("OO2", [r"\bdeputy\s+leader\s+of\s+(?:the\s+)?opp(?:osition)?\b", r"\bdlo\b", r"\boo\s*2\b", r"\bopening\s+opp(?:osition)?\s*(?:2|speaker\s*2)\b"]),
        ("CG1", [r"\bmember\s+of\s+gov(?:ernment)?\b", r"\bmg\b", r"\bcg\s*1\b", r"\bclosing\s+gov(?:ernment)?\s*(?:1|speaker\s*1)\b", r"\bgov(?:ernment)?\s+extension\b"]),
        ("CO1", [r"\bmember\s+of\s+opp(?:osition)?\b", r"\bmo\b", r"\bco\s*1\b", r"\bclosing\s+opp(?:osition)?\s*(?:1|speaker\s*1)\b", r"\bopp(?:osition)?\s+extension\b"]),
        ("CG2", [r"\bgov(?:ernment)?\s+whip\b", r"\bgw\b", r"\bcg\s*2\b", r"\bclosing\s+gov(?:ernment)?\s*(?:2|speaker\s*2)\b"]),
        ("CO2", [r"\bopp(?:osition)?\s+whip\b", r"\bow\b", r"\bco\s*2\b", r"\bclosing\s+opp(?:osition)?\s*(?:2|speaker\s*2)\b"]),
        ("GOV1", [r"\bprime\s+minister\b", r"\bpm\b", r"\bgov(?:ernment)?\s*(?:1|speaker\s*1)\b", r"\b1st\s+gov"]),
        ("OPP1", [r"\bleader\s+of\s+(?:the\s+)?opp(?:osition)?\b", r"\blo\b", r"\bopp(?:osition)?\s*(?:1|speaker\s*1)\b", r"\b1st\s+opp"]),
        ("GOV2", [r"\bdeputy\s+prime\s+minister\b", r"\bdpm\b", r"\bgov(?:ernment)?\s*(?:2|speaker\s*2)\b", r"\b2nd\s+gov"]),
        ("OPP2", [r"\bdeputy\s+leader\s+of\s+(?:the\s+)?opp(?:osition)?\b", r"\bdlo\b", r"\bopp(?:osition)?\s*(?:2|speaker\s*2)\b", r"\b2nd\s+opp"]),
        ("GOV3", [r"\bgov(?:ernment)?\s+whip\b", r"\bgov(?:ernment)?\s*(?:3|speaker\s*3)\b", r"\b3rd\s+gov"]),
        ("OPP3", [r"\bopp(?:osition)?\s+whip\b", r"\bopp(?:osition)?\s*(?:3|speaker\s*3)\b", r"\b3rd\s+opp"]),
        ("OPPR", [r"\bopp(?:osition)?\s+reply\b"]),
        ("GOVR", [r"\bgov(?:ernment)?\s+reply\b"]),
    ]

    valid_ids = {s["id"] for s in slots}
    # Check specific compound roles before shorter aliases (e.g. Deputy Prime Minister before Prime Minister)
    ordered_checks = sorted(
        [(sid, pats) for sid, pats in role_patterns if sid in valid_ids],
        key=lambda item: 0 if ("2" in item[0] or "3" in item[0] or "R" in item[0]) else 1,
    )
    for sid, pats in ordered_checks:
        for pat in pats:
            if re.search(pat, low, re.I):
                return sid
    return None


@log_call
def map_timestamps_to_debate_slots(
    parsed_timestamps: List[Dict[str, Any]],
    segments: List[Dict[str, Any]],
    debate_format: str = "BP",
) -> Optional[List[Dict[str, Any]]]:
    """
    Apply YouTube caption/description timestamps to populate AP/BP speech slots
    with exact start/end times and sliced transcripts. Returns None if fewer
    than 2 speaker slots could be matched.
    """
    from services.full_debate_analyzer import DEBATE_FORMATS
    from services.speech_sessions import _slice_segments_proportional

    fmt = "AP" if (debate_format or "").upper() == "AP" else "BP"
    slots = DEBATE_FORMATS[fmt]["speaking_order"]

    slot_windows: Dict[str, Dict[str, Any]] = {}
    for entry in parsed_timestamps:
        sid = _match_label_to_slot_id(entry["label"], slots)
        if sid and sid not in slot_windows:
            slot_windows[sid] = entry

    if len(slot_windows) < 2:
        return None

    mapped: List[Dict[str, Any]] = []
    for slot in slots:
        win = slot_windows.get(slot["id"])
        if win:
            txt, _ = _slice_segments_proportional(segments, win["start_sec"], win["end_sec"])
            mapped.append(
                {
                    **slot,
                    "text": txt,
                    "start_sec": win["start_sec"],
                    "end_sec": win["end_sec"],
                    "start_formatted": win["start_formatted"],
                    "end_formatted": win["end_formatted"],
                    "time_range": f"{win['start_formatted']}–{win['end_formatted']}",
                    "timestamp_source": "youtube_metadata",
                }
            )
        else:
            mapped.append(
                {
                    **slot,
                    "text": "",
                    "start_sec": None,
                    "end_sec": None,
                    "start_formatted": "",
                    "end_formatted": "",
                    "time_range": "",
                    "timestamp_source": "unassigned",
                }
            )
    return mapped


def _fetch_youtube_metadata(url: str) -> Dict[str, Any]:
    """Fetch title, description, duration, and chapters for a YouTube URL using yt-dlp."""
    if not HAS_YT_DLP:
        return {}
    opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": False,
        "socket_timeout": 15,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False) or {}
            return {
                "title": info.get("title") or "",
                "description": info.get("description") or "",
                "duration": float(info.get("duration") or 0.0),
                "chapters": info.get("chapters") or [],
                "uploader": info.get("uploader") or "",
            }
    except Exception as exc:
        logger.warning("yt-dlp metadata extraction warning for %s: %s", url, exc)
        return {}


def _fetch_youtube_captions(video_id: str) -> List[Dict[str, Any]]:
    """Fetch fine-grained timestamped captions using youtube-transcript-api (v1.x & v0.x compatible)."""
    if not HAS_YT_TRANSCRIPT_API:
        return []
    try:
        # youtube-transcript-api >= 1.0 instance API
        if hasattr(YouTubeTranscriptApi, "fetch"):
            api = YouTubeTranscriptApi()
            fetched = api.fetch(video_id, languages=config.YOUTUBE_PREFERRED_LANGS)
            raw_snippets = list(fetched)
        else:
            raw_snippets = YouTubeTranscriptApi.get_transcript(video_id, languages=config.YOUTUBE_PREFERRED_LANGS)

        segments: List[Dict[str, Any]] = []
        for item in raw_snippets:
            if isinstance(item, dict):
                start = float(item.get("start", 0.0))
                dur = float(item.get("duration", 1.5))
                text = (item.get("text") or "").replace("\n", " ").strip()
            else:
                start = float(getattr(item, "start", 0.0))
                dur = float(getattr(item, "duration", 1.5))
                text = str(getattr(item, "text", "")).replace("\n", " ").strip()

            # Clean non-speech bracket markers like [Music] while preserving [POI]
            if re.fullmatch(r"\[(?:music|applause|laughter)\]", text, re.I):
                continue
            if text:
                segments.append(
                    {
                        "start_sec": round(start, 2),
                        "end_sec": round(start + max(0.5, dur), 2),
                        "text": text,
                    }
                )
        return segments
    except Exception as exc:
        logger.info("YouTube captions unavailable for %s (%s); will try audio STT fallback.", video_id, exc)
        return []


def _download_youtube_audio_bytes(url: str) -> Tuple[bytes, str]:
    """Download lightweight audio stream from YouTube via yt-dlp when captions are unavailable."""
    if not HAS_YT_DLP:
        raise RuntimeError("yt-dlp is not installed. Run: pip install -r requirements.txt")

    with tempfile.TemporaryDirectory() as tmpdir:
        out_tmpl = os.path.join(tmpdir, "yt_audio.%(ext)s")
        opts = {
            "quiet": True,
            "no_warnings": True,
            "format": "bestaudio[ext=m4a]/bestaudio/best",
            "outtmpl": out_tmpl,
            "socket_timeout": 20,
            "noplaylist": True,
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filepath = ydl.prepare_filename(info)

        if not os.path.exists(filepath):
            files = [os.path.join(tmpdir, f) for f in os.listdir(tmpdir)]
            if not files:
                raise RuntimeError("yt-dlp did not produce an audio file.")
            filepath = files[0]

        with open(filepath, "rb") as f:
            return f.read(), os.path.basename(filepath)


@log_call
def ingest_youtube_debate(
    url: str,
    mode: str = "single",
    debate_format: str = "BP",
    language: Optional[str] = None,
    job_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Ingest a YouTube debate URL for either `single` (1 Speaker) or `full` (AP/BP)
    analysis. Extracts metadata, motion, description/chapter timestamps, and
    captions (or falls back to audio download + parallel Google STT).
    """
    from services.full_debate_analyzer import segment_timestamped_audio_speeches
    from services.speech_transcriber import _update_progress, transcribe_media_speech

    video_id = extract_youtube_video_id(url)
    if not video_id:
        return {
            "status": "error",
            "error": "Invalid YouTube URL. Please enter a valid youtube.com or youtu.be video link.",
        }

    _update_progress(job_id, 1, 10, "Fetching YouTube metadata & chapters...")
    meta = _fetch_youtube_metadata(url)
    title = meta.get("title") or f"YouTube Video ({video_id})"
    description = meta.get("description") or ""
    duration_sec = float(meta.get("duration") or 0.0)
    chapters = meta.get("chapters") or []

    max_allowed = config.MAX_SPEECH_SECONDS if mode == "single" else config.FULL_DEBATE_MAX_SECONDS
    if duration_sec > max_allowed + 15 and mode == "single":
        # Still allow ingestion if captions exist—user can trim to their 8-min speech window!
        pass

    detected_motion = extract_motion_from_metadata(title, description)
    parsed_timestamps = parse_timestamps_from_metadata(
        description=description,
        chapters=chapters,
        duration_seconds=duration_sec,
    )

    _update_progress(job_id, 3, 10, "Checking YouTube captions & timestamps...")
    segments = _fetch_youtube_captions(video_id)
    transcript_source = "youtube_captions"
    rms_profile = None
    pcm_bytes = None
    acoustic_pauses: List[float] = []

    if segments:
        if duration_sec <= 0:
            duration_sec = float(segments[-1]["end_sec"])
        full_transcript = " ".join(s["text"] for s in segments).strip()
        _update_progress(job_id, 9, 10, "Mapping captions & timestamps...")
    else:
        _update_progress(job_id, 4, 10, "No captions found — downloading YouTube audio for parallel Google STT...")
        try:
            audio_bytes, audio_name = _download_youtube_audio_bytes(url)
        except Exception as exc:
            return {
                "status": "error",
                "error": f"Could not fetch YouTube captions or download audio: {exc}",
            }

        stt = transcribe_media_speech(
            media_bytes=audio_bytes,
            filename=audio_name,
            language=language or config.STT_DEFAULT_LANGUAGE,
            max_seconds=max_allowed,
            job_id=job_id,
            return_session_assets=True,
        )
        if stt.get("status") != "ok":
            return stt

        segments = stt.get("segments") or []
        full_transcript = stt.get("transcript") or ""
        duration_sec = float(stt.get("duration_seconds") or duration_sec)
        rms_profile = stt.get("rms_profile")
        pcm_bytes = stt.get("pcm_bytes")
        acoustic_pauses = stt.get("acoustic_turn_pauses") or []
        transcript_source = "youtube_audio_stt"

    session_id = create_speech_session(
        segments=segments,
        duration_seconds=duration_sec,
        source_type=transcript_source,
        source_label=title,
        rms_profile=rms_profile,
        pcm_bytes=pcm_bytes,
        metadata={
            "video_id": video_id,
            "url": url,
            "title": title,
            "detected_motion": detected_motion,
            "parsed_timestamps": parsed_timestamps,
        },
    )

    # For Full Debate mode: map metadata timestamps first; otherwise use acoustic/cadence segmentation
    speeches = None
    timestamp_source_used = "cadence_segmentation"
    if mode == "full":
        mapped = map_timestamps_to_debate_slots(
            parsed_timestamps=parsed_timestamps,
            segments=segments,
            debate_format=debate_format,
        )
        if mapped:
            speeches = mapped
            timestamp_source_used = "youtube_description_timestamps"
        else:
            speeches = segment_timestamped_audio_speeches(
                segments=segments,
                total_duration_sec=duration_sec,
                acoustic_pauses=acoustic_pauses,
                debate_format=debate_format,
                full_transcript=full_transcript,
            )

    delivery = analyze_speech_delivery(
        transcript=full_transcript,
        duration_seconds=duration_sec,
        segments=segments,
        rms_profile=rms_profile,
        start_sec=0.0,
        end_sec=duration_sec,
    )

    _update_progress(job_id, 10, 10, "YouTube debate ready!")

    return {
        "status": "ok",
        "session_id": session_id,
        "video_id": video_id,
        "title": title,
        "detected_motion": detected_motion,
        "transcript_source": transcript_source,
        "timestamp_source": timestamp_source_used,
        "parsed_timestamps": parsed_timestamps,
        "duration_seconds": round(duration_sec, 1),
        "start_formatted": "00:00",
        "end_formatted": format_seconds_mmss(duration_sec),
        "in_overrun_buffer": duration_sec > config.STANDARD_SPEECH_SECONDS,
        "transcript": full_transcript,
        "word_count": delivery["word_count"],
        "wpm": delivery["wpm"],
        "delivery": delivery,
        "speeches": speeches,
    }

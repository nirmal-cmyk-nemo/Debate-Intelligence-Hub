"""
Debate Argument Analyzer & Full Debate Coach REST API Routes.

Feature Overview:
    Exposes Flask JSON endpoints powering Tab 2 (Debate Argument Analyzer),
    covering both "Analyze Yourself (1 Speaker)" and "Full Debate (AP / BP)"
    modes: argument coaching, parallel MP3/MP4/WAV speech transcription,
    live chunk progress polling, YouTube debate link & caption timestamp
    ingestion, editable start/end time STT re-evaluation, full-round AP/BP
    opposition clash analysis, and saved analysis history.

Use Cases:
    1. Single-Speaker Coaching: Evaluate a typed, live-dictated, uploaded,
       or YouTube-imported speech against a motion and chosen side (Propose/Oppose).
    2. Full AP/BP Round Coaching: Upload a full recording or YouTube debate,
       adjust individual speaker start/end times to re-evaluate STT output,
       and measure head-to-head clash engagement and role fulfillment.
"""

from flask import Blueprint, jsonify, request

from database.db import (
    delete_debate_analysis,
    list_debate_analyses,
    save_debate_analysis,
)
from services.debate_analyzer import analyze_debate_argument
from services.full_debate_analyzer import (
    DEBATE_FORMATS,
    analyze_full_debate_round,
    segment_full_debate_transcript,
    segment_timestamped_audio_speeches,
)
from services.logging_utils import log_call
from services.speech_sessions import reslice_session_window
from services.speech_transcriber import (
    get_transcription_progress,
    transcribe_media_speech,
)
from services.youtube_ingestor import ingest_youtube_debate

debate_bp = Blueprint("debate", __name__, url_prefix="/api/debate")


@debate_bp.route("/analyze", methods=["POST"])
def api_analyze_argument():
    payload = request.get_json(silent=True) or {}
    motion = (payload.get("motion") or "").strip()
    argument = (payload.get("argument") or "").strip()
    desired_stance = (payload.get("desired_stance") or "auto").strip().lower()

    if not motion:
        return jsonify({"error": "Please enter a debate motion."}), 400
    if not argument:
        return jsonify({"error": "Please enter your argument to receive coaching feedback."}), 400

    analysis = analyze_debate_argument(
        motion=motion,
        argument=argument,
        desired_stance=desired_stance,
    )
    saved = save_debate_analysis(
        motion=motion,
        argument=argument,
        feedback=analysis,
        score=analysis["scores"]["overall"],
    )
    return jsonify({"id": saved["id"], "created_at": saved["created_at"], "analysis": analysis})


@debate_bp.route("/transcribe", methods=["POST"])
def api_transcribe_speech():
    if "audio" not in request.files:
        return jsonify({"error": "Please upload a .mp3, .mp4, or .wav file under form field 'audio'."}), 400

    audio_file = request.files["audio"]
    language = (request.form.get("language") or "en-US").strip()
    job_id = (request.form.get("job_id") or "").strip() or None
    media_bytes = audio_file.read()
    result = transcribe_media_speech(
        media_bytes,
        filename=audio_file.filename or "speech.wav",
        language=language,
        job_id=job_id,
    )
    if result.get("status") != "ok":
        return jsonify({"error": result.get("error", "Transcription failed.")}), 400
    return jsonify(result)


@debate_bp.route("/transcribe-progress/<job_id>", methods=["GET"])
def api_transcribe_progress(job_id: str):
    """Return live chunk-by-chunk transcription progress for a running STT or YouTube job."""
    return jsonify(get_transcription_progress(job_id))


@debate_bp.route("/youtube", methods=["POST"])
@log_call
def api_ingest_youtube():
    """Ingest a YouTube debate URL for either Single Speaker or Full Debate (AP/BP) mode."""
    payload = request.get_json(silent=True) or {}
    url = (payload.get("url") or "").strip()
    mode = (payload.get("mode") or "single").strip().lower()
    debate_format = (payload.get("format") or "BP").strip().upper()
    language = (payload.get("language") or "").strip() or None
    job_id = (payload.get("job_id") or "").strip() or None

    if not url:
        return jsonify({"error": "Please enter a YouTube video URL."}), 400
    if mode not in {"single", "full"}:
        mode = "single"

    result = ingest_youtube_debate(
        url=url,
        mode=mode,
        debate_format=debate_format,
        language=language,
        job_id=job_id,
    )
    if result.get("status") != "ok":
        return jsonify({"error": result.get("error", "YouTube ingestion failed.")}), 400
    return jsonify(result)


@debate_bp.route("/reslice", methods=["POST"])
@log_call
def api_reslice_speech():
    """Re-evaluate STT output and vocal delivery metrics for a user-edited start/end time window."""
    payload = request.get_json(silent=True) or {}
    session_id = (payload.get("session_id") or "").strip()
    start_time = payload.get("start_time")
    end_time = payload.get("end_time")
    rerun_stt = bool(payload.get("rerun_stt", False))
    language = (payload.get("language") or "").strip() or None
    slot_id = (payload.get("slot_id") or "").strip() or None

    if not session_id:
        return jsonify({"error": "No active audio/YouTube session found. Upload audio or load a YouTube link first."}), 400

    result = reslice_session_window(
        session_id=session_id,
        start_time=start_time,
        end_time=end_time,
        rerun_stt=rerun_stt,
        language=language,
    )
    if result.get("status") != "ok":
        return jsonify({"error": result.get("error", "Could not re-slice time window.")}), 400
    if slot_id:
        result["slot_id"] = slot_id
    return jsonify(result)


@debate_bp.route("/history", methods=["GET"])
def api_debate_history():
    limit = int(request.args.get("limit", 25))
    return jsonify({"analyses": list_debate_analyses(limit=max(1, min(limit, 100)))})


@debate_bp.route("/history/<int:analysis_id>", methods=["DELETE"])
def api_delete_analysis(analysis_id: int):
    deleted = delete_debate_analysis(analysis_id)
    if not deleted:
        return jsonify({"error": "Analysis entry not found."}), 404
    return jsonify({"deleted": True, "id": analysis_id})


# ---------------------------------------------------------------------------
# Full Debate Round Coach (AP & BP Formats)
# ---------------------------------------------------------------------------

@debate_bp.route("/formats", methods=["GET"])
def api_debate_formats():
    return jsonify({"formats": DEBATE_FORMATS})


@debate_bp.route("/full/segment", methods=["POST"])
def api_segment_full_debate():
    payload = request.get_json(silent=True) or {}
    transcript = (payload.get("transcript") or "").strip()
    debate_format = (payload.get("format") or "BP").strip().upper()
    speeches = segment_full_debate_transcript(transcript, debate_format=debate_format)
    return jsonify({"format": debate_format, "speeches": speeches})


@debate_bp.route("/full/transcribe", methods=["POST"])
def api_transcribe_full_debate():
    if "audio" not in request.files:
        return jsonify({"error": "Please upload an MP3, MP4, or WAV recording under field 'audio'."}), 400

    audio_file = request.files["audio"]
    debate_format = (request.form.get("format") or "BP").strip().upper()
    language = (request.form.get("language") or "en-US").strip()
    single_slot = (request.form.get("slot_id") or "").strip()
    job_id = (request.form.get("job_id") or "").strip() or None

    media_bytes = audio_file.read()
    max_sec = 480 if single_slot else 3900  # 8 min for single speech, 65 min for full round
    result = transcribe_media_speech(
        media_bytes,
        filename=audio_file.filename or "debate.mp4",
        language=language,
        max_seconds=max_sec,
        job_id=job_id,
    )
    if result.get("status") != "ok":
        return jsonify({"error": result.get("error", "Transcription failed.")}), 400

    if single_slot:
        return jsonify({**result, "slot_id": single_slot})

    speeches = segment_timestamped_audio_speeches(
        segments=result.get("segments") or [],
        total_duration_sec=float(result.get("duration_seconds") or 0.0),
        acoustic_pauses=result.get("acoustic_turn_pauses") or [],
        debate_format=debate_format,
        full_transcript=result.get("transcript") or "",
    )
    return jsonify({**result, "format": debate_format, "speeches": speeches})


@debate_bp.route("/full/analyze", methods=["POST"])
def api_analyze_full_debate():
    payload = request.get_json(silent=True) or {}
    motion = (payload.get("motion") or "").strip()
    debate_format = (payload.get("format") or "BP").strip().upper()
    target_speech_id = (payload.get("target_speech_id") or "").strip()
    speeches = payload.get("speeches") or []

    if not motion:
        return jsonify({"error": "Please enter the debate motion."}), 400
    if not target_speech_id:
        return jsonify({"error": "Please select which team and speaker you want analyzed."}), 400

    try:
        report = analyze_full_debate_round(
            motion=motion,
            debate_format=debate_format,
            target_speech_id=target_speech_id,
            speeches=speeches,
        )
    except ValueError as err:
        return jsonify({"error": str(err)}), 400

    target = report["target_speaker"]
    save_debate_analysis(
        motion=f"[{debate_format} • {target['team']} {target['speaker']}] {motion}",
        argument=report["core_analysis"]["argument"],
        feedback=report["core_analysis"],
        score=report["scores"]["overall"],
    )
    return jsonify({"status": "ok", "report": report})

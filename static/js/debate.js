/**
 * Tab 2: Debate Argument Analyzer Controller (Coach-Only Mode)
 */
window.DIH = window.DIH || {};

DIH.debate = {
  sessionId: null,
  lastDelivery: null,
  stt: {
    recognition: null,
    isRecording: false,
    startTime: null,
    elapsedSec: 0,
    timerInterval: null,
    standardSeconds: 420, // 7 minutes standard
    maxSeconds: 480,      // 8 minutes (includes 1-min overrun buffer)
  },

  init() {
    this.bindEvents();
    this.drawRadar({ relevance: 0, logic: 0, mechanisation: 0, evidence: 0, impact: 0 });
    this.loadHistory();
  },

  bindEvents() {
    const argInput = document.getElementById("debateArgumentInput");
    argInput.addEventListener("input", () => {
      const count = argInput.value.trim() ? argInput.value.trim().split(/\s+/).length : 0;
      document.getElementById("argWordCount").textContent = `${count} word${count === 1 ? "" : "s"}`;
      this.updateWpm();
    });

    document.querySelectorAll(".sample-motion-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.getElementById("debateMotionInput").value = btn.dataset.motion;
        document.getElementById("debateArgumentInput").value = btn.dataset.argument;
        document.getElementById("stancePropose").checked = true;
        argInput.dispatchEvent(new Event("input"));
      });
    });

    document.getElementById("btnAnalyzeArgument").addEventListener("click", () => this.analyze());
    document.getElementById("btnClearDebate").addEventListener("click", () => {
      this.stopLiveStt();
      document.getElementById("debateMotionInput").value = "";
      document.getElementById("debateArgumentInput").value = "";
      this.stt.elapsedSec = 0;
      this.updateTimerUi(0);
      argInput.dispatchEvent(new Event("input"));
    });
    document.getElementById("btnRefreshHistory").addEventListener("click", () => this.loadHistory());

    // Mode switcher: Single Speaker vs Full Debate (AP/BP)
    document.querySelectorAll("input[name='debateAnalyzerMode']").forEach((radio) => {
      radio.addEventListener("change", (e) => {
        const isFull = e.target.value === "full";
        document.getElementById("debateModeSingle").classList.toggle("d-none", isFull);
        document.getElementById("debateModeFull").classList.toggle("d-none", !isFull);
        if (isFull) this.stopLiveStt();
      });
    });

    // Google AI Speech-to-Text (Live 8-min mic + MP3/MP4/WAV upload + YouTube + Editable Times)
    document.getElementById("btnStartSpeech").addEventListener("click", () => this.startLiveStt());
    document.getElementById("btnStopSpeech").addEventListener("click", () => this.stopLiveStt());
    document.getElementById("uploadSpeechMedia").addEventListener("change", (e) => this.handleMediaUpload(e));
    document.getElementById("btnLoadSingleYoutube").addEventListener("click", () => this.handleYoutubeLoad());
    document.getElementById("btnResliceSingle").addEventListener("click", () => this.handleResliceSingle());
  },

  getSelectedStance() {
    const checked = document.querySelector("input[name='debateStance']:checked");
    return checked ? checked.value : "auto";
  },

  formatClock(sec) {
    const s = Math.max(0, Math.floor(sec));
    const mm = String(Math.floor(s / 60)).padStart(2, "0");
    const ss = String(s % 60).padStart(2, "0");
    return `${mm}:${ss}`;
  },

  updateTimerUi(sec) {
    document.getElementById("speechTimerBadge").textContent = `${this.formatClock(sec)} / 08:00`;
    const pct = Math.min(100, (sec / this.stt.maxSeconds) * 100);
    const bar = document.getElementById("speechTimerBar");
    bar.style.width = `${pct}%`;
    bar.className = sec > this.stt.standardSeconds ? "progress-bar bg-warning" : "progress-bar bg-danger";
    this.updateWpm();
  },

  updateWpm() {
    const text = document.getElementById("debateArgumentInput").value.trim();
    const words = text ? text.split(/\s+/).length : 0;
    const sec = this.stt.elapsedSec;
    const wpm = sec >= 5 && words > 0 ? Math.round(words / (sec / 60)) : 0;
    document.getElementById("speechWpmBadge").textContent = `${wpm} WPM`;
  },

  startLiveStt() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      DIH.toast(
        "Live Google STT requires Chrome or Edge. You can still upload a .WAV recording (up to 7 min) using the 'Upload .WAV' button.",
        "warning"
      );
      return;
    }

    if (this.stt.isRecording) return;

    const recognition = new SpeechRecognition();
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.lang = "en-US";

    const argInput = document.getElementById("debateArgumentInput");
    const interimEl = document.getElementById("speechInterimPreview");

    recognition.onresult = (event) => {
      let interim = "";
      let finalChunk = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const transcript = event.results[i][0].transcript;
        if (event.results[i].isFinal) {
          finalChunk += transcript.trim() + " ";
        } else {
          interim += transcript;
        }
      }
      if (finalChunk) {
        argInput.value = (argInput.value.trim() ? argInput.value.trim() + " " : "") + finalChunk.trim();
        argInput.dispatchEvent(new Event("input"));
      }
      if (interim) {
        interimEl.classList.remove("d-none");
        interimEl.textContent = `Listening: "${interim}"`;
      } else {
        interimEl.classList.add("d-none");
      }
    };

    recognition.onerror = (ev) => {
      if (ev.error === "not-allowed") {
        DIH.toast("Microphone permission denied. Allow microphone access in your browser.", "danger");
        this.stopLiveStt();
      }
    };

    // Auto-restart on browser silence timeout so debaters can speak continuously up to 7:00
    recognition.onend = () => {
      if (this.stt.isRecording && this.stt.elapsedSec < this.stt.maxSeconds) {
        try {
          recognition.start();
        } catch (_) {
          this.stopLiveStt();
        }
      }
    };

    this.stt.recognition = recognition;
    this.stt.isRecording = true;
    this.stt.startTime = Date.now() - this.stt.elapsedSec * 1000;

    document.getElementById("btnStartSpeech").classList.add("d-none");
    const stopBtn = document.getElementById("btnStopSpeech");
    stopBtn.classList.remove("d-none");
    stopBtn.classList.add("stt-recording", "btn-danger");
    stopBtn.classList.remove("btn-outline-secondary");

    this.stt.timerInterval = setInterval(() => {
      const elapsed = Math.floor((Date.now() - this.stt.startTime) / 1000);
      this.stt.elapsedSec = elapsed;
      this.updateTimerUi(elapsed);
      if (elapsed >= this.stt.maxSeconds) {
        DIH.toast("Reached 8:00 maximum limit (7 min + 1 min buffer) — recording stopped automatically.", "info");
        this.stopLiveStt();
      }
    }, 500);

    try {
      recognition.start();
      DIH.toast("Google Speech-to-Text started (up to 8:00 including 1-min overrun buffer).", "success");
    } catch (err) {
      DIH.toast(`Could not start microphone: ${err.message}`, "danger");
      this.stopLiveStt();
    }
  },

  stopLiveStt() {
    this.stt.isRecording = false;
    if (this.stt.timerInterval) {
      clearInterval(this.stt.timerInterval);
      this.stt.timerInterval = null;
    }
    if (this.stt.recognition) {
      try {
        this.stt.recognition.stop();
      } catch (_) {}
      this.stt.recognition = null;
    }
    document.getElementById("btnStartSpeech").classList.remove("d-none");
    const stopBtn = document.getElementById("btnStopSpeech");
    stopBtn.classList.add("d-none");
    stopBtn.classList.remove("stt-recording");
    document.getElementById("speechInterimPreview").classList.add("d-none");
  },

  /**
   * Browser-side MP3/MP4/M4A/WEBM -> 16kHz Mono WAV extractor using WebAudio API.
   * Allows MP3/MP4 speech analysis even if ffmpeg is not installed locally.
   */
  async decodeMediaToWavBlob(file, maxAllowedSec = null) {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return null;
    const limitSec = maxAllowedSec || this.stt.maxSeconds;

    const arrayBuf = await file.arrayBuffer();
    const audioCtx = new AudioCtx();
    try {
      const decoded = await audioCtx.decodeAudioData(arrayBuf.slice(0));
      if (decoded.duration > limitSec + 10) {
        const limitLabel = this.formatClock(limitSec);
        throw new Error(
          `Recording is ${this.formatClock(decoded.duration)}, exceeding the ${limitLabel} limit.`
        );
      }

      // Downmix to mono & resample to 16kHz for compact, fast Google STT upload
      const targetRate = 16000;
      const offlineLen = Math.ceil(decoded.duration * targetRate);
      const offline = new OfflineAudioContext(1, offlineLen, targetRate);
      const src = offline.createBufferSource();
      src.buffer = decoded;
      src.connect(offline.destination);
      src.start(0);
      const rendered = await offline.startRendering();
      const samples = rendered.getChannelData(0);

      // Encode 16-bit PCM WAV
      const buffer = new ArrayBuffer(44 + samples.length * 2);
      const view = new DataView(buffer);
      const writeStr = (offset, str) => {
        for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i));
      };
      writeStr(0, "RIFF");
      view.setUint32(4, 36 + samples.length * 2, true);
      writeStr(8, "WAVE");
      writeStr(12, "fmt ");
      view.setUint32(16, 16, true);
      view.setUint16(20, 1, true);
      view.setUint16(22, 1, true);
      view.setUint32(24, targetRate, true);
      view.setUint32(28, targetRate * 2, true);
      view.setUint16(32, 2, true);
      view.setUint16(34, 16, true);
      writeStr(36, "data");
      view.setUint32(40, samples.length * 2, true);

      let offset = 44;
      for (let i = 0; i < samples.length; i++) {
        const s = Math.max(-1, Math.min(1, samples[i]));
        view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
        offset += 2;
      }
      return new Blob([buffer], { type: "audio/wav" });
    } finally {
      audioCtx.close().catch(() => {});
    }
  },

  setSingleUploadProgress(visible, pct = 0, label = "") {
    const wrap = document.getElementById("singleUploadProgressWrap");
    if (!wrap) return;
    wrap.classList.toggle("d-none", !visible);
    if (visible) {
      document.getElementById("singleUploadPct").textContent = `${pct}%`;
      document.getElementById("singleUploadBar").style.width = `${pct}%`;
      if (label) document.getElementById("singleUploadStatus").textContent = label;
    }
  },

  async handleMediaUpload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    this.setSingleUploadProgress(true, 8, `Preparing "${file.name}"...`);

    const jobId = `single_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    try {
      let uploadBlob = file;
      let uploadName = file.name;

      // Try browser-side audio extraction for MP3/MP4/M4A/WEBM first
      if (!file.name.toLowerCase().endsWith(".wav")) {
        this.setSingleUploadProgress(true, 16, "Extracting 16kHz audio track in browser...");
        try {
          const wavBlob = await this.decodeMediaToWavBlob(file, this.stt.maxSeconds);
          if (wavBlob) {
            uploadBlob = wavBlob;
            uploadName = file.name.replace(/\.[^.]+$/, "") + ".wav";
          }
        } catch (decodeErr) {
          if (decodeErr.message && decodeErr.message.includes("exceeding the")) {
            throw decodeErr;
          }
          // Fall back to sending raw MP3/MP4 to server-side ffmpeg extractor
        }
      }

      const formData = new FormData();
      formData.append("audio", uploadBlob, uploadName);
      formData.append("language", "en-US");
      formData.append("job_id", jobId);

      const data = await DIH.uploadWithProgress(
        "/api/debate/transcribe",
        formData,
        (pct, msg) => this.setSingleUploadProgress(true, pct, msg),
        `/api/debate/transcribe-progress/${jobId}`
      );

      const argInput = document.getElementById("debateArgumentInput");
      argInput.value = data.transcript || "";
      this.stt.elapsedSec = data.duration_seconds || 0;
      this.updateTimerUi(this.stt.elapsedSec);
      argInput.dispatchEvent(new Event("input"));

      this.applySessionAndDelivery(data);

      const overrunNote = data.in_overrun_buffer ? " (in 7:00–8:00 overrun buffer)" : "";
      DIH.toast(
        `Transcribed ${data.word_count} words (${this.formatClock(data.duration_seconds)}${overrunNote}, ${data.wpm} WPM).`,
        "success"
      );
      setTimeout(() => this.setSingleUploadProgress(false), 1600);
    } catch (err) {
      DIH.toast(err.message, "danger");
      this.setSingleUploadProgress(false);
    } finally {
      e.target.value = "";
    }
  },

  applySessionAndDelivery(data) {
    if (data.session_id) {
      this.sessionId = data.session_id;
      const wrap = document.getElementById("singleTimeRangeWrap");
      if (wrap) wrap.classList.remove("d-none");
      document.getElementById("singleStartTime").value = data.start_formatted || "00:00";
      document.getElementById("singleEndTime").value = data.end_formatted || this.formatClock(data.duration_seconds || 0);
    }
    if (data.detected_motion && !document.getElementById("debateMotionInput").value.trim()) {
      document.getElementById("debateMotionInput").value = data.detected_motion;
    }
    if (data.delivery) {
      this.lastDelivery = data.delivery;
      this.renderDeliveryBox(data.delivery);
    }
  },

  renderDeliveryBox(d) {
    const box = document.getElementById("singleDeliveryBox");
    if (!box || !d) return;
    box.classList.remove("d-none");
    const ac = d.acoustics || {};
    const tip = (d.coaching || [])[0] || "";
    box.innerHTML = `
      <div class="d-flex flex-wrap justify-content-between align-items-center gap-1 mb-1">
        <span class="fw-semibold text-dark"><i class="bi bi-soundwave me-1 text-primary"></i>Audio Delivery Analysis</span>
        <span class="badge text-bg-primary">Delivery: ${d.delivery_score}/10</span>
      </div>
      <div class="d-flex flex-wrap gap-2 text-muted mb-1" style="font-size: 0.74rem;">
        <span><strong>Pace:</strong> ${d.wpm} WPM (${DIH.escapeHtml(d.pace_label)})</span>
        <span><strong>Fillers:</strong> ${d.filler_count} (${d.filler_per_100_words}/100w)</span>
        <span><strong>Signposts:</strong> ${d.signpost_count}</span>
        ${ac.has_acoustic_data ? `<span><strong>Dynamics:</strong> ${DIH.escapeHtml(ac.dynamic_range_label)}</span>` : ""}
      </div>
      ${tip ? `<div class="text-secondary" style="font-size: 0.75rem;"><i class="bi bi-lightbulb me-1 text-warning"></i>${DIH.escapeHtml(tip)}</div>` : ""}
    `;
  },

  async handleYoutubeLoad() {
    const url = document.getElementById("singleYoutubeUrl").value.trim();
    if (!url) {
      DIH.toast("Please paste a YouTube URL first.", "warning");
      return;
    }
    const jobId = `yt_single_${Date.now()}`;
    this.setSingleUploadProgress(true, 15, "Fetching YouTube metadata & captions...");
    let pollTimer = setInterval(async () => {
      try {
        const p = await DIH.api(`/api/debate/transcribe-progress/${jobId}`);
        if (p && p.total > 0) this.setSingleUploadProgress(true, Math.min(96, p.percent), p.stage);
      } catch (_) {}
    }, 650);

    try {
      const data = await DIH.api("/api/debate/youtube", {
        method: "POST",
        body: JSON.stringify({ url, mode: "single", job_id: jobId }),
      });
      const argInput = document.getElementById("debateArgumentInput");
      argInput.value = data.transcript || "";
      this.stt.elapsedSec = data.duration_seconds || 0;
      this.updateTimerUi(this.stt.elapsedSec);
      argInput.dispatchEvent(new Event("input"));
      this.applySessionAndDelivery(data);

      this.setSingleUploadProgress(true, 100, "YouTube speech loaded!");
      DIH.toast(
        `Loaded "${data.title}" (${data.word_count} words via ${data.transcript_source === "youtube_captions" ? "YouTube captions" : "Google STT"}). Edit Speech Window times if you want to trim.`,
        "success"
      );
      setTimeout(() => this.setSingleUploadProgress(false), 1600);
    } catch (err) {
      DIH.toast(err.message, "danger");
      this.setSingleUploadProgress(false);
    } finally {
      clearInterval(pollTimer);
    }
  },

  async handleResliceSingle() {
    if (!this.sessionId) {
      DIH.toast("Upload an audio/video file or load a YouTube link first.", "warning");
      return;
    }
    const startTime = document.getElementById("singleStartTime").value.trim();
    const endTime = document.getElementById("singleEndTime").value.trim();
    const rerunStt = document.getElementById("singleRerunSttCheck").checked;
    const btn = document.getElementById("btnResliceSingle");
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner-border spinner-border-sm"></span>';

    try {
      const data = await DIH.api("/api/debate/reslice", {
        method: "POST",
        body: JSON.stringify({
          session_id: this.sessionId,
          start_time: startTime,
          end_time: endTime,
          rerun_stt: rerunStt,
        }),
      });
      const argInput = document.getElementById("debateArgumentInput");
      argInput.value = data.transcript || "";
      this.stt.elapsedSec = data.duration_seconds || 0;
      this.updateTimerUi(this.stt.elapsedSec);
      argInput.dispatchEvent(new Event("input"));
      this.applySessionAndDelivery(data);
      DIH.toast(`Re-evaluated STT for ${data.time_range} (${data.word_count} words, ${data.wpm} WPM).`, "success");
    } catch (err) {
      DIH.toast(err.message, "danger");
    } finally {
      btn.disabled = false;
      btn.innerHTML = '<i class="bi bi-scissors me-1"></i>Re-evaluate STT';
    }
  },

  async analyze() {
    const motion = document.getElementById("debateMotionInput").value.trim();
    const argument = document.getElementById("debateArgumentInput").value.trim();
    const desired_stance = this.getSelectedStance();

    if (!motion || !argument) {
      DIH.toast("Please enter both a debate motion and your argument.", "warning");
      return;
    }

    const btn = document.getElementById("btnAnalyzeArgument");
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Analyzing...';

    try {
      const data = await DIH.api("/api/debate/analyze", {
        method: "POST",
        body: JSON.stringify({ motion, argument, desired_stance }),
      });
      this.renderAnalysis(data.analysis);
      this.loadHistory();
      DIH.toast("Argument coaching analysis complete.", "success");
    } catch (err) {
      DIH.toast(err.message, "danger");
    } finally {
      btn.disabled = false;
      btn.innerHTML = '<i class="bi bi-cpu me-1"></i>Analyze Argument';
    }
  },

  renderAnalysis(a) {
    if (!a) return;
    const panel = document.getElementById("debateFeedbackPanel");
    const stanceBadge = document.getElementById("feedbackStanceBadge");
    const desiredLabel = a.link_to_motion?.desired_stance_label;
    const stanceMatch = a.link_to_motion?.stance_match !== false;
    stanceBadge.textContent = desiredLabel && desiredLabel !== "Auto-Detect"
      ? `${desiredLabel} ${stanceMatch ? "✓" : "⚠ Mismatch"}`
      : (a.link_to_motion?.stance || "Evaluated");
    stanceBadge.className = stanceMatch
      ? "badge text-bg-light border text-dark"
      : "badge text-bg-danger";

    const evStatus = a.evidence_evaluation?.status || "missing";
    const evClass =
      evStatus === "supported"
        ? "evidence-supported"
        : evStatus === "weak"
        ? "evidence-weak"
        : "evidence-missing";

    const missingLinksHtml = (a.link_to_motion?.missing_links || []).length
      ? `<ul class="ps-3 mb-0 mt-1 small text-danger">${a.link_to_motion.missing_links
          .map((m) => `<li>${DIH.escapeHtml(m)}</li>`)
          .join("")}</ul>`
      : '<div class="small text-success mt-1">No major missing links detected.</div>';

    const claimCoachHtml = (a.claim_quality?.coaching || [])
      .map((c) => `<li>${DIH.escapeHtml(c)}</li>`)
      .join("");

    const evCoachHtml = (a.evidence_evaluation?.coaching || [])
      .map((c) => `<li>${DIH.escapeHtml(c)}</li>`)
      .join("");

    const logicIssues = a.logical_structure?.issues || [];
    const logicIssuesHtml = logicIssues.length
      ? logicIssues
          .map(
            (i) => `
            <div class="alert alert-warning py-1 px-2 mb-1 small">
              <strong>${DIH.escapeHtml(i.type)}:</strong> ${DIH.escapeHtml(i.explanation)}
            </div>`
          )
          .join("")
      : '<div class="small text-success mb-1">No major structural fallacies flagged.</div>';

    const logicCoachHtml = (a.logical_structure?.coaching || [])
      .map((c) => `<li>${DIH.escapeHtml(c)}</li>`)
      .join("");

    const stakeholders = a.impact_analysis?.stakeholders_identified || [];
    const stakeholderChips = stakeholders.length
      ? stakeholders.map((s) => `<span class="tag-chip">${DIH.escapeHtml(s)}</span>`).join("")
      : '<span class="small text-muted">None explicitly named yet</span>';

    const impactCoachHtml = (a.impact_analysis?.coaching || [])
      .map((c) => `<li>${DIH.escapeHtml(c)}</li>`)
      .join("");

    const poi = a.poi_analysis || { detected: false, accepted_count: 0, declined_count: 0, events: [], coaching: [] };
    const poiEventsHtml = (poi.events || [])
      .map(
        (ev) => `
        <div class="small mb-1">
          <span class="badge ${ev.type.includes("Accepted") ? "text-bg-success" : "text-bg-secondary"} me-1">${DIH.escapeHtml(ev.type)}</span>
          <span class="text-muted">"${DIH.escapeHtml(ev.excerpt)}"</span>
        </div>`
      )
      .join("");
    const poiCoachHtml = (poi.coaching || [])
      .map((c) => `<li>${DIH.escapeHtml(c)}</li>`)
      .join("");

    // Deep Dissection: Main Arguments & Rebuttals
    const breakdown = a.argument_breakdown || { main_arguments: [], rebuttals: [], balance_summary: "" };
    const mainArgsHtml = (breakdown.main_arguments || []).length
      ? breakdown.main_arguments
          .map(
            (ma) => `
            <div class="intel-item mb-2">
              <div class="d-flex justify-content-between align-items-center flex-wrap gap-1 mb-1">
                <strong class="small text-primary">Argument ${ma.index}</strong>
                <span class="badge ${ma.missing_layers?.length ? "text-bg-warning" : "text-bg-success"}">${DIH.escapeHtml(ma.status)}</span>
              </div>
              <div class="small fw-semibold mb-1">"${DIH.escapeHtml(ma.core_claim)}"</div>
              <div class="mb-1">
                ${(ma.layers_present || []).map((l) => `<span class="badge text-bg-light border text-success me-1">✓ ${DIH.escapeHtml(l)}</span>`).join("")}
                ${(ma.missing_layers || []).map((l) => `<span class="badge text-bg-light border text-danger me-1">✗ ${DIH.escapeHtml(l)}</span>`).join("")}
              </div>
              <div class="small text-secondary">${DIH.escapeHtml(ma.coaching)}</div>
            </div>`
          )
          .join("")
      : '<div class="small text-muted mb-2">No standalone constructive blocks detected yet.</div>';

    const rebuttalsHtml = (breakdown.rebuttals || []).length
      ? breakdown.rebuttals
          .map(
            (rb) => `
            <div class="intel-item mb-2">
              <div class="d-flex justify-content-between align-items-center flex-wrap gap-1 mb-1">
                <span class="badge text-bg-dark">Rebuttal ${rb.index}: ${DIH.escapeHtml(rb.tactic)}</span>
                <span class="small text-muted">${rb.has_weighing ? "✓ Weighed" : "⚠ Unweighed"}</span>
              </div>
              <div class="small mb-1"><strong>Target:</strong> ${DIH.escapeHtml(rb.target)}</div>
              <div class="small text-muted fst-italic mb-1">"${DIH.escapeHtml(rb.verbatim_excerpt)}"</div>
              <div class="small text-secondary">${DIH.escapeHtml(rb.coaching)}</div>
            </div>`
          )
          .join("")
      : '<div class="small text-muted">No explicit rebuttal blocks signposted in this speech.</div>';

    // Deep Mechanisation Analysis
    const mech = a.mechanisation || { score: 0, tier: "—", dimensions: [], unmechanised_assertions: [], coaching: [] };
    const mechDimsHtml = (mech.dimensions || [])
      .map(
        (d) => `
        <div class="small mb-1 pb-1 border-bottom">
          <div class="d-flex justify-content-between align-items-center">
            <span class="fw-medium">${d.present ? "✅" : "⚠"} ${DIH.escapeHtml(d.name)}</span>
            <span class="text-muted" style="font-size: 0.72rem;">${d.signal_count} cue(s)</span>
          </div>
          ${d.present && d.example_quote ? `<div class="text-muted fst-italic" style="font-size: 0.75rem;">"${DIH.escapeHtml(d.example_quote)}"</div>` : ""}
          ${!d.present && d.coaching_tip ? `<div class="text-secondary" style="font-size: 0.75rem;">${DIH.escapeHtml(d.coaching_tip)}</div>` : ""}
        </div>`
      )
      .join("");

    const unmechHtml = (mech.unmechanised_assertions || []).length
      ? `<div class="mt-2"><div class="small fw-semibold text-danger mb-1">Unmechanised Assertions Flagged:</div>` +
        mech.unmechanised_assertions
          .map(
            (u) => `
            <div class="alert alert-warning py-1 px-2 mb-1 small">
              <div class="fst-italic">"${DIH.escapeHtml(u.sentence)}"</div>
              <div class="text-dark mt-1"><strong>Coach:</strong> ${DIH.escapeHtml(u.diagnostic_question)}</div>
            </div>`
          )
          .join("") +
        `</div>`
      : "";

    // Deep Evidence Profile
    const evProfile = a.evidence_evaluation?.profile || { items: [], argument_coverage: [] };
    const evItemsHtml = (evProfile.items || []).length
      ? evProfile.items
          .map(
            (it) => `
            <div class="intel-item mb-1 py-1 px-2">
              <div class="d-flex justify-content-between align-items-center flex-wrap gap-1">
                <span class="small fw-semibold text-primary">${DIH.escapeHtml((it.types || []).join(" + "))}</span>
                <span class="badge ${it.integrated_with_warrant ? "text-bg-success" : "text-bg-warning"}">${DIH.escapeHtml(it.integration_label)}</span>
              </div>
              <div class="small text-muted fst-italic">"${DIH.escapeHtml(it.sentence)}"</div>
              ${!it.integrated_with_warrant ? `<div class="small text-secondary">${DIH.escapeHtml(it.coaching)}</div>` : ""}
            </div>`
          )
          .join("")
      : "";

    const evCovHtml = (evProfile.argument_coverage || []).length
      ? `<div class="small fw-semibold mt-2 mb-1">Evidence Coverage per Main Argument:</div>` +
        evProfile.argument_coverage
          .map(
            (cov) => `
            <div class="d-flex justify-content-between align-items-center small py-1 border-top">
              <span class="text-truncate pe-2"><strong>Arg ${cov.argument_index}:</strong> ${DIH.escapeHtml(cov.core_claim)}</span>
              <span class="flex-shrink-0">${DIH.escapeHtml(cov.badge)}</span>
            </div>`
          )
          .join("")
      : "";

    panel.innerHTML = `
      <div class="feedback-block">
        <div class="feedback-block-title">
          <span>1. Link to Motion</span>
          <span class="badge text-bg-light border text-dark">Alignment: ${DIH.escapeHtml(a.link_to_motion?.alignment || "—")}</span>
        </div>
        <div class="small mb-1">${DIH.escapeHtml(a.link_to_motion?.summary || "")}</div>
        ${missingLinksHtml}
      </div>

      <div class="feedback-block">
        <div class="feedback-block-title">
          <span>2. Main Arguments &amp; Rebuttals Identified</span>
          <span class="badge text-bg-light border text-dark">
            ${breakdown.argument_count || 0} Arg(s) &bull; ${breakdown.rebuttal_count || 0} Rebuttal(s)
          </span>
        </div>
        <div class="small text-muted mb-2">${DIH.escapeHtml(breakdown.balance_summary || "")}</div>
        <div class="small fw-bold text-uppercase text-muted mb-1" style="font-size: 0.72rem;">Constructive Arguments</div>
        ${mainArgsHtml}
        <div class="small fw-bold text-uppercase text-muted mt-2 mb-1" style="font-size: 0.72rem;">Rebuttals &amp; Counter-Moves</div>
        ${rebuttalsHtml}
      </div>

      <div class="feedback-block">
        <div class="feedback-block-title">
          <span>3. Mechanisation &amp; Causal Depth</span>
          <span class="badge text-bg-primary">${mech.score || "—"}/10 &bull; ${DIH.escapeHtml(mech.tier || "")}</span>
        </div>
        ${mechDimsHtml}
        ${unmechHtml}
      </div>

      <div class="feedback-block">
        <div class="feedback-block-title">
          <span>4. Evidence &amp; Substantiation Profile</span>
          <span class="evidence-badge ${evClass}">${DIH.escapeHtml(a.evidence_evaluation?.badge || "❌ Evidence missing")}</span>
        </div>
        <div class="small mb-2">${DIH.escapeHtml(a.evidence_evaluation?.summary || "")}</div>
        ${evItemsHtml}
        ${evCovHtml}
        <ul class="ps-3 mb-0 mt-2 small text-secondary">${evCoachHtml}</ul>
      </div>

      <div class="feedback-block">
        <div class="feedback-block-title">
          <span>5. Claim Quality &amp; Logical Structure</span>
          <span class="small text-muted">${logicIssues.length} fallacy flag(s)</span>
        </div>
        <div class="small mb-1"><strong>Clarity:</strong> ${DIH.escapeHtml(a.claim_quality?.clarity || "")} &bull; <strong>Specificity:</strong> ${DIH.escapeHtml(a.claim_quality?.specificity || "")}</div>
        ${logicIssuesHtml}
        <ul class="ps-3 mb-0 mt-1 small text-secondary">${claimCoachHtml}${logicCoachHtml}</ul>
      </div>

      <div class="feedback-block">
        <div class="feedback-block-title">
          <span>6. Impact Analysis</span>
          <span class="small text-muted">
            Chain: ${a.impact_analysis?.impact_chain_complete ? "Complete" : "Incomplete"}
          </span>
        </div>
        <div class="small mb-1"><strong>Stakeholders Identified:</strong> ${stakeholderChips}</div>
        <ul class="ps-3 mb-0 small text-secondary">${impactCoachHtml}</ul>
      </div>

      <div class="feedback-block mb-0">
        <div class="feedback-block-title">
          <span>7. Point of Information (POI) Handling</span>
          <span class="small text-muted">
            ${poi.detected ? `Accepted: ${poi.accepted_count} • Declined: ${poi.declined_count}` : "No POIs detected"}
          </span>
        </div>
        ${poiEventsHtml}
        <ul class="ps-3 mb-0 small text-secondary">${poiCoachHtml}</ul>
      </div>
    `;

    // Update Scoring Dashboard
    const scores = a.scores || { relevance: 0, logic: 0, mechanisation: 0, evidence: 0, impact: 0, overall: 0 };
    this.updateScoreBar("Relevance", scores.relevance);
    this.updateScoreBar("Logic", scores.logic);
    this.updateScoreBar("Mechanisation", scores.mechanisation ?? scores.logic);
    this.updateScoreBar("Evidence", scores.evidence);
    this.updateScoreBar("Impact", scores.impact);
    document.getElementById("overallScoreDisplay").textContent = `Overall: ${scores.overall} / 10`;
    this.drawRadar(scores);
  },

  updateScoreBar(name, val) {
    const clamped = Math.max(0, Math.min(10, Number(val) || 0));
    document.getElementById(`scoreVal${name}`).textContent = `${clamped} / 10`;
    document.getElementById(`scoreBar${name}`).style.width = `${clamped * 10}%`;
  },

  drawRadar(scores) {
    const canvas = document.getElementById("scoreRadarCanvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    const cx = w / 2;
    const cy = h / 2 + 4;
    const radius = 72;

    ctx.clearRect(0, 0, w, h);

    const axes = [
      { label: "Relevance", value: scores.relevance || 0 },
      { label: "Logic", value: scores.logic || 0 },
      { label: "Mech", value: scores.mechanisation ?? scores.logic ?? 0 },
      { label: "Evidence", value: scores.evidence || 0 },
      { label: "Impact", value: scores.impact || 0 },
    ].map((ax, idx, arr) => ({
      ...ax,
      angle: -Math.PI / 2 + (idx * 2 * Math.PI) / arr.length,
    }));

    // Concentric guide rings
    ctx.strokeStyle = "#cbd5e1";
    ctx.lineWidth = 1;
    [0.25, 0.5, 0.75, 1.0].forEach((scale) => {
      ctx.beginPath();
      axes.forEach((ax, i) => {
        const x = cx + Math.cos(ax.angle) * radius * scale;
        const y = cy + Math.sin(ax.angle) * radius * scale;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.closePath();
      ctx.stroke();
    });

    // Axis lines + labels
    ctx.fillStyle = "#334155";
    ctx.font = "600 11px sans-serif";
    ctx.textAlign = "center";
    axes.forEach((ax) => {
      const x = cx + Math.cos(ax.angle) * radius;
      const y = cy + Math.sin(ax.angle) * radius;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(x, y);
      ctx.stroke();

      const lx = cx + Math.cos(ax.angle) * (radius + 20);
      const ly = cy + Math.sin(ax.angle) * (radius + 14) + 4;
      ctx.fillText(ax.label, lx, ly);
    });

    // Data polygon
    ctx.beginPath();
    axes.forEach((ax, i) => {
      const r = (Math.max(0, Math.min(10, ax.value)) / 10) * radius;
      const x = cx + Math.cos(ax.angle) * r;
      const y = cy + Math.sin(ax.angle) * r;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.closePath();
    ctx.fillStyle = "rgba(37, 99, 235, 0.22)";
    ctx.fill();
    ctx.strokeStyle = "#2563eb";
    ctx.lineWidth = 2;
    ctx.stroke();
  },

  async loadHistory() {
    const listEl = document.getElementById("debateHistoryList");
    try {
      const data = await DIH.api("/api/debate/history");
      const items = data.analyses || [];
      if (!items.length) {
        listEl.innerHTML = '<div class="text-muted small">No saved analyses yet.</div>';
        return;
      }

      listEl.innerHTML = items
        .map(
          (item) => `
          <div class="history-item" data-id="${item.id}">
            <div class="d-flex justify-content-between align-items-start gap-2">
              <div class="small fw-semibold text-truncate" title="${DIH.escapeHtml(item.motion)}">
                ${DIH.escapeHtml(item.motion)}
              </div>
              <span class="badge text-bg-primary flex-shrink-0">${item.score}/10</span>
            </div>
            <div class="small text-muted text-truncate mt-1">${DIH.escapeHtml(item.argument)}</div>
            <div class="d-flex justify-content-between align-items-center mt-1">
              <small class="text-muted">${DIH.escapeHtml((item.created_at || "").slice(0, 10))}</small>
              <button class="btn btn-link btn-xs text-danger p-0 btn-del-history" data-id="${item.id}">Delete</button>
            </div>
          </div>`
        )
        .join("");

      listEl.querySelectorAll(".history-item").forEach((el) => {
        el.addEventListener("click", (e) => {
          if (e.target.closest(".btn-del-history")) return;
          const found = items.find((i) => i.id === Number(el.dataset.id));
          if (found) {
            document.getElementById("debateMotionInput").value = found.motion;
            document.getElementById("debateArgumentInput").value = found.argument;
            document.getElementById("debateArgumentInput").dispatchEvent(new Event("input"));
            this.renderAnalysis(found.feedback);
          }
        });
      });

      listEl.querySelectorAll(".btn-del-history").forEach((btn) => {
        btn.addEventListener("click", async (e) => {
          e.stopPropagation();
          try {
            await DIH.api(`/api/debate/history/${btn.dataset.id}`, { method: "DELETE" });
            this.loadHistory();
          } catch (err) {
            DIH.toast(err.message, "danger");
          }
        });
      });
    } catch (err) {
      listEl.innerHTML = `<div class="text-danger small">${DIH.escapeHtml(err.message)}</div>`;
    }
  },
};

/**
 * Full Debate Coach Controller (AP & BP Formats)
 * - Upload full debate MP3/MP4/WAV or paste transcript
 * - Select AP or BP format, Team, and Speaker (e.g. Closing Government, Speaker 2)
 * - Compare how the selected speaker opposed opposing teams' arguments
 */
window.DIH = window.DIH || {};

DIH.fullDebate = {
  formats: {},
  currentFormat: "BP",
  speeches: [],
  sessionId: null,

  async init() {
    try {
      const data = await DIH.api("/api/debate/formats");
      this.formats = data.formats || {};
    } catch (_) {
      return;
    }
    this.bindEvents();
    this.setFormat("BP");
  },

  bindEvents() {
    document.querySelectorAll("input[name='fullDebateFormat']").forEach((radio) => {
      radio.addEventListener("change", (e) => this.setFormat(e.target.value));
    });

    document.getElementById("fullDebateTeam").addEventListener("change", () => {
      this.populateSpeakers();
      this.renderSlots();
    });

    document.getElementById("fullDebateSpeaker").addEventListener("change", () => {
      this.updateSelectedRoleSummary();
      this.renderSlots();
    });

    document.getElementById("btnAutoSegmentTranscript").addEventListener("click", () => this.autoSegment());
    document.getElementById("btnAnalyzeFullDebate").addEventListener("click", () => this.analyzeRound());
    document.getElementById("uploadFullDebateMedia").addEventListener("change", (e) => this.handleFullMediaUpload(e));
    document.getElementById("btnLoadFullYoutube").addEventListener("click", () => this.handleFullYoutubeLoad());
    document.getElementById("btnResliceAllSlots").addEventListener("click", () => this.resliceAllSlots());
    document.getElementById("btnLoadSampleFullDebate").addEventListener("click", () => this.loadSampleBpRound());
  },

  setFormat(fmt) {
    this.currentFormat = fmt;
    const slots = this.formats[fmt]?.speaking_order || [];
    this.speeches = slots.map((s) => ({ ...s, text: "" }));

    const teams = [...new Set(slots.map((s) => s.team))];
    const teamSelect = document.getElementById("fullDebateTeam");
    teamSelect.innerHTML = teams
      .map((t) => `<option value="${DIH.escapeHtml(t)}">${DIH.escapeHtml(t)}</option>`)
      .join("");

    // Default to Closing Government for BP so users immediately see the requested example
    if (fmt === "BP" && teams.includes("Closing Government")) {
      teamSelect.value = "Closing Government";
    }
    this.populateSpeakers();
    this.renderSlots();
  },

  populateSpeakers() {
    const team = document.getElementById("fullDebateTeam").value;
    const slots = (this.formats[this.currentFormat]?.speaking_order || []).filter((s) => s.team === team);
    const spkSelect = document.getElementById("fullDebateSpeaker");
    spkSelect.innerHTML = slots
      .map(
        (s) =>
          `<option value="${DIH.escapeHtml(s.id)}">${DIH.escapeHtml(s.speaker)} (${DIH.escapeHtml(s.role)})</option>`
      )
      .join("");
    if (this.currentFormat === "BP" && team === "Closing Government" && slots.length >= 2) {
      spkSelect.value = "CG2";
    }
    this.updateSelectedRoleSummary();
  },

  getTargetSlot() {
    const targetId = document.getElementById("fullDebateSpeaker").value;
    return this.speeches.find((s) => s.id === targetId) || null;
  },

  updateSelectedRoleSummary() {
    const slot = this.getTargetSlot();
    const el = document.getElementById("selectedRoleSummary");
    if (slot) {
      el.textContent = `${slot.team} — ${slot.speaker} (${slot.role})`;
    } else {
      el.textContent = "—";
    }
  },

  renderSlots() {
    const container = document.getElementById("fullDebateSlotsContainer");
    const target = this.getTargetSlot();
    if (!this.speeches.length) {
      container.innerHTML = '<div class="text-muted small">No speech slots available.</div>';
      return;
    }

    container.innerHTML = this.speeches
      .map((sp) => {
        const isTarget = target && sp.id === target.id;
        const isOpposing = target && sp.side !== target.side;
        const borderClass = isTarget
          ? "border-primary bg-primary-subtle bg-opacity-10"
          : isOpposing
          ? "border-danger-subtle"
          : "border";
        const roleBadge = isTarget
          ? '<span class="badge text-bg-primary">YOUR SPEECH</span>'
          : isOpposing
          ? '<span class="badge text-bg-danger">OPPOSING TEAM</span>'
          : '<span class="badge text-bg-secondary">SAME BENCH</span>';

        const startVal = sp.start_formatted || "";
        const endVal = sp.end_formatted || "";
        const hasSession = Boolean(this.sessionId);

        return `
          <div class="p-2 rounded mb-2 ${borderClass}" style="border-width: 1px; border-style: solid;">
            <div class="d-flex flex-wrap justify-content-between align-items-center gap-1 mb-1">
              <div class="small fw-bold">
                ${DIH.escapeHtml(sp.team)} &bull; ${DIH.escapeHtml(sp.speaker)}
                <span class="text-muted fw-normal">(${DIH.escapeHtml(sp.role)})</span>
              </div>
              <div class="d-flex align-items-center gap-1 flex-wrap">
                ${roleBadge}
                <label class="btn btn-outline-secondary btn-xs mb-0" title="Upload MP3/MP4/WAV for this speaker">
                  <i class="bi bi-upload"></i> Audio
                  <input type="file" class="d-none slot-audio-upload" data-slot-id="${DIH.escapeHtml(sp.id)}" accept=".wav,.mp3,.mp4,.m4a,.webm,audio/*,video/mp4" />
                </label>
              </div>
            </div>
            ${hasSession || startVal || endVal ? `
            <div class="d-flex flex-wrap align-items-center gap-1 mb-1 small">
              <span class="text-muted" style="font-size: 0.72rem;">Time:</span>
              <input type="text" class="form-control form-control-sm font-monospace slot-start-input" data-slot-id="${DIH.escapeHtml(sp.id)}" value="${DIH.escapeHtml(startVal)}" placeholder="00:00" style="width: 68px; padding: 1px 4px; font-size: 0.74rem;" />
              <span>–</span>
              <input type="text" class="form-control form-control-sm font-monospace slot-end-input" data-slot-id="${DIH.escapeHtml(sp.id)}" value="${DIH.escapeHtml(endVal)}" placeholder="07:00" style="width: 68px; padding: 1px 4px; font-size: 0.74rem;" />
              <button type="button" class="btn btn-outline-primary btn-xs btn-reslice-slot" data-slot-id="${DIH.escapeHtml(sp.id)}" ${hasSession ? "" : "disabled"} title="Re-evaluate STT transcript for this speaker's edited time range">
                <i class="bi bi-scissors"></i> Re-slice STT
              </button>
              ${sp.wpm ? `<span class="text-muted ms-auto" style="font-size: 0.72rem;">${sp.wpm} WPM</span>` : ""}
            </div>` : ""}
            <textarea class="form-control form-control-sm slot-textarea" rows="2"
              data-slot-id="${DIH.escapeHtml(sp.id)}"
              placeholder="Speech transcript for ${DIH.escapeHtml(sp.team)} ${DIH.escapeHtml(sp.speaker)}...">${DIH.escapeHtml(sp.text || "")}</textarea>
          </div>`;
      })
      .join("");

    const resliceAllBtn = document.getElementById("btnResliceAllSlots");
    if (resliceAllBtn) resliceAllBtn.classList.toggle("d-none", !this.sessionId);

    container.querySelectorAll(".slot-textarea").forEach((ta) => {
      ta.addEventListener("input", () => {
        const found = this.speeches.find((s) => s.id === ta.dataset.slotId);
        if (found) found.text = ta.value;
      });
    });

    container.querySelectorAll(".slot-start-input").forEach((inp) => {
      inp.addEventListener("input", () => {
        const found = this.speeches.find((s) => s.id === inp.dataset.slotId);
        if (found) found.start_formatted = inp.value.trim();
      });
    });

    container.querySelectorAll(".slot-end-input").forEach((inp) => {
      inp.addEventListener("input", () => {
        const found = this.speeches.find((s) => s.id === inp.dataset.slotId);
        if (found) found.end_formatted = inp.value.trim();
      });
    });

    container.querySelectorAll(".btn-reslice-slot").forEach((btn) => {
      btn.addEventListener("click", () => this.resliceSingleSlot(btn.dataset.slotId));
    });

    container.querySelectorAll(".slot-audio-upload").forEach((input) => {
      input.addEventListener("change", (e) => this.handleSlotMediaUpload(e, input.dataset.slotId));
    });
  },

  async autoSegment() {
    const raw = document.getElementById("rawFullTranscript").value.trim();
    if (!raw) {
      DIH.toast("Paste a full debate transcript first.", "warning");
      return;
    }
    try {
      const res = await DIH.api("/api/debate/full/segment", {
        method: "POST",
        body: JSON.stringify({ transcript: raw, format: this.currentFormat }),
      });
      this.speeches = res.speeches || this.speeches;
      this.renderSlots();
      DIH.toast(`Segmented transcript into ${this.currentFormat} speaker slots.`, "success");
    } catch (err) {
      DIH.toast(err.message, "danger");
    }
  },

  setFullUploadProgress(visible, pct = 0, label = "") {
    const wrap = document.getElementById("fullUploadProgressWrap");
    if (!wrap) return;
    wrap.classList.toggle("d-none", !visible);
    if (visible) {
      document.getElementById("fullUploadPct").textContent = `${pct}%`;
      document.getElementById("fullUploadBar").style.width = `${pct}%`;
      if (label) document.getElementById("fullUploadStatus").textContent = label;
    }
  },

  async handleFullMediaUpload(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    this.setFullUploadProgress(true, 5, `Preparing "${file.name}"...`);

    const jobId = `full_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    try {
      let uploadBlob = file;
      let uploadName = file.name;

      // Fast client-side audio extraction shrinks large MP4 debate videos before upload
      if (!file.name.toLowerCase().endsWith(".wav") && DIH.debate?.decodeMediaToWavBlob && file.size <= 350 * 1024 * 1024) {
        this.setFullUploadProgress(true, 12, "Extracting compact 16kHz audio from video in browser...");
        try {
          const wav = await DIH.debate.decodeMediaToWavBlob(file, 3900);
          if (wav) {
            uploadBlob = wav;
            uploadName = file.name.replace(/\.[^.]+$/, "") + ".wav";
          }
        } catch (decodeErr) {
          if (decodeErr.message && decodeErr.message.includes("exceeding the")) {
            throw decodeErr;
          }
        }
      }

      const formData = new FormData();
      formData.append("audio", uploadBlob, uploadName);
      formData.append("format", this.currentFormat);
      formData.append("language", "en-US");
      formData.append("job_id", jobId);

      const data = await DIH.uploadWithProgress(
        "/api/debate/full/transcribe",
        formData,
        (pct, msg) => this.setFullUploadProgress(true, pct, msg),
        `/api/debate/transcribe-progress/${jobId}`
      );

      document.getElementById("rawFullTranscript").value = data.transcript || "";
      this.sessionId = data.session_id || null;
      this.speeches = data.speeches || this.speeches;
      this.renderSlots();
      DIH.toast(
        `Transcribed ${data.word_count} words (${Math.round((data.duration_seconds || 0) / 60)} min) in parallel and segmented into ${this.currentFormat} speakers. You can edit any speaker's time range and click Re-slice STT.`,
        "success"
      );
      setTimeout(() => this.setFullUploadProgress(false), 1800);
    } catch (err) {
      DIH.toast(err.message, "danger");
      this.setFullUploadProgress(false);
    } finally {
      e.target.value = "";
    }
  },

  async handleFullYoutubeLoad() {
    const url = document.getElementById("fullYoutubeUrl").value.trim();
    if (!url) {
      DIH.toast("Please paste a YouTube debate URL first.", "warning");
      return;
    }
    const jobId = `yt_full_${Date.now()}`;
    this.setFullUploadProgress(true, 10, "Fetching YouTube metadata, chapters & captions...");
    let pollTimer = setInterval(async () => {
      try {
        const p = await DIH.api(`/api/debate/transcribe-progress/${jobId}`);
        if (p && p.total > 0) this.setFullUploadProgress(true, Math.min(96, p.percent), p.stage);
      } catch (_) {}
    }, 650);

    try {
      const data = await DIH.api("/api/debate/youtube", {
        method: "POST",
        body: JSON.stringify({
          url,
          mode: "full",
          format: this.currentFormat,
          job_id: jobId,
        }),
      });
      this.sessionId = data.session_id || null;
      document.getElementById("rawFullTranscript").value = data.transcript || "";
      if (data.detected_motion && !document.getElementById("fullDebateMotion").value.trim()) {
        document.getElementById("fullDebateMotion").value = data.detected_motion;
      }
      if (data.speeches) {
        this.speeches = data.speeches;
      }
      this.renderSlots();
      this.setFullUploadProgress(true, 100, "YouTube debate segmented!");
      const tsNote =
        data.timestamp_source === "youtube_description_timestamps"
          ? "Mapped directly from YouTube description/chapter timestamps!"
          : "Segmented via parliamentary cadence (edit speaker times anytime to refine).";
      DIH.toast(`Loaded "${data.title}" (${data.word_count} words). ${tsNote}`, "success");
      setTimeout(() => this.setFullUploadProgress(false), 1800);
    } catch (err) {
      DIH.toast(err.message, "danger");
      this.setFullUploadProgress(false);
    } finally {
      clearInterval(pollTimer);
    }
  },

  async resliceSingleSlot(slotId) {
    if (!this.sessionId) {
      DIH.toast("Upload a full debate or load a YouTube debate URL first.", "warning");
      return;
    }
    const slot = this.speeches.find((s) => s.id === slotId);
    if (!slot) return;
    const startTime = slot.start_formatted || "00:00";
    const endTime = slot.end_formatted || "";
    if (!endTime) {
      DIH.toast(`Enter an end time (MM:SS) for ${slot.team} ${slot.speaker}.`, "warning");
      return;
    }

    try {
      const data = await DIH.api("/api/debate/reslice", {
        method: "POST",
        body: JSON.stringify({
          session_id: this.sessionId,
          slot_id: slotId,
          start_time: startTime,
          end_time: endTime,
          rerun_stt: false,
        }),
      });
      slot.text = data.transcript || "";
      slot.start_sec = data.start_sec;
      slot.end_sec = data.end_sec;
      slot.start_formatted = data.start_formatted;
      slot.end_formatted = data.end_formatted;
      slot.time_range = data.time_range;
      slot.wpm = data.wpm;
      slot.delivery = data.delivery;
      this.renderSlots();
      DIH.toast(`Re-evaluated ${slot.team} ${slot.speaker} (${data.time_range}: ${data.word_count} words, ${data.wpm} WPM).`, "success");
    } catch (err) {
      DIH.toast(err.message, "danger");
    }
  },

  async resliceAllSlots() {
    if (!this.sessionId) return;
    let updated = 0;
    for (const sp of this.speeches) {
      if (sp.start_formatted && sp.end_formatted) {
        await this.resliceSingleSlot(sp.id);
        updated++;
      }
    }
    if (updated > 0) DIH.toast(`Re-evaluated ${updated} speaker slot(s) from edited timestamps.`, "success");
  },

  async handleSlotMediaUpload(e, slotId) {
    const file = e.target.files?.[0];
    if (!file) return;
    this.setFullUploadProgress(true, 8, `Preparing audio for ${slotId}...`);

    const jobId = `slot_${slotId}_${Date.now()}`;
    try {
      let uploadBlob = file;
      let uploadName = file.name;
      if (!file.name.toLowerCase().endsWith(".wav") && DIH.debate?.decodeMediaToWavBlob) {
        this.setFullUploadProgress(true, 16, `Extracting 16kHz audio for ${slotId}...`);
        try {
          const wav = await DIH.debate.decodeMediaToWavBlob(file, 480);
          if (wav) {
            uploadBlob = wav;
            uploadName = file.name.replace(/\.[^.]+$/, "") + ".wav";
          }
        } catch (decodeErr) {
          if (decodeErr.message && decodeErr.message.includes("exceeding the")) {
            throw decodeErr;
          }
        }
      }

      const formData = new FormData();
      formData.append("audio", uploadBlob, uploadName);
      formData.append("format", this.currentFormat);
      formData.append("slot_id", slotId);
      formData.append("language", "en-US");
      formData.append("job_id", jobId);

      const data = await DIH.uploadWithProgress(
        "/api/debate/full/transcribe",
        formData,
        (pct, msg) => this.setFullUploadProgress(true, pct, `[${slotId}] ${msg}`),
        `/api/debate/transcribe-progress/${jobId}`
      );

      const found = this.speeches.find((s) => s.id === slotId);
      if (found) found.text = data.transcript || "";
      this.renderSlots();
      DIH.toast(`Loaded transcript into ${slotId} (${data.word_count} words).`, "success");
      setTimeout(() => this.setFullUploadProgress(false), 1600);
    } catch (err) {
      DIH.toast(err.message, "danger");
      this.setFullUploadProgress(false);
    } finally {
      e.target.value = "";
    }
  },

  async analyzeRound() {
    const motion = document.getElementById("fullDebateMotion").value.trim();
    const targetId = document.getElementById("fullDebateSpeaker").value;

    if (!motion) {
      DIH.toast("Please enter the debate motion.", "warning");
      return;
    }

    const btn = document.getElementById("btnAnalyzeFullDebate");
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Analyzing Round...';

    try {
      const data = await DIH.api("/api/debate/full/analyze", {
        method: "POST",
        body: JSON.stringify({
          motion,
          format: this.currentFormat,
          target_speech_id: targetId,
          speeches: this.speeches,
        }),
      });
      this.renderReport(data.report);
      DIH.toast("Full-round comparative coaching complete.", "success");
    } catch (err) {
      DIH.toast(err.message, "danger");
    } finally {
      btn.disabled = false;
      btn.innerHTML = '<i class="bi bi-cpu me-1"></i>Analyze My Speech in Round';
    }
  },

  renderReport(r) {
    if (!r) return;
    const badge = document.getElementById("fullDebateOverallBadge");
    badge.textContent = `Overall Round Score: ${r.scores.overall} / 10`;

    const scores = r.scores;
    const rf = r.role_fulfillment || {};
    const benchDiff = rf.bench_differentiation;

    const clashHtml = (r.opposition_clash_matrix || []).length
      ? r.opposition_clash_matrix
          .map(
            (teamRep) => `
            <div class="feedback-block">
              <div class="feedback-block-title">
                <span>vs. ${DIH.escapeHtml(teamRep.opposing_team)}</span>
                <span class="small text-muted">
                  ✅ ${teamRep.engaged_count} Engaged &bull; ⚠ ${teamRep.partial_count} Partial &bull; ❌ ${teamRep.dropped_count} Dropped
                </span>
              </div>
              ${teamRep.clashes
                .map(
                  (c) => `
                  <div class="intel-item">
                    <div class="d-flex justify-content-between align-items-center flex-wrap gap-1 mb-1">
                      <span class="small fw-semibold text-secondary">${DIH.escapeHtml(c.speaker_role)}</span>
                      <span class="badge ${c.status === "engaged" ? "text-bg-success" : c.status === "partial" ? "text-bg-warning" : "text-bg-danger"}">${DIH.escapeHtml(c.badge)}</span>
                    </div>
                    <div class="small mb-1"><strong>Opposing Argument:</strong> "${DIH.escapeHtml(c.opposing_claim)}"</div>
                    ${c.matched_excerpt ? `<div class="small text-primary mb-1"><strong>Your Matched Response:</strong> "${DIH.escapeHtml(c.matched_excerpt)}"</div>` : ""}
                    <div class="small text-muted">${DIH.escapeHtml(c.coaching_note)}</div>
                  </div>`
                )
                .join("")}
            </div>`
          )
          .join("")
      : '<div class="alert alert-light border small">No opposing team speeches were entered yet. Add opposing speeches to evaluate head-to-head clash.</div>';

    const core = r.core_analysis || {};
    const poi = core.poi_analysis || {};
    const breakdown = core.argument_breakdown || { main_arguments: [], rebuttals: [] };
    const mech = core.mechanisation || { score: "—", tier: "", dimensions: [] };
    const evProf = core.evidence_evaluation?.profile || { items: [] };

    const ownArgsHtml = (breakdown.main_arguments || [])
      .map(
        (ma) => `
        <div class="intel-item mb-1 py-1 px-2">
          <div class="d-flex justify-content-between align-items-center">
            <strong class="small text-primary">Arg ${ma.index}</strong>
            <span class="badge ${ma.missing_layers?.length ? "text-bg-warning" : "text-bg-success"}">${DIH.escapeHtml(ma.status)}</span>
          </div>
          <div class="small">"${DIH.escapeHtml(ma.core_claim)}"</div>
          <div class="small text-secondary">${DIH.escapeHtml(ma.coaching)}</div>
        </div>`
      )
      .join("");

    const ownRebHtml = (breakdown.rebuttals || [])
      .map(
        (rb) => `
        <div class="intel-item mb-1 py-1 px-2">
          <div class="d-flex justify-content-between align-items-center">
            <span class="badge text-bg-dark">Rebuttal ${rb.index}: ${DIH.escapeHtml(rb.tactic)}</span>
            <span class="small text-muted">${rb.has_weighing ? "✓ Weighed" : "⚠ Unweighed"}</span>
          </div>
          <div class="small text-muted fst-italic">"${DIH.escapeHtml(rb.verbatim_excerpt)}"</div>
        </div>`
      )
      .join("");

    document.getElementById("fullDebateResultsBody").innerHTML = `
      <div class="row g-2 mb-3">
        <div class="col-6 col-md-2"><div class="brief-stat-card"><div class="brief-stat-value">${scores.clash_engagement}/10</div><div class="small text-muted">Clash</div></div></div>
        <div class="col-6 col-md-2"><div class="brief-stat-card"><div class="brief-stat-value">${scores.role_fulfillment}/10</div><div class="small text-muted">Role Duty</div></div></div>
        <div class="col-6 col-md-2"><div class="brief-stat-card"><div class="brief-stat-value">${scores.mechanisation ?? scores.logic}/10</div><div class="small text-muted">Mechanisation</div></div></div>
        <div class="col-6 col-md-2"><div class="brief-stat-card"><div class="brief-stat-value">${scores.logic}/10</div><div class="small text-muted">Logic</div></div></div>
        <div class="col-6 col-md-2"><div class="brief-stat-card"><div class="brief-stat-value">${scores.evidence}/10</div><div class="small text-muted">Evidence</div></div></div>
        <div class="col-6 col-md-2"><div class="brief-stat-card"><div class="brief-stat-value">${scores.impact}/10</div><div class="small text-muted">Impact</div></div></div>
      </div>

      <div class="row g-3">
        <div class="col-lg-7">
          <h6 class="fw-bold small text-uppercase text-muted mb-2">Head-to-Head Opposition Clash Matrix</h6>
          ${clashHtml}
          <div class="feedback-block">
            <div class="feedback-block-title"><span>Comparative Clash Coaching</span></div>
            <ul class="ps-3 mb-0 small text-secondary">
              ${(r.clash_coaching || []).map((c) => `<li>${DIH.escapeHtml(c)}</li>`).join("")}
            </ul>
          </div>

          <h6 class="fw-bold small text-uppercase text-muted mt-3 mb-2">Your Speech Breakdown (Arguments &amp; Rebuttals)</h6>
          <div class="feedback-block mb-0">
            ${ownArgsHtml || '<div class="small text-muted mb-1">No standalone constructive blocks detected.</div>'}
            ${ownRebHtml || '<div class="small text-muted">No explicit rebuttal blocks signposted.</div>'}
          </div>
        </div>

        <div class="col-lg-5">
          <h6 class="fw-bold small text-uppercase text-muted mb-2">Role Fulfillment (${DIH.escapeHtml(r.debate_format)})</h6>
          <div class="feedback-block">
            <div class="feedback-block-title">
              <span>${DIH.escapeHtml(rf.team)} — ${DIH.escapeHtml(rf.role)}</span>
            </div>
            ${benchDiff ? `
              <div class="alert alert-light border py-1 px-2 small mb-2">
                <strong>Bench Differentiation vs. ${DIH.escapeHtml(benchDiff.opening_bench)}:</strong>
                ${benchDiff.novelty_percent}% Novelty (${DIH.escapeHtml(benchDiff.status)})
              </div>` : ""}
            ${(rf.strengths || []).length ? `<ul class="ps-3 mb-2 small text-success">${rf.strengths.map((s) => `<li>${DIH.escapeHtml(s)}</li>`).join("")}</ul>` : ""}
            <ul class="ps-3 mb-0 small text-secondary">${(rf.coaching || []).map((c) => `<li>${DIH.escapeHtml(c)}</li>`).join("")}</ul>
          </div>

          <h6 class="fw-bold small text-uppercase text-muted mb-2">Mechanisation, Evidence &amp; POI Diagnostics</h6>
          <div class="feedback-block mb-0">
            <div class="small mb-1"><strong>Mechanisation:</strong> ${mech.score}/10 (${DIH.escapeHtml(mech.tier)}) — ${mech.dimensions_present || 0}/${mech.dimensions_total || 5} causal layers</div>
            <div class="small mb-1"><strong>Evidence:</strong> ${DIH.escapeHtml(core.evidence_evaluation?.badge || "")} (${(evProf.items || []).length} cited item(s))</div>
            <div class="small mb-1"><strong>Motion Link:</strong> ${DIH.escapeHtml(core.link_to_motion?.summary || "")}</div>
            <div class="small mb-2"><strong>POIs:</strong> ${poi.detected ? `Accepted ${poi.accepted_count}, Declined ${poi.declined_count}` : "None detected"}</div>
            <ul class="ps-3 mb-0 small text-secondary">
              ${(mech.coaching || []).slice(0, 2).map((c) => `<li>${DIH.escapeHtml(c)}</li>`).join("")}
              ${(core.logical_structure?.coaching || []).slice(0, 1).map((c) => `<li>${DIH.escapeHtml(c)}</li>`).join("")}
              ${(poi.coaching || []).slice(0, 1).map((c) => `<li>${DIH.escapeHtml(c)}</li>`).join("")}
            </ul>
          </div>
        </div>
      </div>
    `;
  },

  loadSampleBpRound() {
    document.getElementById("fmtBP").checked = true;
    this.setFormat("BP");
    document.getElementById("fullDebateMotion").value = "THBT governments should ban private schools";
    document.getElementById("fullDebateTeam").value = "Closing Government";
    this.populateSpeakers();
    document.getElementById("fullDebateSpeaker").value = "CG2";
    this.updateSelectedRoleSummary();

    const sample = {
      OG1: "Private schools create unfair educational outcomes because wealthy families capture better classroom funding and smaller class sizes, worsening social mobility.",
      OO1: "Banning private schools violates parental choice and autonomy, and will overcrowd already strained public school budgets with thousands of transferred students.",
      CG1: "Beyond classroom funding, our Closing Government extension shows that private schools erode democratic political will: when wealthy voters exit public schools, they stop voting for public education funding. According to a 2026 OECD study, systems with high private enrollment see 22% slower public funding growth.",
      CO1: "Even if private schools are banned, wealthy parents will simply buy private tutoring or cluster in expensive housing districts, so inequality remains unchanged while specialized neurodivergent schools disappear.",
      CG2: "Panel, let us weigh the two central clashes of this debate. First, Opening Opposition argued that banning private schools harms parental choice and strains public budgets. However, even at their best, parental choice cannot outweigh the long-term systemic harm to millions of low-income students trapped in underfunded state schools. Second, Closing Opposition claimed wealthy families will simply use private tutoring or housing districts. In response to that point, even if private tutoring persists, keeping affluent voters inside the public system fundamentally changes political incentives and secures higher public school budgets. Point of information? No thank you, sit down. Therefore, Closing Government's political-economy extension outweighs Opening Government's resource point and defeats both Opposition benches.",
    };

    this.speeches.forEach((sp) => {
      sp.text = sample[sp.id] || "";
    });
    this.renderSlots();
    DIH.toast("Loaded sample BP round (selected: Closing Government, Speaker 2 — Government Whip).", "success");
  },
};

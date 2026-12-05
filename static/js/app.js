/**
 * Core App Controller & Utilities for Debate Intelligence Hub.
 */
window.DIH = window.DIH || {};

DIH.escapeHtml = function (value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
};

DIH.api = async function (url, options = {}) {
  const opts = {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  };
  const response = await fetch(url, opts);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.error || `Request failed (${response.status})`);
  }
  return data;
};

DIH.uploadWithProgress = function (url, formData, onProgress, progressPollUrl = null) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    let pollTimer = null;

    const stopPolling = () => {
      if (pollTimer) {
        clearInterval(pollTimer);
        pollTimer = null;
      }
    };

    xhr.open("POST", url, true);

    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable && typeof onProgress === "function") {
        // Upload phase occupies 0% -> 40%; parallel backend STT occupies 40% -> 99%
        const rawPct = Math.round((ev.loaded / ev.total) * 100);
        const scaled = Math.min(40, Math.round(rawPct * 0.4));
        onProgress(scaled, rawPct < 100 ? `Uploading audio (${rawPct}%)...` : "Upload complete — starting parallel Google STT...");
      }
    };

    xhr.upload.onload = () => {
      if (typeof onProgress === "function") {
        onProgress(42, "Analyzing acoustic pauses & transcribing in parallel...");
      }
      if (progressPollUrl && typeof onProgress === "function") {
        pollTimer = setInterval(async () => {
          try {
            const p = await DIH.api(progressPollUrl);
            if (p && p.total > 0) {
              const mappedPct = 42 + Math.round((p.percent / 100) * 56);
              onProgress(Math.min(98, mappedPct), p.stage || "Transcribing segments...");
            }
          } catch (_) {}
        }, 650);
      }
    };

    xhr.onload = () => {
      stopPolling();
      let data = {};
      try {
        data = JSON.parse(xhr.responseText || "{}");
      } catch (_) {}
      if (xhr.status >= 200 && xhr.status < 300) {
        if (typeof onProgress === "function") onProgress(100, "Complete!");
        resolve(data);
      } else {
        reject(new Error(data.error || `Upload failed (${xhr.status})`));
      }
    };

    xhr.onerror = () => {
      stopPolling();
      reject(new Error("Network error during upload."));
    };
    xhr.send(formData);
  });
};

DIH.toast = function (message, variant = "primary") {
  const container = document.getElementById("toastContainer");
  if (!container) return;
  const el = document.createElement("div");
  el.className = `toast align-items-center text-bg-${variant} border-0`;
  el.setAttribute("role", "alert");
  el.innerHTML = `
    <div class="d-flex">
      <div class="toast-body small">${DIH.escapeHtml(message)}</div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
    </div>
  `;
  container.appendChild(el);
  const bsToast = new bootstrap.Toast(el, { delay: 3500 });
  bsToast.show();
  el.addEventListener("hidden.bs.toast", () => el.remove());
};

DIH.switchTab = function (tabName) {
  document.querySelectorAll(".sidebar-nav .nav-link").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-view").forEach((view) => {
    view.classList.toggle("active", view.id === `tab-${tabName}`);
  });
  const sidebar = document.getElementById("appSidebar");
  if (sidebar) sidebar.classList.remove("open");

  if (tabName === "settings" && DIH.settings) {
    DIH.settings.load();
  } else if (tabName === "debate" && DIH.debate) {
    DIH.debate.loadHistory();
  } else if (tabName === "news" && DIH.news) {
    DIH.news.loadSources();
    DIH.news.loadArticles();
  }
};

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".sidebar-nav .nav-link").forEach((btn) => {
    btn.addEventListener("click", () => DIH.switchTab(btn.dataset.tab));
  });

  const mobileBtn = document.getElementById("mobileMenuBtn");
  const sidebar = document.getElementById("appSidebar");
  if (mobileBtn && sidebar) {
    mobileBtn.addEventListener("click", () => sidebar.classList.toggle("open"));
  }

  const goSettingsBtn = document.getElementById("btnGoSettingsSources");
  if (goSettingsBtn) {
    goSettingsBtn.addEventListener("click", () => DIH.switchTab("settings"));
  }

  if (DIH.news) DIH.news.init();
  if (DIH.debate) DIH.debate.init();
  if (DIH.fullDebate) DIH.fullDebate.init();
  if (DIH.settings) DIH.settings.init();
});

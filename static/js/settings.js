/**
 * Tab 3: Settings & Source Management Controller
 */
window.DIH = window.DIH || {};

DIH.settings = {
  init() {
    this.bindEvents();
  },

  bindEvents() {
    document.getElementById("addSourceForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = document.getElementById("newSourceName").value.trim();
      const url = document.getElementById("newSourceUrl").value.trim();
      try {
        await DIH.api("/api/news/sources", {
          method: "POST",
          body: JSON.stringify({ name, url, active: 1 }),
        });
        document.getElementById("addSourceForm").reset();
        DIH.toast(`Added source "${name}".`, "success");
        this.load();
      } catch (err) {
        DIH.toast(err.message, "danger");
      }
    });

    document.getElementById("btnExportSources").addEventListener("click", async () => {
      try {
        const data = await DIH.api("/api/news/sources/export");
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "debate-intelligence-hub-sources.json";
        a.click();
        URL.revokeObjectURL(url);
        DIH.toast(`Exported ${data.exported_count} sources.`, "success");
      } catch (err) {
        DIH.toast(err.message, "danger");
      }
    });

    document.getElementById("importSourcesFile").addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      try {
        const text = await file.text();
        const parsed = JSON.parse(text);
        const sources = Array.isArray(parsed) ? parsed : parsed.sources;
        const res = await DIH.api("/api/news/sources/import", {
          method: "POST",
          body: JSON.stringify({ sources }),
        });
        DIH.toast(`Imported ${res.added} source(s) (${res.skipped} skipped).`, "success");
        this.load();
      } catch (err) {
        DIH.toast(`Import failed: ${err.message}`, "danger");
      } finally {
        e.target.value = "";
      }
    });

    document.getElementById("btnReseedKeep").addEventListener("click", async () => {
      try {
        await DIH.api("/api/settings/reseed", { method: "POST", body: JSON.stringify({ reset: false }) });
        DIH.toast("Default sources and sample articles restored.", "success");
        this.load();
      } catch (err) {
        DIH.toast(err.message, "danger");
      }
    });

    document.getElementById("btnResetDb").addEventListener("click", async () => {
      if (!confirm("Reset the local SQLite database to the clean sample dataset?")) return;
      try {
        await DIH.api("/api/settings/reseed", { method: "POST", body: JSON.stringify({ reset: true }) });
        DIH.toast("Database reset to clean sample dataset.", "warning");
        this.load();
      } catch (err) {
        DIH.toast(err.message, "danger");
      }
    });
  },

  async load() {
    await Promise.all([this.loadSourcesTable(), this.loadStats()]);
  },

  async loadSourcesTable() {
    const tbody = document.getElementById("settingsSourcesTable");
    try {
      const data = await DIH.api("/api/news/sources");
      const sources = data.sources || [];
      if (!sources.length) {
        tbody.innerHTML = '<tr><td colspan="4" class="text-muted small">No sources configured.</td></tr>';
        return;
      }

      tbody.innerHTML = sources
        .map(
          (s) => `
          <tr>
            <td>
              <div class="form-check form-switch mb-0">
                <input class="form-check-input src-toggle" type="checkbox" data-id="${s.id}" ${s.active ? "checked" : ""} />
              </div>
            </td>
            <td class="fw-semibold small">${DIH.escapeHtml(s.name)}</td>
            <td class="small text-muted text-truncate" style="max-width: 280px;">${DIH.escapeHtml(s.url)}</td>
            <td class="text-end">
              <button class="btn btn-outline-danger btn-xs src-delete" data-id="${s.id}" data-name="${DIH.escapeHtml(s.name)}">
                Remove
              </button>
            </td>
          </tr>`
        )
        .join("");

      tbody.querySelectorAll(".src-toggle").forEach((chk) => {
        chk.addEventListener("change", async () => {
          try {
            await DIH.api(`/api/news/sources/${chk.dataset.id}`, {
              method: "PATCH",
              body: JSON.stringify({ active: chk.checked ? 1 : 0 }),
            });
            this.loadStats();
          } catch (err) {
            DIH.toast(err.message, "danger");
            chk.checked = !chk.checked;
          }
        });
      });

      tbody.querySelectorAll(".src-delete").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await DIH.api(`/api/news/sources/${btn.dataset.id}`, { method: "DELETE" });
            DIH.toast(`Removed "${btn.dataset.name}".`, "secondary");
            this.load();
          } catch (err) {
            DIH.toast(err.message, "danger");
          }
        });
      });
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="4" class="text-danger small">${DIH.escapeHtml(err.message)}</td></tr>`;
    }
  },

  async loadStats() {
    const list = document.getElementById("dbStatsList");
    try {
      const s = await DIH.api("/api/settings/stats");
      list.innerHTML = `
        <li class="list-group-item d-flex justify-content-between px-0">
          <span>Active / Total Sources</span><strong>${s.sources_active} / ${s.sources_total}</strong>
        </li>
        <li class="list-group-item d-flex justify-content-between px-0">
          <span>Stored Articles</span><strong>${s.articles_total}</strong>
        </li>
        <li class="list-group-item d-flex justify-content-between px-0">
          <span>Timeline Milestones</span><strong>${s.timelines_total}</strong>
        </li>
        <li class="list-group-item d-flex justify-content-between px-0">
          <span>Saved Debate Analyses</span><strong>${s.analyses_total}</strong>
        </li>
        <li class="list-group-item px-0">
          <div class="text-muted">Database Path</div>
          <code class="small text-break">${DIH.escapeHtml(s.db_path)}</code>
        </li>
      `;
    } catch (err) {
      list.innerHTML = `<li class="list-group-item text-danger small">${DIH.escapeHtml(err.message)}</li>`;
    }
  },
};

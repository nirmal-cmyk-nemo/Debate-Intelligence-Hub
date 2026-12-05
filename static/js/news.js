/**
 * Tab 1: News Intelligence Controller
 * - Source toggles & Filters
 * - Modern News Feed Cards
 * - Multi-Source Comparison Engine
 * - Interactive Event Timeline Generator (Zoom, Filter, Sort, Expand/Collapse)
 */
window.DIH = window.DIH || {};

DIH.news = {
  selectedArticleId: null,
  intelPanelOpen: false,
  articlesCache: [],
  qaAnchorArticle: null,
  timelineState: {
    articleId: null,
    topic: null,
    sortOrder: "asc",
    sourceFilter: "",
    zoom: "normal",
    expandedAll: false,
  },

  init() {
    this.bindEvents();
    this.loadSources();
    this.loadArticles(false);
    this.autoSyncLatestHeadlines();
  },

  setIntelPanelOpen(open) {
    this.intelPanelOpen = Boolean(open);
    const feedCol = document.getElementById("newsFeedCol");
    const intelCol = document.getElementById("intelPanelCol");
    const toggleBtn = document.getElementById("btnToggleIntelPanel");
    if (intelCol) intelCol.classList.toggle("d-none", !this.intelPanelOpen);
    if (feedCol) {
      feedCol.classList.toggle("col-xl-9", !this.intelPanelOpen);
      feedCol.classList.toggle("col-xl-5", this.intelPanelOpen);
    }
    if (toggleBtn) {
      toggleBtn.innerHTML = this.intelPanelOpen
        ? '<i class="bi bi-layout-sidebar-inset-reverse me-1"></i>Hide Consensus &amp; Timeline'
        : '<i class="bi bi-layout-sidebar-inset-reverse me-1"></i>Show Consensus &amp; Timeline';
    }
  },

  async autoSyncLatestHeadlines() {
    // Automatically pull newest live headlines from active default sources once per browser session
    if (sessionStorage.getItem("dih_live_synced") === "1") return;
    sessionStorage.setItem("dih_live_synced", "1");
    const badge = document.getElementById("liveSyncStatus");
    if (badge) badge.classList.remove("d-none");
    try {
      const res = await DIH.api("/api/news/collect", {
        method: "POST",
        body: JSON.stringify({ max_per_source: 6 }),
      });
      if (res && res.total_fetched > 0) {
        await this.loadArticles(false);
      }
    } catch (_) {
      // Offline or sandboxed — keep cached articles gracefully
    } finally {
      if (badge) badge.classList.add("d-none");
    }
  },

  bindEvents() {
    const debounce = (fn, ms = 250) => {
      let t;
      return (...args) => {
        clearTimeout(t);
        t = setTimeout(() => fn(...args), ms);
      };
    };

    document.getElementById("filterSearch").addEventListener("input", debounce(() => this.loadArticles()));
    document.getElementById("filterSearch").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        this.runDeepSearch();
      }
    });
    document.getElementById("btnGoogleQuickPull").addEventListener("click", () => this.runDeepSearch());
    ["filterTopic", "filterSource", "filterDateFrom", "filterDateTo", "filterSort"].forEach((id) => {
      document.getElementById(id).addEventListener("change", () => this.loadArticles());
    });

    document.getElementById("btnResetFilters").addEventListener("click", () => {
      document.getElementById("filterSearch").value = "";
      document.getElementById("filterTopic").value = "";
      document.getElementById("filterSource").value = "";
      document.getElementById("filterDateFrom").value = "";
      document.getElementById("filterDateTo").value = "";
      document.getElementById("filterSort").value = "date_desc";
      this.loadArticles();
    });

    document.getElementById("btnCollectNews").addEventListener("click", () => this.collectLiveRss());
    document.getElementById("btnDeepSearch").addEventListener("click", () => this.runDeepSearch());
    document.getElementById("scrapeUrlForm").addEventListener("submit", (e) => this.handleScrapeUrl(e));

    // Collapsible Consensus & Timeline Panel toggles
    document.getElementById("btnToggleIntelPanel").addEventListener("click", () => {
      this.setIntelPanelOpen(!this.intelPanelOpen);
    });
    document.getElementById("btnCollapseIntelClose").addEventListener("click", () => {
      this.setIntelPanelOpen(false);
    });

    // Morning Brief Modal
    const briefModal = document.getElementById("morningBriefModal");
    if (briefModal) {
      briefModal.addEventListener("show.bs.modal", () => this.loadMorningBrief());
    }
    document.getElementById("briefDaysSelect").addEventListener("change", () => this.loadMorningBrief());
    document.getElementById("briefActiveTopicsOnly").addEventListener("change", () => this.loadMorningBrief());
    document.getElementById("btnRefreshBrief").addEventListener("click", () => this.loadMorningBrief());
    document.getElementById("btnCopyBrief").addEventListener("click", () => this.copyMorningBrief());

    // Topics Manager Modal
    const topicsModal = document.getElementById("topicsModal");
    if (topicsModal) {
      topicsModal.addEventListener("show.bs.modal", () => this.loadTopicsManager());
    }
    document.getElementById("addTopicForm").addEventListener("submit", (e) => this.handleAddTopic(e));

    // Investigative Q&A Search Engine ("Ask & Origins")
    document.getElementById("qaSearchForm").addEventListener("submit", (e) => {
      e.preventDefault();
      this.runQaSearch();
    });
    document.getElementById("btnClearQaAnchor").addEventListener("click", () => {
      this.setQaAnchor(null);
    });
    document.querySelectorAll(".qa-preset-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.getElementById("qaQuestionInput").value = btn.dataset.q;
        this.runQaSearch();
      });
    });

    document.getElementById("btnRunCompareQuery").addEventListener("click", () => {
      const q = document.getElementById("compareTopicInput").value.trim();
      if (q) this.runComparison({ query: q });
    });

    // Timeline Zoom controls
    document.querySelectorAll(".timeline-zoom-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".timeline-zoom-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        this.timelineState.zoom = btn.dataset.zoom;
        const container = document.getElementById("timelineResults");
        container.className = `timeline-zoom-${this.timelineState.zoom}`;
      });
    });

    // Timeline Sort toggle
    document.getElementById("btnTimelineSort").addEventListener("click", () => {
      this.timelineState.sortOrder = this.timelineState.sortOrder === "asc" ? "desc" : "asc";
      const icon = document.querySelector("#btnTimelineSort i");
      icon.className = this.timelineState.sortOrder === "asc" ? "bi bi-sort-down-alt" : "bi bi-sort-up";
      this.runTimeline({
        article_id: this.timelineState.articleId,
        topic: this.timelineState.topic,
      });
    });

    // Timeline Source filter
    document.getElementById("timelineSourceFilter").addEventListener("change", (e) => {
      this.timelineState.sourceFilter = e.target.value;
      this.runTimeline({
        article_id: this.timelineState.articleId,
        topic: this.timelineState.topic,
      });
    });

    // Timeline Expand/Collapse all
    document.getElementById("btnTimelineExpandAll").addEventListener("click", () => {
      this.timelineState.expandedAll = !this.timelineState.expandedAll;
      document.querySelectorAll("#timelineResults .timeline-details").forEach((el) => {
        el.classList.toggle("d-none", !this.timelineState.expandedAll);
      });
    });
  },

  async loadSources() {
    try {
      const data = await DIH.api("/api/news/sources");
      const sources = data.sources || [];

      // Populate sidebar toggles
      const listEl = document.getElementById("sidebarSourcesList");
      if (!sources.length) {
        listEl.innerHTML = '<div class="text-muted small">No sources configured.</div>';
      } else {
        listEl.innerHTML = sources
          .map(
            (s) => `
            <div class="form-check form-switch d-flex justify-content-between align-items-center ps-0 py-1 border-bottom">
              <label class="form-check-label small fw-medium text-truncate pe-2" for="srcSwitch-${s.id}">
                ${DIH.escapeHtml(s.name)}
              </label>
              <input class="form-check-input m-0 flex-shrink-0" type="checkbox" role="switch"
                id="srcSwitch-${s.id}" ${s.active ? "checked" : ""} data-source-id="${s.id}" />
            </div>`
          )
          .join("");

        listEl.querySelectorAll("input[type='checkbox']").forEach((chk) => {
          chk.addEventListener("change", async () => {
            try {
              await DIH.api(`/api/news/sources/${chk.dataset.sourceId}`, {
                method: "PATCH",
                body: JSON.stringify({ active: chk.checked ? 1 : 0 }),
              });
              this.loadArticles();
            } catch (err) {
              DIH.toast(err.message, "danger");
              chk.checked = !chk.checked;
            }
          });
        });
      }

      // Populate filterSource dropdown
      const sourceSelect = document.getElementById("filterSource");
      const currentVal = sourceSelect.value;
      sourceSelect.innerHTML =
        '<option value="">All Active Publishers</option>' +
        sources
          .filter((s) => s.active)
          .map((s) => `<option value="${DIH.escapeHtml(s.name)}">${DIH.escapeHtml(s.name)}</option>`)
          .join("");
      sourceSelect.value = currentVal;
    } catch (err) {
      DIH.toast(`Failed to load sources: ${err.message}`, "danger");
    }
  },

  async loadArticles(autoPreviewFirst = false) {
    const params = new URLSearchParams({
      search: document.getElementById("filterSearch").value.trim(),
      topic: document.getElementById("filterTopic").value,
      source: document.getElementById("filterSource").value,
      date_from: document.getElementById("filterDateFrom").value,
      date_to: document.getElementById("filterDateTo").value,
      sort_by: document.getElementById("filterSort").value,
    });

    try {
      const data = await DIH.api(`/api/news/articles?${params.toString()}`);
      const articles = data.articles || [];
      this.articlesCache = articles;
      document.getElementById("articleCountBadge").textContent = articles.length;

      // Refresh topics dropdown preserving selection
      const topicSelect = document.getElementById("filterTopic");
      const curTopic = topicSelect.value;
      topicSelect.innerHTML =
        '<option value="">All Topics</option>' +
        (data.topics || [])
          .map((t) => `<option value="${DIH.escapeHtml(t)}">${DIH.escapeHtml(t)}</option>`)
          .join("");
      topicSelect.value = curTopic;

      this.renderFeed(articles);

      if (autoPreviewFirst && articles.length > 0 && !this.selectedArticleId) {
        this.selectAndCompare(articles[0].id);
      }
    } catch (err) {
      DIH.toast(`Failed to load articles: ${err.message}`, "danger");
    }
  },

  renderFeed(articles) {
    const container = document.getElementById("newsFeedContainer");
    if (!articles.length) {
      container.innerHTML = `
        <div class="panel-card p-4 text-center text-muted">
          <i class="bi bi-inbox fs-2 d-block mb-2"></i>
          <p class="small mb-0">No articles match your current filters.</p>
        </div>`;
      return;
    }

    container.innerHTML = articles
      .map((art) => {
        const isSelected = art.id === this.selectedArticleId ? "selected" : "";
        const tagsHtml = (art.tags || [])
          .map((tag) => `<span class="tag-chip">#${DIH.escapeHtml(tag)}</span>`)
          .join("");
        const linkHtml = art.url
          ? `<a href="${DIH.escapeHtml(art.url)}" target="_blank" rel="noopener noreferrer" class="btn btn-link btn-sm p-0 text-decoration-none">
               Original <i class="bi bi-box-arrow-up-right"></i>
             </a>`
          : "";

        return `
          <article class="article-card ${isSelected}" data-article-id="${art.id}">
            <div class="article-meta">
              <span class="publisher-badge">${DIH.escapeHtml(art.source)}</span>
              <span><i class="bi bi-calendar3 me-1"></i>${DIH.escapeHtml(art.publish_date)}</span>
              <span class="badge text-bg-light border text-secondary">${DIH.escapeHtml(art.topic)}</span>
            </div>
            <h2 class="article-title">${DIH.escapeHtml(art.title)}</h2>
            <p class="article-summary">${DIH.escapeHtml(art.summary)}</p>
            <div class="mb-2">${tagsHtml}</div>
            <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 pt-2 border-top">
              <div class="d-flex flex-wrap gap-1">
                <button class="btn btn-outline-primary btn-xs btn-compare" data-id="${art.id}">
                  <i class="bi bi-columns-gap me-1"></i>Compare Sources
                </button>
                <button class="btn btn-outline-secondary btn-xs btn-timeline" data-id="${art.id}">
                  <i class="bi bi-clock-history me-1"></i>Timeline
                </button>
                <button class="btn btn-outline-dark btn-xs btn-ask-origins" data-id="${art.id}">
                  <i class="bi bi-patch-question me-1"></i>Ask How It Started
                </button>
              </div>
              ${linkHtml}
            </div>
          </article>`;
      })
      .join("");

    container.querySelectorAll(".btn-compare").forEach((btn) => {
      btn.addEventListener("click", () => this.selectAndCompare(Number(btn.dataset.id)));
    });
    container.querySelectorAll(".btn-timeline").forEach((btn) => {
      btn.addEventListener("click", () => this.selectAndTimeline(Number(btn.dataset.id)));
    });
    container.querySelectorAll(".btn-ask-origins").forEach((btn) => {
      btn.addEventListener("click", () => this.selectAndAskOrigins(Number(btn.dataset.id)));
    });
  },

  highlightSelectedCard(articleId) {
    this.selectedArticleId = articleId;
    document.querySelectorAll(".article-card").forEach((card) => {
      card.classList.toggle("selected", Number(card.dataset.articleId) === articleId);
    });
    const found = (this.articlesCache || []).find((a) => a.id === articleId);
    if (found) this.setQaAnchor(found);
  },

  setQaAnchor(article) {
    this.qaAnchorArticle = article || null;
    const banner = document.getElementById("qaAnchorBanner");
    const titleEl = document.getElementById("qaAnchorTitle");
    if (!banner || !titleEl) return;
    if (article) {
      titleEl.textContent = `${article.title} (${article.source}, ${article.publish_date})`;
      titleEl.title = article.title;
      banner.classList.remove("d-none");
    } else {
      titleEl.textContent = "—";
      banner.classList.add("d-none");
    }
  },

  selectAndAskOrigins(articleId) {
    this.setIntelPanelOpen(true);
    this.highlightSelectedCard(articleId);
    const tabBtn = document.getElementById("btnShowAsk");
    if (tabBtn) bootstrap.Tab.getOrCreateInstance(tabBtn).show();
    const qInput = document.getElementById("qaQuestionInput");
    if (!qInput.value.trim()) {
      qInput.value = "How did this event start and what led up to it?";
    }
    this.runQaSearch();
  },

  formatAnswerWithCitations(rawText) {
    const escaped = DIH.escapeHtml(rawText);
    return escaped.replace(/\[(\d+)\]/g, (_, num) => {
      return `<a href="#qaCiteCard-${num}" class="qa-cite-pill" data-cite="${num}">[${num}]</a>`;
    });
  },

  async runQaSearch() {
    const question = document.getElementById("qaQuestionInput").value.trim();
    const autoFetch = document.getElementById("qaFetchHistoryToggle").checked;
    if (!question) {
      DIH.toast("Please enter a question to search across past articles.", "warning");
      return;
    }

    const target = document.getElementById("qaResults");
    const btn = document.getElementById("btnSubmitQa");
    btn.disabled = true;
    target.innerHTML = `
      <div class="text-center py-4 small text-muted">
        <span class="spinner-border spinner-border-sm me-2"></span>
        ${autoFetch ? "Pulling deeper historical archive & tracing linked past articles..." : "Searching archive & linking past articles..."}
      </div>`;

    try {
      const data = await DIH.api("/api/news/ask", {
        method: "POST",
        body: JSON.stringify({
          question,
          article_id: this.qaAnchorArticle ? this.qaAnchorArticle.id : null,
          auto_fetch_history: autoFetch,
        }),
      });

      if (autoFetch && data.archive_articles_pulled > 0) {
        this.loadArticles();
      }

      const blocks = data.blocks || [];
      const blocksHtml = blocks.length
        ? blocks
            .map(
              (b) => `
              <div class="intel-item mb-2">
                <div class="fw-bold small text-dark mb-1">${DIH.escapeHtml(b.heading)}</div>
                <div class="small" style="line-height: 1.55;">${this.formatAnswerWithCitations(b.text)}</div>
              </div>`
            )
            .join("")
        : `<div class="intel-item small">${this.formatAnswerWithCitations(data.answer || "")}</div>`;

      const citations = data.citations || [];
      const citationsHtml = citations.length
        ? citations
            .map(
              (c) => `
              <div class="intel-item qa-source-card" id="qaCiteCard-${c.citation_num}">
                <div class="d-flex justify-content-between align-items-center flex-wrap gap-1 mb-1">
                  <div>
                    <span class="badge text-bg-primary me-1">[${c.citation_num}]</span>
                    <span class="publisher-badge">${DIH.escapeHtml(c.source)}</span>
                    <span class="small text-muted ms-1">${DIH.escapeHtml(c.publish_date)}</span>
                  </div>
                  ${c.is_earlier_than_anchor ? '<span class="badge text-bg-warning">Earlier Past Report</span>' : ""}
                </div>
                <div class="fw-semibold small mb-1">${DIH.escapeHtml(c.title)}</div>
                <div class="small text-secondary mb-2">"${DIH.escapeHtml(c.matched_excerpt)}"</div>
                <div class="d-flex justify-content-between align-items-center">
                  <button type="button" class="btn btn-outline-primary btn-xs btn-jump-past-article" data-id="${c.id}">
                    <i class="bi bi-arrow-left-circle me-1"></i>Inspect &amp; Compare
                  </button>
                  ${c.url ? `<a href="${DIH.escapeHtml(c.url)}" target="_blank" rel="noopener noreferrer" class="small text-decoration-none">Read Original <i class="bi bi-box-arrow-up-right"></i></a>` : ""}
                </div>
              </div>`
            )
            .join("")
        : '<div class="small text-muted">No matching past articles found yet. Try enabling "Also pull deeper past archive" above.</div>';

      target.innerHTML = `
        <div class="small text-muted mb-2 d-flex justify-content-between flex-wrap gap-1">
          <span><i class="bi bi-cpu me-1"></i>${DIH.escapeHtml(data.engine || "Hybrid Q&A")}</span>
          ${data.archive_articles_pulled > 0 ? `<span class="text-success fw-semibold">+${data.archive_articles_pulled} historical article(s) added</span>` : ""}
        </div>
        ${blocksHtml}
        <div class="intel-section-title mt-3">
          <i class="bi bi-journal-bookmark-fill text-primary"></i> Linked Past Articles (${citations.length})
        </div>
        ${citationsHtml}
      `;

      target.querySelectorAll(".qa-cite-pill").forEach((pill) => {
        pill.addEventListener("click", (ev) => {
          ev.preventDefault();
          const card = document.getElementById(`qaCiteCard-${pill.dataset.cite}`);
          if (card) {
            target.querySelectorAll(".qa-source-card").forEach((el) => el.classList.remove("cite-highlight"));
            card.classList.add("cite-highlight");
            card.scrollIntoView({ behavior: "smooth", block: "nearest" });
          }
        });
      });

      target.querySelectorAll(".btn-jump-past-article").forEach((jumpBtn) => {
        jumpBtn.addEventListener("click", () => {
          const aid = Number(jumpBtn.dataset.id);
          const cardEl = document.querySelector(`.article-card[data-article-id="${aid}"]`);
          if (cardEl) {
            cardEl.scrollIntoView({ behavior: "smooth", block: "center" });
          }
          this.selectAndCompare(aid);
        });
      });
    } catch (err) {
      target.innerHTML = `<div class="alert alert-danger small">${DIH.escapeHtml(err.message)}</div>`;
    } finally {
      btn.disabled = false;
    }
  },

  selectAndCompare(articleId) {
    this.setIntelPanelOpen(true);
    this.highlightSelectedCard(articleId);
    const tabBtn = document.getElementById("btnShowComparison");
    if (tabBtn) bootstrap.Tab.getOrCreateInstance(tabBtn).show();
    this.runComparison({ article_id: articleId });
  },

  selectAndTimeline(articleId) {
    this.setIntelPanelOpen(true);
    this.highlightSelectedCard(articleId);
    this.timelineState.articleId = articleId;
    this.timelineState.topic = null;
    this.timelineState.sourceFilter = "";
    const tabBtn = document.getElementById("btnShowTimeline");
    if (tabBtn) bootstrap.Tab.getOrCreateInstance(tabBtn).show();
    this.runTimeline({ article_id: articleId });
  },

  classificationBadge(cls) {
    const map = {
      "Broad agreement": "cls-broad",
      "Mixed reporting": "cls-mixed",
      "Conflicting reports": "cls-conflicting",
      "Not yet confirmed": "cls-unconfirmed",
    };
    const klass = map[cls] || "cls-unconfirmed";
    return `<span class="cls-badge ${klass}">${DIH.escapeHtml(cls)}</span>`;
  },

  async runComparison(payload) {
    const target = document.getElementById("comparisonResults");
    target.innerHTML = '<div class="text-center py-4 small text-muted">Analyzing multi-source coverage...</div>';
    try {
      const data = await DIH.api("/api/news/compare", {
        method: "POST",
        body: JSON.stringify(payload),
      });

      if (data.status === "empty") {
        target.innerHTML = `<div class="alert alert-light border small">${DIH.escapeHtml(data.message)}</div>`;
        return;
      }

      const consensusHtml = (data.consensus_across_sources || []).length
        ? data.consensus_across_sources
            .map(
              (c) => `
              <div class="intel-item">
                <div class="d-flex justify-content-between align-items-start gap-2 mb-1">
                  <span class="fw-medium">${DIH.escapeHtml(c.fact)}</span>
                </div>
                <div class="d-flex flex-wrap justify-content-between align-items-center gap-1 mt-1">
                  <small class="text-muted">Sources: ${DIH.escapeHtml((c.sources || []).join(", "))}</small>
                  ${this.classificationBadge(c.classification || "Broad agreement")}
                </div>
              </div>`
            )
            .join("")
        : '<div class="small text-muted">Not enough multi-outlet overlap yet.</div>';

      const diff = data.reporting_differences || {};
      const interpHtml = (diff.interpretations || [])
        .map((i) => `<li class="mb-1"><strong>${DIH.escapeHtml(i.source)}</strong> (${DIH.escapeHtml(i.framing)}): ${DIH.escapeHtml(i.detail)}</li>`)
        .join("");
      const evHtml = (diff.evidence_used || [])
        .map((e) => `<li class="mb-1"><strong>${DIH.escapeHtml(e.source)}:</strong> ${DIH.escapeHtml(e.evidence_cited)}</li>`)
        .join("");
      const missHtml = (diff.missing_information || [])
        .map((m) => `<li class="mb-1">${DIH.escapeHtml(m.detail)}</li>`)
        .join("");

      const claimsHtml = (data.claims_requiring_verification || []).length
        ? data.claims_requiring_verification
            .map(
              (c) => `
              <div class="intel-item">
                <div class="d-flex justify-content-between align-items-center gap-2 mb-1">
                  <span class="small fw-semibold text-secondary">${DIH.escapeHtml(c.category)}</span>
                  ${this.classificationBadge(c.classification)}
                </div>
                <div class="mb-1">${DIH.escapeHtml(c.claim)}</div>
                <small class="text-muted d-block">${DIH.escapeHtml(c.guidance || "")}</small>
              </div>`
            )
            .join("")
        : '<div class="small text-muted">No conflicting figures or anonymous-source claims flagged across compared articles.</div>';

      target.innerHTML = `
        <div class="mb-2 pb-2 border-bottom">
          <div class="d-flex justify-content-between align-items-center flex-wrap gap-1 mb-1">
            <span class="badge text-bg-primary">${DIH.escapeHtml(data.topic)}</span>
            ${this.classificationBadge(data.overall_classification)}
          </div>
          <div class="small text-muted">
            Comparing <strong>${(data.articles_compared || []).length}</strong> articles across
            <strong>${DIH.escapeHtml((data.sources_included || []).join(", "))}</strong>
          </div>
        </div>

        <button class="intel-section-title btn btn-link p-0 text-decoration-none w-100 d-flex justify-content-between align-items-center" type="button" data-bs-toggle="collapse" data-bs-target="#collapseConsensusSec" aria-expanded="true">
          <span><i class="bi bi-check2-circle text-success me-1"></i> Consensus Across Sources</span>
          <i class="bi bi-chevron-down small text-muted"></i>
        </button>
        <div class="collapse show" id="collapseConsensusSec">
          ${consensusHtml}
        </div>

        <button class="intel-section-title btn btn-link p-0 text-decoration-none w-100 d-flex justify-content-between align-items-center" type="button" data-bs-toggle="collapse" data-bs-target="#collapseDiffSec" aria-expanded="true">
          <span><i class="bi bi-intersect text-primary me-1"></i> Reporting Differences</span>
          <i class="bi bi-chevron-down small text-muted"></i>
        </button>
        <div class="collapse show" id="collapseDiffSec">
          <div class="intel-item">
            ${interpHtml ? `<div class="fw-semibold small mb-1">Framing &amp; Interpretations</div><ul class="ps-3 mb-2 small">${interpHtml}</ul>` : ""}
            ${evHtml ? `<div class="fw-semibold small mb-1">Different Evidence Cited</div><ul class="ps-3 mb-2 small">${evHtml}</ul>` : ""}
            ${missHtml ? `<div class="fw-semibold small mb-1">Omitted / Missing Information</div><ul class="ps-3 mb-0 small">${missHtml}</ul>` : ""}
            ${!interpHtml && !evHtml && !missHtml ? '<div class="small text-muted">Add more outlets on this topic to surface differences.</div>' : ""}
          </div>
        </div>

        <button class="intel-section-title btn btn-link p-0 text-decoration-none w-100 d-flex justify-content-between align-items-center" type="button" data-bs-toggle="collapse" data-bs-target="#collapseVerifySec" aria-expanded="true">
          <span><i class="bi bi-exclamation-diamond text-warning me-1"></i> Claims Requiring Additional Verification</span>
          <i class="bi bi-chevron-down small text-muted"></i>
        </button>
        <div class="collapse show" id="collapseVerifySec">
          ${claimsHtml}
        </div>
      `;
    } catch (err) {
      target.innerHTML = `<div class="alert alert-danger small">${DIH.escapeHtml(err.message)}</div>`;
    }
  },

  async runTimeline(payload) {
    const target = document.getElementById("timelineResults");
    target.innerHTML = '<div class="text-center py-4 small text-muted">Building event timeline...</div>';

    try {
      const data = await DIH.api("/api/news/timeline", {
        method: "POST",
        body: JSON.stringify({
          ...payload,
          sort_order: this.timelineState.sortOrder,
          source_filter: this.timelineState.sourceFilter,
          persist: true,
        }),
      });

      const filterSelect = document.getElementById("timelineSourceFilter");
      if (!this.timelineState.sourceFilter) {
        filterSelect.innerHTML =
          '<option value="">All Sources</option>' +
          (data.available_sources || [])
            .map((s) => `<option value="${DIH.escapeHtml(s)}">${DIH.escapeHtml(s)}</option>`)
            .join("");
      }

      const events = data.events || [];
      if (!events.length) {
        target.innerHTML = '<div class="alert alert-light border small">No linked timeline events found.</div>';
        return;
      }

      const nodesHtml = events
        .map((ev, idx) => {
          const sourcesHtml = (ev.sources || [])
            .map((s) => `<span class="publisher-badge me-1">${DIH.escapeHtml(s)}</span>`)
            .join("");
          const entitiesHtml = (ev.entities || [])
            .map((e) => `<span class="tag-chip">${DIH.escapeHtml(e)}</span>`)
            .join("");
          const articlesHtml = (ev.articles || [])
            .map(
              (a) => `
              <li class="mb-1">
                <strong>${DIH.escapeHtml(a.source)}:</strong> ${DIH.escapeHtml(a.title)}
                ${a.url ? `<a href="${DIH.escapeHtml(a.url)}" target="_blank" rel="noopener" class="ms-1"><i class="bi bi-box-arrow-up-right"></i></a>` : ""}
              </li>`
            )
            .join("");

          return `
            <div class="timeline-node ${ev.is_anchor_event ? "anchor-event" : ""}">
              <div class="d-flex justify-content-between align-items-center mb-1">
                <span class="badge text-bg-dark">${DIH.escapeHtml(ev.date)}</span>
                <button class="btn btn-link btn-xs p-0 text-decoration-none btn-toggle-node" data-idx="${idx}">
                  Details <i class="bi bi-chevron-down"></i>
                </button>
              </div>
              <div class="fw-bold small mb-1">${DIH.escapeHtml(ev.event_name)}</div>
              <p class="timeline-summary small text-muted mb-2">${DIH.escapeHtml(ev.summary)}</p>
              <div class="mb-1">${sourcesHtml}</div>
              <div class="timeline-entities mt-1">${entitiesHtml}</div>
              <div class="timeline-details ${this.timelineState.expandedAll ? "" : "d-none"} mt-2 pt-2 border-top small" id="tlDetail-${idx}">
                <div class="fw-semibold mb-1">Linked Source Reports:</div>
                <ul class="ps-3 mb-0">${articlesHtml}</ul>
              </div>
            </div>`;
        })
        .join("");

      target.className = `timeline-zoom-${this.timelineState.zoom}`;
      target.innerHTML = `
        <div class="small text-muted mb-2">
          Showing <strong>${events.length}</strong> chronological milestone(s) for
          <strong>${DIH.escapeHtml(data.topic)}</strong>
        </div>
        <div class="timeline-rail">${nodesHtml}</div>
      `;

      target.querySelectorAll(".btn-toggle-node").forEach((btn) => {
        btn.addEventListener("click", () => {
          const detail = document.getElementById(`tlDetail-${btn.dataset.idx}`);
          if (detail) detail.classList.toggle("d-none");
        });
      });
    } catch (err) {
      target.innerHTML = `<div class="alert alert-danger small">${DIH.escapeHtml(err.message)}</div>`;
    }
  },

  async collectLiveRss() {
    const btn = document.getElementById("btnCollectNews");
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Collecting...';
    try {
      const res = await DIH.api("/api/news/collect", { method: "POST", body: JSON.stringify({ max_per_source: 5 }) });
      DIH.toast(
        `Checked ${res.sources_checked} source(s), collected ${res.total_fetched} article(s).`,
        res.total_fetched > 0 ? "success" : "warning"
      );
      this.loadArticles();
    } catch (err) {
      DIH.toast(`Collection failed: ${err.message}`, "danger");
    } finally {
      btn.disabled = false;
      btn.innerHTML = '<i class="bi bi-arrow-clockwise me-1"></i>Collect Live RSS';
    }
  },

  async handleScrapeUrl(e) {
    e.preventDefault();
    const url = document.getElementById("scrapeUrlInput").value.trim();
    const source = document.getElementById("scrapeSourceInput").value.trim();
    const btn = document.getElementById("btnSubmitScrape");
    btn.disabled = true;
    btn.textContent = "Extracting...";
    try {
      const res = await DIH.api("/api/news/scrape-url", {
        method: "POST",
        body: JSON.stringify({ url, source }),
      });
      DIH.toast(`Saved article: ${res.article.title}`, "success");
      document.getElementById("scrapeUrlForm").reset();
      const modalEl = document.getElementById("scrapeUrlModal");
      bootstrap.Modal.getInstance(modalEl)?.hide();
      this.loadArticles();
    } catch (err) {
      DIH.toast(err.message, "danger");
    } finally {
      btn.disabled = false;
      btn.textContent = "Extract & Save";
    }
  },

  async runDeepSearch() {
    const query = document.getElementById("filterSearch").value.trim();
    const dateFrom = document.getElementById("filterDateFrom").value;
    const dateTo = document.getElementById("filterDateTo").value;
    const topic = document.getElementById("filterTopic").value;

    if (!query) {
      DIH.toast("Enter a search term in the Search box first.", "warning");
      document.getElementById("filterSearch").focus();
      return;
    }

    const btn = document.getElementById("btnDeepSearch");
    const quickBtn = document.getElementById("btnGoogleQuickPull");
    btn.disabled = true;
    if (quickBtn) quickBtn.disabled = true;
    btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Pulling from Google News...';

    try {
      const res = await DIH.api("/api/news/deep-search", {
        method: "POST",
        body: JSON.stringify({
          query,
          date_from: dateFrom,
          date_to: dateTo,
          topic,
          max_articles: 120,
        }),
      });
      const extLink = document.getElementById("googleNewsExternalLink");
      if (extLink && res.google_news_url) {
        extLink.href = res.google_news_url;
        extLink.classList.remove("d-none");
      }
      DIH.toast(
        `Google Search pulled ${res.collected} article(s) across ${res.windows_searched} time window(s) (${res.date_span}).`,
        res.collected > 0 ? "success" : "warning"
      );
      await this.loadArticles();
    } catch (err) {
      DIH.toast(`Google Search failed: ${err.message}`, "danger");
    } finally {
      btn.disabled = false;
      if (quickBtn) quickBtn.disabled = false;
      btn.innerHTML = '<i class="bi bi-google me-1"></i>Google Search &amp; Pull All Articles';
    }
  },

  lastBriefData: null,

  async loadMorningBrief() {
    const body = document.getElementById("morningBriefBody");
    const sub = document.getElementById("morningBriefSubtitle");
    const days = document.getElementById("briefDaysSelect").value;
    const activeOnly = document.getElementById("briefActiveTopicsOnly").checked;

    body.innerHTML = '<div class="text-center py-5 text-muted small">Building Morning Intelligence Brief...</div>';
    try {
      const data = await DIH.api(`/api/news/morning-brief?days=${days}&active_topics_only=${activeOnly}`);
      this.lastBriefData = data;

      if (data.status === "empty") {
        sub.textContent = data.generated_at || "";
        body.innerHTML = `<div class="alert alert-light border small">${DIH.escapeHtml(data.message)}</div>`;
        return;
      }

      sub.textContent = `${data.editorial_engine || "Editorial Bot"} • ${data.date_span}${data.fallback_used ? " (latest digest)" : ""}`;

      const trendingHtml = (data.stats.trending_entities || [])
        .map((e) => `<span class="tag-chip">${DIH.escapeHtml(e)}</span>`)
        .join("");

      const sectionsHtml = (data.sections || [])
        .map(
          (sec) => `
          <div class="panel-card mb-3">
            <div class="panel-header d-flex justify-content-between align-items-center">
              <span class="fw-bold">${DIH.escapeHtml(sec.topic)}</span>
              <span class="small text-muted">${sec.story_count} unique stor${sec.story_count === 1 ? "y" : "ies"} (from ${sec.article_count} report${sec.article_count === 1 ? "" : "s"})</span>
            </div>
            <div class="panel-body py-2">
              <ul class="list-unstyled mb-0">
                ${sec.stories
                  .map(
                    (st) => `
                  <li class="py-2 border-bottom">
                    <div class="d-flex justify-content-between align-items-start gap-2 mb-1">
                      <strong class="small">${DIH.escapeHtml(st.headline)}</strong>
                      <span class="badge text-bg-light border text-secondary flex-shrink-0">${DIH.escapeHtml(st.date)}</span>
                    </div>
                    <div class="mb-1">
                      ${(st.sources || []).map((s) => `<span class="publisher-badge me-1">${DIH.escapeHtml(s)}</span>`).join("")}
                      ${st.merged_count > 1 ? `<small class="text-muted ms-1">(${st.merged_count} overlapping reports merged)</small>` : ""}
                    </div>
                    <div class="small mt-1">
                      <span class="fw-semibold text-dark">Key Details:</span>
                      <span class="text-secondary">${DIH.escapeHtml(st.key_details)}</span>
                    </div>
                    <div class="small mt-1">
                      <span class="fw-semibold text-primary">Why &amp; How:</span>
                      <span class="text-secondary">${DIH.escapeHtml(st.why_and_how)}</span>
                    </div>
                    ${st.implications ? `
                    <div class="small mt-1">
                      <span class="fw-semibold text-dark">Implications:</span>
                      <span class="text-secondary">${DIH.escapeHtml(st.implications)}</span>
                    </div>` : ""}
                    ${(st.links || []).length ? `
                    <div class="small mt-1 d-flex flex-wrap gap-2">
                      ${st.links.map((lk) => `<a href="${DIH.escapeHtml(lk.url)}" target="_blank" rel="noopener" class="text-decoration-none">${DIH.escapeHtml(lk.source)} <i class="bi bi-box-arrow-up-right"></i></a>`).join("")}
                    </div>` : ""}
                  </li>`
                  )
                  .join("")}
              </ul>
            </div>
          </div>`
        )
        .join("");

      const consensusHtml = (data.consensus_highlights || []).length
        ? data.consensus_highlights
            .map(
              (c) => `
              <div class="intel-item">
                <div class="d-flex justify-content-between mb-1">
                  <span class="badge text-bg-light border text-dark">${DIH.escapeHtml(c.topic)}</span>
                  ${this.classificationBadge(c.classification)}
                </div>
                <div class="small">${DIH.escapeHtml(c.fact)}</div>
                <small class="text-muted">Outlets: ${DIH.escapeHtml(c.sources.join(", "))}</small>
              </div>`
            )
            .join("")
        : '<div class="small text-muted">Collect multiple outlets on a topic to surface cross-source consensus.</div>';

      const watchHtml = (data.verification_watchlist || []).length
        ? data.verification_watchlist
            .map(
              (w) => `
              <div class="intel-item">
                <div class="d-flex justify-content-between mb-1">
                  <span class="small fw-semibold text-secondary">${DIH.escapeHtml(w.topic)}</span>
                  ${this.classificationBadge(w.classification)}
                </div>
                <div class="small">${DIH.escapeHtml(w.claim)}</div>
              </div>`
            )
            .join("")
        : '<div class="small text-muted">No conflicting or unconfirmed claims flagged in this window.</div>';

      const anglesHtml = (data.debate_angles || [])
        .map(
          (ang) => `
          <div class="intel-item d-flex justify-content-between align-items-center gap-2 flex-wrap">
            <div>
              <div class="fw-semibold small">${DIH.escapeHtml(ang.motion)}</div>
              <small class="text-muted">${DIH.escapeHtml(ang.context)}</small>
            </div>
            <button class="btn btn-outline-primary btn-xs btn-send-motion" data-motion="${DIH.escapeHtml(ang.motion)}">
              Practice in Debate Analyzer
            </button>
          </div>`
        )
        .join("");

      body.innerHTML = `
        <div class="row g-2 mb-3">
          <div class="col-6 col-md-3">
            <div class="brief-stat-card">
              <div class="brief-stat-value">${data.stats.unique_stories}</div>
              <div class="small text-muted">Unique Stories</div>
            </div>
          </div>
          <div class="col-6 col-md-3">
            <div class="brief-stat-card">
              <div class="brief-stat-value">${data.stats.duplicates_merged}</div>
              <div class="small text-muted">Duplicates Merged</div>
            </div>
          </div>
          <div class="col-6 col-md-3">
            <div class="brief-stat-card">
              <div class="brief-stat-value">${data.stats.unique_sources}</div>
              <div class="small text-muted">Outlets</div>
            </div>
          </div>
          <div class="col-6 col-md-3">
            <div class="brief-stat-card">
              <div class="brief-stat-value">${data.stats.topic_count}</div>
              <div class="small text-muted">Topics</div>
            </div>
          </div>
        </div>

        ${trendingHtml ? `<div class="mb-3"><span class="small fw-semibold me-2">Key Entities:</span>${trendingHtml}</div>` : ""}

        <div class="row g-3">
          <div class="col-lg-7">
            <h6 class="fw-bold small text-uppercase text-muted mb-2">Top Stories by Topic</h6>
            ${sectionsHtml}
          </div>
          <div class="col-lg-5">
            <h6 class="fw-bold small text-uppercase text-muted mb-2">Cross-Source Consensus</h6>
            ${consensusHtml}
            <h6 class="fw-bold small text-uppercase text-muted mt-3 mb-2">Verification Watchlist</h6>
            ${watchHtml}
            <h6 class="fw-bold small text-uppercase text-muted mt-3 mb-2">Debate-Ready Motions</h6>
            ${anglesHtml}
          </div>
        </div>
      `;

      body.querySelectorAll(".btn-send-motion").forEach((btn) => {
        btn.addEventListener("click", () => {
          document.getElementById("debateMotionInput").value = btn.dataset.motion;
          bootstrap.Modal.getInstance(document.getElementById("morningBriefModal"))?.hide();
          DIH.switchTab("debate");
          DIH.toast("Motion loaded into Debate Analyzer.", "primary");
        });
      });
    } catch (err) {
      body.innerHTML = `<div class="alert alert-danger small">${DIH.escapeHtml(err.message)}</div>`;
    }
  },

  copyMorningBrief() {
    const d = this.lastBriefData;
    if (!d || d.status !== "ok") return;
    const lines = [
      `# Morning Intelligence Brief (${d.generated_at})`,
      `Coverage: ${d.date_span} | ${d.stats.total_articles} stories across ${d.stats.unique_sources} outlets`,
      "",
    ];
    (d.sections || []).forEach((s) => {
      lines.push(`## ${s.topic} (${s.story_count} unique stories)`);
      s.stories.forEach((st) => {
        lines.push(`- **${st.headline}** (${(st.sources || []).join(", ")} | ${st.date})`);
        lines.push(`  - Key Details: ${st.key_details}`);
        lines.push(`  - Why & How: ${st.why_and_how}`);
        if (st.implications) lines.push(`  - Implications: ${st.implications}`);
      });
      lines.push("");
    });
    navigator.clipboard?.writeText(lines.join("\n"));
    DIH.toast("Morning Brief copied to clipboard.", "success");
  },

  async loadTopicsManager() {
    const tbody = document.getElementById("topicsManagerTable");
    try {
      const data = await DIH.api("/api/news/topics");
      const topics = data.topics || [];
      if (!topics.length) {
        tbody.innerHTML = '<tr><td colspan="4" class="text-muted small">No topics configured yet.</td></tr>';
        return;
      }

      tbody.innerHTML = topics
        .map(
          (t) => `
          <tr data-topic-id="${t.id}">
            <td>
              <div class="form-check form-switch mb-0">
                <input class="form-check-input topic-active-toggle" type="checkbox" ${t.active ? "checked" : ""} />
              </div>
            </td>
            <td>
              <input type="text" class="form-control form-control-sm topic-name-input" value="${DIH.escapeHtml(t.name)}" />
            </td>
            <td>
              <input type="text" class="form-control form-control-sm topic-kw-input" value="${DIH.escapeHtml(t.keywords || "")}" placeholder="comma-separated keywords" />
            </td>
            <td class="text-end text-nowrap">
              <button class="btn btn-outline-primary btn-xs btn-save-topic me-1" type="button">Save</button>
              <button class="btn btn-outline-danger btn-xs btn-del-topic" type="button">Delete</button>
            </td>
          </tr>`
        )
        .join("");

      tbody.querySelectorAll("tr[data-topic-id]").forEach((row) => {
        const id = row.dataset.topicId;
        row.querySelector(".btn-save-topic").addEventListener("click", async () => {
          const name = row.querySelector(".topic-name-input").value.trim();
          const keywords = row.querySelector(".topic-kw-input").value.trim();
          const active = row.querySelector(".topic-active-toggle").checked ? 1 : 0;
          try {
            const res = await DIH.api(`/api/news/topics/${id}`, {
              method: "PATCH",
              body: JSON.stringify({ name, keywords, active }),
            });
            DIH.toast(`Saved topic "${name}" (${res.reclassified_articles} article(s) re-tagged).`, "success");
            this.loadArticles();
          } catch (err) {
            DIH.toast(err.message, "danger");
          }
        });

        row.querySelector(".btn-del-topic").addEventListener("click", async () => {
          try {
            await DIH.api(`/api/news/topics/${id}`, { method: "DELETE" });
            DIH.toast("Topic removed.", "secondary");
            this.loadTopicsManager();
            this.loadArticles();
          } catch (err) {
            DIH.toast(err.message, "danger");
          }
        });
      });
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="4" class="text-danger small">${DIH.escapeHtml(err.message)}</td></tr>`;
    }
  },

  async handleAddTopic(e) {
    e.preventDefault();
    const name = document.getElementById("newTopicName").value.trim();
    const keywords = document.getElementById("newTopicKeywords").value.trim();
    if (!name) return;
    try {
      const res = await DIH.api("/api/news/topics", {
        method: "POST",
        body: JSON.stringify({ name, keywords, active: 1 }),
      });
      document.getElementById("addTopicForm").reset();
      DIH.toast(`Added topic "${name}" (${res.reclassified_articles} article(s) matched).`, "success");
      this.loadTopicsManager();
      this.loadArticles();
    } catch (err) {
      DIH.toast(err.message, "danger");
    }
  },
};

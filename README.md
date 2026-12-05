# Debate Intelligence Hub

A complete, local-first web application built for students, debaters, researchers, and policy analysts. Runs entirely on `localhost` with a Python Flask backend, SQLite database, Bootstrap 5 responsive UI, and open-source NLP — **zero paid APIs required**.

---

## Overview

**Debate Intelligence Hub** combines two complementary research workflows in one workspace:

1. **News Intelligence** — Collects multi-outlet reporting from RSS feeds and public news URLs, compares coverage to highlight **Consensus Across Sources**, **Reporting Differences**, and **Claims Requiring Additional Verification** (never labeling claims as "false"), and generates interactive chronological **Event Timelines**.
2. **Debate Argument Analyzer** — Acts strictly as a **debate coach**, never a speech writer. Evaluates a user's argument against a debate motion across Link to Motion, Claim Quality, Evidence Evaluation (`✅` / `⚠` / `❌`), Logical Structure, Impact Analysis, and 1–10 Argument Strength Scores.

---

## Features

### Tab 1: News Intelligence
- **News Collection**: Collects articles from RSS feeds (`feedparser`) and public news pages (`newspaper3k` with `BeautifulSoup` fallback).
- **Default Outlets**: Reuters, Associated Press, BBC, Al Jazeera, NPR, CNBC, The Guardian, Financial Times, and DW News.
- **Source Management**: Add, remove, enable/disable sources, persist preferences in SQLite, and import/export source lists as JSON.
- **News Feed Dashboard**: Modern cards displaying headline, publication date, publisher badge, local extractive summary, topic tags, and original link, with search, date filters, source/topic filters, and sorting.
- **Deep Search Archive**: Multi-year historical search (e.g., from `2024-01-01` onwards) that slices long date ranges into chronological windows across Google News RSS and the open GDELT 2.0 archive.
- **Custom Topics Manager**: Add, edit, enable/disable, or delete your desired news topics and keywords, automatically re-tagging matching articles.
- **Morning Intelligence Brief (Editorial Decision Bot)**: Deduplicates and clusters overlapping multi-outlet coverage so headlines never repeat, extracting structured **Key Details**, **Why & How It Happened**, and **Implications** (with optional local Ollama AI refinement via `DIH_OLLAMA_MODEL`), plus consensus highlights, verification watchlist, and debate-ready motions.
- **Multi-Source Comparison Engine**:
  - **Consensus Across Sources**: Facts, dates, and organizational statements reported across outlets.
  - **Reporting Differences**: Contrasting interpretations/framing, different evidence cited, lead emphasis, and omitted details.
  - **Claims Requiring Additional Verification**: Flags conflicting numbers, contradictory claims, unverified statements, and anonymous-source reporting using four strict epistemic labels: `Broad agreement`, `Mixed reporting`, `Conflicting reports`, and `Not yet confirmed`.
- **Event Timeline Generator**: Links related articles via TF-IDF keyword similarity, Named Entity Recognition, and topic clustering. Supports *"Show timeline leading to this event"*, zoom controls (Compact / 100% / Detailed), source filtering, chronological sorting, and expand/collapse details.

### Tab 2: Debate Argument Analyzer (Coach-Only)
- **Propose / Oppose Stance Selector**: Explicitly choose **Propose (Proposition)**, **Oppose (Opposition)**, or **Auto-Detect** so the coach checks side-alignment and gives side-specific burden-of-proof feedback.
- **Google AI Speech-to-Text & MP3/MP4 Upload (Up to 8-Minute Buffer)**: Supports live continuous Google Web Speech dictation (`00:00 / 08:00` — 7-minute standard speech + 1-minute overrun buffer with WPM pace) and direct `.mp3`, `.mp4`, or `.wav` speech uploads with automatic audio extraction.
- **Point of Information (POI) Detection & Coaching**: Automatically identifies opposing POI interjections, accepted engagements, and declined POIs in recorded speeches—filtering out procedural declines so they do not penalize stance or logic scores while giving parliamentary engagement feedback.
- **Link to Motion**: Identifies stance (Proposition / Opposition / Nuanced), directness of alignment, and missing logical links.
- **Claim Quality**: Evaluates clarity, specificity (flags vague buzzwords), and relevance with constructive coaching.
- **Evidence Evaluation**: Classifies support as `✅ Evidence supports claim`, `⚠ Evidence weakly supports claim`, or `❌ Evidence missing`.
- **Logical Structure**: Detects Non sequiturs, Logical leaps, Circular reasoning, False causation, Weak assumptions, and Overgeneralization.
- **Impact Analysis**: Checks clarity of harms/benefits, completeness of impact chains, and identified stakeholders.
- **Scoring Dashboard**: 1–10 scores for Relevance, Logic, Evidence, and Impact with progress gauges, an interactive radar chart, and saved SQLite history.
- **Strict Coach-Only Guardrail**: Never writes speeches, rebuttals, complete arguments, or debate cases.

---

## Screenshots

| View | Description |
| :--- | :--- |
| **News Intelligence** | 3-column layout: Left Sources & Filters, Center News Feed Cards, Right Comparison Engine & Interactive Timeline Preview. |
| **Debate Analyzer** | Top Motion Input, Middle Argument Input, Right Structured Coaching Feedback Panel, Bottom Scoring Dashboard & Radar Chart. |
| **Settings** | Full Source Manager table with JSON Import/Export and Local SQLite Database Maintenance. |

*(Run the app locally at `http://127.0.0.1:5000` to capture and add screenshots to `docs/screenshots/`.)*

---

## Architecture

```text
Debate-Intelligence-Hub/
├── app.py                     # Flask application factory & localhost entry point
├── config.py                  # App config, SQLite path, and default RSS sources
├── init_db.py                 # Standalone SQLite schema initializer & sample data seeder
├── requirements.txt           # Open-source Python dependencies
├── data/
│   └── debate_hub.db          # Pre-populated sample SQLite database
├── database/
│   ├── __init__.py
│   └── db.py                  # SQLite tables (Sources, Articles, Timelines, DebateAnalyses) & CRUD
├── services/
│   ├── __init__.py
│   ├── nlp_utils.py           # Local TF-IDF similarity, NER, extractive summarization, tagging
│   ├── news_collector.py      # RSS (feedparser) & Web (newspaper3k + BeautifulSoup) collector
│   ├── comparison_engine.py   # Multi-source consensus, differences & verification classifier
│   ├── timeline_engine.py     # Event linking & chronological timeline builder
│   └── debate_analyzer.py     # Coach-only argument evaluator & 1-10 scoring engine
├── routes/
│   ├── __init__.py
│   ├── news_routes.py         # /api/news/* endpoints
│   ├── debate_routes.py       # /api/debate/* endpoints
│   └── settings_routes.py     # /api/settings/* endpoints
├── templates/
│   ├── base.html              # Responsive Bootstrap 5 shell with left navigation
│   └── index.html             # News Intelligence, Debate Analyzer & Settings views
└── static/
    ├── css/styles.css         # Custom modern UI styles
    └── js/
        ├── app.js             # Navigation, API client & notifications
        ├── news.js            # Feed, filters, comparison engine & interactive timeline
        ├── debate.js          # Argument analyzer, coaching panel, radar chart & history
        └── settings.js        # Source management & DB maintenance
```

---

## Installation

### Prerequisites
- Python 3.10+ (3.11–3.14 supported)
- `pip`

### Steps

```bash
# 1. Navigate to the project folder
cd Debate-Intelligence-Hub

# 2. Create and activate a virtual environment
python -m venv .venv
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. (Optional) Initialize or reset the sample SQLite database
python init_db.py

# 5. Start the local server
python app.py
```

Open your browser to **http://127.0.0.1:5000**.

---

## Usage

1. **Explore Sample Data Immediately**: The app ships with a pre-populated SQLite database (`data/debate_hub.db`) containing multi-source articles across AI Governance, Climate & Energy, and Education Policy so you can test multi-source comparisons and timelines even offline.
2. **Collect Live News**: Click **Collect Live RSS** in the News Intelligence tab to pull the latest headlines from all enabled outlets, or click **Add Article URL** to scrape any public article.
3. **Compare Perspectives & Build Timelines**: Click **Compare Sources** or **Show Timeline Leading to This Event** on any article card.
4. **Coach Your Debate Arguments**: Switch to **Debate Analyzer**, enter a motion (or click a sample motion button), type your argument, and click **Analyze Argument** for structured coaching feedback and 1–10 scores.

---

## GitHub Upload Instructions

### Initialize Repository
```bash
git init
git add .
git commit -m "Initial Debate Intelligence Hub release"
```

### Option A: Create GitHub Repository Using GitHub CLI
```bash
gh auth login
gh repo create Debate-Intelligence-Hub --public --source=. --push
```

### Option B: Manual GitHub Upload
1. Create a new repository on GitHub named `Debate-Intelligence-Hub`.
2. Run:
```bash
git remote add origin https://github.com/YOUR_USERNAME/Debate-Intelligence-Hub.git
git branch -M main
git push -u origin main
```

---

## Future Improvements
- Optional local LLM integration (e.g., Ollama) for deeper semantic fallacy detection while preserving coach-only guardrails.
- Exportable research dossiers (Markdown / PDF) combining comparison briefs and event timelines.
- Cross-debate round tracking (Proposition vs. Opposition clash matrix).
- Full-text SQLite FTS5 indexing for large local news archives.

---

## Contributing

Contributions are welcome! Please fork the repository, create a feature branch, ensure all coach-only restrictions and epistemic neutrality rules are preserved, and open a pull request.

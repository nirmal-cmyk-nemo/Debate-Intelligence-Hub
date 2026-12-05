# Debate Intelligence Hub — System Design Document (`Design.md`)

## 1. Overview & Architecture Principles

**Debate Intelligence Hub** is a local-first web application running entirely on `localhost` (`127.0.0.1:5000`) built for students, debaters, researchers, and policy analysts.

- **Stack**: Python Flask backend, SQLite (WAL mode) local database, Bootstrap 5 + Vanilla ES6 frontend, and open-source NLP/audio libraries (`feedparser`, `beautifulsoup4`, `newspaper3k`, `scikit-learn`, `SpeechRecognition`, `imageio-ffmpeg`, `yt-dlp`, `youtube-transcript-api`).
- **Zero Paid APIs Required**: All summarization, multi-source comparison, event timeline linking, investigative Q&A, vocal delivery analytics, and debate coaching run locally. Optional local LLM enhancement via Ollama (`config.OLLAMA_MODEL`) is supported with full GenAI audit logging.
- **Modular One-Feature-Per-File Layout**: Every distinct capability lives in its own dedicated module with detailed header documentation, function docstrings, centralized configuration (`config.py`), and INFO-level call logging (`services/logging_utils.py`).

### Non-Negotiable Domain Guardrails
1. **Strict Coach-Only Mode (Debate Analyzer & Full Debate Coach)**: The application **never** writes speeches, rebuttals, complete arguments, or debate cases. All outputs are diagnostic feedback, structural flags, and coaching questions verified by `_enforce_coach_only_guardrail()`.
2. **Epistemic Neutrality (News Intelligence)**: The Multi-Source Comparison Engine **never** labels claims as "false". Every disputed or unverified claim is classified strictly as `Broad agreement`, `Mixed reporting`, `Conflicting reports`, or `Not yet confirmed`.

---

## 2. Directory & Module Map

| File | Feature / Responsibility |
| :--- | :--- |
| `app.py` | Flask application factory, startup SQLite schema/seeding, blueprint registration, and logging bootstrap. |
| `config.py` | **Centralized configuration** for server host/port, SQLite paths/timeouts, logging, optional Ollama GenAI model/endpoint/temperature, STT chunking & speech time limits, delivery WPM thresholds, YouTube caption languages, default RSS outlets, and default policy topics. |
| `init_db.py` | Standalone SQLite database initializer and multi-source sample data seeder (`--reset` supported). |
| `database/db.py` | WAL-enabled SQLite connection helper (with 16MB page cache + `Articles_fts` FTS5 full-text search virtual table & triggers) and CRUD for `Sources`, `Articles`, `Timelines`, `DebateAnalyses`, and `Topics`, including single-transaction `bulk_upsert_articles()`. |
| `services/http_client.py` | Shared thread-safe `requests.Session` with TCP/TLS keep-alive connection pooling (`HTTPAdapter`) reused across concurrent RSS, Google News, GDELT, and Ollama calls. |
| `services/logging_utils.py` | Centralized INFO-level logger (`@log_call` decorator + `log_genai_call()`), automatically stripping raw binary/inline media data before logging. |
| `services/nlp_utils.py` | Local NLP primitives with `@lru_cache` tokenization/sentence splitting, pre-compiled regexes, inverted-index TF-IDF cosine similarity, Named Entity Recognition (NER), extractive summarization, dynamic topic classification, and numeric claim extraction. |
| `services/news_collector.py` | Concurrent RSS collection (`feedparser`), single-URL article extraction (`newspaper3k` + `BeautifulSoup`), and Google-linked multi-window historical archive search (Google News RSS + GDELT 2.0). |
| `services/comparison_engine.py` | Multi-Source Comparison Engine producing **Consensus Across Sources**, **Reporting Differences**, and **Claims Requiring Additional Verification**. |
| `services/timeline_engine.py` | Event Timeline Generator linking related articles via TF-IDF, NER, and topic clustering (*"Show timeline leading to this event"*). |
| `services/editorial_bot.py` | Editorial Decision-Making Bot that clusters/deduplicates overlapping articles across outlets and synthesizes non-repetitive **Key Details**, **Why & How**, and **Implications** (with optional logged Ollama refinement). |
| `services/morning_brief.py` | Generates daily Morning Intelligence Briefs using `editorial_bot.py`, consensus highlights, verification watchlists, and debate-ready motions. |
| `services/qa_search_engine.py` | Investigative Q&A Search Engine (*"Ask & Origins"*) using Hybrid BM25 + TF-IDF + Entity + Temporal Precursor Ranking to answer questions (e.g., *"How did this event start?"*) with clickable inline citations (`[1]`, `[2]`) linked directly to past articles. |
| `services/debate_analyzer.py` | Single-speaker coach-only argument analyzer with pre-compiled DFA lexicons: Link to Motion, Main Arguments & Rebuttals Dissection, Deep Mechanisation, Claim Quality, Deep Evidence Evaluation, Logical Structure, Impact Analysis, POI Handling, and 5-axis Strength Scores. |
| `services/argument_dissector.py` | Segments speeches into constructive argument blocks and rebuttal moves (`Even-If`, `Turn`, `Assumption Challenge`, `Mitigation`, `Direct Refutation`), checking Claim/Mechanisation/Evidence/Impact completeness per block. |
| `services/mechanisation_analyzer.py` | Evaluates 5 parliamentary mechanisation dimensions (Actor Incentives, Institutional Process, Multi-Step Chaining, Implementation Friction, Counterfactual Delta) and pinpoints unmechanised assertions. |
| `services/evidence_profiler.py` | Extracts and classifies every evidence item (Quantitative, Institutional/Study, Historical Precedent, Concrete Example), checks warrant integration, and maps evidence coverage across each Main Argument. |
| `services/full_debate_analyzer.py` | AP (2-team) & BP (4-team) Full Debate Coach: speaker turn segmentation (header-based + acoustic/cadence-based), Role Fulfillment, BP Bench Differentiation, and Head-to-Head Opposition Clash Matrix. |
| `services/speech_transcriber.py` | High-speed parallel Google STT (`ThreadPoolExecutor`, 8 workers), multi-threaded `ffmpeg` memory-streamed extraction, pure-Python 0.5s RMS VAD & acoustic pause boundary detection, exact-window PCM re-transcription, and live job progress tracking. |
| `services/audio_delivery.py` | Acoustic & vocal delivery analyzer: WPM pace, minute-by-minute rush detection, strategic vs. hesitation pauses, RMS dynamic range, filler-word density, judge-friendly signposting, and 1–10 Delivery Score. |
| `services/speech_sessions.py` | Thread-safe in-memory speech session cache (with TTL & capacity pruning) enabling instant editable start/end time STT re-evaluation (`MM:SS` / `HH:MM:SS`) and optional exact-window audio re-transcription. |
| `services/youtube_ingestor.py` | YouTube debate link ingestion (`yt-dlp` + `youtube-transcript-api`): URL validation, motion detection, description/chapter timestamp parsing mapped to AP/BP speaker slots, fast caption retrieval, and automatic audio-STT fallback. |
| `routes/news_routes.py` | REST API endpoints under `/api/news/*`. |
| `routes/debate_routes.py` | REST API endpoints under `/api/debate/*`. |
| `routes/settings_routes.py` | REST API endpoints under `/api/settings/*`. |
| `templates/base.html`, `templates/index.html` | Responsive Bootstrap 5 UI with Left Navigation (`News Intelligence`, `Debate Analyzer`, `Settings`). |
| `static/js/{app,news,debate,full_debate,settings}.js` | Modular frontend controllers for navigation/upload progress, News Intelligence, Single-Speaker Debate Analyzer, Full Debate (AP/BP) Coach, and Settings. |

---

## 3. Feature Summary

### Tab 1: News Intelligence
1. **Multi-Source News Feed & Source Management**: 9 default outlets (Reuters, AP, BBC, Al Jazeera, NPR, CNBC, The Guardian, Financial Times, DW News) automatically sync the newest live RSS headlines on first page load; default feed strictly displays newest headlines from enabled configured sources, while search queries include the broader archive.
2. **Collapsible Consensus, Timeline & Origins Drawer**: The right-hand Intelligence Panel (`Consensus`, `Timeline`, `Ask & Origins`) and each individual comparison section (*Consensus Across Sources*, *Reporting Differences*, *Claims Requiring Additional Verification*) can be collapsed or expanded on demand, automatically expanding the News Feed column when hidden.
2. **Google-Linked Historical Search**: Multi-window chronological Google News RSS + outlet-targeted queries + GDELT 2.0 archive pulling up to 120+ articles across multi-year ranges (e.g., 2024–present) with a direct Google News link.
3. **Custom Desired Topics**: Add, edit, toggle, or delete custom topics and keyword rules in SQLite with automatic article reclassification.
4. **Multi-Source Comparison Engine**: Surfaces *Consensus Across Sources*, *Reporting Differences*, and *Claims Requiring Additional Verification*.
5. **Interactive Event Timeline**: Chronological milestone rail with zoom (Compact / 100% / Detailed), source filtering, sort toggle, and expandable linked reports.
6. **Morning Intelligence Brief**: Editorial Decision Bot deduplicates overlapping reports into unique stories with *Key Details*, *Why & How*, *Implications*, and one-click *Debate-Ready Motions*.
7. **Investigative Q&A Search Engine ("Ask & Origins")**: Ask questions like *"How did this event start?"* from any article card to receive chronologically cited answers (`[1]`, `[2]`) linking directly to earlier past articles, with optional historical archive backfill.

### Tab 2: Debate Argument Analyzer (Unified Single Speaker + Full Debate AP/BP)
1. **Analyze Yourself (1 Speaker)**:
   - Motion input + **Propose / Oppose / Auto-Detect** side selector.
   - **8-Minute Speech Limit** (7:00 standard + 1:00 overrun buffer): Live continuous Google Web Speech STT, MP3/MP4/WAV upload with real server-side chunk progress bar, and **YouTube URL import** (captions & metadata).
   - **Editable Speech Start/End Times (`MM:SS`)**: Trim or adjust start/end times and click **Re-evaluate STT** (or check *Re-run audio STT*) to immediately update transcript, word count, WPM, and vocal delivery diagnostics.
   - **Audio Delivery Analysis**: Pace (WPM), minute-by-minute rush detection, pause balance, vocal dynamics, filler density, signposting, and 1–10 Delivery Score.
   - **6-Part Coaching Feedback + Scoring Dashboard**: Link to Motion, Claim Quality, Evidence (`✅`/`⚠`/`❌`), Logical Structure, Impact Analysis, Point of Information (POI) Handling, 1–10 gauges, radar chart, and SQLite history.
2. **Full Debate (AP / BP)**:
   - Format switcher (**BP 4-team / 8 speeches** vs. **AP 2-team / 6 substantive + 2 reply**), Team & Speaker role selector (e.g., *Closing Government, Speaker 2 — Government Whip*).
   - Upload full-debate MP3/MP4/WAV (up to 65 min), upload per-speaker clips, paste a transcript, or paste a **YouTube full-debate URL** (auto-detects Motion and maps YouTube description/chapter timestamps directly to speaker slots).
   - **Per-Speaker Editable Start/End Times**: Edit any speaker's `MM:SS` start/end range and click **Re-slice STT** (or **Re-evaluate All Times**) to update that speaker's transcript and WPM before running round analysis.
   - **Comparative Round Coaching**: Head-to-Head Opposition Clash Matrix (`✅ Directly Engaged`, `⚠ Partially Addressed`, `❌ Unaddressed / Dropped`), Role Fulfillment, BP Bench Differentiation (Novelty %), POI Handling, and 6-metric 1–10 Round Scores.

---

## 4. Database Schema (SQLite WAL + FTS5)
- `Sources (id, name, url, active)`
- `Articles (id, title, content, summary, source, publish_date, topic, url, tags, entities)`
- `Articles_fts` — SQLite **FTS5** full-text virtual table synchronized via `AFTER INSERT / UPDATE / DELETE` triggers for sub-millisecond search
- `Timelines (id, event_name, date, summary, topic, sources)`
- `DebateAnalyses (id, motion, argument, feedback, score, created_at)`
- `Topics (id, name, keywords, active)`

---

## 5. API Endpoints Reference

| Endpoint | Method | Purpose |
| :--- | :--- | :--- |
| `/api/news/articles` | GET | Filter/search/sort stored articles + distinct topics |
| `/api/news/collect` | POST | Concurrent live RSS ingestion from active sources |
| `/api/news/deep-search` | POST | Google-linked multi-window historical archive pull |
| `/api/news/scrape-url` | POST | Extract and save a single public news URL |
| `/api/news/sources` | GET/POST | List or add news sources |
| `/api/news/sources/<id>` | PATCH/DELETE | Toggle/update or remove a source |
| `/api/news/sources/export`, `/import` | GET/POST | Export or import JSON source lists |
| `/api/news/topics` | GET/POST | List or add custom desired topics |
| `/api/news/topics/<id>` | PATCH/DELETE | Edit/toggle or remove a topic |
| `/api/news/compare` | POST | Multi-Source Comparison Engine |
| `/api/news/timeline` | POST | Generate interactive chronological event timeline |
| `/api/news/morning-brief` | GET | Deduplicated Editorial Bot Morning Brief |
| `/api/news/ask` | POST | Investigative Q&A Search Engine with linked past articles |
| `/api/debate/analyze` | POST | Single-speaker coach-only analysis (with stance & POI) |
| `/api/debate/transcribe` | POST | Parallel MP3/MP4/WAV STT + delivery analysis + session creation |
| `/api/debate/transcribe-progress/<job_id>` | GET | Real-time chunk-by-chunk STT/YouTube job progress |
| `/api/debate/youtube` | POST | Ingest YouTube link (captions/chapters/motion/audio fallback) |
| `/api/debate/reslice` | POST | Re-evaluate STT & delivery metrics for edited start/end times |
| `/api/debate/formats` | GET | AP & BP team/speaker speaking orders |
| `/api/debate/full/segment` | POST | Segment full-debate transcript into AP/BP slots |
| `/api/debate/full/transcribe` | POST | Full-debate MP3/MP4/WAV parallel STT + acoustic turn segmentation |
| `/api/debate/full/analyze` | POST | Head-to-head AP/BP clash & role fulfillment coaching |
| `/api/debate/history` | GET/DELETE | Retrieve or remove saved debate analyses |
| `/api/settings/stats`, `/reseed` | GET/POST | SQLite statistics and sample dataset restoration |

---

## 6. Observability & Logging Policy
- All backend calls decorated with `@log_call` emit structured `INFO` logs to both stdout and `data/debate_hub.log` (`config.LOG_FILE`).
- All GenAI/LLM invocations emit `GENAI_CALL` `INFO` logs via `log_genai_call()` containing `provider`, `model`, `config`, `prompt`, `status`, and `output`.
- Binary blobs (`bytes`, `bytearray`, `memoryview`, `pcm_bytes`, `media_bytes`, and `data:*;base64,...` inline URIs) are automatically stripped by `strip_inline_data()`.

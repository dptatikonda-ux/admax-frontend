# AdMax Intelligence: What it is, how it was built, and how it runs

> **Last Updated:** 2026-12-03  
> **Audience:** Leadership, Managers, Media Buyers, and Publishing Operations Teams (Written in Plain English)

---

## a) Purpose

**Who it is for:**  
AdMax Intelligence is built for publishing executives, revenue managers, yield analysts, and programmatic teams who need fast, verified answers without digging through a dozen industry newsletters or guessing numbers.

**The problem it solves:**  
Advertising technology reports often scatter prices across PDFs, blog posts, and vendor blogs—and mix incompatible measurements (for example, what buyers spend vs. what publishers actually receive). AdMax Intelligence separates verified numbers from forecasts and highlights missing data openly instead of hiding gaps behind estimates.

**What decisions it supports:**  
- Comparing your own quarterly ad price performance (Q1, Q2, Q3) against verified industry direction.
- Deciding when price floors help or hurt net revenue (using break-even fill-rate math in the Yield Analyzer).
- Tracking breaking privacy, browser (Safari/Firefox/Chrome), and technical updates (like Prebid.js and Google Ad Manager changes) that impact daily monetization.
- Checking live website `ads.txt` files for missing or mismatched seller authorization lines.

---

## b) What It Does

AdMax Intelligence is organized into three simple workspaces:

1. **Latest AdTech News (`index.html?tab=updates`)**  
   Shows verified AdTech industry articles only (filtering out unrelated consumer/brand news). Every headline card opens a full-detail reader view, links directly back to the original article, supports bookmarking (**Save**), and tracks feed source health.

2. **Industry Benchmarks (`index.html?tab=trends`)**  
   Displays verified 2026 **CPM** (*cost per 1,000 ad views*) rates and percentage movements by channel across **Q1, Q2, Q3, and a Q4 Forecast**:
   - Interactive Quarter buttons (**All Quarters**, **Q1**, **Q2**, **Q3**, **Q4 Forecast**) let you inspect either one isolated quarter or the full side-by-side comparison.
   - Green **▲ Uplift** and red **▼ Down** indicators show direction immediately.
   - Missing quarterly figures are clearly shown as **Not published** (never guessed).
   - Charts and benchmark tables stay clean of clickable clutter; all source attribution links live together at the bottom of the page.

3. **Tools Lab (`lab.html`) & Ria AI Assistant**  
   - **Ads.txt Website Line Checker:** Fetches a live publisher `/ads.txt` file and checks whether required seller lines exist, mismatch, or are missing.
   - **Yield Analyzer:** Calculates baseline revenue, Page RPM, and the **Break-Even Minimum Fill Rate** before raising price floors hurts total revenue.
   - **Request Analysis & VAST Error Lookup:** Inspects GAM, VAST, and OpenRTB payloads and diagnoses video ad errors (100–901).
   - **Saved Articles & Chat History (`history.html`):** Reopens bookmarked stories and saved Ria AI sessions.
   - **Ria AI Copilot:** Answers questions grounded in the verified data files and live web search when backend AI providers are reachable; displays a transparent error card when upstream AI providers fail rather than guessing answers.

---

## c) How It Is Built

| Layer | Technology & Role |
| :--- | :--- |
| **Front End** | Static HTML, CSS, and vanilla JavaScript hosted on GitHub Pages (`index.html`, `lab.html`, `history.html`, `styles.css`). |
| **Back End** | Python **FastAPI** web service hosted on Render (`https://admax-adtech-agent.onrender.com/api`). |
| **Database** | **Supabase PostgreSQL** storing `adtech_news` articles, `chat_sessions`, and `knowledge_docs`. |
| **AI Providers** | **Google Gemini** (`gemini-2.5-flash` primary) with **Groq** (`openai/gpt-oss-120b` / `qwen/qwen3.8-27b` / `openai/gpt-oss-20b` active fallback) and DuckDuckGo web search. |
| **Single-Source Data Layer (`data/`)** | Local versioned JSON files (`data/industry_trends.json`, `data/seasonality.json`, `data/metrics.json`, `data/sources.json`, `data/forecast_log.json`, `data/validation_report.csv`). Every benchmark number on screen traces back to these files. |

---

## d) How It Runs

- **Daily 8:00 AM Scheduled Run:** The backend background scheduler (`main.py` -> `scheduled_news`) wakes once daily at **8:00 AM UTC** to re-fetch enabled AdTech RSS/Atom/page-watch news sources and execute `run_daily_benchmark_check()` (`services/benchmark_updater.py`) to check for newly published Q4 2026 benchmark updates and log run timestamps to `data/forecast_log.json`.
- **Daily Auto-Refresh on Open:** If loaded news is older than 24 hours, the front end automatically triggers a backend feed refresh and labels the feed status as **Stale** until fresh data arrives (it shows **Live** only within 24 hours).
- **14-Minute Keep-Alive Ping:** The Render backend sends an internal self-ping every 14 minutes (`keep_alive`) to reduce cold-start sleep delays.
- **90-Second Request Timeout:** All live news fetches, refresh calls, and AI chat requests allow up to **90 seconds** to accommodate free-tier cold starts, showing a clear status message while waiting.
- **Two-Provider AI Fallback & Retry:** Ria calls Gemini first with exponential backoff on rate-limit/retry-delay errors (up to ~49s), falls back cleanly to Groq active models (`openai/gpt-oss-120b` etc.), and never shows an empty reply or guessed benchmark if both fail.

---

## e) Data Sources and Tiers

### News & Release Monitoring Registry (`data/sources.json`)

| Source Name | Tier | Category | Active Status | Why Included |
| :--- | :--- | :--- | :--- | :--- |
| **Prebid.js Releases** | Tier 1 (Primary) | Prebid | Working (RSS/Atom) | Official open-source header bidding release tracking. |
| **IAB Tech Lab** | Tier 1 (Primary) | Standards | Working (RSS) | Technical specs (`ads.txt`, `sellers.json`, OpenRTB, VAST). |
| **WebKit Blog** | Tier 1 (Primary, Vendor) | Privacy | Working (RSS) | Safari ITP & privacy tracking policy updates. |
| **Chromium Blog** | Tier 1 (Primary, Vendor) | Privacy | Working (Atom) | Chrome cookie, Privacy Sandbox & browser updates. |
| **IAB** | Tier 1 (Primary) | Standards | Working (RSS) | Official industry standards & US digital ad spend guidance. |
| **Google Ad Manager Release Notes** | Tier 1 (Primary, Vendor) | GAM | Working (`page_watch`) | Platform changes affecting publisher ad serving & UPR floors. |
| **AdExchanger** | Tier 2 (Trade Press) | Industry | Working (RSS) | Programmatic platforms, privacy policy, and SSP/DSP reporting. |
| **Digiday** | Tier 2 (Trade Press) | Industry | Working (RSS) | Executive media buying, CTV, and publisher monetization coverage. |
| **ExchangeWire** | Tier 2 (Trade Press) | Industry | Working (RSS) | Independent AdTech market analysis and EMEA/global shifts. |
| **Adweek** | Tier 2 (Trade Press) | Industry | Working (RSS) | Major platform & publisher ecosystem news (filtered strictly for AdTech). |
| **PPC Land** | Tier 2 (Trade Press) | Industry | Working (RSS) | Frequent reporting on DataBeat, AdRoll & Google ad updates. |
| **Nieman Lab** | Tier 2 (Trade Press) | Publishing | Working (RSS) | Digital publishing revenue & audience sustainability analysis. |
| Privacy Sandbox Blog | Tier 1 (Vendor) | Privacy | Disabled (`feed not found`) | Feed `/rss/` returns HTML and `/news/feed/` returns 404. |
| Prebid.org | Tier 1 | Prebid | Disabled (`feed not found`) | `/feed.xml` returns 404 & `/feed/` blocks standard clients (403); covered via GitHub Releases. |
| MediaPost | Tier 2 | Industry | Disabled (`feed not found`) | Feed blocked by HTTP 403 WAF. |
| The Drum | Tier 2 | Industry | Disabled (`feed not found`) | Feed gated behind HTTP 202 anti-bot challenge. |
| INMA | Tier 2 | Publishing | Disabled (`feed not found`) | RSS URL returns HTTP 404 Not Found. |

---

## f) Accuracy Statement & Validation Summary

- **Exact Validation Count:** **38 of 54 items (70.4%) verified directly against live reachable external URLs or endpoints on 2026-12-03.** The remaining **16 items** are explicitly tagged non-external entries: **6** internal Yield Analyzer baseline assumptions (`metrics.json`), **5** explicit gap markers (`No verified figure` / `no_base_data` where industry reports have not published Q1/Q4/Video numbers), and **5** disabled RSS feeds in `sources.json`. **0 differing values. 0 values removed.**
- **Validation Method:** Automated Python verification (`validate_all_data.py`, output saved in `data/validation_report.csv`) fetched every source URL on **2026-12-03** and confirmed numeric token matches against source page text.
- **Important Note on Bot-Gated URLs:** `searchengineland.com` returned `HTTP 403 Forbidden` to automated HTTP checks for Display Prospecting; those exact figures (`-11%`, `-48%`, `-45%`, `-25.5%`) were verified `HTTP 200` against its listed secondary source (`palai.media`). We never guess missing data or claim 100% external verification.

---

## g) Known Data Gaps & Fill Plan

| Missing Item | Current Display | How It Will Be Filled |
| :--- | :--- | :--- |
| **CTV Q1 2026 Dollar CPM** | `Not published` | Monitor ANA quarterly CTV updates; add only if a verified buyer/publisher Q1 series is published. |
| **Mobile & Desktop Q1 & Q3 Dollar CPM** | `Not published` | Daily/quarterly checks of DataBeat monthly programmatic reports. |
| **In-App Dollar CPM Levels** | `Not published ($)` (Growth YoY only) | Await DataBeat or Singular release providing dollar levels rather than percentage growth alone. |
| **Display Dollar CPM Levels** | `Index / % YoY only` | Publish dollar levels only if a primary benchmark releases comparable Q1–Q4 open-market display rates. |
| **Open Programmatic Video (Q1–Q3)** | `Not published ($)` / `No data` | Await verified DataBeat monthly US programmatic video series. |
| **Q4 2026 Actuals (Oct–Nov)** | `Not published` (Display Forecast band only) | Daily 8 AM benchmark check (`benchmark_updater.py`) monitors DataBeat/ANA releases and updates Q4 once officially published. |

---

## h) Maintenance Schedule

- **Daily (Automated — 8:00 AM UTC):** Backend cron thread refreshes all 12 enabled news feeds/page-watch URLs and logs Q4 benchmark checks to `data/forecast_log.json`.
- **Every 14 Minutes (Automated):** Render self-ping keeps the API warm during active hours.
- **Quarterly / Upon Report Publication (Human + Automated Check):** Whenever ANA, DataBeat, AdRoll, or Singular release new quarterly benchmarks (such as final Q4 2026 actuals in January 2027), review the source URL, update `data/industry_trends.json` + `data/validation_report.csv`, and commit to `main` on GitHub Pages.

---

## i) Complete Benchmark & Reference Sources

1. **ANA Q3 2026 CTV Buyer Panel & TrueCPM** — Digiday (`2026-12-01`): https://digiday.com/media-buying/ad-tech-briefing-ctv-ad-costs-rose-nearly-20-in-q3-after-adjusting-for-quality/
2. **CTV Quality-Adjusted TrueCPM Mirror** — Urgent News (`2026-12-01`): https://urgent.news/2026/12/01/ad-tech-briefing-ctv-ad-costs-rose-nearly-20-in-q3-after-adjusting
3. **Publisher Exchange CTV Clearing Rates** — Webtonic / DataBeat (`2026-07`): https://www.webtonic.io/blog/ad-exchange-statistics
4. **Mobile vs Desktop June 2026 Publisher Rates** — NA Media Experts / DataBeat (`2026-07`): https://www.namediaexperts.com/blog-posts/programmatic-advertising-costs-cpm-cpc-cpv-2026
5. **Upfront CTV 2026–27 Primetime Rates** — Media Dynamics via NA Media Experts (`2026-08`): https://www.namediaexperts.com/blog-posts/ctv-advertising-benchmarks-2026-cpm-vcr-roas
6. **Mobile App Campaign CPMs (Q3 & Q2 2026)** — Singular Quarterly Reports (`2026-Q2` / `2026-Q3`): https://www.singular.net/quarterly-report-2026-q3/ and https://www.singular.net/quarterly-report-2026-q2/
7. **US Programmatic & In-App June 2026 YoY (+51.0% / +50.4%)** — PPC Land / DataBeat (`2026-07-01`): https://ppc.land/us-programmatic-cpms-gain-51-year-over-year-databeat-finds/
8. **January 2026 Post-Holiday Reset** — PPC Land / DataBeat (`2026-02-26`): https://ppc.land/p/b3de37ea-5446-4c69-83ec-5f2af44e3f6d/
9. **Prior-Year November 2025 Seasonal Lift Reference** — DataBeat (`2025-12`): https://databeat.io/blog/us-programmatic-trends-november-2025/
10. **Q4 2025 to Q1 2026 ANA Programmatic Blend** — Christoph Olivier Consulting (`2026-05`): https://christopholivierconsulting.com/programmatic-advertising-statistics/
11. **Display Prospecting Q1–Q3 Index & YoY Drops** — AdRoll via Palai Media (`2026-09-15`, primary Search Engine Land gated HTTP 403): https://palai.media/en/news/display-ad-costs-for-new-audiences-drop-45 and https://searchengineland.com/display-ad-costs-fall-ahead-of-the-holiday-shopping-rush-490265
12. **The Trade Desk Q1–Q3 2026 Revenue Context (Not CPM)** — AlphaSense / TTD (`2026-11-09`): https://www.alpha-sense.com/earnings/ttd/
13. **Chrome / Privacy Sandbox Policy** — Google Privacy Sandbox (`2026-12-03`): https://privacysandbox.com/
14. **Prebid.js Official Releases** — GitHub API (`2026-12-03`): https://github.com/prebid/Prebid.js/releases

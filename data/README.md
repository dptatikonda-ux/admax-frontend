# AdMax Intelligence Data Layer (`data/`)

**Data as of:** `2026-12-03`  
**Schema version:** `2.0.0`

## Files in This Folder

1. **`industry_trends.json`** — Verified 2025–2026 AdTech CPM & measurement records (Q1–Q4 2026). No estimates or merged conflicting series.
2. **`seasonality.json`** — Explicit Q4 2026 seasonal lift assumptions and Q3 base selection rules.
3. **`sources.json`** — News RSS/Atom & HTML-watch registry with Tier (1/2/3), active status, and scoring formula.
4. **`forecast_log.json`** — Append-only JSON log of timestamped forecast runs (starts empty `[]`).
5. **`metrics.json`** — Runtime thresholds, Yield Calculator formula & defaults, Prebid GitHub API URL, and unified guidance.

## Field Dictionary

Every metric or benchmark record follows a strict traceability schema:

| Field | Type | Description |
| :--- | :--- | :--- |
| `id` | string | Unique stable identifier (for example `ana_ctv_cpm`, `databeat_overall_yoy`). |
| `channel` | string | Market channel (`CTV`, `Display`, `Video`, `Mobile app`, `Upfront`, `All programmatic`). |
| `metric` | string | Exact measurement definition (for example `Average CPM`, `Quality-adjusted TrueCPM`). |
| `periods` | object | Key-value map of values keyed by named period (`"Q2 2026"`, `"Jun 2026"`). |
| `unit` | string | Explicit unit (`USD`, `% YoY`, `% MoM`, `%`, `Index`). |
| `change` | string | Headline delta across the stated comparison window. |
| `change_basis` | string | Explicit basis (`YoY`, `QoQ`, `MoM`, `Q2 to Q3 2026`, etc.). |
| `type` | enum | One of: `sourced`, `secondary`, `conflict`, `forecast`, `assumption`, `calculated`, `no_data`. |
| `source` | string | Human-readable publisher or research organization name. |
| `source_url` | string | Direct citation URL (empty only when `type = "no_data"`). |
| `source_date` | string | Publication or dataset date (`YYYY-MM-DD`, `YYYY-MM`, or quarter label). |
| `scope` | string | Exact cohort, sample size, or methodology caveats — protects against misreading. |

## News Scoring Formula (`sources.json`)

- **Tier 1 (Primary):** Base `95`
- **Tier 2 (Trade press):** Base `80`
- **Tier 3 (Aggregators & blogs):** Base `60` (leads only; never sole source for a figure)
- **Adjustments (clamped 0–100):**
  - `+3` if covered by 2 or more independent sources within 48 hours
  - `-10` if older than 30 days in a `pricing` or `deadline` category
  - `-15` if `is_vendor_content` is `true`
- UI displays Tier label and `"Corroborated by N sources"` only (never displays raw score as a percentage).

## How to Cite

> [Source Name], "[Metric] ([Period])", dated [source_date]. Retrieved via AdMax Intelligence (`data/industry_trends.json`, record `[id]`): [source_url]

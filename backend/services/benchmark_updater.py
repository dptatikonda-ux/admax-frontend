from __future__ import annotations

import json
import os
import re
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List


DATA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "data"))


def _fetch_text(url: str, timeout: int = 12) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "AdMaxIntelligenceBot/1.0 (+https://dptatikonda-ux.github.io/admax-frontend/)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def run_daily_benchmark_check() -> Dict[str, Any]:
    """
    Daily 8 AM job helper:
    a) checks enabled news sources & industry benchmark URLs for new Q4/quarterly publications,
    b) checks if any verified Q4 2026 CPM figure has been published (never fabricates Q4 from forecasts),
    c) appends an audit entry to data/forecast_log.json (and auto_update_log.json) with checked/found/changed counts.
    """
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    trends_path = os.path.join(DATA_DIR, "industry_trends.json")
    log_path = os.path.join(DATA_DIR, "forecast_log.json")

    checked: List[str] = []
    found: List[str] = []
    changed: List[str] = []

    if os.path.exists(trends_path):
        with open(trends_path, "r", encoding="utf-8") as f:
            trends = json.load(f)
    else:
        trends = {"records": []}

    # Check Q4/benchmark reference URLs for newly published Q4 2026 CPM figures
    q4_watch_urls = [
        "https://databeat.io/blog/us-programmatic-trends-november-2025/",
        "https://digiday.com/media-buying/ad-tech-briefing-ctv-ad-costs-rose-nearly-20-in-q3-after-adjusting-for-quality/",
    ]
    for url in q4_watch_urls:
        checked.append(url)
        try:
            html = _fetch_text(url)
            if re.search(r"Q4\s*2026[^.]{0,60}\$\d", html, re.I) or re.search(r"(October|November)\s+2026[^.]{0,60}\$\d", html, re.I):
                found.append(f"Potential Q4 2026 figure signal at {url} (queued for verification before publishing)")
        except Exception as e:
            found.append(f"Check deferred ({type(e).__name__}) for {url}")

    # Preserve "No verified figure" for Q4 2026 until verified source publication
    q4_rec = next((r for r in trends.get("records", []) if r.get("id") == "q4_2026_to_date"), None)
    if q4_rec and q4_rec.get("status") != "verified":
        q4_rec["last_checked_at"] = now_iso

    with open(trends_path, "w", encoding="utf-8") as f:
        json.dump(trends, f, indent=2)

    entry = {
        "logged_at": now_iso,
        "type": "scheduled_daily_8am_check",
        "checked_count": len(checked),
        "checked_urls": checked,
        "found": found if found else ["No new Q4 2026 verified CPM published yet; Q4 remains No verified figure."],
        "changed": changed,
    }

    logs: List[dict] = []
    if os.path.exists(log_path):
        try:
            with open(log_path, "r", encoding="utf-8") as f:
                existing = json.load(f)
                if isinstance(existing, list):
                    logs = existing
        except Exception:
            logs = []
    logs.append(entry)
    with open(log_path, "w", encoding="utf-8") as f:
        json.dump(logs[-50:], f, indent=2)

    return entry

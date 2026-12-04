from __future__ import annotations

import json
import os
import re
import threading
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

DATA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "data"))
BENCHMARK_DOC_TITLE = "admax_benchmarks_live_snapshot"
BENCHMARK_DOC_TYPE = "benchmark_snapshot"
_REFRESH_LOCK = threading.Lock()


def _fetch_text(url: str, timeout: int = 12) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _strip_html(raw: str) -> str:
    txt = re.sub(r"<style[\s\S]*?</style>|<script[\s\S]*?</script>|<[^>]+>", " ", raw or "", flags=re.I)
    return re.sub(r"\s+", " ", txt).strip()


def load_baseline_benchmarks() -> Dict[str, Any]:
    path = os.path.join(DATA_DIR, "inventory_benchmarks_2026.json")
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"[benchmark_updater] Failed reading baseline benchmarks: {e}")
    return {
        "schema_version": "3.0.0",
        "data_as_of": "2026-12-04",
        "kpis": [],
        "inventories": [],
        "quality_chart": {"viewability": [], "ivt": []},
        "sources": [],
    }


def _get_supabase():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_KEY")
    if not url or not key:
        return None
    from supabase import create_client
    return create_client(url, key)


def load_persisted_snapshot() -> Optional[Dict[str, Any]]:
    try:
        sb = _get_supabase()
        if sb is None:
            return None
        res = (
            sb.table("knowledge_docs")
            .select("id, content, title, doc_type")
            .eq("doc_type", BENCHMARK_DOC_TYPE)
            .order("id", desc=True)
            .limit(1)
            .execute()
        )
        rows = res.data or []
        if rows and rows[0].get("content"):
            parsed = json.loads(rows[0]["content"])
            baseline = load_baseline_benchmarks()
            if (
                isinstance(parsed, dict)
                and parsed.get("schema_version") == baseline.get("schema_version")
                and parsed.get("cpm_rates_table")
                and parsed.get("cpm_growth_table")
            ):
                return parsed
    except Exception as e:
        print(f"[benchmark_updater] Supabase load skipped: {e}")
    return None


def save_persisted_snapshot(snapshot: Dict[str, Any]) -> bool:
    try:
        sb = _get_supabase()
        if sb is None:
            return False
        payload_str = json.dumps(snapshot, ensure_ascii=False)
        existing = (
            sb.table("knowledge_docs")
            .select("id")
            .eq("doc_type", BENCHMARK_DOC_TYPE)
            .eq("title", BENCHMARK_DOC_TITLE)
            .limit(1)
            .execute()
        )
        rows = existing.data or []
        if rows:
            sb.table("knowledge_docs").update(
                {"content": payload_str, "tags": [f"year:{snapshot.get('auto_sync', {}).get('active_year', 2026)}"]}
            ).eq("id", rows[0]["id"]).execute()
        else:
            sb.table("knowledge_docs").insert(
                {
                    "title": BENCHMARK_DOC_TITLE,
                    "content": payload_str,
                    "doc_type": BENCHMARK_DOC_TYPE,
                    "tags": [f"year:{snapshot.get('auto_sync', {}).get('active_year', 2026)}"],
                }
            ).execute()
        return True
    except Exception as e:
        print(f"[benchmark_updater] Supabase save error: {e}")
        return False


def build_candidate_benchmark_urls(now: datetime) -> List[Tuple[str, str, str]]:
    """
    Generate upcoming monthly DataBeat & quarterly benchmark candidate URLs
    based on current date so Q4 completion & future quarters resolve automatically.
    Returns list of (month_label, report_title, url).
    """
    month_names = [
        "january", "february", "march", "april", "may", "june",
        "july", "august", "september", "october", "november", "december",
    ]
    candidates: List[Tuple[str, str, str]] = []
    # Check current month and previous two months automatically
    for delta in (0, 1, 2):
        m_idx = (now.month - 1 - delta) % 12
        yr = now.year - (1 if (now.month - 1 - delta) < 0 else 0)
        if yr < 2026 or (yr == 2026 and m_idx < 10):
            continue
        m_slug = month_names[m_idx]
        m_cap = m_slug.capitalize()
        # DataBeat monthly posts cover the prior month actuals (e.g., Dec 2026 data publishes Jan 2027,
        # or late-month Dec 2026 Trends post).
        url = f"https://databeat.io/blog/us-programmatic-trends-{m_slug}-{yr}/"
        title = f"DataBeat US Programmatic Trends — {m_cap} {yr}"
        candidates.append((f"{m_cap} {yr}", title, url))
    return candidates


def _extract_databeat_metrics(txt: str) -> Dict[str, str]:
    """Deterministically extract verified DataBeat YoY / MoM / Fill metrics literally present in text."""
    out: Dict[str, str] = {}
    if not txt:
        return out

    m_yoy = re.search(r"overall\s+CPMs?\s+(?:up|rose|gained|fell|declined|down)\s+(\d+(?:\.\d+)?)%(?:\s+year[- ]over[- ]year|\s+YoY)?", txt, re.I)
    if m_yoy:
        sign = "-" if any(w in m_yoy.group(0).lower() for w in ("fell", "declined", "down")) else "+"
        out["overall_yoy"] = f"{sign}{m_yoy.group(1)}% YoY"

    m_mom = re.search(r"(\d+(?:\.\d+)?)%\s+overall\s+CPM\s+(?:gain|decline|increase|drop)", txt, re.I)
    if m_mom:
        sign = "-" if any(w in m_mom.group(0).lower() for w in ("decline", "drop")) else "+"
        out["overall_mom"] = f"{sign}{m_mom.group(1)}% MoM"

    m_fill = re.search(r"fill\s+rate[,\s]+(?:up|down|rose|fell)\s+(\d+(?:\.\d+)?)%", txt, re.I)
    if m_fill:
        sign = "-" if any(w in m_fill.group(0).lower() for w in ("down", "fell")) else "+"
        out["fill_yoy"] = f"{sign}{m_fill.group(1)}% YoY"

    m_vid_yoy = re.search(r"Video\s+CPMs?\s+(?:gained|rose|up|fell|declined|down)\s+(\d+(?:\.\d+)?)%", txt, re.I)
    if m_vid_yoy:
        sign = "-" if any(w in m_vid_yoy.group(0).lower() for w in ("fell", "declined", "down")) else "+"
        out["video_cpm"] = f"{sign}{m_vid_yoy.group(1)}%"

    m_disp = re.search(r"Display\s+CPMs?\s+(?:gained|rose|up|fell|declined|down)\s+(\d+(?:\.\d+)?)%", txt, re.I)
    if m_disp:
        sign = "-" if any(w in m_disp.group(0).lower() for w in ("fell", "declined", "down")) else "+"
        out["display_cpm"] = f"{sign}{m_disp.group(1)}%"

    return out


def apply_calendar_rollover(snapshot: Dict[str, Any], now: datetime) -> Dict[str, Any]:
    """Automatically advance year/quarter window context after Q4 completes (no manual edits needed)."""
    current_q = (now.month - 1) // 3 + 1
    rolled_past_2026 = now.year > 2026
    snapshot.setdefault("auto_sync", {})
    snapshot["auto_sync"].update(
        {
            "active_year": now.year,
            "active_quarter": f"Q{current_q}",
            "q4_2026_completed": rolled_past_2026,
            "auto_rollover_active": True,
            "schedule": "Daily 08:00 UTC + stale-on-demand sync",
        }
    )
    return snapshot


def _upsert_source(snapshot: Dict[str, Any], title: str, url: str) -> None:
    sources = snapshot.setdefault("sources", [])
    if any(s.get("url") == url for s in sources):
        return
    sources.insert(0, {"title": title, "url": url})


def _apply_extracted_update(
    snapshot: Dict[str, Any],
    month_label: str,
    url: str,
    title: str,
    metrics: Dict[str, str],
) -> List[str]:
    changed: List[str] = []
    if not metrics:
        return changed

    _upsert_source(snapshot, title, url)
    overall = next((inv for inv in snapshot.get("inventories", []) if inv.get("id") == "overall"), None)

    # Determine whether this post completes Dec 2026 (Q4 final) or belongs to a 2027+ quarter
    if "2026" in month_label and ("December" in month_label or "January 2027" in month_label):
        target_q = "q4"
        tag_lbl = "Q4 Final Actual"
    elif "2027" in month_label:
        # Roll forward or attach latest verified update cleanly on Overall Market Q4/Latest slot
        target_q = "q4"
        tag_lbl = month_label
    else:
        target_q = "q4"
        tag_lbl = month_label

    if overall and metrics.get("overall_yoy"):
        chips = overall.setdefault(target_q, [])
        metric_key = f"CPM ({tag_lbl})"
        val_str = metrics["overall_yoy"] + (f" / {metrics['overall_mom']}" if metrics.get("overall_mom") else "")
        if not any(c.get("m") == metric_key and c.get("v") == val_str for c in chips):
            tone = "down" if val_str.startswith("-") else "up"
            chips = [c for c in chips if c.get("m") != metric_key]
            chips.insert(0, {"m": metric_key, "v": val_str, "t": tone})
            overall[target_q] = chips
            changed.append(f"{metric_key}: {val_str}")

        # Update top Overall CPM KPI card with newest verified reading
        kpis = snapshot.get("kpis", [])
        if kpis and kpis[0].get("id") == "overall_cpm":
            num_part = metrics["overall_yoy"].split(" ")[0]
            kpis[0]["value"] = num_part
            kpis[0]["sub"] = f"{metrics.get('overall_mom', 'Verified')} ({month_label})"
            kpis[0]["source"] = title
            kpis[0]["tone"] = "down" if num_part.startswith("-") else "up"

    if overall and metrics.get("fill_yoy"):
        chips = overall.setdefault(target_q, [])
        metric_key = f"Fill Rate ({tag_lbl})"
        val_str = metrics["fill_yoy"]
        if not any(c.get("m") == metric_key and c.get("v") == val_str for c in chips):
            chips = [c for c in chips if c.get("m") != metric_key]
            chips.append({"m": metric_key, "v": val_str, "t": "down" if val_str.startswith("-") else "up"})
            overall[target_q] = chips
            changed.append(f"{metric_key}: {val_str}")

        kpis = snapshot.get("kpis", [])
        if len(kpis) > 1 and kpis[1].get("id") == "fill_rate":
            kpis[1]["value"] = metrics["fill_yoy"].split(" ")[0]
            kpis[1]["sub"] = f"Verified ({month_label})"
            kpis[1]["source"] = title

    return changed


def run_daily_benchmark_check() -> Dict[str, Any]:
    """
    Daily 8 AM + stale-on-demand job:
    1) Checks upcoming DataBeat monthly programmatic URLs + primary watch URLs for newly published Q4/post-Q4 data.
    2) Applies calendar quarter rollover metadata automatically after Q4 completes.
    3) Persists verified updates cleanly into Supabase (knowledge_docs benchmark_snapshot) & local forecast_log.json.
    Never fabricates numbers that do not appear in a fetched source page.
    """
    with _REFRESH_LOCK:
        now = datetime.now(timezone.utc)
        now_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        today_str = now.strftime("%Y-%m-%d")

        snapshot = load_persisted_snapshot() or load_baseline_benchmarks()
        apply_calendar_rollover(snapshot, now)

        checked: List[str] = []
        found: List[str] = []
        changed: List[str] = []

        # Poll current & recent monthly DataBeat candidate URLs automatically
        for month_lbl, title, url in build_candidate_benchmark_urls(now):
            checked.append(url)
            try:
                raw = _fetch_text(url, timeout=10)
                txt = _strip_html(raw)
                extracted = _extract_databeat_metrics(txt)
                if extracted:
                    found.append(f"{month_lbl}: {extracted}")
                    # Only mutate November 2026 baseline once December 2026 / 2027 posts go live
                    if "November 2026" not in month_lbl:
                        updates = _apply_extracted_update(snapshot, month_lbl, url, title, extracted)
                        changed.extend(updates)
            except Exception as e:
                found.append(f"{month_lbl}: awaiting publication ({type(e).__name__})")

        snapshot["data_as_of"] = max(snapshot.get("data_as_of", "2026-12-04"), "2026-12-04")
        if changed:
            snapshot["data_as_of"] = today_str
        snapshot["auto_sync"]["last_checked_at"] = now_iso
        snapshot["auto_sync"]["checked_count"] = len(checked)
        snapshot["auto_sync"]["last_changed"] = changed

        persisted = save_persisted_snapshot(snapshot)

        # Preserve compatibility with data/industry_trends.json & data/forecast_log.json
        trends_path = os.path.join(DATA_DIR, "industry_trends.json")
        log_path = os.path.join(DATA_DIR, "forecast_log.json")
        if os.path.exists(trends_path):
            try:
                with open(trends_path, "r", encoding="utf-8") as f:
                    trends = json.load(f)
                q4_rec = next((r for r in trends.get("records", []) if r.get("id") == "q4_2026_to_date"), None)
                if q4_rec and q4_rec.get("status") != "verified":
                    q4_rec["last_checked_at"] = now_iso
                with open(trends_path, "w", encoding="utf-8") as f:
                    json.dump(trends, f, indent=2)
            except Exception:
                pass

        entry = {
            "logged_at": now_iso,
            "type": "scheduled_daily_benchmark_sync",
            "checked_count": len(checked),
            "checked_urls": checked,
            "found": found,
            "changed": changed,
            "supabase_persisted": persisted,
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
        try:
            with open(log_path, "w", encoding="utf-8") as f:
                json.dump(logs[-50:], f, indent=2)
        except Exception:
            pass

        return entry


def get_latest_benchmarks_payload() -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    snapshot = load_persisted_snapshot() or load_baseline_benchmarks()
    apply_calendar_rollover(snapshot, now)

    # If persisted snapshot hasn't been checked in >20h, refresh asynchronously in background
    last_checked = snapshot.get("auto_sync", {}).get("last_checked_at")
    stale = True
    if last_checked:
        try:
            dt = datetime.fromisoformat(last_checked.replace("Z", "+00:00"))
            stale = (now - dt).total_seconds() > 20 * 3600
        except Exception:
            stale = True

    if stale and not _REFRESH_LOCK.locked():
        threading.Thread(target=run_daily_benchmark_check, daemon=True).start()

    return snapshot

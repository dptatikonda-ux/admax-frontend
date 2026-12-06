import hashlib
import json
import os
import re
from calendar import timegm
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import feedparser
import httpx
from supabase import create_client

DATA_SOURCES_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "data", "sources.json")
)

# Fallback scoring parameters aligned with data/sources.json
TIER_BASE_SCORES = {1: 95, 2: 80, 3: 60}
TIER_LABELS = {1: "Primary", 2: "Trade press", 3: "Aggregator"}

CORE_ADTECH = [
    "programmatic", "adtech", "ad tech", "publisher", "advertiser",
    "prebid", "header bidding", "google ad manager", "gam", "dfp",
    "demand side", "supply side", "dsp", "ssp", "dmp",
    "ad exchange", "adx", "ad network", "ad server",
    "cpm", "rpm", "ecpm", "fill rate", "viewability",
    "bid request", "bid response", "auction", "floor price",
    "ads.txt", "sellers.json", "openrtb", "vast", "vpaid",
    "third party cookie", "first party data", "identity resolution",
    "privacy sandbox", "webkit", "uid2", "id5", "liveramp",
    "magnite", "pubmatic", "index exchange", "xandr",
    "trade desk", "criteo", "amazon publisher",
    "iab tech lab", "ad fraud", "invalid traffic",
    "contextual targeting", "audience targeting",
    "ad revenue", "monetization", "yield optimization",
    "ad operations", "adops", "trafficking", "line item", "prebid.js",
    "ctv", "connected tv", "supply-side", "demand-side", "ad-tech",
    "retail media", "amazon ads", "omid", "gpp", "tcf",
]

CRITICAL_KEYWORDS = [
    "breaking", "urgent", "outage", "down", "breach",
    "shutdown", "banned", "blocked", "deprecated", "sunsetting",
    "emergency", "critical", "zero day", "security vulnerability",
]

HIGH_KEYWORDS = [
    "major update", "new release", "launched", "announced",
    "third-party cookie", "privacy sandbox", "webkit", "prebid",
    "header bidding", "cpm", "revenue impact", "policy change",
    "floor price", "ads.txt", "sellers.json", "google ad manager",
    "new version", "breaking change", "release",
]


def get_supabase():
    return create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))


def load_sources_registry() -> Dict[str, Any]:
    if os.path.exists(DATA_SOURCES_PATH):
        try:
            with open(DATA_SOURCES_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"[news_service] Failed reading {DATA_SOURCES_PATH}: {e}")
    return {"sources": [], "scoring_formula": {"tier_bases": TIER_BASE_SCORES}}


def save_sources_registry(registry: Dict[str, Any]) -> None:
    try:
        with open(DATA_SOURCES_PATH, "w", encoding="utf-8") as f:
            json.dump(registry, f, indent=2)
    except Exception as e:
        print(f"[news_service] Could not persist {DATA_SOURCES_PATH}: {e}")


def strip_utm_params(url: str) -> str:
    """Remove all utm_* query parameters while preserving canonical URL structure."""
    if not url:
        return ""
    try:
        parsed = urlparse(url.strip())
        kept_qs = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=True)
            if not k.lower().startswith("utm_")
        ]
        cleaned = parsed._replace(query=urlencode(kept_qs, doseq=True), fragment="")
        return urlunparse(cleaned).rstrip("?")
    except Exception:
        return url.strip()


def normalize_title_tokens(title: str) -> set:
    return set(re.findall(r"[a-z0-9]+", (title or "").lower()))


def title_token_overlap(title_a: str, title_b: str) -> float:
    """Compute overlap ratio relative to the shorter normalized token set (0.0 to 1.0)."""
    a = normalize_title_tokens(title_a)
    b = normalize_title_tokens(title_b)
    if not a or not b:
        return 0.0
    return len(a & b) / float(min(len(a), len(b)))


def extract_published_iso(entry: Dict[str, Any]) -> str:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        try:
            return datetime.fromtimestamp(timegm(parsed), tz=timezone.utc).isoformat()
        except Exception:
            pass
    raw_dt = entry.get("published_at") or entry.get("created_at")
    if raw_dt:
        try:
            dt = datetime.fromisoformat(str(raw_dt).replace("Z", "+00:00"))
            return dt.astimezone(timezone.utc).isoformat()
        except Exception:
            pass
    return datetime.now(timezone.utc).isoformat()


def _parse_iso_utc(iso_str: Optional[str]) -> Optional[datetime]:
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def clean_text(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text or "")
    text = re.sub(r"https?://\S+\.(jpg|jpeg|png|gif|webp|svg)\S*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"\s*\[\.{3}\]\s*The post\s+.*$", "...", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*The post\s+.*?\s+appeared first on\s+.*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text)
    return text.strip()[:400]


NON_ADTECH_EXCLUSIONS = re.compile(
    r"(^game:\s|"
    r"sixteen terms in four groups|"
    r"\b(xbox|game pass|playstation|nintendo|dlc fighter|indie game|co-op|video game|esports)\b|"
    r"\b(snickers|big game spot|super bowl\s+\d+|nfl game draws|thanksgiving eve nfl|box office)\b|"
    r"\b(dei\b|employee attrition|wrongful termination|lanza\s+i-lab|compa[ñn][ií]a\s+especializada)\b)",
    re.I,
)

CORE_ADTECH_RX = re.compile(
    r"\b(?:"
    + "|".join(
        re.escape(k)
        for k in sorted(CORE_ADTECH, key=len, reverse=True)
    )
    + r")\b",
    re.I,
)


def is_adtech_relevant(title: str, summary: str) -> bool:
    t = (title or "").strip()
    s = (summary or "").strip()
    blob = f"{t} {s}"
    if NON_ADTECH_EXCLUSIONS.search(t) or NON_ADTECH_EXCLUSIONS.search(blob):
        return False
    return bool(CORE_ADTECH_RX.search(blob))


def get_importance(title: str, summary: str) -> str:
    text = f"{title} {summary}".lower()
    if any(k in text for k in CRITICAL_KEYWORDS):
        return "critical"
    if any(k in text for k in HIGH_KEYWORDS):
        return "high"
    return "medium"


def compute_article_score(
    tier: int,
    is_vendor_content: bool = False,
    corroborated_48h_count: int = 1,
    published_iso: Optional[str] = None,
    category: str = "",
    now_utc: Optional[datetime] = None,
) -> int:
    """
    Part 5 deterministic scoring rule:
    - Base: Tier 1 = 95, Tier 2 = 80, Tier 3 = 60
    - +3 if covered by >= 2 independent sources within 48 hours
    - -10 if older than 30 days and category in {'pricing', 'deadline'}
    - -15 if is_vendor_content is True
    - Clamped [0, 100]
    """
    score = TIER_BASE_SCORES.get(int(tier or 3), 60)
    if corroborated_48h_count >= 2:
        score += 3
    if is_vendor_content:
        score -= 15
    pub_dt = _parse_iso_utc(published_iso)
    ref_now = now_utc or datetime.now(timezone.utc)
    if pub_dt and (category or "").strip().lower() in ("pricing", "deadline"):
        age_days = (ref_now - pub_dt).total_seconds() / 86400.0
        if age_days > 30.0:
            score -= 10
    return max(0, min(100, int(score)))


def deduplicate_and_corroborate(
    articles: List[Dict[str, Any]],
    source_meta_map: Optional[Dict[str, Dict[str, Any]]] = None,
    overlap_threshold: float = 0.8,
) -> List[Dict[str, Any]]:
    """
    Strip utm_* parameters and group articles with >= 0.8 title token overlap.
    Computes corroborated_count within 48h across independent sources and returns canonical items.
    """
    meta_map = source_meta_map or {}
    groups: List[Dict[str, Any]] = []

    for art in articles:
        item = dict(art)
        item["url"] = strip_utm_params(item.get("url", ""))
        item["published_at"] = extract_published_iso(item)
        src_name = item.get("source") or "Unknown"
        src_info = meta_map.get(src_name, {})
        tier = int(item.get("tier") or src_info.get("tier") or 2)
        item["tier"] = tier
        item["tier_label"] = src_info.get("tier_label") or TIER_LABELS.get(tier, "Trade press")
        item["is_vendor_content"] = bool(
            item.get("is_vendor_content", src_info.get("is_vendor_content", False))
        )

        matched_group = None
        for g in groups:
            rep = g["canonical"]
            same_url = bool(item["url"] and rep.get("url") and item["url"] == rep.get("url"))
            if same_url or title_token_overlap(item.get("title", ""), rep.get("title", "")) >= overlap_threshold:
                matched_group = g
                break

        if matched_group is None:
            groups.append({"canonical": item, "members": [item]})
        else:
            matched_group["members"].append(item)
            # Promote higher authority (lower tier number) as canonical representative
            if item["tier"] < matched_group["canonical"]["tier"]:
                matched_group["canonical"] = item

    now_utc = datetime.now(timezone.utc)
    output: List[Dict[str, Any]] = []
    for g in groups:
        canon = dict(g["canonical"])
        members = g["members"]
        canon_dt = _parse_iso_utc(canon.get("published_at"))
        indep_sources_48h = set()
        all_sources = []
        for m in members:
            s = m.get("source") or "Unknown"
            if s not in all_sources:
                all_sources.append(s)
            m_dt = _parse_iso_utc(m.get("published_at"))
            if canon_dt and m_dt and abs((canon_dt - m_dt).total_seconds()) <= 48 * 3600:
                indep_sources_48h.add(s)
            elif not canon_dt:
                indep_sources_48h.add(s)

        corrob_count = max(1, len(indep_sources_48h))
        score = compute_article_score(
            tier=canon["tier"],
            is_vendor_content=canon["is_vendor_content"],
            corroborated_48h_count=corrob_count,
            published_iso=canon.get("published_at"),
            category=canon.get("category", ""),
            now_utc=now_utc,
        )
        canon["corroborated_count"] = len(all_sources)
        canon["corroborated_sources"] = all_sources
        canon["confidence"] = score
        canon["score"] = score
        output.append(canon)

    return output


def poll_html_change_watch(source_info: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Watch HTML page for changes when publisher provides no RSS feed (for example GAM release notes)."""
    url = source_info["feed_url"]
    with httpx.Client(follow_redirects=True, timeout=10.0) as client:
        resp = client.get(url, headers={"User-Agent": "AdMaxIntelligence/2.0"})
        resp.raise_for_status()
        digest = hashlib.sha256(resp.text.encode("utf-8", errors="ignore")).hexdigest()[:12]
        m = re.search(r"<title[^>]*>(.*?)</title>", resp.text, re.I | re.S)
        page_title = clean_text(m.group(1)) if m else source_info["name"]
        return [
            {
                "title": f"Google Ad Manager Release Notes (Tracked hash {digest})",
                "summary": f"Change-watched official GAM release notes page ({page_title}). Verify notes directly at source link.",
                "url": strip_utm_params(url),
                "source": source_info["name"],
                "category": source_info.get("category", "GAM"),
                "importance": "high",
                "published_at": datetime.now(timezone.utc).isoformat(),
            }
        ]


def fetch_and_store_news() -> int:
    registry = load_sources_registry()
    sources = registry.get("sources", [])
    source_meta_map = {s["name"]: s for s in sources}
    collected: List[Dict[str, Any]] = []
    skipped = 0
    now_iso = datetime.now(timezone.utc).isoformat()

    for src in sources:
        if not src.get("active"):
            continue
        mode = src.get("mode", "rss")
        try:
            if mode == "html_change_watch":
                entries = poll_html_change_watch(src)
                collected.extend(entries)
                src["status"] = "working"
                src["items_last_fetch"] = len(entries)
                src["last_successful_fetch"] = now_iso
                continue

            if mode == "rss":
                with httpx.Client(follow_redirects=True, timeout=12.0) as client:
                    resp = client.get(src["feed_url"], headers={"User-Agent": "AdMaxIntelligence/2.0"})
                    resp.raise_for_status()
                    body = resp.content
                parsed = feedparser.parse(body)
                if not parsed.entries:
                    src["status"] = "failing"
                    src["items_last_fetch"] = 0
                    src["notes"] = "Feed returned zero valid XML entries"
                    continue

                kept_for_src = 0
                for entry in parsed.entries[:8]:
                    title = (entry.get("title") or "").strip()
                    url = strip_utm_params((entry.get("link") or "").strip())
                    raw_sum = entry.get("summary") or entry.get("description") or ""
                    clean_sum = clean_text(raw_sum)
                    if not title or not url:
                        continue
                    if not is_adtech_relevant(title, clean_sum):
                        skipped += 1
                        continue
                    collected.append(
                        {
                            "title": title,
                            "summary": clean_sum,
                            "url": url,
                            "source": src["name"],
                            "category": src.get("category", "Industry"),
                            "importance": get_importance(title, clean_sum),
                            "published_at": extract_published_iso(entry),
                        }
                    )
                    kept_for_src += 1

                src["status"] = "working"
                src["items_last_fetch"] = len(parsed.entries)
                src["last_successful_fetch"] = now_iso
                src["notes"] = f"Verified valid XML ({kept_for_src} AdTech items kept)"
        except Exception as e:
            src["status"] = "failing"
            src["items_last_fetch"] = 0
            src["notes"] = f"Fetch failed: {str(e)[:120]}"
            print(f"[news_service] Error polling {src['name']}: {e}")

    save_sources_registry(registry)

    deduped = deduplicate_and_corroborate(collected, source_meta_map=source_meta_map)
    sb = get_supabase()
    saved = 0
    for item in deduped:
        try:
            sb.table("adtech_news").insert(
                {
                    "title": item["title"],
                    "summary": item["summary"],
                    "url": item["url"],
                    "source": item["source"],
                    "category": item["category"],
                    "importance": item["importance"],
                    "confidence": item["score"],
                    "published_at": item["published_at"],
                }
            ).execute()
            saved += 1
        except Exception:
            pass  # Duplicate URL in DB

    print(f"News fetch complete. Saved: {saved} | Skipped non-AdTech: {skipped}")
    # Purge any previously stored non-AdTech rows (e.g. legacy 'game' matching 'gam')
    try:
        existing_rows = (
            sb.table("adtech_news")
            .select("id, title, summary")
            .order("published_at", desc=True)
            .limit(120)
            .execute()
            .data
            or []
        )
        purged = 0
        for row in existing_rows:
            if not is_adtech_relevant(row.get("title", ""), row.get("summary", "")):
                sb.table("adtech_news").delete().eq("id", row["id"]).execute()
                purged += 1
        if purged:
            print(f"[news_service] Purged {purged} legacy non-AdTech rows from Supabase.")
    except Exception as e:
        print(f"[news_service] Legacy purge skipped: {e}")

    return saved


def get_sources_health() -> List[Dict[str, Any]]:
    registry = load_sources_registry()
    return registry.get("sources", [])


def get_latest_news(limit: int = 50) -> List[Dict[str, Any]]:
    registry = load_sources_registry()
    source_meta_map = {s["name"]: s for s in registry.get("sources", [])}
    sb = get_supabase()
    result = (
        sb.table("adtech_news")
        .select("*")
        .order("published_at", desc=True)
        .limit(max(limit, 80))
        .execute()
    )
    rows = result.data or []
    filtered = [
        r for r in rows
        if is_adtech_relevant(r.get("title", ""), r.get("summary", ""))
    ]
    return deduplicate_and_corroborate(filtered, source_meta_map=source_meta_map)[:limit]

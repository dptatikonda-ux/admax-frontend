import feedparser
import os
import re
from datetime import datetime, timezone
from supabase import create_client

def get_supabase():
    return create_client(
        os.getenv("SUPABASE_URL"),
        os.getenv("SUPABASE_KEY")
    )

# ONLY pure AdTech sources — no general news
ADTECH_FEEDS = [
    # Core AdTech Industry
    {"url": "https://www.adexchanger.com/feed/", "source": "AdExchanger", "category": "Industry"},
    {"url": "https://digiday.com/feed/", "source": "Digiday", "category": "Industry"},
    {"url": "https://www.mediapost.com/rss/", "source": "MediaPost", "category": "Industry"},
    {"url": "https://www.thedrum.com/rss", "source": "The Drum", "category": "Industry"},

    # Prebid & Header Bidding
    {"url": "https://prebid.org/feed.xml", "source": "Prebid.org", "category": "Prebid"},

    # Google & Privacy Sandbox
    {"url": "https://blog.chromium.org/feeds/posts/default", "source": "Chromium Blog", "category": "Privacy"},

    # IAB & Standards
    {"url": "https://iabtechlab.com/feed/", "source": "IAB Tech Lab", "category": "Standards"},
    {"url": "https://www.iab.com/feed/", "source": "IAB", "category": "Standards"},

    # Publisher Monetization
    {"url": "https://www.niemanlab.org/feed/", "source": "Nieman Lab", "category": "Publishing"},
]

# AdTech relevance filter — article must contain at least one of these
ADTECH_RELEVANCE_KEYWORDS = [
    "ad", "ads", "adtech", "advertising", "programmatic", "publisher",
    "prebid", "header bidding", "cpm", "rpm", "yield", "monetization",
    "dsp", "ssp", "dmp", "adx", "google ad", "gam", "dfp",
    "cookie", "privacy", "tracking", "identity", "targeting",
    "viewability", "impression", "auction", "bid", "floor price",
    "revenue", "inventory", "demand", "supply", "adops",
    "iab", "openrtb", "vast", "vpaid", "ads.txt", "sellers.json",
    "ott", "ctv", "video ad", "display ad", "native ad",
    "amazon", "magnite", "pubmatic", "index exchange", "xandr",
    "criteo", "trade desk", "mediamath", "appnexus"
]

# Keywords that make an article CRITICAL
CRITICAL_KEYWORDS = [
    "breaking", "urgent", "outage", "down", "breach", "security",
    "shutdown", "banned", "blocked", "deprecated", "sunsetting",
    "emergency", "critical update", "zero day"
]

# Keywords that make an article HIGH importance
HIGH_KEYWORDS = [
    "major update", "new release", "launched", "announced",
    "cookie deprecation", "third-party cookie", "privacy sandbox",
    "prebid", "header bidding", "cpm drop", "revenue impact",
    "policy change", "algorithm update", "floor price",
    "ads.txt", "sellers.json", "openrtb", "new standard",
    "google ad manager", "amazon", "magnite", "index exchange"
]

def clean_text(text: str) -> str:
    # Remove HTML tags
    text = re.sub(r'<[^>]+>', '', text)
    # Remove image URLs
    text = re.sub(r'https?://\S+\.(jpg|jpeg|png|gif|webp|svg)\S*', '', text, flags=re.IGNORECASE)
    # Remove all URLs
    text = re.sub(r'https?://\S+', '', text)
    # Remove extra whitespace
    text = re.sub(r'\s+', ' ', text)
    return text.strip()[:400]

def is_adtech_relevant(title: str, summary: str) -> bool:
    text = (title + " " + summary).lower()
    
    # MUST contain at least one core AdTech term
    core_adtech = [
        "programmatic", "adtech", "ad tech", "publisher", "advertiser",
        "prebid", "header bidding", "google ad manager", "gam", "dfp",
        "demand side", "supply side", "dsp", "ssp", "dmp", "cdp",
        "ad exchange", "adx", "ad network", "ad server",
        "cpm", "rpm", "ecpm", "fill rate", "viewability",
        "bid request", "bid response", "auction", "floor price",
        "ads.txt", "sellers.json", "openrtb", "vast", "vpaid",
        "third party cookie", "first party data", "identity resolution",
        "privacy sandbox", "topics api", "protected audience",
        "unified id", "uid2", "id5", "liveramp", "ramp id",
        "magnite", "pubmatic", "index exchange", "xandr", "appnexus",
        "trade desk", "criteo", "amazon publisher", "amazon tam",
        "iab tech lab", "media rating council", "mrc",
        "ad fraud", "invalid traffic", "ivt", "brand safety",
        "contextual targeting", "audience targeting", "retargeting",
        "video advertising", "display advertising", "native advertising",
        "ad revenue", "monetization", "yield optimization",
        "ad operations", "adops", "trafficking", "line item",
        "header bidding wrapper", "prebid.js", "amazon uam"
    ]
    
    return any(k in text for k in core_adtech)

def get_importance(title: str, summary: str) -> str:
    text = (title + " " + summary).lower()
    if any(k in text for k in CRITICAL_KEYWORDS):
        return "critical"
    if any(k in text for k in HIGH_KEYWORDS):
        return "high"
    return "medium"

def get_ai_summary(title: str, summary: str) -> str:
    try:
        from groq import Groq
        client = Groq(api_key=os.getenv("GROQ_API_KEY"))
        prompt = f"""You are a senior AdTech Operations expert. Summarize this article in exactly 2 sentences.
Focus on: what specifically changed, why it matters to publishers and AdOps teams, and revenue impact.
Be direct, technical, and actionable. No fluff.

Title: {title}
Content: {summary}

Return only the 2-sentence summary. Nothing else."""

        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=150,
            temperature=0.1
        )
        return response.choices[0].message.content.strip()
    except Exception:
        return summary[:300]

def fetch_and_store_news():
    sb = get_supabase()
    saved = 0
    skipped = 0
    errors = []

    for feed_info in ADTECH_FEEDS:
        try:
            feed = feedparser.parse(feed_info["url"])
            if not feed.entries:
                print(f"No entries from {feed_info['source']}")
                continue

            for entry in feed.entries[:6]:
                title = entry.get("title", "").strip()
                url = entry.get("link", "").strip()
                raw_summary = entry.get("summary", entry.get("description", ""))
                clean_summary = clean_text(raw_summary)

                if not title or not url:
                    continue

                # Skip non-AdTech articles
                if not is_adtech_relevant(title, clean_summary):
                    skipped += 1
                    continue

                importance = get_importance(title, clean_summary)

                # AI summary for high/critical only (saves Groq quota)
                if importance in ["critical", "high"]:
                    ai_summary = get_ai_summary(title, clean_summary)
                else:
                    ai_summary = clean_summary

                try:
                    sb.table("adtech_news").insert({
                        "title": title,
                        "summary": ai_summary,
                        "url": url,
                        "source": feed_info["source"],
                        "category": feed_info["category"],
                        "importance": importance,
                        "published_at": datetime.now(timezone.utc).isoformat()
                    }).execute()
                    saved += 1
                except Exception:
                    pass  # duplicate URL, skip silently

        except Exception as e:
            errors.append(f"{feed_info['source']}: {str(e)}")

    print(f"News fetch complete. Saved {saved} | Skipped non-AdTech: {skipped}")
    if errors:
        print(f"Feed errors: {errors}")
    return saved

def get_latest_news(limit: int = 50):
    sb = get_supabase()
    result = sb.table("adtech_news")\
        .select("*")\
        .order("created_at", desc=True)\
        .limit(limit)\
        .execute()
    return result.data
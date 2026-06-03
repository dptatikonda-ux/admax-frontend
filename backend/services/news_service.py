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

ADTECH_FEEDS = [
    {"url": "https://www.adexchanger.com/feed/", "source": "AdExchanger", "category": "Industry"},
    {"url": "https://digiday.com/feed/", "source": "Digiday", "category": "Industry"},
    {"url": "https://www.mediapost.com/rss/", "source": "MediaPost", "category": "Industry"},
    {"url": "https://www.thedrum.com/rss", "source": "The Drum", "category": "Industry"},
    {"url": "https://prebid.org/feed.xml", "source": "Prebid.org", "category": "Prebid"},
    {"url": "https://blog.chromium.org/feeds/posts/default", "source": "Chromium Blog", "category": "Privacy"},
    {"url": "https://iabtechlab.com/feed/", "source": "IAB Tech Lab", "category": "Standards"},
    {"url": "https://www.iab.com/feed/", "source": "IAB", "category": "Standards"},
    {"url": "https://www.niemanlab.org/feed/", "source": "Nieman Lab", "category": "Publishing"},
    {"url": "https://www.exchangewire.com/feed/", "source": "ExchangeWire", "category": "Industry"},
    {"url": "https://martechseries.com/feed/", "source": "MarTech Series", "category": "Industry"},
    {"url": "https://www.adweek.com/feed/", "source": "Adweek", "category": "Industry"},
]

CORE_ADTECH = [
    "programmatic", "adtech", "ad tech", "publisher", "advertiser",
    "prebid", "header bidding", "google ad manager", "gam", "dfp",
    "demand side", "supply side", "dsp", "ssp", "dmp",
    "ad exchange", "adx", "ad network", "ad server",
    "cpm", "rpm", "ecpm", "fill rate", "viewability",
    "bid request", "bid response", "auction", "floor price",
    "ads.txt", "sellers.json", "openrtb", "vast", "vpaid",
    "third party cookie", "first party data", "identity resolution",
    "privacy sandbox", "topics api", "protected audience",
    "unified id", "uid2", "id5", "liveramp",
    "magnite", "pubmatic", "index exchange", "xandr",
    "trade desk", "criteo", "amazon publisher",
    "iab tech lab", "ad fraud", "invalid traffic",
    "contextual targeting", "audience targeting",
    "ad revenue", "monetization", "yield optimization",
    "ad operations", "adops", "trafficking", "line item",
    "header bidding wrapper", "prebid.js"
]

CRITICAL_KEYWORDS = [
    "breaking", "urgent", "outage", "down", "breach",
    "shutdown", "banned", "blocked", "deprecated", "sunsetting"
]

HIGH_KEYWORDS = [
    "major update", "new release", "launched", "announced",
    "cookie deprecation", "third-party cookie", "privacy sandbox",
    "prebid", "header bidding", "cpm drop", "revenue impact",
    "policy change", "algorithm update", "floor price",
    "ads.txt", "sellers.json", "google ad manager"
]

def clean_text(text: str) -> str:
    text = re.sub(r'<[^>]+>', '', text)
    text = re.sub(r'https?://\S+\.(jpg|jpeg|png|gif|webp|svg)\S*', '', text, flags=re.IGNORECASE)
    text = re.sub(r'https?://\S+', '', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()[:400]

def is_adtech_relevant(title: str, summary: str) -> bool:
    text = (title + " " + summary).lower()
    return any(k in text for k in CORE_ADTECH)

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
        prompt = f"""You are a senior AdTech expert. Summarize in exactly 2 sentences.
Focus on: what changed, why it matters to publishers/AdOps, revenue impact.
Be direct and technical.

Title: {title}
Content: {summary}

Return only the 2-sentence summary."""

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

    for feed_info in ADTECH_FEEDS:
        try:
            feed = feedparser.parse(feed_info["url"])
            if not feed.entries:
                continue

            for entry in feed.entries[:6]:
                title = entry.get("title", "").strip()
                url = entry.get("link", "").strip()
                raw_summary = entry.get("summary", entry.get("description", ""))
                clean_summary = clean_text(raw_summary)

                if not title or not url:
                    continue

                if not is_adtech_relevant(title, clean_summary):
                    continue

                importance = get_importance(title, clean_summary)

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
                    pass

        except Exception as e:
            print(f"Error fetching {feed_info['source']}: {e}")

    print(f"News fetch complete. Saved {saved} new articles.")
    return saved

def get_latest_news(limit: int = 50):
    sb = get_supabase()
    result = sb.table("adtech_news")\
        .select("*")\
        .order("created_at", desc=True)\
        .limit(limit)\
        .execute()
    return result.data
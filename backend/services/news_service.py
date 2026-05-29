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
    # Core AdTech
    {"url": "https://www.adexchanger.com/feed/", "source": "AdExchanger", "category": "Industry"},
    {"url": "https://digiday.com/feed/", "source": "Digiday", "category": "Industry"},
    {"url": "https://marketingland.com/feed", "source": "Marketing Land", "category": "Industry"},
    {"url": "https://www.thedrum.com/rss", "source": "The Drum", "category": "Industry"},
    {"url": "https://www.businessinsider.com/rss", "source": "Business Insider", "category": "Industry"},

    # Prebid & Header Bidding
    {"url": "https://prebid.org/feed.xml", "source": "Prebid.org", "category": "Prebid"},

    # Google & Privacy
    {"url": "https://blog.chromium.org/feeds/posts/default", "source": "Chromium Blog", "category": "Privacy"},
    {"url": "https://privacysandbox.com/feed.xml", "source": "Privacy Sandbox", "category": "Privacy"},

    # IAB & Standards
    {"url": "https://iabtechlab.com/feed/", "source": "IAB Tech Lab", "category": "Standards"},
    {"url": "https://www.iab.com/feed/", "source": "IAB", "category": "Standards"},

    # Publisher & Monetization
    {"url": "https://www.niemanlab.org/feed/", "source": "Nieman Lab", "category": "Publishing"},
    {"url": "https://www.inma.org/rss/", "source": "INMA", "category": "Publishing"},
]

# Keywords that make an article CRITICAL
CRITICAL_KEYWORDS = [
    "breaking", "urgent", "emergency", "outage", "down", "breach",
    "shutdown", "banned", "blocked", "deprecated", "sunsetting"
]

# Keywords that make an article HIGH importance
HIGH_KEYWORDS = [
    "major update", "new release", "launched", "announced", "privacy",
    "cookie deprecation", "third-party cookie", "google", "prebid",
    "header bidding", "CPM", "revenue", "IAB", "policy change",
    "algorithm", "auction", "floor price", "ads.txt", "sellers.json"
]

def clean_text(text: str) -> str:
    text = re.sub(r'<[^>]+>', '', text)
    text = re.sub(r'https?://\S+\.(jpg|jpeg|png|gif|webp|svg)\S*', '', text, flags=re.IGNORECASE)
    text = re.sub(r'https?://\S+', '', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()[:400]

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
        prompt = f"""You are an AdTech expert. Summarize this article in 2 sentences max.
Focus on: what changed, why it matters to publishers/AdOps teams, revenue impact.
Be direct and technical.

Title: {title}
Content: {summary}

Return only the 2-sentence summary, nothing else."""

        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=120,
            temperature=0.1
        )
        return response.choices[0].message.content.strip()
    except Exception:
        return summary[:300]

def fetch_and_store_news():
    sb = get_supabase()
    saved = 0
    errors = []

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

                importance = get_importance(title, clean_summary)

                # Generate AI summary for high/critical articles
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
                    pass  # duplicate URL, skip

        except Exception as e:
            errors.append(f"{feed_info['source']}: {str(e)}")

    print(f"News fetch complete. Saved {saved} new articles.")
    if errors:
        print(f"Errors: {errors}")
    return saved

def get_latest_news(limit: int = 50):
    sb = get_supabase()
    result = sb.table("adtech_news")\
        .select("*")\
        .order("created_at", desc=True)\
        .limit(limit)\
        .execute()
    return result.data
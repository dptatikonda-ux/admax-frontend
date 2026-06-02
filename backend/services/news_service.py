import feedparser
import os
import re
from datetime import datetime, timezone
from supabase import create_client
from groq import Groq

# ---------------------------------------------------------
# GLOBAL CACHING (Performance Optimization)
# ---------------------------------------------------------
SUPABASE_CLIENT = None
GROQ_CLIENT = None

def get_supabase():
    global SUPABASE_CLIENT
    if not SUPABASE_CLIENT:
        SUPABASE_CLIENT = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))
    return SUPABASE_CLIENT

def get_groq():
    global GROQ_CLIENT
    if not GROQ_CLIENT:
        GROQ_CLIENT = Groq(api_key=os.getenv("GROQ_API_KEY"))
    return GROQ_CLIENT

# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------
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
]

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

CRITICAL_KEYWORDS = [
    "breaking", "urgent", "outage", "down", "breach", "security",
    "shutdown", "banned", "blocked", "deprecated", "sunsetting",
    "emergency", "critical update", "zero day"
]

HIGH_KEYWORDS = [
    "major update", "new release", "launched", "announced",
    "cookie deprecation", "third-party cookie", "privacy sandbox",
    "prebid", "header bidding", "cpm drop", "revenue impact",
    "policy change", "algorithm update", "floor price",
    "ads.txt", "sellers.json", "openrtb", "new standard",
    "google ad manager", "amazon", "magnite", "index exchange"
]

# Compile regex patterns for strict word boundary matching (\b)
RELEVANCE_PATTERN = re.compile(r'\b(?:' + '|'.join(map(re.escape, ADTECH_RELEVANCE_KEYWORDS)) + r')\b')
CRITICAL_PATTERN = re.compile(r'\b(?:' + '|'.join(map(re.escape, CRITICAL_KEYWORDS)) + r')\b')
HIGH_PATTERN = re.compile(r'\b(?:' + '|'.join(map(re.escape, HIGH_KEYWORDS)) + r')\b')

# ---------------------------------------------------------
# HELPER FUNCTIONS
# ---------------------------------------------------------
def clean_text(text: str) -> str:
    text = re.sub(r'<[^>]+>', '', text)
    text = re.sub(r'https?://\S+\.(jpg|jpeg|png|gif|webp|svg)\S*', '', text, flags=re.IGNORECASE)
    text = re.sub(r'https?://\S+', '', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()[:400]

def is_adtech_relevant(title: str, summary: str) -> bool:
    text = (title + " " + summary).lower()
    return bool(RELEVANCE_PATTERN.search(text))

def get_importance(title: str, summary: str) -> str:
    text = (title + " " + summary).lower()
    if CRITICAL_PATTERN.search(text):
        return "critical"
    if HIGH_PATTERN.search(text):
        return "high"
    return "medium"

def get_ai_summary(title: str, summary: str) -> str:
    try:
        client = get_groq()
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
    except Exception as e:
        print(f"AI Summary failed: {e}")
        return summary[:300]

# ---------------------------------------------------------
# MAIN EXECUTION
# ---------------------------------------------------------
def fetch_and_store_news():
    sb = get_supabase()
    saved = 0
    skipped = 0
    duplicates = 0
    errors = []

    # PRE-FETCH: Get last 200 URLs to avoid expensive duplicate processing
    try:
        recent_news = sb.table("adtech_news").select("url").order("created_at", desc=True).limit(200).execute()
        existing_urls = {item["url"] for item in recent_news.data}
    except Exception as e:
        print(f"Failed to fetch existing URLs: {e}")
        existing_urls = set()

    for feed_info in ADTECH_FEEDS:
        try:
            feed = feedparser.parse(feed_info["url"])
            if not feed.entries:
                continue

            for entry in feed.entries[:6]:
                title = entry.get("title", "").strip()
                url = entry.get("link", "").strip()
                
                if not title or not url:
                    continue

                # 1. Immediate Duplicate Check (Saves LLM tokens & Time)
                if url in existing_urls:
                    duplicates += 1
                    continue

                raw_summary = entry.get("summary", entry.get("description", ""))
                clean_summary = clean_text(raw_summary)

                # 2. Strict AdTech Relevance Check
                if not is_adtech_relevant(title, clean_summary):
                    skipped += 1
                    continue

                importance = get_importance(title, clean_summary)

                # 3. AI Summary Generation
                if importance in ["critical", "high"]:
                    ai_summary = get_ai_summary(title, clean_summary)
                else:
                    ai_summary = clean_summary

                # 4. Database Insertion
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
                    
                    existing_urls.add(url) # Add to local cache to prevent mid-loop duplicates
                    saved += 1
                except Exception as e:
                    print(f"DB Insert Error for {url}: {e}")

        except Exception as e:
            errors.append(f"{feed_info['source']}: {str(e)}")

    print(f"✅ Fetch complete. Saved: {saved} | Duplicates skipped: {duplicates} | Irrelevant skipped: {skipped}")
    if errors:
        print(f"⚠️ Feed errors: {errors}")
    return saved

def get_latest_news(limit: int = 50):
    sb = get_supabase()
    try:
        result = sb.table("adtech_news")\
            .select("*")\
            .order("created_at", desc=True)\
            .limit(limit)\
            .execute()
        return result.data
    except Exception as e:
        print(f"Error fetching latest news: {e}")
        return []
from fastapi import APIRouter
from pydantic import BaseModel
from groq import Groq
from ddgs import DDGS
import os

router = APIRouter()

def search_web(query: str) -> str:
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=4))
        if not results:
            return ""
        formatted = []
        for r in results:
            formatted.append(f"Source: {r['href']}\n{r['title']}\n{r['body']}")
        return "\n\n".join(formatted)
    except Exception:
        return ""

def needs_search(message: str) -> bool:
    # Always search for AdTech questions to get 2026 accurate data
    adtech_topics = [
        # Versions and updates
        "version", "latest", "current", "update", "release", "new",
        "2025", "2026", "today", "recent", "changed", "announced",
        "launched", "deprecated", "sunsetting",

        # Products that change frequently
        "prebid", "gam", "google ad manager", "google ads",
        "amazon", "magnite", "pubmatic", "index exchange",
        "xandr", "criteo", "trade desk", "openx",
        "chrome", "chromium", "privacy sandbox",
        "iab", "openrtb", "tcf", "gpp",

        # Topics that need current data
        "cpm", "rpm", "floor price", "bid", "auction",
        "cookie", "third party", "first party", "identity",
        "uid2", "id5", "liveramp", "unified id",
        "core web vitals", "page experience",
        "ads.txt", "sellers.json", "app-ads.txt",

        # News and trends
        "news", "trend", "industry", "market", "report",
        "benchmark", "average cpm", "fill rate",
        "header bidding", "waterfall", "wrapper",
        "viewability", "invalid traffic", "brand safety"
    ]
    return any(k in message.lower() for k in adtech_topics)

router = APIRouter()

class ChatRequest(BaseModel):
    message: str
    session_id: str = "default"
    history: list = []

@router.post("/chat")
async def chat(req: ChatRequest):
    client = Groq(api_key=os.getenv("GROQ_API_KEY"))

    prompt_path = os.path.join(
        os.path.dirname(__file__),
        "../prompts/adops_system.txt"
    )
    system_prompt = open(prompt_path, encoding="utf-8").read()

    # Add web search context if question needs current info
    extra_context = ""
    if needs_search(req.message):
        search_results = search_web(req.message + " AdTech 2026")
        if search_results:
            extra_context = f"""
\n\nCURRENT WEB SEARCH RESULTS (use these for up-to-date information):
{search_results}
\nUse the above search results to give an accurate, current answer.
"""

    full_system = system_prompt + extra_context

    messages = [{"role": "system", "content": full_system}]
    messages += req.history
    messages.append({"role": "user", "content": req.message})

    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=messages,
        max_tokens=2000,
        temperature=0.3
    )

    return {
        "reply": response.choices[0].message.content,
        "session_id": req.session_id
    }
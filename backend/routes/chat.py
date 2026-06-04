from fastapi import APIRouter
from pydantic import BaseModel
from ddgs import DDGS
import os
import google.generativeai as genai

router = APIRouter()


def search_web(query: str) -> str:
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=4))

        if not results:
            return ""

        formatted = []

        for r in results:
            formatted.append(
                f"Source: {r['href']}\n"
                f"Title: {r['title']}\n"
                f"{r['body']}"
            )

        return "\n\n".join(formatted)

    except Exception as e:
        print(f"Web Search Error: {e}")
        return ""


def search_knowledge(query: str) -> str:
    try:
        from services.embed_service import search_knowledge_base

        results = search_knowledge_base(query)

        if not results:
            return ""

        formatted = []

        for r in results:
            source_info = f" ({r.get('url', '')})" if r.get("url") else ""

            formatted.append(
                f"[{r['type'].upper()} from {r['source']}{source_info}]\n"
                f"Title: {r['title']}\n"
                f"{r['content']}"
            )

        return "\n\n".join(formatted)

    except Exception as e:
        print(f"Knowledge Search Error: {e}")
        return ""


def save_chat(session_id: str, role: str, content: str):
    try:
        from supabase import create_client

        sb = create_client(
            os.getenv("SUPABASE_URL"),
            os.getenv("SUPABASE_KEY")
        )

        sb.table("chat_sessions").insert({
            "session_id": session_id,
            "role": role,
            "content": content
        }).execute()

    except Exception as e:
        print(f"Save Chat Error: {e}")


def needs_search(message: str) -> bool:
    adtech_topics = [
        "version", "latest", "current", "update", "release", "new",
        "2025", "2026", "today", "recent", "changed", "announced",
        "launched", "deprecated", "sunsetting",

        "gam", "google ad manager", "google ads", "adx",
        "adsense", "ad exchange", "line item", "creative",
        "key value", "inventory", "ad unit",

        "prebid", "header bidding", "wrapper", "waterfall",
        "bid", "auction", "bidder", "price granularity",

        "amazon", "aps", "magnite", "pubmatic", "index exchange",
        "xandr", "criteo", "trade desk", "openx",
        "sharethrough", "next millennium", "epsilon",

        "cookie", "third party", "first party", "identity",
        "uid2", "id5", "liveramp", "unified id",
        "privacy sandbox", "chrome", "chromium",
        "tcf", "gpp", "iab", "openrtb",

        "cpm", "rpm", "ecpm", "fill rate",
        "floor price", "yield", "revenue",
        "monetization", "publisher", "forecast",

        "video", "vast", "vpaid", "outstream",
        "instream", "video player", "video demand",

        "viewability", "invalid traffic",
        "brand safety", "ads.txt", "app-ads.txt",
        "sellers.json", "core web vitals",

        "news", "trend", "industry", "market",
        "report", "benchmark", "average cpm",
        "programmatic", "advertising"
    ]

    return any(k in message.lower() for k in adtech_topics)


class ChatRequest(BaseModel):
    message: str
    session_id: str = "default"
    history: list = []


@router.post("/chat")
async def chat(req: ChatRequest):

    genai.configure(
        api_key=os.getenv("GEMINI_API_KEY")
    )

    prompt_path = os.path.join(
        os.path.dirname(__file__),
        "../prompts/adops_system.txt"
    )

    with open(prompt_path, encoding="utf-8") as f:
        system_prompt = f.read()

    kb_context = search_knowledge(req.message)

    web_context = ""

    if needs_search(req.message):
        web_context = search_web(
            req.message + " AdTech 2026"
        )

    extra_context = ""

    if kb_context:
        extra_context += f"""

═══════════════════════════════
KNOWLEDGE BASE RESULTS (verified AdTech data):
{kb_context}
═══════════════════════════════
"""

    if web_context:
        extra_context += f"""

═══════════════════════════════
LIVE WEB SEARCH RESULTS (current 2026 data):
{web_context}
═══════════════════════════════
"""

    if extra_context:
        extra_context += """

IMPORTANT:
Use the above sources.
Always cite your sources.
Format citations as:
[Source: name, URL]
"""

    full_system = system_prompt + extra_context

    prompt = f"""
{full_system}

User Question:
{req.message}
"""

    model = genai.GenerativeModel(
        "gemini-2.5-flash"
    )

    response = model.generate_content(prompt)

    reply = response.text

    save_chat(
        req.session_id,
        "user",
        req.message
    )

    save_chat(
        req.session_id,
        "assistant",
        reply
    )

    return {
        "reply": reply,
        "session_id": req.session_id,
        "sources_used": {
            "knowledge_base": bool(kb_context),
            "web_search": bool(web_context)
        }
    }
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
            formatted.append(f"Source: {r['href']}\nTitle: {r['title']}\n{r['body']}")
        return "\n\n".join(formatted)
    except Exception:
        return ""

def search_knowledge(query: str) -> str:
    try:
        from services.embed_service import search_knowledge_base
        results = search_knowledge_base(query)
        if not results:
            return ""
        formatted = []
        for r in results:
            source_info = f" ({r.get('url', '')})" if r.get('url') else ""
            formatted.append(
                f"[{r['type'].upper()} from {r['source']}{source_info}]\n"
                f"Title: {r['title']}\n{r['content']}"
            )
        return "\n\n".join(formatted)
    except Exception:
        return ""

def save_chat(session_id: str, role: str, content: str):
    try:
        import os
        from supabase import create_client
        sb = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))
        sb.table("chat_sessions").insert({
            "session_id": session_id,
            "role": role,
            "content": content
        }).execute()
    except Exception:
        pass

def needs_search(message: str) -> bool:
    adtech_topics = [
        "version", "latest", "current", "update", "release", "new",
        "2025", "2026", "today", "recent", "changed", "announced",
        "launched", "deprecated", "sunsetting",
        "prebid", "gam", "google ad manager", "google ads",
        "amazon", "magnite", "pubmatic", "index exchange",
        "xandr", "criteo", "trade desk", "openx",
        "chrome", "chromium", "privacy sandbox",
        "iab", "openrtb", "tcf", "gpp",
        "cpm", "rpm", "floor price", "bid", "auction",
        "cookie", "third party", "first party", "identity",
        "uid2", "id5", "liveramp", "unified id",
        "core web vitals", "ads.txt", "sellers.json",
        "news", "trend", "industry", "market", "report",
        "benchmark", "average cpm", "fill rate",
        "header bidding", "waterfall", "wrapper",
        "viewability", "invalid traffic", "brand safety"
    ]
    return any(k in message.lower() for k in adtech_topics)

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

    # 1. Search knowledge base first
    kb_context = search_knowledge(req.message)

    # 2. Search web for current info
    web_context = ""
    if needs_search(req.message):
        web_context = search_web(req.message + " AdTech 2026")

    # 3. Build context block
    extra_context = ""
    if kb_context:
        extra_context += f"""

═══════════════════════════════
KNOWLEDGE BASE RESULTS (use these first — verified AdTech data):
{kb_context}
═══════════════════════════════"""

    if web_context:
        extra_context += f"""

═══════════════════════════════
LIVE WEB SEARCH RESULTS (current 2026 data):
{web_context}
═══════════════════════════════"""

    if extra_context:
        extra_context += """

IMPORTANT: Use the above sources to answer. Always cite your source.
Format citations as: [Source: name, URL]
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

    reply = response.choices[0].message.content

    # Save to database
    save_chat(req.session_id, "user", req.message)
    save_chat(req.session_id, "assistant", reply)

    return {
        "reply": reply,
        "session_id": req.session_id,
        "sources_used": {
            "knowledge_base": bool(kb_context),
            "web_search": bool(web_context)
        }
    }
import os
import asyncio
from fastapi import APIRouter
from pydantic import BaseModel
from groq import AsyncGroq  # Upgraded to AsyncGroq
from ddgs import DDGS

router = APIRouter()

# ---------------------------------------------------------
# GLOBAL CACHING (Dramatically reduces latency & I/O)
# ---------------------------------------------------------
SYSTEM_PROMPT_CACHE = None
SUPABASE_CLIENT = None

def get_system_prompt() -> str:
    global SYSTEM_PROMPT_CACHE
    if not SYSTEM_PROMPT_CACHE:
        prompt_path = os.path.join(os.path.dirname(__file__), "../prompts/adops_system.txt")
        try:
            with open(prompt_path, encoding="utf-8") as f:
                SYSTEM_PROMPT_CACHE = f.read()
        except FileNotFoundError:
            SYSTEM_PROMPT_CACHE = "You are AdMax, a Senior AdOps AI Engineer."
    return SYSTEM_PROMPT_CACHE

def get_supabase():
    global SUPABASE_CLIENT
    if not SUPABASE_CLIENT:
        from supabase import create_client
        SUPABASE_CLIENT = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))
    return SUPABASE_CLIENT

# ---------------------------------------------------------
# ASYNC WORKER FUNCTIONS
# ---------------------------------------------------------
def _sync_search_web(query: str) -> str:
    """Synchronous web search executed in a separate thread."""
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=3)) # Reduced to 3 for speed
        if not results:
            return ""
        formatted = [f"Source: {r['href']}\nTitle: {r['title']}\n{r['body']}" for r in results]
        return "\n\n".join(formatted)
    except Exception as e:
        print(f"Web Search Error: {e}")
        return ""

def _sync_search_knowledge(query: str) -> str:
    """Synchronous vector search executed in a separate thread."""
    try:
        from services.embed_service import search_knowledge_base
        results = search_knowledge_base(query)
        if not results:
            return ""
        formatted = []
        for r in results:
            source_info = f" ({r.get('url', '')})" if r.get('url') else ""
            formatted.append(f"[{r.get('type', 'DOC').upper()} from {r.get('source', 'DB')}{source_info}]\nTitle: {r.get('title', '')}\n{r.get('content', '')}")
        return "\n\n".join(formatted)
    except Exception as e:
        print(f"Knowledge Search Error: {e}")
        return ""

def _sync_save_chat(session_id: str, role: str, content: str):
    """Synchronous database insert executed in a separate thread."""
    try:
        sb = get_supabase()
        sb.table("chat_sessions").insert({
            "session_id": session_id,
            "role": role,
            "content": content
        }).execute()
    except Exception as e:
        print(f"Failed to save chat: {e}")

# ---------------------------------------------------------
# SMART ROUTING LOGIC
# ---------------------------------------------------------
def needs_search(message: str) -> bool:
    """Only triggers slow web searches for explicitly time-sensitive or news-related queries."""
    time_sensitive_keywords = [
        "latest", "current", "update", "release", "new",
        "2025", "2026", "today", "recent", "announced",
        "launched", "deprecated", "sunsetting", "news", 
        "trend", "outage", "down", "bug"
    ]
    msg_lower = message.lower()
    return any(k in msg_lower for k in time_sensitive_keywords)

class ChatRequest(BaseModel):
    message: str
    session_id: str = "default"
    history: list = []

# ---------------------------------------------------------
# MAIN ENDPOINT
# ---------------------------------------------------------
@router.post("/chat")
async def chat(req: ChatRequest):
    # Use AsyncGroq so the API doesn't block the event loop
    client = AsyncGroq(api_key=os.getenv("GROQ_API_KEY"))
    
    # 1. Fire off Knowledge Base search (Non-blocking)
    kb_task = asyncio.to_thread(_sync_search_knowledge, req.message)
    
    # 2. Fire off Web Search only if needed (Non-blocking)
    web_task = None
    if needs_search(req.message):
        web_task = asyncio.to_thread(_sync_search_web, req.message + " AdTech 2026")

    # Await retrieval tasks
    kb_context = await kb_task
    web_context = await web_task if web_task else ""

    # 3. Construct the Context Block
    extra_context = ""
    if kb_context:
        extra_context += f"\n\n═══════════════════════════════\nKNOWLEDGE BASE RESULTS (Verified Internal Data):\n{kb_context}\n═══════════════════════════════"
    if web_context:
        extra_context += f"\n\n═══════════════════════════════\nLIVE WEB SEARCH RESULTS (Current 2026 Data):\n{web_context}\n═══════════════════════════════"
    
    if extra_context:
        extra_context += "\n\nIMPORTANT: Use the above sources to answer. Always cite your source as [Source: name/URL]."

    # 4. Build Message Array
    full_system = get_system_prompt() + extra_context
    messages = [{"role": "system", "content": full_system}]
    messages += req.history
    messages.append({"role": "user", "content": req.message})

    # 5. Call Groq asynchronously
    response = await client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=messages,
        max_tokens=2000,
        temperature=0.3
    )
    reply = response.choices[0].message.content

    # 6. Save to database in the background without making the user wait
    asyncio.create_task(asyncio.to_thread(_sync_save_chat, req.session_id, "user", req.message))
    asyncio.create_task(asyncio.to_thread(_sync_save_chat, req.session_id, "assistant", reply))

    return {
        "reply": reply,
        "session_id": req.session_id,
        "sources_used": {
            "knowledge_base": bool(kb_context),
            "web_search": bool(web_context)
        }
    }
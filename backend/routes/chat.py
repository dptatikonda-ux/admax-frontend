from fastapi import APIRouter
from pydantic import BaseModel
import os

router = APIRouter()

def search_web(query: str) -> str:
    try:
        from duckduckgo_search import DDGS
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=4))
        if not results:
            return ""
        return "\n\n".join([f"Source: {r['href']}\n{r['title']}\n{r['body']}" for r in results])
    except Exception:
        return ""

def search_knowledge(query: str) -> str:
    try:
        from services.embed_service import search_knowledge_base
        results = search_knowledge_base(query)
        if not results:
            return ""
        return "\n\n".join([f"[{r['type']} from {r['source']}]\n{r['title']}\n{r['content']}" for r in results])
    except Exception:
        return ""

def save_chat(session_id: str, role: str, content: str):
    try:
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
    keywords = [
        "version", "latest", "current", "update", "release", "new",
        "2025", "2026", "today", "recent", "changed", "announced",
        "prebid", "gam", "google ad manager", "chrome", "privacy sandbox",
        "iab", "cpm", "cookie", "header bidding", "news", "trend",
        "earnings", "revenue", "magnite", "trade desk", "pubmatic",
        "ads.txt", "sellers.json", "uid2", "id5"
    ]
    return any(k in message.lower() for k in keywords)

def call_ai(system_prompt: str, messages: list) -> str:
    gemini_key = os.getenv("GEMINI_API_KEY")
    groq_key = os.getenv("GROQ_API_KEY")
    errors = []
    # Try Gemini first
    if gemini_key:
        try:
            import google.generativeai as genai
            genai.configure(api_key=gemini_key)
            model = genai.GenerativeModel(
                model_name="gemini-3.5-flash",
                system_instruction=system_prompt
            )
            # Build conversation history
            history = []
            for msg in messages[:-1]:
                role = "user" if msg["role"] == "user" else "model"
                history.append({"role": role, "parts": [msg["content"]]})

            chat = model.start_chat(history=history)
            response = chat.send_message(messages[-1]["content"])
            return response.text
        except Exception as e:
            errors.append(f"Gemini error: {e}")
            print(f"Gemini error: {e}")

    # Fallback to Groq
    if groq_key:
        try:
            from groq import Groq
            client = Groq(api_key=groq_key)
            full_messages = [{"role": "system", "content": system_prompt}] + messages
            response = client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=full_messages,
                max_tokens=2000,
                temperature=0.3
            )
            return response.choices[0].message.content
        except Exception as e:
            errors.append(f"Groq error: {e}")
            print(f"Groq error: {e}")

    if errors:
        return f"⚠️ Chat Agent Error:\n" + "\n".join(errors)
    return "I'm temporarily unavailable. Please try again in a moment. (No API keys found)"

class ChatRequest(BaseModel):
    message: str
    session_id: str = "default"
    history: list = []

@router.post("/chat")
async def chat(req: ChatRequest):
    prompt_path = os.path.join(os.path.dirname(__file__), "../prompts/adops_system.txt")
    system_prompt = open(prompt_path, encoding="utf-8").read()

    kb_context = search_knowledge(req.message)
    web_context = ""
    if needs_search(req.message):
        web_context = search_web(req.message + " AdTech 2026")

    extra = ""
    if kb_context:
        extra += f"\n\nKNOWLEDGE BASE:\n{kb_context}"
    if web_context:
        extra += f"\n\nWEB SEARCH (current 2026 data):\n{web_context}"
    if extra:
        extra += "\n\nUse above sources naturally. Never show empty source tags."

    full_system = system_prompt + extra
    messages = list(req.history) + [{"role": "user", "content": req.message}]

    reply = call_ai(full_system, messages)

    save_chat(req.session_id, "user", req.message)
    save_chat(req.session_id, "assistant", reply)

    return {"reply": reply, "session_id": req.session_id}
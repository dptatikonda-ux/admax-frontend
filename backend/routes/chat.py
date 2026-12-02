from fastapi import APIRouter
from pydantic import BaseModel
import os
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from typing import Optional, Tuple

router = APIRouter()

def search_web(query: str) -> str:
    def _run():
        from duckduckgo_search import DDGS
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=4))
        if not results:
            return ""
        return "\n\n".join([f"Source: {r['href']}\n{r['title']}\n{r['body']}" for r in results])
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(_run).result(timeout=5.0)
    except (Exception, FuturesTimeout) as e:
        print(f"[{datetime.now(timezone.utc).isoformat()}] /api/chat search_web failed/timed out: {e}")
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
    if "[User uploaded a spreadsheet:" in message or "[User uploaded a screenshot:" in message:
        return False
    keywords = [
        "version", "latest", "current", "update", "release", "new",
        "2025", "2026", "today", "recent", "changed", "announced",
        "prebid", "gam", "google ad manager", "chrome",
        "iab", "cpm", "cookie", "header bidding", "news", "trend",
        "earnings", "revenue", "magnite", "trade desk", "pubmatic",
        "ads.txt", "sellers.json", "uid2", "id5"
    ]
    return any(k in message.lower() for k in keywords)

def call_ai(system_prompt: str, messages: list, image_b64: str = None) -> Tuple[str, str]:
    gemini_key = os.getenv("GEMINI_API_KEY")
    groq_key = os.getenv("GROQ_API_KEY")
    errors = []
    # Try Gemini first
    if gemini_key:
        try:
            import google.generativeai as genai
            genai.configure(api_key=gemini_key)
            model = genai.GenerativeModel(
                model_name="gemini-2.5-flash",
                system_instruction=system_prompt
            )
            # Build conversation history
            history = []
            for msg in messages[:-1]:
                role = "user" if msg["role"] == "user" else "model"
                history.append({"role": role, "parts": [msg["content"]]})

            chat = model.start_chat(history=history)
            
            # If an image was uploaded, send both image and last text content
            last_content = messages[-1]["content"]
            if image_b64:
                import base64
                import io
                from PIL import Image
                
                if "," in image_b64:
                    _, base64_data = image_b64.split(",", 1)
                else:
                    base64_data = image_b64
                
                image_bytes = base64.b64decode(base64_data)
                img = Image.open(io.BytesIO(image_bytes))
                response = chat.send_message([img, last_content])
            else:
                response = chat.send_message(last_content)
            return response.text, "Gemini (gemini-2.5-flash)"
        except Exception as e:
            errors.append(f"Gemini error: {e}")
            print(f"[{datetime.now(timezone.utc).isoformat()}] /api/chat Gemini error: {e}")

    # Fallback to Groq
    if groq_key:
        try:
            from groq import Groq
            client = Groq(api_key=groq_key)
            
            modified_messages = list(messages)
            if image_b64 and modified_messages:
                modified_messages[-1] = {
                    "role": "user",
                    "content": f"[System Note: An image was uploaded by the user, but because Gemini was unavailable, we fell back to a text-only model that cannot view images.]\n{modified_messages[-1]['content']}"
                }
                
            full_messages = [{"role": "system", "content": system_prompt}] + modified_messages
            response = client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=full_messages,
                max_tokens=2000,
                temperature=0.3
            )
            return response.choices[0].message.content, "Groq (llama-3.3-70b-versatile)"
        except Exception as e:
            errors.append(f"Groq error: {e}")
            print(f"[{datetime.now(timezone.utc).isoformat()}] /api/chat Groq error: {e}")

    if errors:
        return "⚠️ Chat Agent Error:\n" + "\n".join(errors), "error"
    return "I'm temporarily unavailable. Please try again in a moment. (No API keys found)", "unavailable"

class ChatRequest(BaseModel):
    message: str
    session_id: str = "default"
    history: list = []
    image: Optional[str] = None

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

    reply, model_used = call_ai(full_system, messages, image_b64=req.image)

    save_chat(req.session_id, "user", req.message)
    save_chat(req.session_id, "assistant", reply)

    return {"reply": reply, "session_id": req.session_id, "model_used": model_used}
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
    keywords = [
        "latest", "current", "version", "update", "new",
        "release", "2025", "2026", "today", "recent",
        "news", "changed", "announced", "launched"
    ]
    return any(k in message.lower() for k in keywords)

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
        search_results = search_web(req.message + " AdTech")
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
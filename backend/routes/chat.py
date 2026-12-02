from fastapi import APIRouter
from pydantic import BaseModel
import json
import os
import re
import time
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from typing import Callable, List, Optional, Tuple

router = APIRouter()

GROQ_FALLBACK_MODELS = [
    "openai/gpt-oss-120b",
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-20b",
]


def load_verified_data_digest() -> str:
    """Load concise summary of data/industry_trends.json, seasonality.json, and metrics.json."""
    data_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "data"))
    lines = ["VERIFIED ADMAX DATASET (as of 2026-12-03):"]
    try:
        trends_path = os.path.join(data_dir, "industry_trends.json")
        if os.path.exists(trends_path):
            t = json.load(open(trends_path, "r", encoding="utf-8"))
            for r in t.get("records", []):
                lines.append(
                    f"- [{r['id']}] channel={r['channel']} | metric={r['metric']} | "
                    f"value={r.get('display_value')} | type={r['type']} | "
                    f"source={r['source']} ({r['source_date']}) | scope={r['scope']}"
                )
        seas_path = os.path.join(data_dir, "seasonality.json")
        if os.path.exists(seas_path):
            s = json.load(open(seas_path, "r", encoding="utf-8"))
            lines.append("Q4 2026 FORECAST RULES: " + s.get("method", ""))
            for ch in s.get("channels", []):
                lines.append(f"- [forecast:{ch['id']}] {ch['channel']}: {ch['base_label']} | {ch['forecast_message']}")
    except Exception as e:
        print(f"[chat] Failed loading dataset digest: {e}")
    return "\n".join(lines)


def parse_retry_delay_seconds(err_text: str) -> Optional[int]:
    """Extract retry delay in seconds from Gemini quota/429 error text."""
    s = str(err_text or "")
    for pat in [
        r"retry_delay\s*\{\s*seconds:\s*(\d+)",
        r"retry in\s*(\d+(?:\.\d+)?)\s*s",
        r"retryAfter[\"']?\s*[:=]\s*[\"']?(\d+)",
    ]:
        m = re.search(pat, s, re.I)
        if m:
            try:
                val = int(float(m.group(1)) + 0.99)
                return max(1, val)
            except Exception:
                pass
    return None


def is_quota_error(err_text: str) -> bool:
    s = str(err_text or "").lower()
    return any(tok in s for tok in ("429", "quota", "resourceexhausted", "resource_exhausted", "rate limit"))


def sanitize_groq_messages(system_prompt: str, messages: list, max_chars: int = 24000) -> List[dict]:
    """Ensure every message strictly matches {role, content} expected by Groq Chat Completions."""
    clean_msgs: List[dict] = []
    for m in messages or []:
        if not isinstance(m, dict):
            continue
        role = str(m.get("role", "user")).lower()
        if role == "model":
            role = "assistant"
        if role not in ("user", "assistant"):
            role = "user"
        content = str(m.get("content") or "").strip()
        if not content:
            continue
        clean_msgs.append({"role": role, "content": content[:6000]})
    if not clean_msgs:
        clean_msgs = [{"role": "user", "content": "Hello"}]
    # Keep system prompt + recent messages within TPM-safe length
    sys_msg = {"role": "system", "content": str(system_prompt or "")[:10000]}
    bounded = [sys_msg]
    running = len(sys_msg["content"])
    tail: List[dict] = []
    for m in reversed(clean_msgs):
        if running + len(m["content"]) > max_chars and tail:
            break
        tail.append(m)
        running += len(m["content"])
    bounded.extend(reversed(tail))
    return bounded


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
            "content": content,
        }).execute()
    except Exception as e:
        print(f"[{datetime.now(timezone.utc).isoformat()}] save_chat failed: {e}")


def needs_search(message: str) -> bool:
    if "[User uploaded a spreadsheet:" in message or "[User uploaded a screenshot:" in message:
        return False
    keywords = [
        "version", "latest", "current", "update", "release", "new",
        "2026", "today", "recent", "changed", "announced",
        "prebid", "gam", "google ad manager", "chrome",
        "iab", "cpm", "cookie", "header bidding", "news", "trend",
        "earnings", "revenue", "magnite", "trade desk", "pubmatic",
        "ads.txt", "sellers.json", "uid2", "id5",
    ]
    return any(k in (message or "").lower() for k in keywords)


def call_ai(
    system_prompt: str,
    messages: list,
    image_b64: Optional[str] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Tuple[str, str, str, Optional[int]]:
    """
    Returns (reply_text, model_used, status, retry_after_seconds).
    Never returns raw API error JSON in reply_text.
    """
    gemini_key = os.getenv("GEMINI_API_KEY")
    groq_key = os.getenv("GROQ_API_KEY")
    retry_delay: Optional[int] = None

    # 1. Try Gemini primary
    if gemini_key:
        try:
            import google.generativeai as genai
            genai.configure(api_key=gemini_key)
            model = genai.GenerativeModel(
                model_name="gemini-2.5-flash",
                system_instruction=system_prompt,
            )
            history = []
            for msg in messages[:-1]:
                role = "user" if msg.get("role") == "user" else "model"
                history.append({"role": role, "parts": [str(msg.get("content") or "")]})
            chat_sess = model.start_chat(history=history)
            last_content = str(messages[-1].get("content") or "") if messages else ""
            if image_b64:
                import base64
                import io
                from PIL import Image
                _, base64_data = image_b64.split(",", 1) if "," in image_b64 else ("", image_b64)
                img = Image.open(io.BytesIO(base64.b64decode(base64_data)))
                response = chat_sess.send_message([img, last_content])
            else:
                response = chat_sess.send_message(last_content)
            text = (getattr(response, "text", None) or "").strip()
            if text:
                return text, "Gemini (gemini-2.5-flash)", "online", None
            raise ValueError("Empty text response from Gemini")
        except Exception as e:
            err_str = repr(e)
            print(f"[{datetime.now(timezone.utc).isoformat()}] /api/chat Gemini failure: {err_str}")
            if is_quota_error(err_str):
                retry_delay = parse_retry_delay_seconds(err_str) or 49
                wait_secs = min(retry_delay, 70)
                print(f"[{datetime.now(timezone.utc).isoformat()}] Gemini quota hit; waiting {wait_secs}s before Groq fallback")
                sleep_fn(wait_secs)

    # 2. Fallback to Groq using verified active models on this account
    if groq_key:
        try:
            from groq import Groq
            client = Groq(api_key=groq_key)
            mod_messages = list(messages or [])
            if image_b64 and mod_messages:
                mod_messages[-1] = {
                    "role": "user",
                    "content": (
                        "[Note: User attached an image; text-only fallback is answering without image pixels.]\n"
                        + str(mod_messages[-1].get("content") or "")
                    ),
                }
            full_messages = sanitize_groq_messages(system_prompt, mod_messages)
            for model_id in GROQ_FALLBACK_MODELS:
                try:
                    response = client.chat.completions.create(
                        model=model_id,
                        messages=full_messages,
                        max_completion_tokens=1600,
                        temperature=0.25,
                    )
                    text = (response.choices[0].message.content or "").strip()
                    if text:
                        status_lbl = "limited" if retry_delay else "online"
                        return text, f"Groq ({model_id})", status_lbl, retry_delay
                except Exception as inner_e:
                    print(f"[{datetime.now(timezone.utc).isoformat()}] /api/chat Groq model {model_id} error: {repr(inner_e)}")
                    continue
        except Exception as e:
            print(f"[{datetime.now(timezone.utc).isoformat()}] /api/chat Groq client error: {repr(e)}")

    # 3. Clean user-facing unavailable message (NEVER raw JSON/exceptions)
    wait_hint = retry_delay or 49
    return (
        f"Ria is temporarily unavailable due to upstream AI capacity limits. Please try again in about {wait_hint} seconds.",
        "Unavailable",
        "unavailable",
        wait_hint,
    )


class ChatRequest(BaseModel):
    message: str
    session_id: str = "default"
    history: list = []
    image: Optional[str] = None


@router.get("/chat/health")
async def chat_health():
    gemini_ok = bool(os.getenv("GEMINI_API_KEY"))
    groq_ok = bool(os.getenv("GROQ_API_KEY"))
    return {
        "status": "online" if (gemini_ok or groq_ok) else "unavailable",
        "gemini_configured": gemini_ok,
        "groq_configured": groq_ok,
        "groq_fallback_model": GROQ_FALLBACK_MODELS[0],
        "as_of": datetime.now(timezone.utc).isoformat(),
    }


@router.post("/chat")
async def chat(req: ChatRequest):
    prompt_path = os.path.join(os.path.dirname(__file__), "../prompts/adops_system.txt")
    system_prompt = open(prompt_path, encoding="utf-8").read()

    dataset_digest = load_verified_data_digest()
    kb_context = search_knowledge(req.message)
    web_context = ""
    if needs_search(req.message):
        web_context = search_web(req.message + " AdTech 2026")

    extra = f"\n\n{dataset_digest}"
    if kb_context:
        extra += f"\n\nKNOWLEDGE BASE:\n{kb_context}"
    if web_context:
        extra += f"\n\nWEB SEARCH (2026 context):\n{web_context}"

    full_system = system_prompt + extra
    messages = list(req.history) + [{"role": "user", "content": req.message}]

    reply, model_used, status, retry_after = call_ai(full_system, messages, image_b64=req.image)

    save_chat(req.session_id, "user", req.message)
    if status != "unavailable":
        save_chat(req.session_id, "assistant", reply)

    return {
        "reply": reply,
        "session_id": req.session_id,
        "model_used": model_used,
        "status": status,
        "retry_after_seconds": retry_after,
    }

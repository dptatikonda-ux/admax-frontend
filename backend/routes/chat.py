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
    "llama-3.3-70b-versatile",
    "openai/gpt-oss-120b",
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-20b",
]
AI_FAILURE_LOG: List[dict] = []


def record_ai_failure(provider: str, error_code: str, detail: str, extra: Optional[dict] = None) -> dict:
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "provider": provider,
        "error_code": str(error_code),
        "detail": str(detail)[:800],
    }
    if extra:
        entry.update(extra)
    AI_FAILURE_LOG.append(entry)
    if len(AI_FAILURE_LOG) > 50:
        del AI_FAILURE_LOG[:-50]
    print(f"[{entry['timestamp']}] AI_FAILURE provider={provider} code={error_code} detail={entry['detail']}")
    return entry


def resolve_active_groq_models(client) -> List[str]:
    """Return Groq models in priority order that actually exist on the configured account."""
    try:
        listed = [m.id for m in client.models.list().data if getattr(m, "id", None)]
        matched = [m for m in GROQ_FALLBACK_MODELS if m in listed]
        if matched:
            return matched
        chat_candidates = [m for m in listed if not any(bad in m for bad in ("whisper", "guard", "orpheus"))]
        if chat_candidates:
            return chat_candidates[:3]
    except Exception as e:
        record_ai_failure("groq", "models_list_error", repr(e))
    return ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"]


def load_verified_data_digest() -> str:
    """Load concise summary of live/persisted 2026+ inventory benchmarks, industry_trends.json, and seasonality.json."""
    data_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "data"))
    lines = ["VERIFIED ADMAX BENCHMARKS & DATASET:"]
    try:
        from services.benchmark_updater import get_latest_benchmarks_payload
        live_bench = get_latest_benchmarks_payload()
        if live_bench and live_bench.get("inventories"):
            lines.append(f"Benchmark As Of: {live_bench.get('data_as_of', '2026-12-04')} | Auto-Rollover Active Year: {live_bench.get('auto_sync', {}).get('active_year', 2026)} ({live_bench.get('auto_sync', {}).get('active_quarter', 'Q4')})")
            for k in live_bench.get("kpis", []):
                lines.append(f"- [KPI:{k.get('id')}] {k.get('label')}: {k.get('value')} ({k.get('unit')}) | {k.get('sub')} | Source: {k.get('source')}")
            for r in live_bench.get("cpm_rates_table", []):
                lines.append(
                    f"- [USD_CPM:{r.get('id')}] {r.get('inventory')}: "
                    f"Q1={r.get('q1',{}).get('val')} | Q2={r.get('q2',{}).get('val')} | "
                    f"Q3={r.get('q3',{}).get('val')} | Q4 Forecast={r.get('q4',{}).get('val')}"
                )
            for g in live_bench.get("cpm_growth_table", []):
                q2s = ", ".join(f"{c.get('k')}: {c.get('v')}" for c in g.get("q2", [])) or "—"
                q3s = ", ".join(f"{c.get('k')}: {c.get('v')}" for c in g.get("q3", [])) or "—"
                q4s = ", ".join(f"{c.get('k')}: {c.get('v')}" for c in g.get("q4", [])) or "—"
                lines.append(f"- [Growth:{g.get('id')}] {g.get('segment')}: Q2({q2s}) | Q3({q3s}) | Q4({q4s})")
            qc = live_bench.get("quality_chart", {})
            for v in qc.get("viewability", []):
                lines.append(f"- [Viewability] {v.get('format')}: {v.get('value')}% ({v.get('source')})")
            for iv in qc.get("ivt", []):
                lines.append(f"- [US_IVT] {iv.get('format')}: {iv.get('value')}% — {iv.get('note')} ({iv.get('source')})")
    except Exception as e:
        print(f"[chat] Failed loading live benchmark snapshot: {e}")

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


GEMINI_TEXT_MODELS = ["gemini-2.5-flash", "gemini-2.5-flash-lite"]
GEMINI_VISION_MODELS = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"]


def call_ai(
    system_prompt: str,
    messages: list,
    image_b64: Optional[str] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Tuple[str, str, str, Optional[int]]:
    """
    Fallback order: Gemini (with model & exponential backoff retry on 429) -> Groq (text-only) -> clear "AI unavailable" message.
    Never returns empty text, fake image analysis, or raw API stack traces.
    """
    gemini_key = os.getenv("GEMINI_API_KEY")
    groq_key = os.getenv("GROQ_API_KEY")
    retry_delay: Optional[int] = None
    max_gemini_retries = 2
    gemini_models = GEMINI_VISION_MODELS if image_b64 else GEMINI_TEXT_MODELS

    # 1. Try Gemini primary with model fallback + exponential backoff reading retry delay from error response
    if gemini_key:
        import google.generativeai as genai
        genai.configure(api_key=gemini_key)
        for g_model_name in gemini_models:
            for attempt in range(max_gemini_retries):
                try:
                    model = genai.GenerativeModel(
                        model_name=g_model_name,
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
                        return text, f"Gemini ({g_model_name})", "online", None
                    raise ValueError("Empty text response from Gemini")
                except Exception as e:
                    err_str = repr(e)
                    quota_hit = is_quota_error(err_str)
                    err_code = "429_quota" if quota_hit else type(e).__name__
                    parsed_delay = parse_retry_delay_seconds(err_str)
                    if quota_hit:
                        retry_delay = parsed_delay or 49
                    record_ai_failure("gemini", err_code, err_str, {"model": g_model_name, "attempt": attempt + 1, "retry_delay": parsed_delay})
                    if quota_hit and attempt + 1 < max_gemini_retries and g_model_name == gemini_models[-1] and (image_b64 or not groq_key):
                        backoff = min(parsed_delay or (2 ** (attempt + 1) * 5), 49)
                        print(f"[{datetime.now(timezone.utc).isoformat()}] Gemini busy ({err_code}); retrying in {backoff}s")
                        sleep_fn(backoff)
                        continue
                    break

    # If user specifically sent an image/screenshot and all vision-capable Gemini models failed, do NOT let text-only Groq guess
    if image_b64:
        wait_hint = retry_delay or 49
        return (
            f"AI vision is temporarily unavailable to read your screenshot (Gemini quota/capacity limit). Retry after about {wait_hint} seconds, or paste tabular CSV/sheet values as text.",
            "Unavailable (Vision)",
            "unavailable",
            wait_hint,
        )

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
            candidate_models = resolve_active_groq_models(client)
            for model_id in candidate_models:
                req_summary = {
                    "model": model_id,
                    "message_count": len(full_messages),
                    "roles": [m["role"] for m in full_messages],
                    "max_completion_tokens": 1600,
                }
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
                    record_ai_failure("groq", "empty_response", f"Empty completion from {model_id}", {"request": req_summary})
                except Exception as inner_e:
                    resp_body = getattr(getattr(inner_e, "response", None), "text", None) or repr(inner_e)
                    status_code = getattr(getattr(inner_e, "response", None), "status_code", type(inner_e).__name__)
                    record_ai_failure(
                        "groq",
                        str(status_code),
                        repr(inner_e),
                        {"request": req_summary, "response_body": str(resp_body)[:1000]},
                    )
                    continue
        except Exception as e:
            record_ai_failure("groq", type(e).__name__, repr(e))

    # 3. Clear unavailable fallback (never empty)
    wait_hint = retry_delay or 49
    return (
        f"AI unavailable: Both Gemini and Groq failed to respond cleanly. Retry after about {wait_hint} seconds.",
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
async def chat_health(live: bool = True):
    """Run tiny live test prompts against Gemini and Groq and report pass/fail per provider."""
    checked_at = datetime.now(timezone.utc).isoformat()
    gemini_res = {"configured": bool(os.getenv("GEMINI_API_KEY")), "status": "fail", "model": "gemini-2.5-flash", "error": None}
    groq_res = {"configured": bool(os.getenv("GROQ_API_KEY")), "status": "fail", "model": None, "error": None}

    if live and gemini_res["configured"]:
        try:
            import google.generativeai as genai
            genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
            out = genai.GenerativeModel("gemini-2.5-flash").generate_content("Reply OK").text
            if (out or "").strip():
                gemini_res["status"] = "pass"
            else:
                gemini_res["error"] = "Empty response from Gemini"
        except Exception as e:
            gemini_res["error"] = repr(e)[:400]
            record_ai_failure("gemini", "health_check", repr(e))
    elif not gemini_res["configured"]:
        gemini_res["error"] = "GEMINI_API_KEY not configured"

    if live and groq_res["configured"]:
        try:
            from groq import Groq
            client = Groq(api_key=os.getenv("GROQ_API_KEY"))
            models = resolve_active_groq_models(client)
            groq_res["model"] = models[0]
            r = client.chat.completions.create(
                model=models[0],
                messages=[{"role": "user", "content": "Reply with OK"}],
                max_completion_tokens=64,
                temperature=0.0,
            )
            if (r.choices[0].message.content or "").strip():
                groq_res["status"] = "pass"
            else:
                groq_res["error"] = f"Empty response from {models[0]}"
        except Exception as e:
            groq_res["error"] = repr(e)[:400]
            record_ai_failure("groq", "health_check", repr(e))
    elif not groq_res["configured"]:
        groq_res["error"] = "GROQ_API_KEY not configured"

    overall = "online" if (gemini_res["status"] == "pass" or groq_res["status"] == "pass") else "unavailable"
    return {
        "status": overall,
        "gemini": gemini_res,
        "groq": groq_res,
        "recent_failures": AI_FAILURE_LOG[-10:],
        "as_of": checked_at,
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

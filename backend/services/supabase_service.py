from supabase import create_client
import os

def get_supabase():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_KEY")
    return create_client(url, key)

def save_chat(session_id: str, role: str, content: str):
    sb = get_supabase()
    sb.table("chat_sessions").insert({
        "session_id": session_id,
        "role": role,
        "content": content
    }).execute()

def get_latest_news(limit: int = 10):
    sb = get_supabase()
    result = sb.table("adtech_news")\
        .select("*")\
        .order("created_at", desc=True)\
        .limit(limit)\
        .execute()
    return result.data
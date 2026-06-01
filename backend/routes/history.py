from fastapi import APIRouter
from supabase import create_client
import os

router = APIRouter()

def get_supabase():
    return create_client(
        os.getenv("SUPABASE_URL"),
        os.getenv("SUPABASE_KEY")
    )

@router.get("/history/sessions")
async def get_sessions():
    sb = get_supabase()
    # Get unique sessions with their first message and time
    result = sb.table("chat_sessions")\
        .select("session_id, role, content, created_at")\
        .eq("role", "user")\
        .order("created_at", desc=True)\
        .limit(100)\
        .execute()

    # Group by session
    sessions = {}
    for row in result.data:
        sid = row["session_id"]
        if sid not in sessions:
            sessions[sid] = {
                "session_id": sid,
                "first_message": row["content"][:80],
                "created_at": row["created_at"],
                "message_count": 0
            }
        sessions[sid]["message_count"] += 1

    return {"sessions": list(sessions.values())}

@router.get("/history/{session_id}")
async def get_session(session_id: str):
    sb = get_supabase()
    result = sb.table("chat_sessions")\
        .select("*")\
        .eq("session_id", session_id)\
        .order("created_at", asc=True)\
        .execute()
    return {"messages": result.data}
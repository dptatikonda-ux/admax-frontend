from fastapi import APIRouter, Query
from supabase import create_client
import os

router = APIRouter()

def get_supabase():
    return create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))

@router.get("/history/sessions")
async def get_sessions():
    try:
        sb = get_supabase()
        result = sb.table("chat_sessions")\
            .select("session_id, role, content, created_at")\
            .eq("role", "user")\
            .order("created_at", desc=True)\
            .limit(300)\
            .execute()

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

        return {
            "sessions": sorted(
                sessions.values(),
                key=lambda x: x["created_at"],
                reverse=True
            )
        }
    except Exception as e:
        print(f"Sessions error: {e}")
        return {"sessions": [], "error": str(e)}

@router.get("/history/session")
async def get_session(session_id: str = Query(...)):
    try:
        sb = get_supabase()
        print(f"Loading session: {repr(session_id)}")
        result = sb.table("chat_sessions")\
            .select("*")\
            .eq("session_id", session_id)\
            .order("created_at", asc=True)\
            .execute()
        print(f"Found {len(result.data)} messages")
        return {"messages": result.data}
    except Exception as e:
        print(f"Session load error: {e}")
        return {"messages": [], "error": str(e)}
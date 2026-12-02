from fastapi import APIRouter
from services.news_service import fetch_and_store_news, get_latest_news, get_sources_health

router = APIRouter()


@router.get("/news")
async def get_news():
    news = get_latest_news(50)
    health = get_sources_health()
    return {
        "news": news,
        "count": len(news),
        "sources_health": health,
    }


@router.get("/news/health")
async def get_news_health():
    health = get_sources_health()
    return {"sources": health, "count": len(health)}


@router.post("/news/fetch")
async def trigger_fetch():
    saved = fetch_and_store_news()
    return {"message": f"Fetched news. Saved {saved} new articles."}

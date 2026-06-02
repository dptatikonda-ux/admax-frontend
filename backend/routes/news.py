from fastapi import APIRouter
from services.news_service import fetch_and_store_news, get_latest_news

router = APIRouter()

@router.get("/news")
async def get_news():
    news = get_latest_news(50)
    return {"news": news, "count": len(news)}

@router.post("/news/fetch")
async def trigger_fetch():
    saved = fetch_and_store_news()
    return {"message": f"Fetched news. Saved {saved} new articles."}
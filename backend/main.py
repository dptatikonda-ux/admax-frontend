from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
import os
import threading
import time

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

from routes.chat import router as chat_router
from routes.news import router as news_router
from routes.knowledge import router as knowledge_router
from routes.history import router as history_router
from routes.benchmarks import router as benchmarks_router

app = FastAPI(title="AdTech AI Agent")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat_router, prefix="/api")
app.include_router(news_router, prefix="/api")
app.include_router(knowledge_router, prefix="/api")
app.include_router(history_router, prefix="/api")
app.include_router(benchmarks_router, prefix="/api")

def scheduled_news():
    """Run daily 8am news feed fetch + benchmark Q4 check."""
    while True:
        try:
            now = time.localtime()
            # Run once per day at 8am
            if now.tm_hour == 8 and now.tm_min == 0:
                from services.news_service import fetch_and_store_news
                from services.benchmark_updater import run_daily_benchmark_check
                fetch_and_store_news()
                run_daily_benchmark_check()
                time.sleep(61)  # avoid double-run
            time.sleep(30)
        except Exception as e:
            print(f"Scheduler error: {e}")
            time.sleep(60)

def keep_alive():
    """Ping self every 14 mins to prevent sleep"""
    time.sleep(60)  # wait 1 min after startup
    while True:
        try:
            import urllib.request
            urllib.request.urlopen(
                'https://admax-adtech-agent.onrender.com/',
                timeout=10
            )
            print("Keep-alive ping sent")
        except Exception as e:
            print(f"Keep-alive error: {e}")
        time.sleep(840)  # 14 minutes

@app.get("/")
def root():
    return {"status": "AdMax AdTech Agent is running"}

@app.on_event("startup")
async def startup():
    print("AdMax starting up...")
    threading.Thread(target=keep_alive, daemon=True).start()
    threading.Thread(target=scheduled_news, daemon=True).start()
    print("Background threads started")
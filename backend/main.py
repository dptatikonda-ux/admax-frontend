import threading
import time
import urllib.request

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from apscheduler.schedulers.background import BackgroundScheduler
import os

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

from routes.chat import router as chat_router
from routes.news import router as news_router
from routes.knowledge import router as knowledge_router
from routes.history import router as history_router
from services.news_service import fetch_and_store_news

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

scheduler = BackgroundScheduler()
scheduler.add_job(fetch_and_store_news, 'cron', hour=8, minute=0)
scheduler.start()

@app.get("/")
def root():
    return {"status": "AdMax AdTech Agent is running"}

@app.on_event("startup")
async def startup():
    print("AdMax starting up...")
    import threading, time, urllib.request
    def keep_alive():
        while True:
            time.sleep(840)
            try:
                urllib.request.urlopen('https://admax-adtech-agent.onrender.com/')
                print("Keep-alive ping sent")
            except:
                pass
    threading.Thread(target=keep_alive, daemon=True).start()

@app.on_event("startup")
async def startup():
    print("AdMax starting up...")
    # Start keep-alive thread
    t = threading.Thread(target=keep_alive, daemon=True)
    t.start()
    print("AdMax starting up...")
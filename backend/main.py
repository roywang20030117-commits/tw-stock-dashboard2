from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import os
import datetime

from . import scraper
from . import analyzer
from . import notify
from .database import engine, Base

# Ensure DB tables are created
Base.metadata.create_all(bind=engine)

app = FastAPI(title="籌碼戰情室 API")

# Setup CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend")
# Make sure frontend dir exists
os.makedirs(FRONTEND_DIR, exist_ok=True)

# Mount static files correctly
app.mount("/assets", StaticFiles(directory=FRONTEND_DIR), name="assets")

@app.get("/")
async def read_index():
    index_file = os.path.join(FRONTEND_DIR, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    raise HTTPException(status_code=404, detail="Index file not found")

@app.get("/api/update")
async def trigger_update(background_tasks: BackgroundTasks, date_str: str = None):
    """
    Trigger a fetch of TWSE data. Runs in background.
    """
    if date_str is None:
        today = datetime.datetime.now()
        # TWSE data usually available around 15:00. Let's handle weekends by just fetching.
        # But for user simplicity, we leave the actual trading day logic simple.
        date_str = today.strftime('%Y%m%d')

    def task(d_str):
        print(f"Starting background update and backfill...")
        # Automatically backfill 10 days on update so multi-day analysis works
        scraper.backfill_historical_data(10)
        
        # Then specifically fetch the requested date if it wasn't backfilled
        updated = scraper.update_db_for_date(d_str)
        if updated:
            rankings = analyzer.get_co_buy_rankings(d_str)
            notify.send_daily_report(d_str, rankings)

    background_tasks.add_task(task, date_str)
    return {"message": f"Update task for {date_str} started in background.", "status": "processing"}

@app.get("/api/rankings")
async def get_rankings(date_str: str = None, period: int = 1, mode: str = "buy"):
    """
    Get the co-buy/sell rankings for a given date and period of days.
    If date_str is not provided, defaults to the latest available date.
    mode: "buy" or "sell"
    """
    if not date_str:
        date_str = analyzer.get_latest_available_date()
        if not date_str:
            return {"date": None, "data": [], "message": "無歷史資料，請先執行更新。"}
            
    rankings = analyzer.get_co_buy_rankings(date_str, period_days=period, mode=mode)
    return {"date": date_str, "data": rankings, "message": "成功"}

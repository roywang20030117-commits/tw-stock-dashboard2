from sqlalchemy import desc, func
from .database import SessionLocal, InstitutionalDailyBuy
import datetime
import json
import os

# Load categories memory cache
CATEGORIES_FILE = os.path.join(os.path.dirname(__file__), '..', 'stock_categories.json')
STOCK_CATEGORIES = {}
if os.path.exists(CATEGORIES_FILE):
    try:
        with open(CATEGORIES_FILE, 'r', encoding='utf-8') as f:
            STOCK_CATEGORIES = json.load(f)
    except Exception as e:
        print(f"Error loading categories: {e}")

def get_co_buy_rankings(date_str=None, min_total_buy=20, top_n=50, period_days=1, mode="buy"):
    """
    Get stocks that were bought (or sold) by all three institutional investors over 'period_days'.
    date_str: end date (YYYYMMDD). If None, gets the latest.
    min_total_buy: Exclude small buys/sells (in lots) out of the total over the period.
    mode: "buy" for Co-Buy (>0), "sell" for Co-Sell (<0)
    """
    db = SessionLocal()
    
    # Determine the latest available date if date_str is not provided
    if date_str is None:
        latest = db.query(InstitutionalDailyBuy.date).order_by(desc(InstitutionalDailyBuy.date)).first()
        if not latest:
            db.close()
            return []
        target_date = latest[0]
    else:
        target_date = datetime.datetime.strptime(date_str, "%Y%m%d").date()

    # Get the latest `period_days` distinct trading dates up to target_date
    recent_dates_query = db.query(InstitutionalDailyBuy.date).filter(
        InstitutionalDailyBuy.date <= target_date
    ).distinct().order_by(desc(InstitutionalDailyBuy.date)).limit(period_days).all()
    
    if not recent_dates_query:
        db.close()
        return []
        
    valid_dates = [d[0] for d in recent_dates_query]
    
    # Query with sum and group by stock_id over these valid_dates
    query = db.query(
        InstitutionalDailyBuy.stock_id,
        InstitutionalDailyBuy.stock_name,
        func.sum(InstitutionalDailyBuy.foreign_buy).label('sum_foreign'),
        func.sum(InstitutionalDailyBuy.trust_buy).label('sum_trust'),
        func.sum(InstitutionalDailyBuy.dealer_buy).label('sum_dealer'),
        func.sum(InstitutionalDailyBuy.total_buy).label('sum_total'),
        func.sum(InstitutionalDailyBuy.margin_diff).label('sum_margin_diff'),
        func.sum(InstitutionalDailyBuy.short_diff).label('sum_short_diff'),
        func.max(InstitutionalDailyBuy.margin_balance).label('cur_margin_balance'),
        func.max(InstitutionalDailyBuy.short_balance).label('cur_short_balance')
    ).filter(
        InstitutionalDailyBuy.date.in_(valid_dates)
    ).group_by(
        InstitutionalDailyBuy.stock_id,
        InstitutionalDailyBuy.stock_name
    )
    
    if mode == "buy":
        query = query.having(
            func.sum(InstitutionalDailyBuy.foreign_buy) > 0,
            func.sum(InstitutionalDailyBuy.trust_buy) > 0,
            func.sum(InstitutionalDailyBuy.dealer_buy) > 0,
            func.sum(InstitutionalDailyBuy.total_buy) >= min_total_buy
        ).order_by(desc('sum_total'))
    else: # mode == "sell"
        query = query.having(
            func.sum(InstitutionalDailyBuy.foreign_buy) < 0,
            func.sum(InstitutionalDailyBuy.trust_buy) < 0,
            func.sum(InstitutionalDailyBuy.dealer_buy) < 0,
            func.sum(InstitutionalDailyBuy.total_buy) <= -min_total_buy
        ).order_by('sum_total')  # Ascending, so most negative first

    query = query.limit(top_n)
    
    results = query.all()
    db.close()
    
    return [
        {
            "stock_id": r.stock_id,
            "stock_name": r.stock_name,
            "category": STOCK_CATEGORIES.get(r.stock_id, "未知族群"),
            "foreign_buy": r.sum_foreign,
            "trust_buy": r.sum_trust,
            "dealer_buy": r.sum_dealer,
            "total_buy": r.sum_total,
            "margin_diff": r.sum_margin_diff,
            "short_diff": r.sum_short_diff,
            "margin_balance": r.cur_margin_balance,
            "short_balance": r.cur_short_balance
        }
        for r in results
    ]

def get_latest_available_date():
    db = SessionLocal()
    latest_record = db.query(InstitutionalDailyBuy.date).order_by(desc(InstitutionalDailyBuy.date)).first()
    db.close()
    if latest_record:
        return latest_record[0].strftime("%Y%m%d")
    return None

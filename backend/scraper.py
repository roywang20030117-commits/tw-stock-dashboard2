import requests
import datetime
import time
import json
from .database import SessionLocal, InstitutionalDailyBuy

def fetch_twse_t86(date_str=None):
    """
    Fetch TWSE T86 (三大法人買賣超日報) data for a given date.
    date_str format: YYYYMMDD
    Returns a list of dicts.
    """
    if date_str is None:
        date_str = datetime.datetime.now().strftime('%Y%m%d')
        
    url = f"https://www.twse.com.tw/fund/T86?response=json&selectType=ALL&date={date_str}"
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
    }
    
    try:
        response = requests.get(url, headers=headers)
        data = response.json()
        
        if data.get('stat') != 'OK':
            print(f"Data not available for {date_str} or TWSE blocked request (stat: {data.get('stat')}).")
            return []
            
        fields = data.get('fields', [])
        rows = data.get('data', [])
        
        # Mapping standard TWSE T86 columns
        try:
            col_id = fields.index("證券代號")
            col_name = fields.index("證券名稱")
            col_foreign = fields.index("外陸資買賣超股數(不含外資自營商)")
            col_trust = fields.index("投信買賣超股數")
            col_dealer = fields.index("自營商買賣超股數")
            col_total = fields.index("三大法人買賣超股數")
        except ValueError as e:
            print(f"Schema mismatch on {date_str}: {e}")
            return []

        parsed_data = []
        for row in rows:
            if len(row) <= max([col_id, col_name, col_foreign, col_trust, col_dealer, col_total]):
                continue

            # Convert string to integer, handle commas
            def clean_int(val_str):
                try:
                    return int(val_str.replace(',', '').strip())
                except ValueError:
                    return 0
            
            parsed_data.append({
                "date": datetime.datetime.strptime(date_str, "%Y%m%d").date(),
                "stock_id": row[col_id].strip(),
                "stock_name": row[col_name].strip(),
                "foreign_buy": clean_int(row[col_foreign]) // 1000, # Convert to '張' (lots)
                "trust_buy": clean_int(row[col_trust]) // 1000,
                "dealer_buy": clean_int(row[col_dealer]) // 1000,
                "total_buy": clean_int(row[col_total]) // 1000
            })
            
        return parsed_data
        
    except Exception as e:
        print(f"Error fetching TWSE data for {date_str}: {e}")
        return []

def fetch_twse_margin(date_str):
    url = f"https://www.twse.com.tw/exchangeReport/MI_MARGN?response=json&selectType=ALL&date={date_str}"
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
    try:
        response = requests.get(url, headers=headers)
        data = response.json()
        
        if data.get('stat') != 'OK':
            return {}
            
        tables = data.get('tables', [])
        if len(tables) < 2:
            return {}
            
        rows = tables[1].get('data', [])
        
        result = {}
        for row in rows:
            if len(row) < 13:
                continue

            def clean_int(val_str):
                try:
                    return int(val_str.replace(',', '').strip())
                except ValueError:
                    return 0
            
            # MI_MARGN Unit is lots (張)
            # 5: 融資前日餘額, 6: 融資今日餘額. 11: 融券前日餘額, 12: 融券今日餘額
            margin_diff = clean_int(row[6]) - clean_int(row[5])
            short_diff = clean_int(row[12]) - clean_int(row[11])
            
            result[row[0].strip()] = {
                "margin_diff": margin_diff,
                "margin_balance": clean_int(row[6]),
                "short_diff": short_diff,
                "short_balance": clean_int(row[12])
            }
        return result
    except Exception as e:
        print(f"Error fetching Margin data for {date_str}: {e}")
        return {}

def fetch_merged_data(date_str=None):
    if date_str is None:
        date_str = datetime.datetime.now().strftime('%Y%m%d')
        
    t86_data = fetch_twse_t86(date_str)
    if not t86_data:
        return []
        
    margin_data = fetch_twse_margin(date_str)
    
    for item in t86_data:
        m_info = margin_data.get(item['stock_id'], {})
        item['margin_diff'] = m_info.get('margin_diff', 0)
        item['margin_balance'] = m_info.get('margin_balance', 0)
        item['short_diff'] = m_info.get('short_diff', 0)
        item['short_balance'] = m_info.get('short_balance', 0)
        
    return t86_data

def update_db_for_date(date_str=None):
    """
    Fetch and update DB for the given date.
    Skips if data already exists to avoid duplication.
    """
    if date_str is None:
        date_str = datetime.datetime.now().strftime('%Y%m%d')
        
    target_date = datetime.datetime.strptime(date_str, "%Y%m%d").date()
    db = SessionLocal()
    
    # Check if data exists
    existing = db.query(InstitutionalDailyBuy).filter(InstitutionalDailyBuy.date == target_date).first()
    if existing:
        print(f"Data for {date_str} already exists in DB.")
        db.close()
        return True
        
    print(f"Fetching data for {date_str}...")
    data = fetch_merged_data(date_str)
    
    if not data:
        print(f"No data retrieved for {date_str}. Could be a holiday or not yet updated.")
        db.close()
        return False
        
    objects = []
    for item in data:
        objects.append(InstitutionalDailyBuy(**item))
        
    db.add_all(objects)
    db.commit()
    print(f"Inserted {len(objects)} records for {date_str}.")
    db.close()
    return True

def backfill_historical_data(trading_days_needed=10):
    """
    Backfill TWSE T86 data for the past 'trading_days_needed' trading days.
    Skips days that are already in DB or are non-trading days (holidays/weekends).
    """
    db = SessionLocal()
    current_date = datetime.datetime.now().date()
    days_backfilled = 0
    days_checked = 0
    
    # Check how many distinct trading days we currently have in DB
    distinct_dates = db.query(InstitutionalDailyBuy.date).distinct().count()
    if distinct_dates >= trading_days_needed:
        print(f"DB already has {distinct_dates} days of data. Skipping backfill.")
        db.close()
        return

    print("Starting backfill for historical data...")
    # Go back up to 30 days to find 'trading_days_needed' trading days
    while days_backfilled < trading_days_needed and days_checked < 30:
        target_date = current_date - datetime.timedelta(days=days_checked)
        date_str = target_date.strftime('%Y%m%d')
        
        # Check if already exists in DB
        existing = db.query(InstitutionalDailyBuy).filter(InstitutionalDailyBuy.date == target_date).first()
        if not existing:
            data = fetch_merged_data(date_str)
            if data:
                objects = [InstitutionalDailyBuy(**item) for item in data]
                db.add_all(objects)
                db.commit()
                print(f"Backfilled {len(objects)} records for {date_str}.")
                days_backfilled += 1
            else:
                # No data means holiday or weekend, we don't count it towards days_backfilled
                pass
        else:
            # It already exists, so it's a valid trading day we already backfilled
            days_backfilled += 1
            
        days_checked += 1
        time.sleep(1) # Be nice to TWSE API
        
    db.close()
    print(f"Backfill complete. Backfilled {days_backfilled} days.")

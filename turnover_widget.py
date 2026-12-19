"""
台股高周轉率 & 量能暴增戰情室 (桌面獨立 GUI 程式)
支援：
  1. 上市 (TWSE) + 上櫃 (TPEx) 全市場
  2. Tab 1 🔥 高周轉率排行 (當日成交量 / 流通發行股數)
  3. Tab 2 📊 成交量暴增排行 (當日成交量 vs 5日均量 倍數異動)
  4. Tab 3 ⭐ 法人＋量強勢股 (高周轉/量暴增 ∩ 外資、投信、自營商三大法人合買)
  5. Tab 4 📈 多周期量增比較 (10日/15日/20日/60日 均量暴增倍數一覽)
  6. 雙擊直接開啟 Yahoo 股市即時行情圖
  7. 支援點選欄位排序 (可升冪/降冪)
"""

import tkinter as tk
from tkinter import ttk, messagebox
import requests
import threading
import datetime
import time
import webbrowser
import concurrent.futures

# ─────────────────────────── 常數與風格 ──────────────────────────────
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
TOP_N            = 80      # 排行最多顯示筆數
MIN_TURNOVER_PCT = 0.5     # 最低周轉率門檻 (%)
MIN_VOL_MULTIPLE = 1.8     # 量增門檻 (今日量 >= 5日均量 * 倍數)
MIN_INST_BUY     = 20      # 三大法人買超門檻 (張)
VOL_SURGE_DAYS   = 5       # 均量天數
MAX_CANDIDATES   = 80      # 篩選量能倍數的候選池上限 (兼顧精準度與即時速度)

COLOR_UP   = "#ff4d4f"     # 漲：亮紅
COLOR_DOWN = "#52c41a"     # 跌：亮綠
COLOR_FLAT = "#d9d9d9"     # 平盤：淺灰
COLOR_HOT  = "#faad14"     # 特殊指標焦點：金黃色

BG_MAIN    = "#141414"     # 主背景深黑
BG_PANEL   = "#1f1f1f"     # 卡片與表格深灰
BG_HEADER  = "#2a2a2a"     # 表頭與按鈕
FG_PRIMARY = "#ffffff"     # 主文字白
FG_MUTED   = "#8c8c8c"     # 輔助文字灰
ACCENT     = "#177ddc"     # 科技藍標誌色


# ───────────────────────────── 輔助函式 ─────────────────────────────

def clean_int(v) -> int:
    try:
        return int(str(v).replace(",", "").replace(" ", "").strip())
    except (ValueError, TypeError):
        return 0

def clean_float(v) -> float:
    try:
        return float(str(v).replace(",", "").replace(" ", "").strip())
    except (ValueError, TypeError):
        return 0.0

def get_latest_trading_date() -> tuple[str, str, str]:
    """
    動態探測最近一個有交易資料的日期。
    回傳 (YYYYMMDD, YYYY/MM/DD, 民國YYY/MM/DD)
    """
    now = datetime.datetime.now()
    d = now.date()
    # 下午 15:30 之前通常未出完整盤後資料，先以昨收/前一日為準
    if now.hour < 15 or (now.hour == 15 and now.minute < 30):
        d -= datetime.timedelta(days=1)
    
    for _ in range(10):
        if d.weekday() < 5:  # 週一到週五
            ds = d.strftime("%Y%m%d")
            url = f"https://www.twse.com.tw/exchangeReport/MI_INDEX?response=json&type=ALL&date={ds}"
            try:
                r = requests.get(url, headers=HEADERS, timeout=6)
                if r.json().get("stat") == "OK":
                    roc_year = d.year - 1911
                    return ds, d.strftime("%Y/%m/%d"), f"{roc_year}/{d.strftime('%m/%d')}"
            except Exception:
                pass
        d -= datetime.timedelta(days=1)
        
    roc_year = d.year - 1911
    return d.strftime("%Y%m%d"), d.strftime("%Y/%m/%d"), f"{roc_year}/{d.strftime('%m/%d')}"


# ─────────────────────────── 資料抓取模組 ──────────────────────────────

def fetch_shares_outstanding() -> dict[str, int]:
    """
    從 TWSE & TPEx 官方 OpenAPI 抓取所有上市與上櫃股票之流通發行股數。
    回傳 {stock_id: 發行張數 (張)}
    """
    shares_map = {}
    
    # 1. TWSE 上市股票流通發行股數
    try:
        url_twse = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"
        r = requests.get(url_twse, headers=HEADERS, timeout=8)
        for item in r.json():
            sid = item.get("公司代號")
            raw_shares = None
            for k in item.keys():
                if "已發行普通股數" in k or "發行股數" in k:
                    raw_shares = item[k]
                    break
            if not raw_shares:
                raw_shares = item.get("實收資本額(元)")
                if raw_shares:
                    # 資本額 10 元面額換算股數
                    shares_map[sid] = (clean_int(raw_shares) // 10) // 1000
                    continue
            if sid and raw_shares:
                s_lots = clean_int(raw_shares) // 1000  # 股 -> 張
                if s_lots > 0:
                    shares_map[sid] = s_lots
    except Exception as e:
        print(f"[fetch_shares] TWSE err: {e}")

    # 2. TPEx 上櫃股票流通發行股數
    try:
        url_tpex = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"
        r = requests.get(url_tpex, headers=HEADERS, timeout=8)
        for item in r.json():
            sid = item.get("SecuritiesCompanyCode")
            raw = item.get("IssueShares")
            if not raw:
                raw = item.get("Paidin.Capital.NTDollars")
                if raw:
                    shares_map[sid] = (clean_int(raw) // 10) // 1000
                    continue
            if sid and raw:
                s_lots = clean_int(raw) // 1000
                if s_lots > 0:
                    shares_map[sid] = s_lots
    except Exception as e:
        print(f"[fetch_shares] TPEx err: {e}")

    return shares_map


def fetch_twse_market(date_str: str) -> list[dict]:
    """
    抓取 TWSE 上市每日全市場行情 (MI_INDEX table[8])
    """
    url = f"https://www.twse.com.tw/exchangeReport/MI_INDEX?response=json&type=ALL&date={date_str}"
    try:
        r = requests.get(url, headers=HEADERS, timeout=10)
        data = r.json()
        if data.get("stat") != "OK":
            return []
        tables = data.get("tables", [])
        if len(tables) < 9:
            return []
        
        rows = tables[8].get("data", [])
        stocks = []
        for r_item in rows:
            if len(r_item) < 11:
                continue
            sid = str(r_item[0]).strip()
            # 僅處理一般個股 (4碼) 與 ETF
            if not (len(sid) in (4, 5) and sid.isdigit()):
                continue
            sname = str(r_item[1]).strip()
            vol_shares = clean_int(r_item[2])
            vol_lots = vol_shares // 1000
            close_val = clean_float(r_item[8])
            chg_html = str(r_item[9])
            chg_pct = clean_float(r_item[10])
            
            if "color:green" in chg_html and chg_pct > 0:
                chg_pct = -chg_pct

            if close_val > 0 and vol_lots > 0:
                stocks.append({
                    "stock_id": sid,
                    "stock_name": sname,
                    "market": "上市",
                    "close": close_val,
                    "change_pct": round(chg_pct, 2),
                    "volume": vol_lots,
                })
        return stocks
    except Exception as e:
        print(f"[fetch_twse_market] err: {e}")
        return []


def fetch_tpex_market(date_slash: str) -> list[dict]:
    """
    抓取 TPEx 上櫃每日全市場行情 (stk_wn1430)
    """
    url = (
        "https://www.tpex.org.tw/web/stock/aftertrading/"
        f"otc_quotes_no1430/stk_wn1430_result.php?l=zh-tw&d={date_slash}&se=EW&o=json"
    )
    try:
        r = requests.get(url, headers=HEADERS, timeout=10)
        data = r.json()
        tables = data.get("tables", [])
        if not tables:
            return []
        rows = tables[0].get("data", [])
        stocks = []
        for r_item in rows:
            if len(r_item) < 9:
                continue
            sid = str(r_item[0]).strip()
            # 僅處理一般個股 (4碼) 與 ETF / 權證以外標的
            if not (len(sid) in (4, 5) and sid.isdigit()):
                continue
            sname = str(r_item[1]).strip()
            close_val = clean_float(r_item[2])
            chg_str = str(r_item[3]).replace(",", "").strip()
            vol_shares = clean_int(r_item[7])
            vol_lots = vol_shares // 1000  # 股 -> 張
            
            # 計算漲跌幅
            try:
                chg_val = float(chg_str.lstrip("+"))
                prev_close = close_val - chg_val
                chg_pct = (chg_val / prev_close * 100) if prev_close > 0 else 0.0
            except ValueError:
                chg_pct = 0.0

            if close_val > 0 and vol_lots > 0:
                stocks.append({
                    "stock_id": sid,
                    "stock_name": sname,
                    "market": "上櫃",
                    "close": close_val,
                    "change_pct": round(chg_pct, 2),
                    "volume": vol_lots,
                })
        return stocks
    except Exception as e:
        print(f"[fetch_tpex_market] err: {e}")
        return []


def fetch_institutional_buyers(date_str: str, roc_date: str) -> dict[str, int]:
    """
    抓取上市與上櫃「三大法人同步買超 (合買)」的股票清單。
    回傳 {stock_id: 三大法人合計買超 (張)}
    """
    co_buy_map = {}

    # 1. TWSE 上市三大法人 (T86)
    try:
        url_twse = f"https://www.twse.com.tw/fund/T86?response=json&selectType=ALL&date={date_str}"
        r = requests.get(url_twse, headers=HEADERS, timeout=10)
        data = r.json()
        if data.get("stat") == "OK":
            fields = data.get("fields", [])
            col_id = fields.index("證券代號")
            col_f  = fields.index("外陸資買賣超股數(不含外資自營商)")
            col_t  = fields.index("投信買賣超股數")
            col_d  = fields.index("自營商買賣超股數")
            col_tot= fields.index("三大法人買賣超股數")

            for row in data.get("data", []):
                sid = str(row[col_id]).strip()
                f_buy = clean_int(row[col_f])
                t_buy = clean_int(row[col_t])
                d_buy = clean_int(row[col_d])
                tot_buy = clean_int(row[col_tot]) // 1000 # 股 -> 張
                # 條件：外資 > 0, 投信 > 0, 自營商 > 0, 合計達門檻
                if f_buy > 0 and t_buy > 0 and d_buy > 0 and tot_buy >= MIN_INST_BUY:
                    co_buy_map[sid] = tot_buy
    except Exception as e:
        print(f"[fetch_inst] TWSE err: {e}")

    # 2. TPEx 上櫃三大法人 (3itrade_hedge)
    try:
        url_tpex = (
            "https://www.tpex.org.tw/web/stock/3insti/daily_trade/"
            f"3itrade_hedge_result.php?l=zh-tw&d={roc_date}&se=EW&t=D&o=json"
        )
        r = requests.get(url_tpex, headers=HEADERS, timeout=10)
        data = r.json()
        tables = data.get("tables", [])
        if tables:
            rows = tables[0].get("data", [])
            for row in rows:
                if len(row) < 24:
                    continue
                sid = str(row[0]).strip()
                f_buy = clean_int(row[10])   # 外資及陸資買賣超股數合計
                t_buy = clean_int(row[13])   # 投信買賣超股數
                d_buy = clean_int(row[22])   # 自營商買賣超股數合計
                tot_buy = clean_int(row[23]) // 1000 # 股 -> 張

                if f_buy > 0 and t_buy > 0 and d_buy > 0 and tot_buy >= MIN_INST_BUY:
                    co_buy_map[sid] = tot_buy
    except Exception as e:
        print(f"[fetch_inst] TPEx err: {e}")

    return co_buy_map


# ─────────────────────────── 多周期均量設定 ──────────────────────────────
# 各周期名稱與天數定義，用於 Tab 4
MULTI_PERIODS = [
    ("10日",  10),
    ("15日",  15),
    ("20日",  20),
    ("60日",  60),   # 約三個月
]
# 候選股數量：Tab4 取全市場成交量前 N 名
MULTI_PERIOD_CANDIDATES = 100
# 最低任一周期倍數門檻（低於此值則不顯示於 Tab4）
MIN_ANY_PERIOD_MULTIPLE = 1.5


def fetch_stock_5d_avg_volume(sid: str, market: str) -> float:
    """
    抓取單一股票過去 5 日平均成交量 (張)。
    上市優先用 TWSE STOCK_DAY API，失敗則 fallback 到 Yahoo Finance。
    """
    if market == "上市":
        try:
            today_str = datetime.date.today().strftime("%Y%m%d")
            url = f"https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY?date={today_str}&stockNo={sid}&response=json"
            r = requests.get(url, headers=HEADERS, timeout=4)
            rows = r.json().get("data", [])
            if len(rows) >= 2:
                hist_rows = rows[-6:-1] if len(rows) >= 6 else rows[:-1]
                vols = [clean_int(row[1]) // 1000 for row in hist_rows if clean_int(row[1]) > 0]
                if vols:
                    return sum(vols) / len(vols)
        except Exception:
            pass

    suffix = ".TW" if market == "上市" else ".TWO"
    url_yf = f"https://query1.finance.yahoo.com/v8/finance/chart/{sid}{suffix}?range=1mo&interval=1d"
    try:
        r = requests.get(url_yf, headers=HEADERS, timeout=4)
        chart = r.json()["chart"]["result"][0]
        vols = [v for v in chart["indicators"]["quote"][0].get("volume", []) if v]
        if len(vols) >= 2:
            hist_vols = vols[-6:-1] if len(vols) >= 6 else vols[:-1]
            return sum(hist_vols) / len(hist_vols) / 1000
    except Exception:
        pass

    return 0.0


def fetch_stock_multi_period_vols(sid: str, market: str) -> dict[str, float]:
    """
    一次取得個股在 10/15/20/60 日各周期的平均成交量 (張)。
    利用 Yahoo Finance 抓取 3 個月 (range=3mo) 日線資料，
    避免多次 API 呼叫，效率最佳。

    回傳:
        {
          "today_vol": float,   # 最後一日成交量 (張)，作為今日量（盤後資料）
          "10日":  float,       # 前 10 個交易日平均量 (張)
          "15日":  float,
          "20日":  float,
          "60日":  float,
        }
    結果若某周期資料不足則對應值為 0.0。
    """
    suffix = ".TW" if market == "上市" else ".TWO"
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sid}{suffix}?range=3mo&interval=1d"
    result = {label: 0.0 for label, _ in MULTI_PERIODS}
    result["today_vol"] = 0.0

    try:
        r = requests.get(url, headers=HEADERS, timeout=5)
        chart = r.json()["chart"]["result"][0]
        raw_vols = chart["indicators"]["quote"][0].get("volume", [])
        # 過濾 None，轉為張
        vols_lots = [v / 1000 for v in raw_vols if v is not None]

        if not vols_lots:
            return result

        # 最後一筆為今日（或最近一個已完成交易日）
        result["today_vol"] = round(vols_lots[-1])

        # 各周期均量：取倒數第 (days+1) 到 -1，排除今日避免今日量影響均線
        hist = vols_lots[:-1]   # 不含今日
        for label, days in MULTI_PERIODS:
            if len(hist) >= days:
                window = hist[-days:]
            elif hist:
                window = hist   # 資料不足 days 天，用全部現有資料
            else:
                result[label] = 0.0
                continue
            result[label] = round(sum(window) / len(window), 1)

    except Exception:
        pass

    return result



# ────────────────────────── 數據組合與策略計算 ──────────────────────────────

def load_all_market_data(status_callback=None) -> dict:
    """
    全流程非同步多執行緒整合資料：
    1. 探測最近交易日
    2. 同步獲取發行股數、上市/上櫃市場行情、三大法人合買資料
    3. 計算 Tab 1: 高周轉率
    4. 計算 Tab 2: 成交量暴增倍數 (以多執行緒批次查詢候選均量)
    5. 計算 Tab 3: 法人合買 ∩ (高周轉 OR 量暴增)
    """
    def log(msg):
        if status_callback:
            status_callback(msg)
        print(f"[戰情室] {msg}")

    log("🔍 偵測最新市場交易日資料...")
    date_str, date_slash, roc_date = get_latest_trading_date()
    log(f"📅 資料交易基準日：{date_slash}")

    # 使用執行緒平行請求基礎資料，大幅縮短載入時間
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        f_shares = executor.submit(fetch_shares_outstanding)
        f_twse   = executor.submit(fetch_twse_market, date_str)
        f_tpex   = executor.submit(fetch_tpex_market, date_slash)
        f_inst   = executor.submit(fetch_institutional_buyers, date_str, roc_date)

        log("📡 同步抓取上市櫃行情、全市場股數、三大法人籌碼...")
        shares_map = f_shares.result()
        twse_stocks = f_twse.result()
        tpex_stocks = f_tpex.result()
        co_buy_map = f_inst.result()

    all_stocks = twse_stocks + tpex_stocks
    log(f"📊 市場個股總數: {len(all_stocks)} 檔 (上市: {len(twse_stocks)}, 上櫃: {len(tpex_stocks)})")

    # ── 1. 高周轉率排行計算 ──
    log("⚙️ 運算全市場高周轉率排行...")
    turnover_results = []
    for s in all_stocks:
        sid = s["stock_id"]
        total_shares = shares_map.get(sid, 0)
        vol_lots = s["volume"]
        if total_shares > 0 and vol_lots > 0:
            to_pct = round((vol_lots / total_shares) * 100, 2)
            if to_pct >= MIN_TURNOVER_PCT:
                item = dict(s)
                item["turnover_pct"] = to_pct
                item["shares_lots"] = total_shares
                turnover_results.append(item)

    turnover_results.sort(key=lambda x: x["turnover_pct"], reverse=True)
    top_turnover = turnover_results[:TOP_N]

    # ── 2. 成交量暴增排行計算 ──
    log("⚙️ 篩選成交量能異動候選股，計算 5 日均量...")
    # 取周轉率名列前茅 + 全市場成交量前茅，組建高勝率候選池
    cand_map = {s["stock_id"]: s for s in top_turnover[:MAX_CANDIDATES // 2]}
    vol_sorted = sorted(all_stocks, key=lambda x: x["volume"], reverse=True)
    for s in vol_sorted:
        if len(cand_map) >= MAX_CANDIDATES:
            break
        if s["stock_id"] not in cand_map:
            cand_map[s["stock_id"]] = s

    candidates = list(cand_map.values())
    vol_surge_results = []

    # 透過 ThreadPoolExecutor 平行高速計算 5 日均量
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        future_to_stock = {
            executor.submit(fetch_stock_5d_avg_volume, s["stock_id"], s["market"]): s
            for s in candidates
        }
        for future in concurrent.futures.as_completed(future_to_stock):
            s = future_to_stock[future]
            try:
                avg_vol = future.result()
                today_vol = s["volume"]
                if avg_vol > 0 and today_vol > 0:
                    multiple = round(today_vol / avg_vol, 1)
                    if multiple >= MIN_VOL_MULTIPLE:
                        item = dict(s)
                        item["avg_5d_vol"] = round(avg_vol)
                        item["vol_multiple"] = multiple
                        # 若已有計算周轉率則補上
                        total_shares = shares_map.get(s["stock_id"], 0)
                        if total_shares > 0:
                            item["turnover_pct"] = round((today_vol / total_shares) * 100, 2)
                        vol_surge_results.append(item)
            except Exception:
                pass

    vol_surge_results.sort(key=lambda x: x["vol_multiple"], reverse=True)
    top_vol_surge = vol_surge_results[:TOP_N]

    # ── 3. 法人合買 ∩ (高周轉率 OR 量暴增) ──
    log("⭐ 計算法人合買強勢股交集...")
    to_ids = {s["stock_id"] for s in top_turnover}
    vs_ids = {s["stock_id"] for s in top_vol_surge}
    
    # 建立股票屬性索引
    stock_dict = {s["stock_id"]: s for s in top_turnover + top_vol_surge}
    inst_combined = []

    for sid, buy_lots in co_buy_map.items():
        if sid in stock_dict:
            base = dict(stock_dict[sid])
            base["inst_total_buy"] = buy_lots
            base["in_turnover"] = sid in to_ids
            base["in_vol_surge"] = sid in vs_ids
            
            # 若無均量資訊則補設為預設值
            if "vol_multiple" not in base:
                base["vol_multiple"] = "-"
            if "avg_5d_vol" not in base:
                base["avg_5d_vol"] = "-"
            if "turnover_pct" not in base:
                total_shares = shares_map.get(sid, 0)
                if total_shares > 0:
                    base["turnover_pct"] = round((base["volume"] / total_shares) * 100, 2)
                else:
                    base["turnover_pct"] = "-"
            inst_combined.append(base)

    inst_combined.sort(key=lambda x: x["inst_total_buy"], reverse=True)

    # ── 4. 多周期量增比較 (Tab 4) ──
    log("📈 計算多周期 (10/15/20/60日) 量增倍數排行...")
    # 候選池：取全市場成交量前 MULTI_PERIOD_CANDIDATES 名
    mp_candidates = sorted(all_stocks, key=lambda x: x["volume"], reverse=True)[:MULTI_PERIOD_CANDIDATES]

    multi_period_results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        future_to_stock_mp = {
            executor.submit(fetch_stock_multi_period_vols, s["stock_id"], s["market"]): s
            for s in mp_candidates
        }
        for future in concurrent.futures.as_completed(future_to_stock_mp):
            s = future_to_stock_mp[future]
            try:
                mp_vols = future.result()
                today_vol = s["volume"]  # 使用當日市場行情資料的成交量（較準確）
                if today_vol <= 0:
                    continue

                # 計算各周期倍數
                multiples = {}
                any_above_threshold = False
                for label, _ in MULTI_PERIODS:
                    avg = mp_vols.get(label, 0.0)
                    if avg > 0:
                        m = round(today_vol / avg, 1)
                        multiples[label] = m
                        if m >= MIN_ANY_PERIOD_MULTIPLE:
                            any_above_threshold = True
                    else:
                        multiples[label] = None

                if not any_above_threshold:
                    continue

                item = dict(s)
                item["mp_multiples"] = multiples   # {"10日": 2.3, "15日": 1.8, ...}
                total_shares = shares_map.get(s["stock_id"], 0)
                if total_shares > 0:
                    item["turnover_pct"] = round((today_vol / total_shares) * 100, 2)
                multi_period_results.append(item)
            except Exception:
                pass

    # 以 20 日倍數降冪排序（若無則用 10 日）
    def mp_sort_key(x):
        m = x.get("mp_multiples", {})
        return m.get("20日") or m.get("10日") or 0

    multi_period_results.sort(key=mp_sort_key, reverse=True)

    log(f"✅ 計算完成！(周轉前{len(top_turnover)}檔 / 5日量暴增{len(top_vol_surge)}檔 / 法人強勢{len(inst_combined)}檔 / 多周期{len(multi_period_results)}檔)")
    return {
        "date_str":     date_slash,
        "turnover":     top_turnover,
        "vol_surge":    top_vol_surge,
        "inst_combined":inst_combined,
        "multi_period": multi_period_results,
    }



# ────────────────────────── 桌面 GUI 介面實作 ──────────────────────────────

class HighTurnoverApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("🔥 台股高周轉率 & 成交量暴增 戰情分析系統")
        self.geometry("1200x750")
        self.minsize(980, 560)
        self.configure(bg=BG_MAIN)
        
        self._data = None
        self._is_loading = False

        self._init_theme()
        self._build_header_toolbar()
        self._build_notebook_tabs()
        self._build_statusbar()

        # 啟動後延遲自動載入
        self.after(200, self.start_data_refresh)

    def _init_theme(self):
        style = ttk.Style(self)
        style.theme_use("clam")

        # Notebook 樣式
        style.configure("TNotebook", background=BG_MAIN, borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            background=BG_HEADER,
            foreground=FG_PRIMARY,
            padding=[16, 8],
            font=("微軟正黑體", 11, "bold")
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", ACCENT)],
            foreground=[("selected", "#ffffff")]
        )

        # 表格 Treeview 樣式
        style.configure(
            "Treeview",
            background=BG_PANEL,
            fieldbackground=BG_PANEL,
            foreground=FG_PRIMARY,
            rowheight=28,
            font=("微軟正黑體", 10)
        )
        style.configure(
            "Treeview.Heading",
            background=BG_HEADER,
            foreground=FG_PRIMARY,
            font=("微軟正黑體", 10, "bold"),
            relief="flat"
        )
        style.map(
            "Treeview",
            background=[("selected", "#096dd9")],
            foreground=[("selected", "#ffffff")]
        )

        # 按鈕樣式
        style.configure(
            "Primary.TButton",
            background=ACCENT,
            foreground="#ffffff",
            font=("微軟正黑體", 10, "bold"),
            padding=[12, 6],
            relief="flat"
        )
        style.map(
            "Primary.TButton",
            background=[("active", "#40a9ff")]
        )

    def _build_header_toolbar(self):
        toolbar = tk.Frame(self, bg=BG_MAIN, pady=10, padx=16)
        toolbar.pack(fill=tk.X)

        title_lbl = tk.Label(
            toolbar,
            text="📈 台股高周轉率 & 量暴增戰情室",
            font=("微軟正黑體", 15, "bold"),
            bg=BG_MAIN,
            fg=FG_PRIMARY
        )
        title_lbl.pack(side=tk.LEFT)

        self.date_lbl = tk.Label(
            toolbar,
            text="基準日期: 載入中...",
            font=("微軟正黑體", 10),
            bg=BG_MAIN,
            fg=FG_MUTED
        )
        self.date_lbl.pack(side=tk.LEFT, padx=16)

        # 重新整理按鈕
        self.refresh_btn = ttk.Button(
            toolbar,
            text="⟳  立即更新資料",
            style="Primary.TButton",
            command=self.start_data_refresh
        )
        self.refresh_btn.pack(side=tk.RIGHT, padx=4)

        # 市場過濾單選紐 (上市 / 上櫃 / 全部)
        self.market_filter = tk.StringVar(value="全部")
        filter_box = tk.Frame(toolbar, bg=BG_MAIN)
        filter_box.pack(side=tk.RIGHT, padx=20)

        tk.Label(
            filter_box,
            text="市場別：",
            font=("微軟正黑體", 10, "bold"),
            bg=BG_MAIN,
            fg=FG_PRIMARY
        ).pack(side=tk.LEFT)

        for m_name in ("全部", "上市", "上櫃"):
            rb = tk.Radiobutton(
                filter_box,
                text=m_name,
                variable=self.market_filter,
                value=m_name,
                bg=BG_MAIN,
                fg=FG_PRIMARY,
                selectcolor=BG_HEADER,
                activebackground=BG_MAIN,
                font=("微軟正黑體", 10),
                command=self._apply_market_filter
            )
            rb.pack(side=tk.LEFT, padx=4)

    def _build_notebook_tabs(self):
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=12, pady=4)

        # 建立四個主要功能頁籤
        self.tab_to = tk.Frame(self.notebook, bg=BG_MAIN)
        self.tab_vs = tk.Frame(self.notebook, bg=BG_MAIN)
        self.tab_ic = tk.Frame(self.notebook, bg=BG_MAIN)
        self.tab_mp = tk.Frame(self.notebook, bg=BG_MAIN)

        self.notebook.add(self.tab_to, text="🔥 高周轉率排行 (全市場)")
        self.notebook.add(self.tab_vs, text="📊 成交量暴增排行 (異動狂飆)")
        self.notebook.add(self.tab_ic, text="⭐ 法人＋量強勢股 (合買交叉)")
        self.notebook.add(self.tab_mp, text="📈 多周期量增比較 (10/15/20/60日)")

        self.tree_to = self._create_treeview(self.tab_to, [
            ("rank",        "排名",        55,  "center"),
            ("stock",       "股票代號 / 名稱", 180, "w"),
            ("market",      "市場",        65,  "center"),
            ("close",       "收盤價",       85,  "e"),
            ("change_pct",  "當日漲跌",     95,  "e"),
            ("volume",      "成交量(張)",   110, "e"),
            ("turnover",    "周轉率 (%)",   110, "e"),
        ])

        self.tree_vs = self._create_treeview(self.tab_vs, [
            ("rank",        "排名",        55,  "center"),
            ("stock",       "股票代號 / 名稱", 180, "w"),
            ("market",      "市場",        65,  "center"),
            ("close",       "收盤價",       85,  "e"),
            ("change_pct",  "當日漲跌",     95,  "e"),
            ("volume",      "今日量(張)",   110, "e"),
            ("avg_vol",     "5日均量(張)",  110, "e"),
            ("multiple",    "量增倍數",     100, "e"),
            ("turnover",    "周轉率 (%)",   100, "e"),
        ])

        self.tree_ic = self._create_treeview(self.tab_ic, [
            ("rank",        "排名",        55,  "center"),
            ("stock",       "股票代號 / 名稱", 180, "w"),
            ("market",      "市場",        65,  "center"),
            ("close",       "收盤價",       85,  "e"),
            ("change_pct",  "當日漲跌",     95,  "e"),
            ("inst_buy",    "三大法人合計買超(張)", 140, "e"),
            ("turnover",    "周轉率 (%)",   100, "e"),
            ("vol_mult",    "量增倍數",     100, "e"),
            ("signal",      "觸發指標",     130, "center"),
        ])

        # Tab 4：多周期量增比較
        # 動態產生欄位：今日量 + 各周期均量倍數
        mp_columns = [
            ("rank",       "排名",        55,  "center"),
            ("stock",      "股票代號 / 名稱", 175, "w"),
            ("market",     "市場",        55,  "center"),
            ("close",      "收盤價",       80,  "e"),
            ("change_pct", "漲跌幅",       85,  "e"),
            ("volume",     "今日量(張)",   105, "e"),
            ("turnover",   "周轉率(%)",    90,  "e"),
        ]
        for label, _ in MULTI_PERIODS:
            mp_columns.append((f"mp_{label}", f"vs {label}均量", 100, "e"))

        self.tree_mp = self._create_treeview(self.tab_mp, mp_columns)

    def _create_treeview(self, parent, columns):
        col_ids = [c[0] for c in columns]
        tree = ttk.Treeview(parent, columns=col_ids, show="headings", selectmode="browse")

        for cid, label, width, align in columns:
            tree.heading(
                cid,
                text=label,
                command=lambda c=cid, t=tree: self._sort_treeview_column(t, c, False)
            )
            tree.column(cid, width=width, anchor=align, minwidth=40)

        # 標籤色彩設定
        tree.tag_configure("up",   foreground=COLOR_UP)
        tree.tag_configure("down", foreground=COLOR_DOWN)
        tree.tag_configure("flat", foreground=COLOR_FLAT)
        tree.tag_configure("hot",  foreground=COLOR_HOT)

        # 捲軸
        scrollbar = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        tree.pack(fill=tk.BOTH, expand=True)

        # 雙擊列開啟 Yahoo 行情圖
        tree.bind("<Double-1>", self._on_tree_row_double_click)
        return tree

    def _build_statusbar(self):
        bottom_frame = tk.Frame(self, bg=BG_PANEL, pady=5, padx=16)
        bottom_frame.pack(fill=tk.X, side=tk.BOTTOM)

        self.status_var = tk.StringVar(value="系統初始化完成。")
        tk.Label(
            bottom_frame,
            textvariable=self.status_var,
            font=("微軟正黑體", 9),
            bg=BG_PANEL,
            fg=FG_MUTED,
            anchor="w"
        ).pack(side=tk.LEFT)

        hint_lbl = tk.Label(
            bottom_frame,
            text="💡 提示：點擊表頭可自訂排序 | 雙擊任一股票可直接開啟 Yahoo 股市即時圖",
            font=("微軟正黑體", 9),
            bg=BG_PANEL,
            fg=COLOR_HOT,
            anchor="e"
        )
        hint_lbl.pack(side=tk.RIGHT)

    # ── 非同步載入機制 ──
    def start_data_refresh(self):
        if self._is_loading:
            return
        self._is_loading = True
        self.refresh_btn.config(state="disabled")
        self.status_var.set("⏳ 正在全力抓取並運算台股上市櫃全市場即時數據...")

        def worker():
            data = load_all_market_data(status_callback=lambda msg: self.after(0, lambda m=msg: self.status_var.set(m)))
            self.after(0, lambda: self._on_data_loaded(data))

        threading.Thread(target=worker, daemon=True).start()

    def _on_data_loaded(self, data):
        self._data = data
        self._is_loading = False
        self.refresh_btn.config(state="normal")
        self.date_lbl.config(text=f"基準日期: {data['date_str']}")
        self._apply_market_filter()

    def _apply_market_filter(self):
        if not self._data:
            return
        m_sel = self.market_filter.get()

        def filter_fn(lst):
            if m_sel == "全部":
                return lst
            return [x for x in lst if x.get("market") == m_sel]

        self._render_turnover_tree(filter_fn(self._data["turnover"]))
        self._render_vol_surge_tree(filter_fn(self._data["vol_surge"]))
        self._render_inst_tree(filter_fn(self._data["inst_combined"]))
        self._render_multi_period_tree(filter_fn(self._data.get("multi_period", [])))


    # ── 表格數據渲染 ──
    def _clear_tree(self, tree):
        for item in tree.get_children():
            tree.delete(item)

    def _get_tag(self, chg_pct, is_special=False):
        if is_special:
            return "hot"
        if chg_pct > 0:
            return "up"
        if chg_pct < 0:
            return "down"
        return "flat"

    def _render_turnover_tree(self, rows):
        self._clear_tree(self.tree_to)
        for i, s in enumerate(rows, 1):
            pct = s.get("change_pct", 0.0)
            to_val = s.get("turnover_pct", 0.0)
            tag = self._get_tag(pct, is_special=(to_val >= 15.0))
            self.tree_to.insert("", tk.END, values=(
                i,
                f"{s['stock_name']} ({s['stock_id']})",
                s["market"],
                f"{s['close']:.2f}",
                f"{pct:+.2f}%",
                f"{s['volume']:,}",
                f"{to_val:.2f}%",
            ), tags=(tag,))

    def _render_vol_surge_tree(self, rows):
        self._clear_tree(self.tree_vs)
        for i, s in enumerate(rows, 1):
            pct = s.get("change_pct", 0.0)
            mult = s.get("vol_multiple", 0.0)
            tag = self._get_tag(pct, is_special=(mult >= 4.0))
            to_str = f"{s['turnover_pct']:.2f}%" if "turnover_pct" in s else "-"
            self.tree_vs.insert("", tk.END, values=(
                i,
                f"{s['stock_name']} ({s['stock_id']})",
                s["market"],
                f"{s['close']:.2f}",
                f"{pct:+.2f}%",
                f"{s['volume']:,}",
                f"{s['avg_5d_vol']:,}",
                f"{mult:.1f} 倍",
                to_str,
            ), tags=(tag,))

    def _render_inst_tree(self, rows):
        self._clear_tree(self.tree_ic)
        for i, s in enumerate(rows, 1):
            pct = s.get("change_pct", 0.0)
            to_val = s.get("turnover_pct")
            to_str = f"{to_val:.2f}%" if isinstance(to_val, (int, float)) else str(to_val)
            mult_val = s.get("vol_multiple")
            mult_str = f"{mult_val:.1f} 倍" if isinstance(mult_val, (int, float)) else str(mult_val)

            tags = []
            if s.get("in_turnover"):
                tags.append("高換手")
            if s.get("in_vol_surge"):
                tags.append("量能暴增")
            sig_str = " + ".join(tags) if tags else "法人主力買超"

            self.tree_ic.insert("", tk.END, values=(
                i,
                f"{s['stock_name']} ({s['stock_id']})",
                s["market"],
                f"{s['close']:.2f}",
                f"{pct:+.2f}%",
                f"+{s['inst_total_buy']:,}",
                to_str,
                mult_str,
                sig_str,
            ), tags=("hot",))

    def _render_multi_period_tree(self, rows):
        """Tab 4：多周期 (10/15/20/60日) 量增倍數比較表格渲染"""
        self._clear_tree(self.tree_mp)
        for i, s in enumerate(rows, 1):
            pct = s.get("change_pct", 0.0)
            to_val = s.get("turnover_pct")
            to_str = f"{to_val:.2f}%" if isinstance(to_val, (int, float)) else "-"
            mp = s.get("mp_multiples", {})

            # 決定列顏色：60日倍數最高者標金色，其次看漲跌
            m60 = mp.get("60日") or 0
            m20 = mp.get("20日") or 0
            is_hot = (m60 >= 3.0 or m20 >= 5.0)
            tag = self._get_tag(pct, is_special=is_hot)

            # 各周期倍數格式化
            def fmt_m(val):
                if val is None or val == 0:
                    return "-"
                color_hint = "🔥" if val >= 5.0 else ("⬆" if val >= 2.0 else "")
                return f"{color_hint}{val:.1f}x"

            row_vals = [
                i,
                f"{s['stock_name']} ({s['stock_id']})",
                s["market"],
                f"{s['close']:.2f}",
                f"{pct:+.2f}%",
                f"{s['volume']:,}",
                to_str,
            ]
            for label, _ in MULTI_PERIODS:
                row_vals.append(fmt_m(mp.get(label)))

            self.tree_mp.insert("", tk.END, values=tuple(row_vals), tags=(tag,))



    # ── 排序與點擊互動 ──
    def _sort_treeview_column(self, tree, col, reverse):
        data = [(tree.set(child, col), child) for child in tree.get_children("")]

        def parse_value(v):
            clean = (
                str(v)
                .replace(",", "")
                .replace("%", "")
                .replace("倍", "")
                .replace("+", "")
                .strip()
            )
            try:
                return float(clean)
            except ValueError:
                return clean

        data.sort(key=lambda x: parse_value(x[0]), reverse=reverse)
        for idx, (_, child) in enumerate(data):
            tree.move(child, "", idx)
            
        tree.heading(col, command=lambda: self._sort_treeview_column(tree, col, not reverse))

    def _on_tree_row_double_click(self, event):
        tree = event.widget
        item = tree.focus()
        if not item:
            return
        vals = tree.item(item, "values")
        if len(vals) < 3:
            return
        try:
            stock_str = str(vals[1])   # 例如 "台積電 (2330)"
            mkt_str   = str(vals[2])   # "上市" 或 "上櫃"
            sid = stock_str.split("(")[1].split(")")[0].strip()
            suffix = ".TW" if mkt_str == "上市" else ".TWO"
            url = f"https://tw.stock.yahoo.com/quote/{sid}{suffix}"
            webbrowser.open(url)
        except Exception as e:
            print(f"[open_browser] err: {e}")


# ────────────────────────── 程式進入點 ──────────────────────────────

if __name__ == "__main__":
    app = HighTurnoverApp()
    app.mainloop()

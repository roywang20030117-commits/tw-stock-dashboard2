"""
台股族群看盤與多空技術分析戰情室 (全市場走勢陣列 & 籌碼雙副圖版)
功能特色：
  1. SQLite 核心資料庫 (stock_database.db)，覆蓋全市場近 2000 檔上市櫃股票與 48+ 個族群
  2. 當日分時走勢圖【嚴格以上下 10% 漲跌停為基準】標示漲停(+10%)、平盤(0%)、跌停(-10%)刻度線
  3. 技術分析週期擴充支援【1月、3月、6月、1年、3年、5年】超長期技術線型
  4. 日K主圖重疊【BBand 布林軌道線 (天數:20, 上:2.0, 下:2.0)】與多條移動平均線 (MA5/10/20/60)
  5. 技術分析雙副圖並列展示：
     - 副圖 1 (技術指標)：KD / MACD / RSI 可自由切換
     - 副圖 2 (籌碼指標)：外資 / 投信 / 融資 / 融券 Bar+Line 雙軸重疊線圖
  6. 【📊 族群走勢圖陣列 (可滾動畫面)】：一覽族群內所有股票的當日即時分時走勢與量能（對應經典操盤手走勢圖矩陣牆）
  7. 【🗂️ 族群九宮格多空戰情矩陣】：自適應多欄佈滿螢幕、消除黑邊、各小表格支援表頭點擊排序 (漲跌/總量/成交等)
  8. 內建【🛠️ 族群資料庫管理】視窗：支援自由自訂分類、CSV 匯出/匯入 (相容 Excel)
"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import requests
import threading
import concurrent.futures
import datetime
import time
import json
import os
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use('TkAgg')
import matplotlib.pyplot as plt
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import matplotlib.dates as mdates
import matplotlib.ticker as ticker

from db_manager import StockDatabaseManager

# ─────────────────────────── 全域色彩與常數 ──────────────────────────────
BG_DARK      = "#121214"   # 深度黑底
BG_PANEL     = "#1c1d21"   # 面板底色
BG_CARD      = "#24262c"   # 卡片底色
BG_ACTIVE    = "#2d3039"   # 選中底色
BORDER_COLOR = "#323541"   # 邊框灰
FG_WHITE     = "#f0f2f5"   # 主白字
FG_MUTED     = "#8e94a0"   # 灰色文字
COLOR_UP     = "#ff4d4f"   # 漲：亮紅
COLOR_DOWN   = "#00e676"   # 跌：亮綠
COLOR_FLAT   = "#d1d5db"   # 平盤：亮灰
COLOR_YELLOW = "#facc15"   # 焦點黃 / 走勢折線亮黃
COLOR_CYAN   = "#38bdf8"   # 輔助青
COLOR_PURPLE = "#c084fc"   # 均線紫
COLOR_BBAND  = "#f43f5e"   # 布林軌道桃紅
COLOR_MARGIN = "#eab308"   # 融資金黃
COLOR_SHORT  = "#a855f7"   # 融券亮紫

plt.rcParams['font.sans-serif'] = ['Microsoft JhengHei', 'Microsoft YaHei', 'SimHei', 'sans-serif']
plt.rcParams['axes.unicode_minus'] = False
plt.rcParams['toolbar'] = 'None'

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
}


# ─────────────────────────── 行情與籌碼抓取模組 ──────────────────────────────
class StockQuoteFetcher:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self.chips_cache = {}
        self._init_session()

    def _init_session(self):
        try:
            self.session.get('https://mis.twse.com.tw/stock/index.jsp', timeout=4)
        except Exception:
            pass

    def fetch_group_quotes(self, stock_list):
        quotes = {}
        if not stock_list:
            return quotes

        try:
            ch_list = []
            for s in stock_list:
                code = s["code"]
                m = s.get("market", "")
                if m == "tse":
                    ch_list.append(f"tse_{code}.tw")
                elif m == "otc":
                    ch_list.append(f"otc_{code}.tw")
                else:
                    ch_list.append(f"tse_{code}.tw")
                    ch_list.append(f"otc_{code}.tw")

            chunk_size = 60
            for i in range(0, len(ch_list), chunk_size):
                sub_ch = ch_list[i:i + chunk_size]
                ts = int(time.time() * 1000)
                url = f"https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch={'|'.join(sub_ch)}&json=1&delay=0&_={ts}"
                r = self.session.get(url, timeout=4)
                if r.status_code == 200:
                    data = r.json().get("msgArray", [])
                    for item in data:
                        c = item.get("c")
                        if not c:
                            continue
                        price_str = item.get("z", "-")
                        yest_str = item.get("y", "-")
                        open_str = item.get("o", "-")
                        high_str = item.get("h", "-")
                        low_str = item.get("l", "-")
                        vol_str = item.get("v", "0")
                        time_str = item.get("t", "")

                        try:
                            yest = float(yest_str)
                        except:
                            yest = 0.0

                        try:
                            price = float(price_str)
                        except:
                            price = yest

                        change = round(price - yest, 2) if yest > 0 else 0.0
                        change_pct = round((change / yest) * 100, 2) if yest > 0 else 0.0

                        quotes[c] = {
                            "code": c,
                            "name": item.get("n", ""),
                            "price": price,
                            "change": change,
                            "change_pct": change_pct,
                            "volume": int(float(vol_str)) if vol_str.replace('.', '', 1).isdigit() else 0,
                            "open": float(open_str) if open_str not in ("-", "") else price,
                            "high": float(high_str) if high_str not in ("-", "") else price,
                            "low": float(low_str) if low_str not in ("-", "") else price,
                            "prev_close": yest,
                            "time": time_str
                        }
        except Exception as e:
            print("TWSE MIS fetch error:", e)

        for s in stock_list:
            c = s["code"]
            if c in quotes:
                if s.get("name"):
                    quotes[c]["name"] = s["name"]
                elif not quotes[c]["name"] or quotes[c]["name"] == "-":
                    quotes[c]["name"] = c

        return quotes

    def fetch_intraday_data(self, code, market="tse"):
        suffixes = [".TW", ".TWO"] if market == "tse" else [".TWO", ".TW"]
        for suffix in suffixes:
            try:
                url = f"https://query1.finance.yahoo.com/v8/finance/chart/{code}{suffix}?range=1d&interval=1m"
                r = requests.get(url, headers=HEADERS, timeout=4)
                if r.status_code == 200:
                    data = r.json().get("chart", {}).get("result", [])
                    if data:
                        res = data[0]
                        meta = res.get("meta", {})
                        prev_close = meta.get("previousClose") or meta.get("chartPreviousClose", 0.0)
                        timestamps = res.get("timestamp", [])
                        quotes = res.get("indicators", {}).get("quote", [{}])[0]
                        closes = quotes.get("close", [])
                        volumes = quotes.get("volume", [])

                        times = []
                        valid_closes = []
                        valid_vols = []
                        cum_amount = 0.0
                        cum_vol = 0
                        avg_prices = []

                        last_valid_close = prev_close
                        for t, c, v in zip(timestamps, closes, volumes):
                            dt = datetime.datetime.fromtimestamp(t)
                            times.append(dt)
                            curr_close = c if c is not None else last_valid_close
                            curr_vol = v if v is not None else 0
                            last_valid_close = curr_close

                            valid_closes.append(curr_close)
                            valid_vols.append(curr_vol)

                            cum_vol += curr_vol
                            cum_amount += curr_close * curr_vol
                            avg_prices.append(cum_amount / cum_vol if cum_vol > 0 else curr_close)

                        return {
                            "code": code,
                            "prev_close": prev_close,
                            "times": times,
                            "closes": valid_closes,
                            "volumes": valid_vols,
                            "avg_prices": avg_prices,
                            "regularPrice": meta.get("regularMarketPrice", last_valid_close),
                            "high": meta.get("regularMarketDayHigh", max(valid_closes) if valid_closes else last_valid_close),
                            "low": meta.get("regularMarketDayLow", min(valid_closes) if valid_closes else last_valid_close),
                        }
            except Exception as e:
                print(f"Error fetching intraday for {code}{suffix}: {e}")
        return None

    def fetch_chips_data(self, code, start_date):
        cache_key = f"{code}_{start_date}"
        if cache_key in self.chips_cache:
            return self.chips_cache[cache_key]

        f_map = {}
        t_map = {}
        mp_diff = {}
        mp_bal = {}
        ss_diff = {}
        ss_bal = {}

        # 1. 抓取法人
        try:
            u_inst = f"https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockInstitutionalInvestorsBuySell&data_id={code}&start_date={start_date}"
            r1 = requests.get(u_inst, timeout=5)
            if r1.status_code == 200:
                for item in r1.json().get("data", []):
                    d = item["date"]
                    name = item["name"]
                    diff_sh = (item["buy"] - item["sell"]) // 1000
                    if name == "Foreign_Investor":
                        f_map[d] = diff_sh
                    elif name == "Investment_Trust":
                        t_map[d] = diff_sh
        except Exception as e:
            print(f"Error fetching institutional chips for {code}: {e}")

        # 2. 抓取融資融券
        try:
            u_margin = f"https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockMarginPurchaseShortSale&data_id={code}&start_date={start_date}"
            r2 = requests.get(u_margin, timeout=5)
            if r2.status_code == 200:
                for item in r2.json().get("data", []):
                    d = item["date"]
                    m_buy = item.get("MarginPurchaseBuy", 0)
                    m_sell = item.get("MarginPurchaseSell", 0)
                    m_repay = item.get("MarginPurchaseCashRepayment", 0)
                    s_buy = item.get("ShortSaleBuy", 0)
                    s_sell = item.get("ShortSaleSell", 0)
                    s_repay = item.get("ShortSaleCashRepayment", 0)

                    mp_diff[d] = m_buy - m_sell - m_repay
                    mp_bal[d] = item.get("MarginPurchaseTodayBalance", 0)
                    ss_diff[d] = s_sell - s_buy - s_repay
                    ss_bal[d] = item.get("ShortSaleTodayBalance", 0)
        except Exception as e:
            print(f"Error fetching margin chips for {code}: {e}")

        res = {
            "foreign_buy": f_map,
            "trust_buy": t_map,
            "mp_diff": mp_diff,
            "mp_bal": mp_bal,
            "ss_diff": ss_diff,
            "ss_bal": ss_bal
        }
        self.chips_cache[cache_key] = res
        return res

    def fetch_stock_chips_summary(self, code):
        """抓取單一股票近20個交易日籌碼摘要，回傳 dict 或 None"""
        start_date = (datetime.datetime.today() - datetime.timedelta(days=40)).strftime("%Y-%m-%d")
        try:
            chips = self.fetch_chips_data(code, start_date)
        except Exception:
            return None

        # 外資
        f_dates = sorted(chips["foreign_buy"].keys())
        foreign_1d = chips["foreign_buy"].get(f_dates[-1], 0) if f_dates else 0
        foreign_5d = sum(chips["foreign_buy"].get(d, 0) for d in f_dates[-5:])
        foreign_cum = sum(chips["foreign_buy"].values())

        # 投信
        t_dates = sorted(chips["trust_buy"].keys())
        trust_1d = chips["trust_buy"].get(t_dates[-1], 0) if t_dates else 0
        trust_5d = sum(chips["trust_buy"].get(d, 0) for d in t_dates[-5:])
        trust_cum = sum(chips["trust_buy"].values())

        # 融資
        mp_dates = sorted(chips["mp_diff"].keys())
        mp_1d = chips["mp_diff"].get(mp_dates[-1], 0) if mp_dates else 0
        mp_5d = sum(chips["mp_diff"].get(d, 0) for d in mp_dates[-5:])
        mp_bal = chips["mp_bal"].get(mp_dates[-1], 0) if mp_dates else 0

        # 融券
        ss_dates = sorted(chips["ss_diff"].keys())
        ss_1d = chips["ss_diff"].get(ss_dates[-1], 0) if ss_dates else 0
        ss_5d = sum(chips["ss_diff"].get(d, 0) for d in ss_dates[-5:])
        ss_bal = chips["ss_bal"].get(ss_dates[-1], 0) if ss_dates else 0

        return {
            "foreign_1d": int(foreign_1d),
            "foreign_5d": int(foreign_5d),
            "foreign_cum": int(foreign_cum),
            "trust_1d": int(trust_1d),
            "trust_5d": int(trust_5d),
            "trust_cum": int(trust_cum),
            "mp_1d": int(mp_1d),
            "mp_5d": int(mp_5d),
            "mp_bal": int(mp_bal),
            "ss_1d": int(ss_1d),
            "ss_5d": int(ss_5d),
            "ss_bal": int(ss_bal),
        }

    def fetch_daily_kline(self, code, market="tse", range_period="6mo"):
        suffixes = [".TW", ".TWO"] if market == "tse" else [".TWO", ".TW"]
        for suffix in suffixes:
            try:
                url = f"https://query1.finance.yahoo.com/v8/finance/chart/{code}{suffix}?range={range_period}&interval=1d"
                r = requests.get(url, headers=HEADERS, timeout=6)
                if r.status_code == 200:
                    data = r.json().get("chart", {}).get("result", [])
                    if data:
                        res = data[0]
                        meta = res.get("meta", {})
                        timestamps = list(res.get("timestamp", []))
                        quotes = res.get("indicators", {}).get("quote", [{}])[0]
                        if not timestamps or not quotes:
                            continue

                        opens = list(quotes.get("open", []))
                        highs = list(quotes.get("high", []))
                        lows = list(quotes.get("low", []))
                        closes = list(quotes.get("close", []))
                        volumes = list(quotes.get("volume", []))

                        # 🛠️ 修復【技術分析少了一天】：當天收盤或盤中 Yahoo 的 close 可能是 None，需從 meta 或即時行情補足
                        reg_price = meta.get("regularMarketPrice")
                        if closes and closes[-1] is None and reg_price is not None:
                            closes[-1] = float(reg_price)
                            if opens and opens[-1] is None:
                                opens[-1] = float(meta.get("regularMarketDayOpen", reg_price))
                            if highs and highs[-1] is None:
                                highs[-1] = float(meta.get("regularMarketDayHigh", reg_price))
                            if lows and lows[-1] is None:
                                lows[-1] = float(meta.get("regularMarketDayLow", reg_price))
                            if volumes and volumes[-1] is None:
                                volumes[-1] = float(meta.get("regularMarketVolume", 0))

                        # 若 Yahoo 完全未收錄今天且本地有即時報價，補入今天
                        reg_time = meta.get("regularMarketTime")
                        if reg_time and timestamps:
                            reg_dt = datetime.datetime.fromtimestamp(reg_time).date()
                            last_bar_dt = datetime.datetime.fromtimestamp(timestamps[-1]).date()
                            if reg_dt > last_bar_dt and reg_price is not None:
                                timestamps.append(reg_time)
                                closes.append(float(reg_price))
                                opens.append(float(meta.get("regularMarketDayOpen", reg_price)))
                                highs.append(float(meta.get("regularMarketDayHigh", reg_price)))
                                lows.append(float(meta.get("regularMarketDayLow", reg_price)))
                                volumes.append(float(meta.get("regularMarketVolume", 0)))

                        df = pd.DataFrame({
                            "timestamp": timestamps,
                            "open": opens,
                            "high": highs,
                            "low": lows,
                            "close": closes,
                            "volume": volumes
                        }).dropna(subset=["close"])

                        if df.empty:
                            continue

                        df["date"] = df["timestamp"].apply(lambda t: datetime.datetime.fromtimestamp(t))

                        
                        # 移動平均線 MA
                        df["ma5"] = df["close"].rolling(5).mean()
                        df["ma10"] = df["close"].rolling(10).mean()
                        df["ma20"] = df["close"].rolling(20).mean()
                        df["ma60"] = df["close"].rolling(60).mean()

                        # 🔥 BBand 布林軌道線 (天數: 20, 上軌: 2.0, 下軌: 2.0)
                        df["bb_mid"] = df["close"].rolling(20).mean()
                        bb_std = df["close"].rolling(20).std()
                        df["bb_up"] = df["bb_mid"] + 2.0 * bb_std
                        df["bb_dn"] = df["bb_mid"] - 2.0 * bb_std

                        # 成交量均線
                        df["vma5"] = df["volume"].rolling(5).mean()
                        df["vma20"] = df["volume"].rolling(20).mean()

                        # KD (9, 3, 3)
                        low_min = df["low"].rolling(9).min()
                        high_max = df["high"].rolling(9).max()
                        diff = (high_max - low_min).replace(0, np.nan)
                        rsv = (100 * ((df["close"] - low_min) / diff)).fillna(50)
                        
                        k_list = [50.0]
                        d_list = [50.0]
                        for r_val in rsv:
                            k_new = (2/3) * k_list[-1] + (1/3) * r_val
                            d_new = (2/3) * d_list[-1] + (1/3) * k_new
                            k_list.append(k_new)
                            d_list.append(d_new)
                        df["k"] = k_list[1:]
                        df["d"] = d_list[1:]

                        # MACD (12, 26, 9)
                        ema12 = df["close"].ewm(span=12, adjust=False).mean()
                        ema26 = df["close"].ewm(span=26, adjust=False).mean()
                        df["dif"] = ema12 - ema26
                        df["dea"] = df["dif"].ewm(span=9, adjust=False).mean()
                        df["macd_osc"] = 2 * (df["dif"] - df["dea"])

                        # RSI (6, 12)
                        delta = df["close"].diff()
                        gain = delta.clip(lower=0)
                        loss = -delta.clip(upper=0)
                        avg_gain6 = gain.rolling(6).mean()
                        avg_loss6 = loss.rolling(6).mean()
                        rs6 = avg_gain6 / avg_loss6.replace(0, np.nan)
                        df["rsi6"] = 100 - (100 / (1 + rs6))

                        avg_gain12 = gain.rolling(12).mean()
                        avg_loss12 = loss.rolling(12).mean()
                        rs12 = avg_gain12 / avg_loss12.replace(0, np.nan)
                        df["rsi12"] = 100 - (100 / (1 + rs12))

                        # 🔥 整合籌碼數據 (外資、投信、融資、融券)
                        start_d = (df["date"].iloc[0] - datetime.timedelta(days=10)).strftime("%Y-%m-%d")
                        chips = self.fetch_chips_data(code, start_d)
                        df["date_str"] = df["date"].apply(lambda dt: dt.strftime("%Y-%m-%d"))

                        df["foreign_buy"] = df["date_str"].map(chips["foreign_buy"]).fillna(0)
                        df["trust_buy"] = df["date_str"].map(chips["trust_buy"]).fillna(0)
                        df["foreign_cum"] = df["foreign_buy"].cumsum()
                        df["trust_cum"] = df["trust_buy"].cumsum()

                        df["mp_diff"] = df["date_str"].map(chips["mp_diff"]).fillna(0)
                        df["mp_bal"] = df["date_str"].map(chips["mp_bal"]).ffill().fillna(0)
                        df["ss_diff"] = df["date_str"].map(chips["ss_diff"]).fillna(0)
                        df["ss_bal"] = df["date_str"].map(chips["ss_bal"]).ffill().fillna(0)

                        return df
            except Exception as e:
                print(f"Error fetching K-line for {code}{suffix}: {e}")
        return None


# ────────────────────── 族群分類資料庫管理對話框 ──────────────────────
class GroupManagerDialog(tk.Toplevel):
    def __init__(self, parent, db_mgr, on_update_callback):
        super().__init__(parent)
        self.title("🛠️ 全市場股票與族群分類資料庫管理")
        self.geometry("1100x680")
        self.minsize(950, 580)
        self.configure(bg=BG_DARK)
        self.db = db_mgr
        self.on_update_callback = on_update_callback

        self._build_ui()
        self._load_group_list()
        self._search_all_stocks()

        self.protocol("WM_DELETE_WINDOW", self.on_close_dialog)
        self.transient(parent)
        self.grab_set()

    def _build_ui(self):
        top_bar = tk.Frame(self, bg=BG_PANEL, height=44, bd=0)
        top_bar.pack(fill=tk.X, side=tk.TOP, padx=10, pady=(10, 6))

        lbl_title = tk.Label(top_bar, text="📁 族群分類與全市場股票自訂編輯庫", font=("Microsoft JhengHei", 12, "bold"), bg=BG_PANEL, fg=COLOR_YELLOW)
        lbl_title.pack(side=tk.LEFT, padx=10, pady=8)

        lbl_f = tk.Label(top_bar, text="分類篩選:", font=("Microsoft JhengHei", 9), bg=BG_PANEL, fg=FG_MUTED)
        lbl_f.pack(side=tk.LEFT, padx=(15, 4))
        self.cbo_filter_type = ttk.Combobox(top_bar, values=["全部族群", "🎯 概念題材", "🏭 官方產業", "⭐ 自訂族群"], state="readonly", width=12)
        self.cbo_filter_type.current(0)
        self.cbo_filter_type.bind("<<ComboboxSelected>>", lambda e: self._load_group_list())
        self.cbo_filter_type.pack(side=tk.LEFT, padx=(0, 15))

        btn_exp = tk.Button(top_bar, text="📥 匯出 CSV", font=("Microsoft JhengHei", 9), bg=BG_ACTIVE, fg=FG_WHITE, bd=0, padx=8, pady=3, cursor="hand2", command=self.export_csv)
        btn_exp.pack(side=tk.LEFT, padx=4)

        btn_imp = tk.Button(top_bar, text="📤 匯入 CSV", font=("Microsoft JhengHei", 9), bg=BG_ACTIVE, fg=FG_WHITE, bd=0, padx=8, pady=3, cursor="hand2", command=self.import_csv)
        btn_imp.pack(side=tk.LEFT, padx=4)

        btn_sync = tk.Button(top_bar, text="🔄 同步官方名單", font=("Microsoft JhengHei", 9), bg="#1e3a8a", fg="#93c5fd", bd=0, padx=8, pady=3, cursor="hand2", command=self.sync_official_stocks)
        btn_sync.pack(side=tk.LEFT, padx=8)

        body = tk.Frame(self, bg=BG_DARK)
        body.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        left_box = tk.LabelFrame(body, text=" 📂 族群分類列表 ", font=("Microsoft JhengHei", 10, "bold"), bg=BG_PANEL, fg=COLOR_YELLOW, bd=1, relief="solid")
        left_box.pack(side=tk.LEFT, fill=tk.BOTH, expand=False, padx=(0, 6))
        left_box.configure(width=320)
        left_box.pack_propagate(False)

        # ── 工具列 1: 增改刪 ──
        grp_btn_bar = tk.Frame(left_box, bg=BG_PANEL)
        grp_btn_bar.pack(fill=tk.X, side=tk.TOP, padx=6, pady=(6, 2))
        tk.Button(grp_btn_bar, text="➕ 新增", font=("Microsoft JhengHei", 9), bg="#15803d", fg=FG_WHITE, bd=0, padx=6, pady=2, cursor="hand2", command=self.on_create_group).pack(side=tk.LEFT, padx=2)
        tk.Button(grp_btn_bar, text="✏️ 改名", font=("Microsoft JhengHei", 9), bg=BG_ACTIVE, fg=FG_WHITE, bd=0, padx=6, pady=2, cursor="hand2", command=self.on_rename_group).pack(side=tk.LEFT, padx=2)
        tk.Button(grp_btn_bar, text="🗑️ 刪除", font=("Microsoft JhengHei", 9), bg="#991b1b", fg=FG_WHITE, bd=0, padx=6, pady=2, cursor="hand2", command=self.on_delete_group).pack(side=tk.LEFT, padx=2)

        # ── 工具列 2: 自由移動位置按鈕 (置頂 / 上移 / 下移 / 置底) ──
        grp_move_bar = tk.Frame(left_box, bg=BG_PANEL)
        grp_move_bar.pack(fill=tk.X, side=tk.TOP, padx=6, pady=(2, 2))
        tk.Button(grp_move_bar, text="⏫ 置頂", font=("Microsoft JhengHei", 8, "bold"), bg=BG_ACTIVE, fg=COLOR_YELLOW, bd=0, padx=5, pady=2, cursor="hand2", command=self.on_move_group_top).pack(side=tk.LEFT, padx=2)
        tk.Button(grp_move_bar, text="⬆ 上移", font=("Microsoft JhengHei", 8, "bold"), bg="#2563eb", fg=FG_WHITE, bd=0, padx=6, pady=2, cursor="hand2", command=self.on_move_group_up).pack(side=tk.LEFT, padx=2)
        tk.Button(grp_move_bar, text="⬇ 下移", font=("Microsoft JhengHei", 8, "bold"), bg="#2563eb", fg=FG_WHITE, bd=0, padx=6, pady=2, cursor="hand2", command=self.on_move_group_down).pack(side=tk.LEFT, padx=2)
        tk.Button(grp_move_bar, text="⏬ 置底", font=("Microsoft JhengHei", 8, "bold"), bg=BG_ACTIVE, fg=COLOR_YELLOW, bd=0, padx=5, pady=2, cursor="hand2", command=self.on_move_group_bottom).pack(side=tk.LEFT, padx=2)

        lbl_hint = tk.Label(left_box, text="💡 提示：可點上方按鈕或以滑鼠直接拖曳排序", font=("Microsoft JhengHei", 8), bg=BG_PANEL, fg=FG_MUTED)
        lbl_hint.pack(fill=tk.X, side=tk.TOP, padx=8, pady=(1, 4))

        # ── 族群列表 (附垂直滾動軸 & 滑鼠拖曳排序 & 右鍵功能選單) ──
        grp_tree_frame = tk.Frame(left_box, bg=BG_PANEL)
        grp_tree_frame.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))

        self.tree_groups = ttk.Treeview(grp_tree_frame, columns=("name", "count"), show="headings", selectmode="browse")
        self.tree_groups.heading("name", text="族群名稱")
        self.tree_groups.heading("count", text="股數")
        self.tree_groups.column("name", width=195, anchor="w")
        self.tree_groups.column("count", width=55, anchor="center")

        grp_scroll = ttk.Scrollbar(grp_tree_frame, orient=tk.VERTICAL, command=self.tree_groups.yview)
        self.tree_groups.configure(yscrollcommand=grp_scroll.set)

        self.tree_groups.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        grp_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree_groups.bind("<<TreeviewSelect>>", self.on_group_selected)

        # 綁定滑鼠拖曳排序事件 (自由上下拖曳位置)
        self.tree_groups.bind("<ButtonPress-1>", self._on_grp_drag_start, add="+")
        self.tree_groups.bind("<B1-Motion>", self._on_grp_drag_motion, add="+")
        self.tree_groups.bind("<ButtonRelease-1>", self._on_grp_drag_release, add="+")

        # 綁定快捷鍵 (Alt+Up / Alt+Down / Ctrl+Up / Ctrl+Down)
        self.tree_groups.bind("<Alt-Up>", lambda e: self.on_move_group_up())
        self.tree_groups.bind("<Alt-Down>", lambda e: self.on_move_group_down())
        self.tree_groups.bind("<Control-Up>", lambda e: self.on_move_group_up())
        self.tree_groups.bind("<Control-Down>", lambda e: self.on_move_group_down())
        self.tree_groups.bind("<Control-Home>", lambda e: self.on_move_group_top())
        self.tree_groups.bind("<Control-End>", lambda e: self.on_move_group_bottom())

        # 族群右鍵快捷功能選單
        self._grp_popup = tk.Menu(self, tearoff=0, bg=BG_CARD, fg=FG_WHITE, activebackground=COLOR_YELLOW, activeforeground="#000")
        self._grp_popup.add_command(label="⏫ 置頂 (Top)", command=self.on_move_group_top)
        self._grp_popup.add_command(label="⬆ 上移 (Up)", command=self.on_move_group_up)
        self._grp_popup.add_command(label="⬇ 下移 (Down)", command=self.on_move_group_down)
        self._grp_popup.add_command(label="⏬ 置底 (Bottom)", command=self.on_move_group_bottom)
        self._grp_popup.add_separator()
        self._grp_popup.add_command(label="➕ 新增族群", command=self.on_create_group)
        self._grp_popup.add_command(label="✏️ 改名", command=self.on_rename_group)
        self._grp_popup.add_command(label="🗑️ 刪除", command=self.on_delete_group)

        def _on_grp_right_click(event):
            item = self.tree_groups.identify_row(event.y)
            if item:
                self.tree_groups.selection_set(item)
                self.on_group_selected()
                self._grp_popup.post(event.x_root, event.y_root)

        self.tree_groups.bind("<Button-3>", _on_grp_right_click)

        mid_box = tk.LabelFrame(body, text=" 📋 族群成分股 ", font=("Microsoft JhengHei", 10, "bold"), bg=BG_PANEL, fg=COLOR_CYAN, bd=1, relief="solid")
        mid_box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6))

        mid_btn_bar = tk.Frame(mid_box, bg=BG_PANEL)
        mid_btn_bar.pack(fill=tk.X, side=tk.TOP, padx=6, pady=6)
        self.lbl_cur_group = tk.Label(mid_btn_bar, text="未選擇族群", font=("Microsoft JhengHei", 10, "bold"), bg=BG_PANEL, fg=FG_WHITE)
        self.lbl_cur_group.pack(side=tk.LEFT, padx=4)

        tk.Button(mid_btn_bar, text="❌ 移出族群", font=("Microsoft JhengHei", 9), bg="#991b1b", fg=FG_WHITE, bd=0, padx=8, pady=2, cursor="hand2", command=self.on_remove_stock_from_group).pack(side=tk.RIGHT, padx=4)

        self.tree_group_stocks = ttk.Treeview(mid_box, columns=("code", "name", "market", "industry"), show="headings", selectmode="extended")
        self.tree_group_stocks.heading("code", text="代號")
        self.tree_group_stocks.heading("name", text="簡稱")
        self.tree_group_stocks.heading("market", text="市場")
        self.tree_group_stocks.heading("industry", text="官方產業")
        self.tree_group_stocks.column("code", width=65, anchor="center")
        self.tree_group_stocks.column("name", width=85, anchor="w")
        self.tree_group_stocks.column("market", width=55, anchor="center")
        self.tree_group_stocks.column("industry", width=110, anchor="w")
        self.tree_group_stocks.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))

        right_box = tk.LabelFrame(body, text=" 🔍 全市場股票庫 (近2000檔) ", font=("Microsoft JhengHei", 10, "bold"), bg=BG_PANEL, fg="#4ade80", bd=1, relief="solid")
        right_box.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        right_top = tk.Frame(right_box, bg=BG_PANEL)
        right_top.pack(fill=tk.X, side=tk.TOP, padx=6, pady=6)

        self.txt_stock_search = tk.Entry(right_top, width=12, font=("Microsoft JhengHei", 9), bg=BG_CARD, fg=FG_WHITE, insertbackground=FG_WHITE)
        self.txt_stock_search.pack(side=tk.LEFT, padx=(4, 4))
        self.txt_stock_search.bind("<KeyRelease>", lambda e: self._search_all_stocks())

        tk.Button(right_top, text="搜尋", font=("Microsoft JhengHei", 9), bg=BG_ACTIVE, fg=FG_WHITE, bd=0, padx=6, pady=2, cursor="hand2", command=self._search_all_stocks).pack(side=tk.LEFT, padx=(0, 8))

        btn_add = tk.Button(right_top, text="⬅️ 加入至當前族群", font=("Microsoft JhengHei", 9, "bold"), bg="#15803d", fg=FG_WHITE, bd=0, padx=8, pady=2, cursor="hand2", command=self.on_add_stock_to_group)
        btn_add.pack(side=tk.RIGHT, padx=4)

        self.tree_all_stocks = ttk.Treeview(right_box, columns=("code", "name", "market", "industry"), show="headings", selectmode="extended")
        self.tree_all_stocks.heading("code", text="代號")
        self.tree_all_stocks.heading("name", text="名稱")
        self.tree_all_stocks.heading("market", text="市場")
        self.tree_all_stocks.heading("industry", text="官方產業")
        self.tree_all_stocks.column("code", width=65, anchor="center")
        self.tree_all_stocks.column("name", width=85, anchor="w")
        self.tree_all_stocks.column("market", width=55, anchor="center")
        self.tree_all_stocks.column("industry", width=110, anchor="w")
        self.tree_all_stocks.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))

        bottom_bar = tk.Frame(self, bg=BG_DARK)
        bottom_bar.pack(fill=tk.X, side=tk.BOTTOM, padx=10, pady=(0, 10))

        lbl_db_info = tk.Label(bottom_bar, text=f"資料庫位置: {os.path.abspath(self.db.db_path)} (全市場個股: {self.db.get_total_stock_count()} 檔)", font=("Consolas", 8), bg=BG_DARK, fg=FG_MUTED)
        lbl_db_info.pack(side=tk.LEFT, padx=4)

        self.lbl_mgr_status = tk.Label(bottom_bar, text="", font=("Microsoft JhengHei", 9), bg=BG_DARK, fg=COLOR_CYAN)
        self.lbl_mgr_status.pack(side=tk.LEFT, padx=15)

        tk.Button(bottom_bar, text="關閉並套用", font=("Microsoft JhengHei", 10, "bold"), bg=COLOR_YELLOW, fg="#000", bd=0, padx=16, pady=4, cursor="hand2", command=self.on_close_dialog).pack(side=tk.RIGHT, padx=4)

    def _load_group_list(self):
        f_type_str = self.cbo_filter_type.get()
        f_type = None
        if "概念" in f_type_str:
            f_type = "concept"
        elif "官方" in f_type_str:
            f_type = "official"
        elif "自訂" in f_type_str:
            f_type = "custom"

        # 記住當前選取的族群名稱，重新整理後儘量保留選取狀態
        prev_selected_name = None
        sel = self.tree_groups.selection()
        if sel:
            try:
                prev_selected_name = self.tree_groups.item(sel[0])["values"][0]
            except Exception:
                pass

        self.tree_groups.delete(*self.tree_groups.get_children())
        groups = self.db.get_all_groups(f_type)
        first_item = None
        target_item = None
        for g_name, g_type in groups:
            stocks = self.db.get_stocks_in_group(g_name)
            item_id = self.tree_groups.insert("", tk.END, values=(g_name, len(stocks)))
            if first_item is None:
                first_item = item_id
            if prev_selected_name and str(g_name) == str(prev_selected_name):
                target_item = item_id

        item_to_sel = target_item or first_item
        if item_to_sel:
            self.tree_groups.selection_set(item_to_sel)
            self.tree_groups.focus(item_to_sel)
            self.tree_groups.see(item_to_sel)
            self.on_group_selected()

    # ────────────────────── 族群自由排列與拖曳排序 ──────────────────────
    def _save_groups_order(self):
        """將目前畫面上的族群排列順序寫入資料庫"""
        children = self.tree_groups.get_children()
        if not children:
            return
        ordered_names = [self.tree_groups.item(c)["values"][0] for c in children]

        f_type_str = self.cbo_filter_type.get()
        f_type = None
        if "概念" in f_type_str:
            f_type = "concept"
        elif "官方" in f_type_str:
            f_type = "official"
        elif "自訂" in f_type_str:
            f_type = "custom"

        self.db.update_groups_order(ordered_names, filter_type=f_type)
        if hasattr(self, "lbl_mgr_status"):
            sel = self.tree_groups.selection()
            g_name = self.tree_groups.item(sel[0])["values"][0] if sel else "族群"
            self.lbl_mgr_status.configure(text=f"✓ 已調整【{g_name}】排序位置並自動儲存")

    def on_move_group_up(self):
        """將選定族群上移一格"""
        sel = self.tree_groups.selection()
        if not sel:
            return
        item = sel[0]
        idx = self.tree_groups.index(item)
        if idx > 0:
            self.tree_groups.move(item, "", idx - 1)
            self.tree_groups.see(item)
            self.tree_groups.selection_set(item)
            self._save_groups_order()

    def on_move_group_down(self):
        """將選定族群下移一格"""
        sel = self.tree_groups.selection()
        if not sel:
            return
        item = sel[0]
        idx = self.tree_groups.index(item)
        total = len(self.tree_groups.get_children())
        if idx < total - 1:
            self.tree_groups.move(item, "", idx + 1)
            self.tree_groups.see(item)
            self.tree_groups.selection_set(item)
            self._save_groups_order()

    def on_move_group_top(self):
        """將選定族群直接置頂"""
        sel = self.tree_groups.selection()
        if not sel:
            return
        item = sel[0]
        idx = self.tree_groups.index(item)
        if idx > 0:
            self.tree_groups.move(item, "", 0)
            self.tree_groups.see(item)
            self.tree_groups.selection_set(item)
            self._save_groups_order()

    def on_move_group_bottom(self):
        """將選定族群直接置底"""
        sel = self.tree_groups.selection()
        if not sel:
            return
        item = sel[0]
        idx = self.tree_groups.index(item)
        total = len(self.tree_groups.get_children())
        if idx < total - 1:
            self.tree_groups.move(item, "", total - 1)
            self.tree_groups.see(item)
            self.tree_groups.selection_set(item)
            self._save_groups_order()

    def _on_grp_drag_start(self, event):
        item = self.tree_groups.identify_row(event.y)
        if item:
            self._drag_item = item
            self._drag_moved = False

    def _on_grp_drag_motion(self, event):
        if not hasattr(self, "_drag_item") or not self._drag_item:
            return
        children = self.tree_groups.get_children()
        if not children:
            return
        target = self.tree_groups.identify_row(event.y)
        if not target:
            if event.y <= 25:
                target = children[0]
            elif event.y >= self.tree_groups.winfo_height() - 10:
                target = children[-1]

        if target and target != self._drag_item:
            self.tree_groups.configure(cursor="fleur")
            target_idx = self.tree_groups.index(target)
            self.tree_groups.move(self._drag_item, "", target_idx)
            self.tree_groups.see(self._drag_item)
            self.tree_groups.selection_set(self._drag_item)
            self._drag_moved = True

    def _on_grp_drag_release(self, event):
        self.tree_groups.configure(cursor="")
        if hasattr(self, "_drag_moved") and self._drag_moved:
            self._save_groups_order()
        self._drag_item = None
        self._drag_moved = False

    def on_group_selected(self, event=None):
        sel = self.tree_groups.selection()
        if not sel:
            return
        g_name = self.tree_groups.item(sel[0])["values"][0]
        self.lbl_cur_group.configure(text=f"【{g_name}】")
        self.tree_group_stocks.delete(*self.tree_group_stocks.get_children())
        stocks = self.db.get_stocks_in_group(g_name)
        for s in stocks:
            m_text = "上市" if s["market"] == "tse" else "上櫃"
            self.tree_group_stocks.insert("", tk.END, values=(s["code"], s["name"], m_text, s.get("industry", "")))

    def _search_all_stocks(self):
        kw = self.txt_stock_search.get().strip()
        self.tree_all_stocks.delete(*self.tree_all_stocks.get_children())
        stocks = self.db.search_all_stocks(kw, limit=120)
        for s in stocks:
            m_text = "上市" if s["market"] == "tse" else "上櫃"
            self.tree_all_stocks.insert("", tk.END, values=(s["code"], s["name"], m_text, s.get("industry", "")))

    def on_create_group(self):
        dialog = tk.Toplevel(self)
        dialog.title("新增族群")
        dialog.geometry("320x150")
        dialog.configure(bg=BG_PANEL)
        dialog.transient(self)
        dialog.grab_set()

        tk.Label(dialog, text="請輸入新族群名稱:", font=("Microsoft JhengHei", 10), bg=BG_PANEL, fg=FG_WHITE).pack(padx=15, pady=(15, 6))
        txt_name = tk.Entry(dialog, font=("Microsoft JhengHei", 10), width=24)
        txt_name.pack(padx=15, pady=4)
        txt_name.focus()

        def do_add():
            name = txt_name.get().strip()
            ok, msg = self.db.create_group(name, category_type="custom")
            if ok:
                dialog.destroy()
                self._load_group_list()
            else:
                messagebox.showerror("錯誤", msg)

        txt_name.bind("<Return>", lambda e: do_add())
        tk.Button(dialog, text="確定建立", font=("Microsoft JhengHei", 9, "bold"), bg=COLOR_YELLOW, fg="#000", bd=0, padx=12, pady=3, command=do_add).pack(pady=12)

    def on_rename_group(self):
        sel = self.tree_groups.selection()
        if not sel:
            messagebox.showinfo("提示", "請先在左側選取要改名的族群！")
            return
        old_name = self.tree_groups.item(sel[0])["values"][0]

        dialog = tk.Toplevel(self)
        dialog.title("重新命名族群")
        dialog.geometry("320x150")
        dialog.configure(bg=BG_PANEL)
        dialog.transient(self)
        dialog.grab_set()

        tk.Label(dialog, text=f"將【{old_name}】改名為:", font=("Microsoft JhengHei", 10), bg=BG_PANEL, fg=FG_WHITE).pack(padx=15, pady=(15, 6))
        txt_name = tk.Entry(dialog, font=("Microsoft JhengHei", 10), width=24)
        txt_name.insert(0, old_name)
        txt_name.pack(padx=15, pady=4)
        txt_name.focus()

        def do_rename():
            new_name = txt_name.get().strip()
            ok, msg = self.db.rename_group(old_name, new_name)
            if ok:
                dialog.destroy()
                self._load_group_list()
            else:
                messagebox.showerror("錯誤", msg)

        txt_name.bind("<Return>", lambda e: do_rename())
        tk.Button(dialog, text="確定修改", font=("Microsoft JhengHei", 9, "bold"), bg=COLOR_YELLOW, fg="#000", bd=0, padx=12, pady=3, command=do_rename).pack(pady=12)

    def on_delete_group(self):
        sel = self.tree_groups.selection()
        if not sel:
            messagebox.showinfo("提示", "請先選取要刪除的族群！")
            return
        g_name = self.tree_groups.item(sel[0])["values"][0]
        if messagebox.askyesno("確認刪除", f"確定要刪除族群【{g_name}】嗎？\n這將移除該族群分類設定（不影響股票基本資料）。"):
            self.db.delete_group(g_name)
            self._load_group_list()

    def on_add_stock_to_group(self):
        sel_grp = self.tree_groups.selection()
        if not sel_grp:
            messagebox.showinfo("提示", "請先在左欄選取目標族群！")
            return
        g_name = self.tree_groups.item(sel_grp[0])["values"][0]

        sel_stocks = self.tree_all_stocks.selection()
        if not sel_stocks:
            messagebox.showinfo("提示", "請先在右側全市場庫選取一檔或多檔股票！")
            return

        added_cnt = 0
        for item_id in sel_stocks:
            vals = self.tree_all_stocks.item(item_id)["values"]
            code = str(vals[0])
            ok, _ = self.db.add_stock_to_group(g_name, code)
            if ok:
                added_cnt += 1

        self.on_group_selected()
        cnt = len(self.db.get_stocks_in_group(g_name))
        self.tree_groups.item(sel_grp[0], values=(g_name, cnt))

    def on_remove_stock_from_group(self):
        sel_grp = self.tree_groups.selection()
        if not sel_grp:
            return
        g_name = self.tree_groups.item(sel_grp[0])["values"][0]

        sel_stocks = self.tree_group_stocks.selection()
        if not sel_stocks:
            messagebox.showinfo("提示", "請先在中欄選取要移出的股票！")
            return

        for item_id in sel_stocks:
            vals = self.tree_group_stocks.item(item_id)["values"]
            code = str(vals[0])
            self.db.remove_stock_from_group(g_name, code)

        self.on_group_selected()
        cnt = len(self.db.get_stocks_in_group(g_name))
        self.tree_groups.item(sel_grp[0], values=(g_name, cnt))

    def export_csv(self):
        f_path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV 檔案", "*.csv")], initialfile="台股族群分類名單.csv")
        if f_path:
            ok, msg = self.db.export_to_csv(f_path)
            if ok:
                messagebox.showinfo("成功", f"族群名單已成功匯出至:\n{f_path}\n您可以使用 Excel 開啟編輯！")
            else:
                messagebox.showerror("失敗", msg)

    def import_csv(self):
        f_path = filedialog.askopenfilename(filetypes=[("CSV 檔案", "*.csv")])
        if f_path:
            ok, msg = self.db.import_from_csv(f_path)
            if ok:
                messagebox.showinfo("成功", msg)
                self._load_group_list()
            else:
                messagebox.showerror("失敗", msg)

    def sync_official_stocks(self):
        if messagebox.askyesno("同步確認", "確定要從 TWSE 與 TPEx 官方網站重新同步全市場最新股票清單嗎？\n(這需要數秒連線時間)"):
            cnt = self.db.sync_all_market_stocks()
            messagebox.showinfo("完成", f"同步完成！目前全市場上市櫃個股總數: {cnt} 檔")
            self._search_all_stocks()

    def on_close_dialog(self):
        if self.on_update_callback:
            self.on_update_callback()
        self.destroy()


# ─────────────────────────── 主視窗 GUI ──────────────────────────────
class TaiwanStockApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("台股族群看盤與多空技術分析戰情室 (雙副圖 & 長期線型版)")
        self.geometry("1540x920")
        self.minsize(1200, 720)
        self.configure(bg=BG_DARK)

        self.db = StockDatabaseManager()
        self.fetcher = StockQuoteFetcher()

        self.all_groups_data = self.db.export_to_dict()
        self.current_group_name = list(self.all_groups_data.keys())[0] if self.all_groups_data else ""
        self.current_stock_code = ""
        self.current_stock_name = ""
        self.current_stock_market = "tse"
        self.quotes_cache = {}
        self.matrix_sort_state = {}
        self.sort_column = "change_pct"
        self.sort_reverse = True
        self.auto_refresh_sec = 10
        self.auto_refresh_job = None
        self.active_tab_mode = "single"  # "single", "grid", "matrix"

        # 🔥 技術分析狀態 (支援 1月~5年、雙副圖指標)
        self.kline_period = "6mo"       # "1mo", "3mo", "6mo", "1y", "3y", "5y"
        self.tech_indicator1 = "KD"     # 副圖 1 (技術): "KD", "MACD", "RSI"
        self.tech_indicator2 = "全部"   # 副圖 2 (籌碼): "全部", "外資", "投信", "融資", "融券"
        self.show_bband = True          # 重疊 BBand 布林軌道線

        self._setup_style()
        self._build_header()
        self._build_main_container()

        if self.current_group_name and self.all_groups_data.get(self.current_group_name):
            first_stock = self.all_groups_data[self.current_group_name][0]
            self.current_stock_code = first_stock["code"]
            self.current_stock_name = first_stock.get("name", "")
            self.current_stock_market = first_stock.get("market", "tse")

        self.refresh_group_quotes()
        self.schedule_auto_refresh()

    def _setup_style(self):
        style = ttk.Style(self)
        style.theme_use("clam")

        style.configure(".", background=BG_DARK, foreground=FG_WHITE, font=("Microsoft JhengHei", 10))
        style.configure("Treeview",
                        background=BG_PANEL,
                        fieldbackground=BG_PANEL,
                        foreground=FG_WHITE,
                        rowheight=26,
                        font=("Microsoft JhengHei", 9),
                        borderwidth=0)
        style.configure("Treeview.Heading",
                        background=BG_ACTIVE,
                        foreground=COLOR_YELLOW,
                        font=("Microsoft JhengHei", 9, "bold"),
                        relief="flat")
        style.map("Treeview",
                  background=[("selected", "#3b4252")],
                  foreground=[("selected", "#ffffff")])
        style.map("Treeview.Heading",
                  background=[("active", "#4c566a")])
        style.configure("TCombobox",
                        fieldbackground=BG_CARD,
                        background=BG_ACTIVE,
                        foreground=FG_WHITE,
                        arrowcolor=COLOR_YELLOW,
                        bordercolor=BORDER_COLOR)

    def _build_header(self):
        header_frame = tk.Frame(self, bg=BG_PANEL, height=52, bd=0, highlightthickness=1, highlightbackground=BORDER_COLOR)
        header_frame.pack(fill=tk.X, side=tk.TOP, padx=6, pady=(6, 4))

        title_box = tk.Frame(header_frame, bg=BG_PANEL)
        title_box.pack(side=tk.LEFT, padx=12, pady=6)
        
        lbl_title = tk.Label(title_box, text="⚡ 台股族群即時看盤 & 技術分析", font=("Microsoft JhengHei", 13, "bold"), bg=BG_PANEL, fg=COLOR_YELLOW)
        lbl_title.pack(side=tk.LEFT, padx=(0, 10))

        lbl_cat = tk.Label(title_box, text="族群分類:", font=("Microsoft JhengHei", 10, "bold"), bg=BG_PANEL, fg=FG_WHITE)
        lbl_cat.pack(side=tk.LEFT, padx=(5, 4))

        group_names = list(self.all_groups_data.keys())
        self.cbo_groups = ttk.Combobox(title_box, values=group_names, state="readonly", width=18, font=("Microsoft JhengHei", 10, "bold"))
        if group_names:
            self.cbo_groups.current(0)
        self.cbo_groups.bind("<<ComboboxSelected>>", self.on_group_selected)
        self.cbo_groups.pack(side=tk.LEFT, padx=(0, 8))

        btn_manage_db = tk.Button(title_box, text="🛠️ 族群資料庫", font=("Microsoft JhengHei", 9, "bold"), bg="#854d0e", fg="#fef08a", activebackground="#a16207", activeforeground="#fff", bd=0, padx=8, pady=2, cursor="hand2", command=self.open_db_manager)
        btn_manage_db.pack(side=tk.LEFT, padx=(0, 10))

        lbl_search = tk.Label(title_box, text="代號:", font=("Microsoft JhengHei", 9), bg=BG_PANEL, fg=FG_MUTED)
        lbl_search.pack(side=tk.LEFT, padx=(4, 2))

        self.txt_search = tk.Entry(title_box, width=6, font=("Consolas", 10, "bold"), bg=BG_CARD, fg=COLOR_YELLOW, insertbackground=FG_WHITE, bd=1, relief="solid")
        self.txt_search.pack(side=tk.LEFT, padx=(0, 4))
        self.txt_search.bind("<Return>", lambda e: self.on_search_stock())

        btn_search = tk.Button(title_box, text="鎖定", font=("Microsoft JhengHei", 9), bg=BG_ACTIVE, fg=FG_WHITE, bd=0, padx=6, pady=2, cursor="hand2", command=self.on_search_stock)
        btn_search.pack(side=tk.LEFT, padx=(0, 4))

        btn_fav = tk.Button(title_box, text="+自選", font=("Microsoft JhengHei", 9), bg="#1e3a8a", fg="#93c5fd", bd=0, padx=6, pady=2, cursor="hand2", command=self.add_current_to_watchlist)
        btn_fav.pack(side=tk.LEFT, padx=(0, 10))

        self.btn_mode_single = tk.Button(title_box, text="📈 個股技術分析", font=("Microsoft JhengHei", 9, "bold"), bg=COLOR_YELLOW, fg="#000", bd=0, padx=8, pady=2, cursor="hand2", command=lambda: self.switch_view_mode("single"))
        self.btn_mode_single.pack(side=tk.LEFT, padx=(0, 3))

        self.btn_mode_grid = tk.Button(title_box, text="📊 族群走勢圖陣列", font=("Microsoft JhengHei", 9, "bold"), bg=BG_ACTIVE, fg=FG_WHITE, bd=0, padx=8, pady=2, cursor="hand2", command=lambda: self.switch_view_mode("grid"))
        self.btn_mode_grid.pack(side=tk.LEFT, padx=(0, 3))

        self.btn_mode_matrix = tk.Button(title_box, text="🗂️ 九宮格全螢幕看板", font=("Microsoft JhengHei", 9, "bold"), bg=BG_ACTIVE, fg=FG_WHITE, bd=0, padx=8, pady=2, cursor="hand2", command=lambda: self.switch_view_mode("matrix"))
        self.btn_mode_matrix.pack(side=tk.LEFT, padx=(0, 3))

        self.btn_mode_chips = tk.Button(title_box, text="📋 族群籌碼總覽", font=("Microsoft JhengHei", 9, "bold"), bg=BG_ACTIVE, fg=FG_WHITE, bd=0, padx=8, pady=2, cursor="hand2", command=lambda: self.switch_view_mode("chips"))
        self.btn_mode_chips.pack(side=tk.LEFT, padx=(0, 10))


        right_box = tk.Frame(header_frame, bg=BG_PANEL)
        right_box.pack(side=tk.RIGHT, padx=12, pady=6)

        lbl_refresh = tk.Label(right_box, text="自動刷新:", font=("Microsoft JhengHei", 9), bg=BG_PANEL, fg=FG_MUTED)
        lbl_refresh.pack(side=tk.LEFT, padx=(0, 4))

        self.cbo_refresh = ttk.Combobox(right_box, values=["5秒", "10秒", "30秒", "關閉"], state="readonly", width=6, font=("Microsoft JhengHei", 9))
        self.cbo_refresh.current(1)
        self.cbo_refresh.bind("<<ComboboxSelected>>", self.on_refresh_rate_changed)
        self.cbo_refresh.pack(side=tk.LEFT, padx=(0, 10))

        self.lbl_status = tk.Label(right_box, text="就緒", font=("Microsoft JhengHei", 9), bg=BG_PANEL, fg=COLOR_CYAN)
        self.lbl_status.pack(side=tk.LEFT, padx=(0, 10))

        btn_manual_refresh = tk.Button(right_box, text="🔄 立即刷新", font=("Microsoft JhengHei", 9, "bold"), bg="#15803d", fg=FG_WHITE, activebackground="#16a34a", activeforeground=FG_WHITE, bd=0, padx=10, pady=2, cursor="hand2", command=self.refresh_group_quotes)
        btn_manual_refresh.pack(side=tk.LEFT)

    def _build_main_container(self):
        self.content_container = tk.Frame(self, bg=BG_DARK)
        self.content_container.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))

        # 視圖 1: 單股深度分析視圖
        self.single_view = tk.Frame(self.content_container, bg=BG_DARK)
        self.single_view.pack(fill=tk.BOTH, expand=True)
        self._build_single_view()

        # 視圖 2: 族群所有走勢圖陣列 (可滾動)
        self.grid_view = tk.Frame(self.content_container, bg=BG_DARK)
        self._build_grid_view()

        # 視圖 3: 族群九宮格純報價看板 (佈滿版面 & 表頭排序)
        self.matrix_view = tk.Frame(self.content_container, bg=BG_DARK)
        self._build_matrix_view()

        # 視圖 4: 族群籌碼總覽 (外資/投信/融資/融券全覽表)
        self.chips_view = tk.Frame(self.content_container, bg=BG_DARK)
        self._build_chips_view()


    # ────────────────────────── 視圖 1: 個股走勢與技術分析 ──────────────────────────
    def _build_single_view(self):
        self.paned = tk.PanedWindow(self.single_view, orient=tk.HORIZONTAL, bg=BORDER_COLOR, bd=0, sashwidth=4, sashrelief="flat")
        self.paned.pack(fill=tk.BOTH, expand=True)

        left_panel = tk.Frame(self.paned, bg=BG_PANEL, width=440, bd=0)
        self.paned.add(left_panel, minsize=380)

        tbl_header_frame = tk.Frame(left_panel, bg=BG_ACTIVE, height=32)
        tbl_header_frame.pack(fill=tk.X, side=tk.TOP)
        self.lbl_group_title = tk.Label(tbl_header_frame, text=f"【{self.current_group_name}】成份股報價", font=("Microsoft JhengHei", 10, "bold"), bg=BG_ACTIVE, fg=COLOR_YELLOW)
        self.lbl_group_title.pack(side=tk.LEFT, padx=10, pady=5)
        
        lbl_hint = tk.Label(tbl_header_frame, text="點擊切換走勢 / 表頭排序", font=("Microsoft JhengHei", 8), bg=BG_ACTIVE, fg=FG_MUTED)
        lbl_hint.pack(side=tk.RIGHT, padx=10)

        columns = ("code", "name", "price", "change", "change_pct", "volume", "high", "low")
        self.tree = ttk.Treeview(left_panel, columns=columns, show="headings", selectmode="browse")

        self.tree.heading("code", text="代號", command=lambda: self.sort_tree("code"))
        self.tree.heading("name", text="名稱", command=lambda: self.sort_tree("name"))
        self.tree.heading("price", text="成交", command=lambda: self.sort_tree("price"))
        self.tree.heading("change", text="漲跌", command=lambda: self.sort_tree("change"))
        self.tree.heading("change_pct", text="幅%", command=lambda: self.sort_tree("change_pct"))
        self.tree.heading("volume", text="總量", command=lambda: self.sort_tree("volume"))
        self.tree.heading("high", text="最高", command=lambda: self.sort_tree("high"))
        self.tree.heading("low", text="最低", command=lambda: self.sort_tree("low"))

        self.tree.column("code", width=55, anchor="center")
        self.tree.column("name", width=75, anchor="w")
        self.tree.column("price", width=65, anchor="e")
        self.tree.column("change", width=55, anchor="e")
        self.tree.column("change_pct", width=60, anchor="e")
        self.tree.column("volume", width=65, anchor="e")
        self.tree.column("high", width=55, anchor="e")
        self.tree.column("low", width=55, anchor="e")

        tree_scroll = ttk.Scrollbar(left_panel, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)

        self.tree.pack(fill=tk.BOTH, expand=True, side=tk.LEFT)
        tree_scroll.pack(fill=tk.Y, side=tk.RIGHT)
        self.tree.bind("<<TreeviewSelect>>", self.on_stock_row_selected)

        right_panel = tk.Frame(self.paned, bg=BG_DARK)
        self.paned.add(right_panel, minsize=650)

        self.right_paned = tk.PanedWindow(right_panel, orient=tk.VERTICAL, bg=BORDER_COLOR, bd=0, sashwidth=4, sashrelief="flat")
        self.right_paned.pack(fill=tk.BOTH, expand=True)

        self.intraday_frame = tk.Frame(self.right_paned, bg=BG_PANEL)
        self.right_paned.add(self.intraday_frame, minsize=260)
        self._build_intraday_chart_panel()

        self.tech_frame = tk.Frame(self.right_paned, bg=BG_PANEL)
        self.right_paned.add(self.tech_frame, minsize=400)
        self._build_tech_chart_panel()

    def _build_intraday_chart_panel(self):
        top_info_bar = tk.Frame(self.intraday_frame, bg=BG_CARD, height=36)
        top_info_bar.pack(fill=tk.X, side=tk.TOP)

        self.lbl_intra_name = tk.Label(top_info_bar, text="--", font=("Microsoft JhengHei", 12, "bold"), bg=BG_CARD, fg=COLOR_YELLOW)
        self.lbl_intra_name.pack(side=tk.LEFT, padx=(10, 8), pady=4)

        self.lbl_intra_price = tk.Label(top_info_bar, text="--", font=("Consolas", 13, "bold"), bg=BG_CARD, fg=FG_WHITE)
        self.lbl_intra_price.pack(side=tk.LEFT, padx=(0, 8), pady=4)

        self.lbl_intra_diff = tk.Label(top_info_bar, text="--", font=("Consolas", 11, "bold"), bg=BG_CARD, fg=FG_WHITE)
        self.lbl_intra_diff.pack(side=tk.LEFT, padx=(0, 15), pady=4)

        self.lbl_intra_ohlc = tk.Label(top_info_bar, text="", font=("Microsoft JhengHei", 9), bg=BG_CARD, fg=FG_MUTED)
        self.lbl_intra_ohlc.pack(side=tk.LEFT, padx=(0, 10), pady=4)

        lbl_chart_tag = tk.Label(top_info_bar, text="⚡ 當日分時走勢 (基準: ±10% 漲跌停區間)", font=("Microsoft JhengHei", 9), bg=BG_CARD, fg=COLOR_CYAN)
        lbl_chart_tag.pack(side=tk.RIGHT, padx=10, pady=4)

        self.fig_intra = Figure(figsize=(7, 3), dpi=100, facecolor=BG_PANEL)
        self.ax_intra_price = self.fig_intra.add_axes([0.07, 0.32, 0.85, 0.62], facecolor="#14151a")
        self.ax_intra_vol = self.fig_intra.add_axes([0.07, 0.10, 0.85, 0.20], facecolor="#14151a", sharex=self.ax_intra_price)

        self.canvas_intra = FigureCanvasTkAgg(self.fig_intra, master=self.intraday_frame)
        self.canvas_intra.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def _build_tech_chart_panel(self):
        tech_toolbar = tk.Frame(self.tech_frame, bg=BG_CARD, height=34)
        tech_toolbar.pack(fill=tk.X, side=tk.TOP)

        lbl_k_title = tk.Label(tech_toolbar, text="📊 日K線:", font=("Microsoft JhengHei", 9, "bold"), bg=BG_CARD, fg=COLOR_YELLOW)
        lbl_k_title.pack(side=tk.LEFT, padx=(6, 2), pady=3)

        # 🔥 週期按鈕擴充：1月、3月、6月、1年、3年、5年
        self.period_buttons = {}
        for p_key, p_label in [("1mo", "1月"), ("3mo", "3月"), ("6mo", "6月"), ("1y", "1年"), ("3y", "3年"), ("5y", "5年")]:
            btn = tk.Button(tech_toolbar, text=p_label, font=("Microsoft JhengHei", 8),
                            bg=COLOR_YELLOW if p_key == self.kline_period else BG_ACTIVE,
                            fg="#000" if p_key == self.kline_period else FG_WHITE,
                            bd=0, padx=4, pady=1, cursor="hand2",
                            command=lambda pk=p_key: self.set_kline_period(pk))
            btn.pack(side=tk.LEFT, padx=1)
            self.period_buttons[p_key] = btn

        # BBand 按鈕
        self.btn_bband = tk.Button(tech_toolbar, text="✓ BBand(20,2)", font=("Microsoft JhengHei", 8, "bold"),
                                   bg=COLOR_BBAND if self.show_bband else BG_ACTIVE,
                                   fg="#ffffff" if self.show_bband else FG_WHITE,
                                   bd=0, padx=5, pady=1, cursor="hand2",
                                   command=self.toggle_bband)
        self.btn_bband.pack(side=tk.LEFT, padx=(4, 4))

        tk.Label(tech_toolbar, text="|", bg=BG_CARD, fg=BORDER_COLOR).pack(side=tk.LEFT, padx=2)

        # 🔥 副圖一 (技術指標：KD / MACD / RSI)
        lbl_ind1 = tk.Label(tech_toolbar, text="副圖1(技術):", font=("Microsoft JhengHei", 8, "bold"), bg=BG_CARD, fg=COLOR_CYAN)
        lbl_ind1.pack(side=tk.LEFT, padx=(2, 1))

        self.ind1_buttons = {}
        for ind in ["KD", "MACD", "RSI"]:
            btn = tk.Button(tech_toolbar, text=ind, font=("Microsoft JhengHei", 8, "bold"),
                            bg=COLOR_CYAN if ind == self.tech_indicator1 else BG_ACTIVE,
                            fg="#000" if ind == self.tech_indicator1 else FG_WHITE,
                            bd=0, padx=5, pady=1, cursor="hand2",
                            command=lambda i=ind: self.set_tech_indicator1(i))
            btn.pack(side=tk.LEFT, padx=1)
            self.ind1_buttons[ind] = btn

        tk.Label(tech_toolbar, text="|", bg=BG_CARD, fg=BORDER_COLOR).pack(side=tk.LEFT, padx=2)

        # 🔥 副圖二 (籌碼指標：全部 / 外資 / 投信 / 融資 / 融券)
        lbl_ind2 = tk.Label(tech_toolbar, text="副圖2(籌碼):", font=("Microsoft JhengHei", 8, "bold"), bg=BG_CARD, fg="#e879f9")
        lbl_ind2.pack(side=tk.LEFT, padx=(2, 1))

        self.ind2_buttons = {}
        for ind in ["全部", "外資", "投信", "融資", "融券"]:
            btn = tk.Button(tech_toolbar, text=ind, font=("Microsoft JhengHei", 8, "bold"),
                            bg="#e879f9" if ind == self.tech_indicator2 else BG_ACTIVE,
                            fg="#000" if ind == self.tech_indicator2 else FG_WHITE,
                            bd=0, padx=5, pady=1, cursor="hand2",
                            command=lambda i=ind: self.set_tech_indicator2(i))
            btn.pack(side=tk.LEFT, padx=1)
            self.ind2_buttons[ind] = btn

        # 圖例標籤
        ma_legend_frame = tk.Frame(tech_toolbar, bg=BG_CARD)
        ma_legend_frame.pack(side=tk.RIGHT, padx=4)
        tk.Label(ma_legend_frame, text="■ BBand", font=("Consolas", 8, "bold"), bg=BG_CARD, fg=COLOR_BBAND).pack(side=tk.LEFT, padx=1)
        tk.Label(ma_legend_frame, text="■ 5MA", font=("Consolas", 8, "bold"), bg=BG_CARD, fg=COLOR_YELLOW).pack(side=tk.LEFT, padx=1)
        tk.Label(ma_legend_frame, text="■ 20MA", font=("Consolas", 8, "bold"), bg=BG_CARD, fg=COLOR_PURPLE).pack(side=tk.LEFT, padx=1)

        # 🔥 4 層結構畫布：主圖 K線 (40%)、成交量 (14%)、副圖1 (14%)、副圖2 (14%)
        self.fig_tech = Figure(figsize=(7, 4.6), dpi=100, facecolor=BG_PANEL)
        self.ax_kline = self.fig_tech.add_axes([0.07, 0.54, 0.85, 0.42], facecolor="#14151a")
        self.ax_vol = self.fig_tech.add_axes([0.07, 0.38, 0.85, 0.13], facecolor="#14151a", sharex=self.ax_kline)
        self.ax_ind1 = self.fig_tech.add_axes([0.07, 0.22, 0.85, 0.13], facecolor="#14151a", sharex=self.ax_kline)
        self.ax_ind2 = self.fig_tech.add_axes([0.07, 0.06, 0.85, 0.13], facecolor="#14151a", sharex=self.ax_kline)
        self.ax_ind2_twin = None

        self.canvas_tech = FigureCanvasTkAgg(self.fig_tech, master=self.tech_frame)
        self.canvas_tech.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def toggle_bband(self):
        self.show_bband = not self.show_bband
        self.btn_bband.configure(
            bg=COLOR_BBAND if self.show_bband else BG_ACTIVE,
            fg="#ffffff" if self.show_bband else FG_WHITE
        )
        self.update_kline_chart_async()

    def set_tech_indicator1(self, indicator):
        self.tech_indicator1 = indicator
        for ik, btn in self.ind1_buttons.items():
            if ik == indicator:
                btn.configure(bg=COLOR_CYAN, fg="#000")
            else:
                btn.configure(bg=BG_ACTIVE, fg=FG_WHITE)
        self.update_kline_chart_async()

    def set_tech_indicator2(self, indicator):
        self.tech_indicator2 = indicator
        for ik, btn in self.ind2_buttons.items():
            if ik == indicator:
                btn.configure(bg="#e879f9", fg="#000")
            else:
                btn.configure(bg=BG_ACTIVE, fg=FG_WHITE)
        self.update_kline_chart_async()

    # ────────────────────── 視圖 2: 族群走勢圖陣列 (可滾動畫面) ──────────────────────
    def _build_grid_view(self):
        top_ctrl = tk.Frame(self.grid_view, bg=BG_CARD, height=36)
        top_ctrl.pack(fill=tk.X, side=tk.TOP, padx=6, pady=(6, 4))

        self.lbl_grid_info = tk.Label(top_ctrl, text=f"📊 【{self.current_group_name}】全族群當日分時走勢圖陣列 (走勢嚴格以 ±10% 漲跌停為基準)", font=("Microsoft JhengHei", 10, "bold"), bg=BG_CARD, fg=COLOR_YELLOW)
        self.lbl_grid_info.pack(side=tk.LEFT, padx=12, pady=6)

        btn_refresh_grid = tk.Button(top_ctrl, text="🔄 刷新全部走勢", font=("Microsoft JhengHei", 9), bg=BG_ACTIVE, fg=FG_WHITE, bd=0, padx=8, pady=2, cursor="hand2", command=self.render_grid_view)
        btn_refresh_grid.pack(side=tk.RIGHT, padx=10, pady=4)

        self.grid_canvas = tk.Canvas(self.grid_view, bg=BG_DARK, highlightthickness=0)
        self.grid_scrollbar = ttk.Scrollbar(self.grid_view, orient="vertical", command=self.grid_canvas.yview)
        self.scrollable_grid_frame = tk.Frame(self.grid_canvas, bg=BG_DARK)

        self.scrollable_grid_frame.bind(
            "<Configure>",
            lambda e: self.grid_canvas.configure(scrollregion=self.grid_canvas.bbox("all"))
        )
        self.grid_canvas_window = self.grid_canvas.create_window((0, 0), window=self.scrollable_grid_frame, anchor="nw")
        self.grid_canvas.configure(yscrollcommand=self.grid_scrollbar.set)

        self.grid_canvas.pack(side="left", fill="both", expand=True)
        self.grid_scrollbar.pack(side="right", fill="y")

        def _on_mousewheel_grid(event):
            if self.active_tab_mode == "grid":
                self.grid_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        self.grid_canvas.bind_all("<MouseWheel>", _on_mousewheel_grid)

    def render_grid_view(self):
        for widget in self.scrollable_grid_frame.winfo_children():
            widget.destroy()

        stocks = self.all_groups_data.get(self.current_group_name, [])
        if not stocks:
            tk.Label(self.scrollable_grid_frame, text="當前族群尚無成分股，請使用【🛠️ 族群資料庫】新增！", font=("Microsoft JhengHei", 12), bg=BG_DARK, fg=FG_MUTED).pack(pady=40)
            return

        self.lbl_grid_info.configure(text=f"📊 【{self.current_group_name}】全族群當日分時走勢圖陣列 (共 {len(stocks)} 檔，基準: ±10% 漲跌停)")

        cols = 3
        card_widgets = {}

        for idx, s in enumerate(stocks):
            code = s["code"]
            name = s.get("name", code)
            r = idx // cols
            c = idx % cols

            card = tk.Frame(self.scrollable_grid_frame, bg=BG_PANEL, bd=1, relief="solid", highlightbackground=BORDER_COLOR)
            card.grid(row=r, column=c, padx=6, pady=6, sticky="nsew")

            hdr = tk.Frame(card, bg=BG_ACTIVE, height=28)
            hdr.pack(fill=tk.X, side=tk.TOP)

            lbl_name = tk.Label(hdr, text=f"{name} ({code})", font=("Microsoft JhengHei", 9, "bold"), bg=BG_ACTIVE, fg=COLOR_YELLOW)
            lbl_name.pack(side=tk.LEFT, padx=6, pady=4)

            lbl_price = tk.Label(hdr, text="載入中...", font=("Consolas", 10, "bold"), bg=BG_ACTIVE, fg=FG_WHITE)
            lbl_price.pack(side=tk.LEFT, padx=4, pady=4)

            btn_link = tk.Button(hdr, text="🔍 技術K線", font=("Microsoft JhengHei", 8), bg=BG_CARD, fg=COLOR_CYAN, bd=0, padx=6, pady=1, cursor="hand2", command=lambda cd=code, nm=name: self._jump_to_single_stock(cd, nm))
            btn_link.pack(side=tk.RIGHT, padx=6, pady=2)

            content_row = tk.Frame(card, bg=BG_PANEL)
            content_row.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

            fig = Figure(figsize=(3.4, 2.0), dpi=75, facecolor="#14151a")
            ax_p = fig.add_axes([0.08, 0.32, 0.88, 0.62], facecolor="#14151a")
            ax_v = fig.add_axes([0.08, 0.08, 0.88, 0.20], facecolor="#14151a", sharex=ax_p)
            canvas = FigureCanvasTkAgg(fig, master=content_row)
            canvas.get_tk_widget().pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

            detail_box = tk.Frame(content_row, bg=BG_CARD, width=135)
            detail_box.pack(side=tk.RIGHT, fill=tk.Y, padx=(4, 0))
            detail_box.pack_propagate(False)

            lbl_detail = tk.Label(detail_box, text="時間    成交   量\n--:--:--  ---   --\n\n開盤: --\n最高: --\n最低: --\n昨收: --", font=("Consolas", 8), bg=BG_CARD, fg=FG_MUTED, justify=tk.LEFT)
            lbl_detail.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

            card_widgets[code] = {
                "lbl_price": lbl_price,
                "lbl_detail": lbl_detail,
                "fig": fig,
                "ax_p": ax_p,
                "ax_v": ax_v,
                "canvas": canvas,
                "stock": s
            }

        def fetch_worker():
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
                futures = {ex.submit(self.fetcher.fetch_intraday_data, s["code"], s.get("market", "tse")): s["code"] for s in stocks}
                for fut in concurrent.futures.as_completed(futures):
                    code = futures[fut]
                    try:
                        intra_data = fut.result()
                        self.after(0, lambda c=code, d=intra_data: self._render_grid_card(c, d, card_widgets.get(c)))
                    except Exception as e:
                        print(f"Error loading grid card for {code}: {e}")

            self.after(0, lambda: self.lbl_grid_info.configure(text=f"📊 【{self.current_group_name}】全族群當日分時走勢圖陣列 (共 {len(stocks)} 檔，已更新完畢)"))

        threading.Thread(target=fetch_worker, daemon=True).start()

    def _render_grid_card(self, code, intra_data, widgets):
        if not widgets:
            return

        lbl_price = widgets["lbl_price"]
        lbl_detail = widgets["lbl_detail"]
        ax_p = widgets["ax_p"]
        ax_v = widgets["ax_v"]
        canvas = widgets["canvas"]

        ax_p.clear()
        ax_v.clear()

        q = self.quotes_cache.get(code, {})
        price = q.get("price", 0.0)
        chg = q.get("change", 0.0)
        pct = q.get("change_pct", 0.0)
        vol = q.get("volume", 0)
        op = q.get("open", 0.0)
        hi = q.get("high", 0.0)
        lo = q.get("low", 0.0)
        prev = q.get("prev_close", 0.0)
        t_str = q.get("time", "")

        color = COLOR_FLAT
        sign = ""
        if chg > 0:
            color = COLOR_UP
            sign = "+"
        elif chg < 0:
            color = COLOR_DOWN

        if price > 0:
            lbl_price.configure(text=f"{price:.2f} {sign}{chg:.2f} ({sign}{pct:.2f}%)", fg=color)
            lbl_detail.configure(
                text=f"時間: {t_str}\n\n開盤: {op:.2f}\n最高: {hi:.2f}\n最低: {lo:.2f}\n昨收: {prev:.2f}\n總量: {vol:,}張",
                fg=FG_WHITE
            )
        else:
            lbl_price.configure(text="--", fg=FG_MUTED)

        if not intra_data or not intra_data.get("closes"):
            ax_p.text(0.5, 0.5, "暫無分時資料", color=FG_MUTED, ha="center", va="center", transform=ax_p.transAxes, fontsize=8)
            canvas.draw()
            return

        times = intra_data["times"]
        closes = intra_data["closes"]
        vols = intra_data["volumes"]
        prev_close = intra_data["prev_close"]

        line_col = COLOR_YELLOW
        ax_p.plot(times, closes, color=line_col, lw=1.3)

        # 🔥 當日走勢嚴格以 ±10% 為基準
        if prev_close > 0:
            limit_up = prev_close * 1.10
            limit_down = prev_close * 0.90
            ax_p.set_ylim(limit_down, limit_up)

            ax_p.axhline(limit_up, color="#ef4444", lw=0.6, linestyle="--", alpha=0.5)
            ax_p.axhline(prev_close, color="#6b7280", lw=0.7, linestyle=":")
            ax_p.axhline(limit_down, color="#22c55e", lw=0.6, linestyle="--", alpha=0.5)

            ax_p.fill_between(times, closes, prev_close, where=[c >= prev_close for c in closes], color=COLOR_UP, alpha=0.12)
            ax_p.fill_between(times, closes, prev_close, where=[c < prev_close for c in closes], color=COLOR_DOWN, alpha=0.12)

        if closes:
            max_p = max(closes)
            min_p = min(closes)
            max_idx = closes.index(max_p)
            min_idx = closes.index(min_p)
            ax_p.scatter([times[max_idx]], [max_p], color=COLOR_UP, s=15, zorder=5)
            ax_p.annotate(f"{max_p:.1f}", (times[max_idx], max_p), textcoords="offset points", xytext=(0, 2), ha="center", color=COLOR_UP, fontsize=7)
            ax_p.scatter([times[min_idx]], [min_p], color=COLOR_DOWN, s=15, zorder=5)
            ax_p.annotate(f"{min_p:.1f}", (times[min_idx], min_p), textcoords="offset points", xytext=(0, -8), ha="center", color=COLOR_DOWN, fontsize=7)

        ax_p.grid(True, linestyle=":", color="#262833", alpha=0.7)
        ax_p.tick_params(colors=FG_MUTED, labelsize=7)
        plt.setp(ax_p.get_xticklabels(), visible=False)

        vol_colors = [COLOR_UP if closes[i] >= (closes[i-1] if i > 0 else prev_close) else COLOR_DOWN for i in range(len(closes))]
        ax_v.bar(times, vols, width=0.0006, color=vol_colors, alpha=0.85)
        ax_v.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        ax_v.grid(True, linestyle=":", color="#262833", alpha=0.7)
        ax_v.tick_params(colors=FG_MUTED, labelsize=7)
        ax_v.yaxis.set_major_locator(ticker.MaxNLocator(2))

        canvas.draw()

    def _jump_to_single_stock(self, code, name):
        self.current_stock_code = code
        self.current_stock_name = name
        stocks = self.all_groups_data.get(self.current_group_name, [])
        for s in stocks:
            if s["code"] == code:
                self.current_stock_market = s.get("market", "tse")
                break
        self.switch_view_mode("single")
        self.update_charts_for_current_stock()

    # ────────────────────── 視圖 3: 族群九宮格全螢幕看板 (佈滿版面 & 表頭排序) ──────────────────────
    def _build_matrix_view(self):
        top_ctrl = tk.Frame(self.matrix_view, bg=BG_CARD, height=36)
        top_ctrl.pack(fill=tk.X, side=tk.TOP, padx=6, pady=(6, 4))
        self.lbl_mat_info = tk.Label(top_ctrl, text="🗂️ 全市場熱門族群多空戰情矩陣 (已佈滿全螢幕版面，各小表格支援點擊表頭排序)", font=("Microsoft JhengHei", 10, "bold"), bg=BG_CARD, fg=COLOR_YELLOW)
        self.lbl_mat_info.pack(side=tk.LEFT, padx=12, pady=6)

        btn_refresh_mat = tk.Button(top_ctrl, text="🔄 刷新全部看板報價", font=("Microsoft JhengHei", 9), bg=BG_ACTIVE, fg=FG_WHITE, bd=0, padx=8, pady=2, cursor="hand2", command=self.refresh_all_matrix_quotes)
        btn_refresh_mat.pack(side=tk.RIGHT, padx=10, pady=4)

        self.matrix_canvas = tk.Canvas(self.matrix_view, bg=BG_DARK, highlightthickness=0)
        self.matrix_scrollbar = ttk.Scrollbar(self.matrix_view, orient="vertical", command=self.matrix_canvas.yview)
        self.scrollable_matrix = tk.Frame(self.matrix_canvas, bg=BG_DARK)

        self.scrollable_matrix.bind(
            "<Configure>",
            lambda e: self.matrix_canvas.configure(scrollregion=self.matrix_canvas.bbox("all"))
        )
        self.matrix_canvas_window = self.matrix_canvas.create_window((0, 0), window=self.scrollable_matrix, anchor="nw")
        self.matrix_canvas.configure(yscrollcommand=self.matrix_scrollbar.set)

        # 確保滾動容器寬度貼齊畫布寬度，讓卡片填滿整面螢幕不留白邊
        self.matrix_canvas.bind(
            "<Configure>",
            lambda e: self.matrix_canvas.itemconfig(self.matrix_canvas_window, width=e.width)
        )

        self.matrix_canvas.pack(side="left", fill="both", expand=True)
        self.matrix_scrollbar.pack(side="right", fill="y")

        def _on_mousewheel_matrix(event):
            if self.active_tab_mode == "matrix":
                self.matrix_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        self.matrix_canvas.bind_all("<MouseWheel>", _on_mousewheel_matrix)

        self.matrix_view.bind("<Configure>", lambda e: self._on_matrix_resize())
        self._matrix_subtrees = {}  # 保存各族群的 subtree 與 stock_list 以便批次更新報價
        self._matrix_rendered_cols = 0

    def _on_matrix_resize(self):
        if self.active_tab_mode == "matrix":
            view_w = max(self.matrix_view.winfo_width(), 1200)
            new_cols = max(3, view_w // 350)
            if new_cols != self._matrix_rendered_cols:
                self.render_matrix_view()


    # ────────────────────── 視圖 4: 族群籌碼總覽 ──────────────────────
    def _build_chips_view(self):
        # ── 頂部工具列 ──
        top_ctrl = tk.Frame(self.chips_view, bg=BG_CARD, height=40)
        top_ctrl.pack(fill=tk.X, side=tk.TOP, padx=6, pady=(6, 4))

        self.lbl_chips_info = tk.Label(
            top_ctrl,
            text="📋 族群籌碼總覽 — 點擊表頭排序，點擊列查看 K 線",
            font=("Microsoft JhengHei", 10, "bold"), bg=BG_CARD, fg=COLOR_YELLOW
        )
        self.lbl_chips_info.pack(side=tk.LEFT, padx=12, pady=6)

        self.btn_refresh_chips = tk.Button(
            top_ctrl, text="🔄 刷新籌碼", font=("Microsoft JhengHei", 9),
            bg="#15803d", fg=FG_WHITE, bd=0, padx=10, pady=2, cursor="hand2",
            command=self.render_chips_view
        )
        self.btn_refresh_chips.pack(side=tk.RIGHT, padx=10, pady=4)

        # 圖例說明列
        legend_bar = tk.Frame(self.chips_view, bg=BG_PANEL, height=24)
        legend_bar.pack(fill=tk.X, side=tk.TOP, padx=6, pady=(0, 2))
        for txt, col in [
            ("■ 外資1日", "#e879f9"), ("■ 外資5日累計", "#f43f5e"),
            ("■ 投信1日", COLOR_CYAN), ("■ 融資增減", COLOR_MARGIN), ("■ 融券增減", COLOR_SHORT),
            ("▲ 買超/增加", COLOR_UP), ("▼ 賣超/減少", COLOR_DOWN)
        ]:
            tk.Label(legend_bar, text=txt, font=("Microsoft JhengHei", 8),
                     bg=BG_PANEL, fg=col).pack(side=tk.LEFT, padx=6, pady=2)

        # ── 主表格 ──
        chips_cols = (
            "code", "name", "price", "change_pct",
            "f1d", "f5d", "fcum",
            "t1d", "t5d", "tcum",
            "mp1d", "mp5d", "mpbal",
            "ss1d", "ss5d", "ssbal"
        )
        chips_col_labels = {
            "code": "代號", "name": "名稱", "price": "成交", "change_pct": "漲跌%",
            "f1d": "外資\n單日", "f5d": "外資\n5日", "fcum": "外資\n累計",
            "t1d": "投信\n單日", "t5d": "投信\n5日", "tcum": "投信\n累計",
            "mp1d": "融資\n增減", "mp5d": "融資\n5日", "mpbal": "融資\n餘額",
            "ss1d": "融券\n增減", "ss5d": "融券\n5日", "ssbal": "融券\n餘額"
        }
        chips_col_widths = {
            "code": 55, "name": 75, "price": 60, "change_pct": 60,
            "f1d": 68, "f5d": 72, "fcum": 80,
            "t1d": 68, "t5d": 72, "tcum": 80,
            "mp1d": 68, "mp5d": 72, "mpbal": 80,
            "ss1d": 68, "ss5d": 72, "ssbal": 80
        }

        tree_frame = tk.Frame(self.chips_view, bg=BG_PANEL)
        tree_frame.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))

        self.chips_tree = ttk.Treeview(
            tree_frame, columns=chips_cols, show="headings",
            selectmode="browse"
        )

        for col in chips_cols:
            label = chips_col_labels[col]
            w = chips_col_widths[col]
            anchor = "e" if col not in ("code", "name") else ("center" if col == "code" else "w")
            self.chips_tree.heading(col, text=label,
                                    command=lambda c=col: self._sort_chips_tree(c))
            self.chips_tree.column(col, width=w, anchor=anchor, minwidth=w)

        chips_scroll_y = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self.chips_tree.yview)
        chips_scroll_x = ttk.Scrollbar(tree_frame, orient=tk.HORIZONTAL, command=self.chips_tree.xview)
        self.chips_tree.configure(yscrollcommand=chips_scroll_y.set, xscrollcommand=chips_scroll_x.set)

        chips_scroll_y.pack(side=tk.RIGHT, fill=tk.Y)
        chips_scroll_x.pack(side=tk.BOTTOM, fill=tk.X)
        self.chips_tree.pack(fill=tk.BOTH, expand=True)

        self.chips_tree.tag_configure("up", foreground=COLOR_UP)
        self.chips_tree.tag_configure("down", foreground=COLOR_DOWN)
        self.chips_tree.tag_configure("flat", foreground=COLOR_FLAT)
        self.chips_tree.tag_configure("loading", foreground=FG_MUTED)

        self.chips_tree.bind("<<TreeviewSelect>>", self._on_chips_row_selected)

        # 排序狀態
        self.chips_sort_col = "f1d"
        self.chips_sort_rev = True
        self._chips_raw_data = []  # 快取的原始籌碼資料行

    def render_chips_view(self):
        """並行抓取族群內每檔股票的籌碼，填入表格"""
        stocks = self.all_groups_data.get(self.current_group_name, [])
        if not stocks:
            self.chips_tree.delete(*self.chips_tree.get_children())
            return

        group_name = self.current_group_name
        self.lbl_chips_info.configure(
            text=f"📋 【{group_name}】族群籌碼總覽 — 抓取中，共 {len(stocks)} 檔…",
            fg=COLOR_YELLOW
        )
        self.btn_refresh_chips.configure(state="disabled", text="抓取中…")
        self.chips_tree.delete(*self.chips_tree.get_children())

        # 先用報價佔位
        for s in stocks:
            c = s["code"]
            q = self.quotes_cache.get(c, {})
            name = q.get("name") or s.get("name", c)
            price = q.get("price", 0.0)
            pct = q.get("change_pct", 0.0)
            sign = "+" if pct > 0 else ""
            p_str = f"{price:.2f}" if price > 0 else "--"
            pct_str = f"{sign}{pct:.2f}%" if price > 0 else "--"
            self.chips_tree.insert("", tk.END, iid=c, tags=("loading",),
                                   values=(c, name, p_str, pct_str,
                                           "…", "…", "…", "…", "…", "…",
                                           "…", "…", "…", "…", "…", "…"))

        def fetch_worker():
            results = {}
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
                futures = {
                    ex.submit(self.fetcher.fetch_stock_chips_summary, s["code"]): s
                    for s in stocks
                }
                for fut in concurrent.futures.as_completed(futures):
                    s = futures[fut]
                    code = s["code"]
                    try:
                        summary = fut.result()
                    except Exception:
                        summary = None
                    results[code] = (s, summary)

            self.after(0, lambda: self._populate_chips_tree(results))

        threading.Thread(target=fetch_worker, daemon=True).start()

    def _populate_chips_tree(self, results):
        """收到所有股票的籌碼摘要後，統一更新表格"""
        self.chips_tree.delete(*self.chips_tree.get_children())
        rows = []

        for code, (s, summary) in results.items():
            q = self.quotes_cache.get(code, {})
            name = q.get("name") or s.get("name", code)
            price = q.get("price", 0.0)
            pct = q.get("change_pct", 0.0)

            if summary:
                rows.append({
                    "code": code, "name": name, "price": price, "change_pct": pct,
                    **summary
                })
            else:
                rows.append({
                    "code": code, "name": name, "price": price, "change_pct": pct,
                    "foreign_1d": 0, "foreign_5d": 0, "foreign_cum": 0,
                    "trust_1d": 0, "trust_5d": 0, "trust_cum": 0,
                    "mp_1d": 0, "mp_5d": 0, "mp_bal": 0,
                    "ss_1d": 0, "ss_5d": 0, "ss_bal": 0,
                })

        self._chips_raw_data = rows
        self._render_chips_rows()
        self.lbl_chips_info.configure(
            text=f"📋 【{self.current_group_name}】族群籌碼總覽 — 共 {len(rows)} 檔，單位：張",
            fg=COLOR_CYAN
        )
        self.btn_refresh_chips.configure(state="normal", text="🔄 刷新籌碼")


    def _render_chips_rows(self):
        """依目前排序欄排序並重新填入 Treeview"""
        self.chips_tree.delete(*self.chips_tree.get_children())
        rows = list(self._chips_raw_data)

        sort_key_map = {
            "code": "code", "name": "name",
            "price": "price", "change_pct": "change_pct",
            "f1d": "foreign_1d", "f5d": "foreign_5d", "fcum": "foreign_cum",
            "t1d": "trust_1d", "t5d": "trust_5d", "tcum": "trust_cum",
            "mp1d": "mp_1d", "mp5d": "mp_5d", "mpbal": "mp_bal",
            "ss1d": "ss_1d", "ss5d": "ss_5d", "ssbal": "ss_bal",
        }
        field = sort_key_map.get(self.chips_sort_col, "foreign_1d")
        if field in ("code", "name"):
            rows.sort(key=lambda x: str(x[field]), reverse=self.chips_sort_rev)
        else:
            rows.sort(key=lambda x: x[field], reverse=self.chips_sort_rev)

        def fmt(v):
            """整數籌碼格式化，加+/-號"""
            if v == 0:
                return "0"
            return f"+{v:,}" if v > 0 else f"{v:,}"

        def fmtbal(v):
            """餘額格式化"""
            return f"{v:,}" if v != 0 else "--"

        self.chips_tree.tag_configure("up", foreground=COLOR_UP)
        self.chips_tree.tag_configure("down", foreground=COLOR_DOWN)
        self.chips_tree.tag_configure("flat", foreground=COLOR_FLAT)

        for row in rows:
            pct = row["change_pct"]
            price = row["price"]
            sign = "+" if pct > 0 else ""
            tag = "up" if pct > 0 else ("down" if pct < 0 else "flat")

            p_str = f"{price:.2f}" if price > 0 else "--"
            pct_str = f"{sign}{pct:.2f}%" if price > 0 else "--"

            self.chips_tree.insert("", tk.END, iid=row["code"], tags=(tag,), values=(
                row["code"], row["name"], p_str, pct_str,
                fmt(row["foreign_1d"]),   fmt(row["foreign_5d"]),  fmt(row["foreign_cum"]),
                fmt(row["trust_1d"]),     fmt(row["trust_5d"]),    fmt(row["trust_cum"]),
                fmt(row["mp_1d"]),        fmt(row["mp_5d"]),       fmtbal(row["mp_bal"]),
                fmt(row["ss_1d"]),        fmt(row["ss_5d"]),       fmtbal(row["ss_bal"]),
            ))

    def _sort_chips_tree(self, col):
        if self.chips_sort_col == col:
            self.chips_sort_rev = not self.chips_sort_rev
        else:
            self.chips_sort_col = col
            self.chips_sort_rev = True
        self._render_chips_rows()

    def _on_chips_row_selected(self, event=None):
        sel = self.chips_tree.selection()
        if not sel:
            return
        code = sel[0]
        stocks = self.all_groups_data.get(self.current_group_name, [])
        for s in stocks:
            if s["code"] == code:
                self.current_stock_code = code
                self.current_stock_name = s.get("name", code)
                self.current_stock_market = s.get("market", "tse")
                break
        self.switch_view_mode("single")
        self.update_charts_for_current_stock()


    def render_matrix_view(self):
        for widget in self.scrollable_matrix.winfo_children():
            widget.destroy()

        self._matrix_subtrees = {}
        groups = self.all_groups_data
        view_w = max(self.matrix_view.winfo_width(), 1200)
        cols = max(3, view_w // 350)
        self._matrix_rendered_cols = cols

        for c_idx in range(cols):
            self.scrollable_matrix.grid_columnconfigure(c_idx, weight=1)

        row_idx = 0
        col_idx = 0

        for g_name, stock_list in groups.items():
            if not stock_list:
                continue

            card = tk.Frame(self.scrollable_matrix, bg=BG_CARD, bd=1, relief="solid", highlightbackground=BORDER_COLOR)
            card.grid(row=row_idx, column=col_idx, padx=4, pady=5, sticky="nsew")

            card_title = tk.Frame(card, bg=BG_ACTIVE, height=26)
            card_title.pack(fill=tk.X, side=tk.TOP)
            lbl = tk.Label(card_title, text=f"📌 {g_name} ({len(stock_list)})", font=("Microsoft JhengHei", 9, "bold"), bg=BG_ACTIVE, fg=COLOR_YELLOW)
            lbl.pack(side=tk.LEFT, padx=6, pady=3)

            sub_tree = ttk.Treeview(card, columns=("c", "n", "p", "chg", "v"), show="headings", height=8, selectmode="browse")

            sub_tree.heading("c", text="代號", command=lambda st=sub_tree, gn=g_name: self.sort_matrix_tree(st, gn, "c"))
            sub_tree.heading("n", text="名稱", command=lambda st=sub_tree, gn=g_name: self.sort_matrix_tree(st, gn, "n"))
            sub_tree.heading("p", text="成交", command=lambda st=sub_tree, gn=g_name: self.sort_matrix_tree(st, gn, "p"))
            sub_tree.heading("chg", text="漲跌", command=lambda st=sub_tree, gn=g_name: self.sort_matrix_tree(st, gn, "chg"))
            sub_tree.heading("v", text="總量", command=lambda st=sub_tree, gn=g_name: self.sort_matrix_tree(st, gn, "v"))

            sub_tree.column("c", width=50, anchor="center")
            sub_tree.column("n", width=65, anchor="w")
            sub_tree.column("p", width=55, anchor="e")
            sub_tree.column("chg", width=55, anchor="e")
            sub_tree.column("v", width=60, anchor="e")

            sub_tree.tag_configure("up", foreground=COLOR_UP)
            sub_tree.tag_configure("down", foreground=COLOR_DOWN)
            sub_tree.tag_configure("flat", foreground=COLOR_FLAT)

            self._populate_matrix_subtree(sub_tree, g_name, stock_list)
            self._matrix_subtrees[g_name] = (sub_tree, stock_list)

            def make_handler(st=sub_tree, gn=g_name):
                return lambda e: self._on_matrix_item_clicked(st, gn)

            sub_tree.bind("<Double-1>", make_handler())
            sub_tree.bind("<<TreeviewSelect>>", make_handler())

            sub_tree.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)

            col_idx += 1
            if col_idx >= cols:
                col_idx = 0
                row_idx += 1

    def refresh_all_matrix_quotes(self):
        """並行抓取全市場看板個股最新報價，並即時更新九宮格所有表格"""
        all_stocks = []
        seen = set()
        for stock_list in self.all_groups_data.values():
            for s in stock_list:
                if s["code"] not in seen:
                    seen.add(s["code"])
                    all_stocks.append(s)

        if not all_stocks:
            return

        self.lbl_mat_info.configure(text=f"🗂️ 全市場熱門族群多空戰情矩陣 — 正在刷新全市場報價 ({len(all_stocks)} 檔)...", fg=COLOR_YELLOW)

        def worker():
            quotes = self.fetcher.fetch_group_quotes(all_stocks)
            def update_ui():
                self.quotes_cache.update(quotes)
                for g_name, (st, s_list) in self._matrix_subtrees.items():
                    try:
                        self._populate_matrix_subtree(st, g_name, s_list)
                    except Exception:
                        pass
                self.lbl_mat_info.configure(
                    text=f"🗂️ 全市場熱門族群多空戰情矩陣 (共 {len(self.all_groups_data)} 族群，更新時間: {datetime.datetime.now().strftime('%H:%M:%S')})",
                    fg=COLOR_CYAN
                )
            self.after(0, update_ui)

        threading.Thread(target=worker, daemon=True).start()


    def _populate_matrix_subtree(self, sub_tree, group_name, stock_list):
        sub_tree.delete(*sub_tree.get_children())
        rows_data = []

        for s in stock_list:
            c = s["code"]
            q = self.quotes_cache.get(c, {})
            name = q.get("name") or s.get("name", c)
            p = q.get("price", 0.0)
            chg = q.get("change", 0.0)
            pct = q.get("change_pct", 0.0)
            vol = q.get("volume", 0)

            rows_data.append({
                "code": c,
                "name": name,
                "price": p,
                "change": chg,
                "change_pct": pct,
                "volume": vol
            })

        cur_sort = self.matrix_sort_state.get(group_name, ("change_pct", True))
        sort_col, sort_rev = cur_sort

        if sort_col in ["price", "change", "change_pct", "volume"]:
            rows_data.sort(key=lambda x: x[sort_col], reverse=sort_rev)
        else:
            rows_data.sort(key=lambda x: str(x[sort_col]), reverse=sort_rev)

        for row in rows_data:
            tag = "flat"
            sign = ""
            if row["change"] > 0:
                tag = "up"
                sign = "+"
            elif row["change"] < 0:
                tag = "down"

            p_str = f"{row['price']:.2f}" if row['price'] > 0 else "-"
            chg_str = f"{sign}{row['change_pct']:.2f}%" if row['price'] > 0 else "-"
            v_str = f"{row['volume']:,}" if row['volume'] > 0 else "-"

            sub_tree.insert("", tk.END, values=(row["code"], row["name"], p_str, chg_str, v_str), tags=(tag,))

    def sort_matrix_tree(self, sub_tree, group_name, col_key):
        field_map = {"c": "code", "n": "name", "p": "price", "chg": "change_pct", "v": "volume"}
        mapped_field = field_map.get(col_key, "change_pct")

        cur_sort = self.matrix_sort_state.get(group_name, ("change_pct", True))
        if cur_sort[0] == mapped_field:
            new_rev = not cur_sort[1]
        else:
            new_rev = True
        self.matrix_sort_state[group_name] = (mapped_field, new_rev)

        stock_list = self.all_groups_data.get(group_name, [])
        self._populate_matrix_subtree(sub_tree, group_name, stock_list)

    def _on_matrix_item_clicked(self, sub_tree, group_name):
        selected = sub_tree.selection()
        if not selected:
            return
        vals = sub_tree.item(selected[0])["values"]
        code = str(vals[0])
        name = str(vals[1])
        
        self.current_group_name = group_name
        self.cbo_groups.set(group_name)
        self.current_stock_code = code
        self.current_stock_name = name
        self.lbl_group_title.configure(text=f"【{group_name}】成份股報價")

        self.switch_view_mode("single")
        self.refresh_group_quotes()

    # ────────────────────────── 資料庫與管理視窗 ──────────────────────────
    def open_db_manager(self):
        GroupManagerDialog(self, self.db, on_update_callback=self.reload_from_database)

    def reload_from_database(self):
        self.all_groups_data = self.db.export_to_dict()
        group_names = list(self.all_groups_data.keys())
        self.cbo_groups.configure(values=group_names)
        if self.current_group_name not in group_names and group_names:
            self.current_group_name = group_names[0]
            self.cbo_groups.set(self.current_group_name)

        self.lbl_group_title.configure(text=f"【{self.current_group_name}】成份股報價")
        self.refresh_group_quotes(reset_stock=True)
        if self.active_tab_mode == "grid":
            self.render_grid_view()
        elif self.active_tab_mode == "matrix":
            self.render_matrix_view()
        elif self.active_tab_mode == "chips":
            self.render_chips_view()

    # ────────────────────────── 視圖切換與事件 ──────────────────────────
    def switch_view_mode(self, mode):
        self.active_tab_mode = mode
        self.single_view.pack_forget()
        self.grid_view.pack_forget()
        self.matrix_view.pack_forget()
        self.chips_view.pack_forget()

        self.btn_mode_single.configure(bg=BG_ACTIVE, fg=FG_WHITE)
        self.btn_mode_grid.configure(bg=BG_ACTIVE, fg=FG_WHITE)
        self.btn_mode_matrix.configure(bg=BG_ACTIVE, fg=FG_WHITE)
        self.btn_mode_chips.configure(bg=BG_ACTIVE, fg=FG_WHITE)

        if mode == "single":
            self.single_view.pack(fill=tk.BOTH, expand=True)
            self.btn_mode_single.configure(bg=COLOR_YELLOW, fg="#000")
            self.update_charts_for_current_stock()
        elif mode == "grid":
            self.grid_view.pack(fill=tk.BOTH, expand=True)
            self.btn_mode_grid.configure(bg=COLOR_YELLOW, fg="#000")
            self.render_grid_view()
        elif mode == "chips":
            self.chips_view.pack(fill=tk.BOTH, expand=True)
            self.btn_mode_chips.configure(bg="#e879f9", fg="#000")
            self.render_chips_view()
        else:
            self.matrix_view.pack(fill=tk.BOTH, expand=True)
            self.btn_mode_matrix.configure(bg=COLOR_YELLOW, fg="#000")
            self.render_matrix_view()
            self.refresh_all_matrix_quotes()


    def set_kline_period(self, period):
        self.kline_period = period
        for pk, btn in self.period_buttons.items():
            if pk == period:
                btn.configure(bg=COLOR_YELLOW, fg="#000")
            else:
                btn.configure(bg=BG_ACTIVE, fg=FG_WHITE)
        self.update_kline_chart_async()

    def on_group_selected(self, event=None):
        new_group = self.cbo_groups.get()
        if new_group and new_group != self.current_group_name:
            self.current_group_name = new_group
            self.lbl_group_title.configure(text=f"【{self.current_group_name}】成份股報價")
            self.refresh_group_quotes(reset_stock=True)
            if self.active_tab_mode == "grid":
                self.render_grid_view()
            elif self.active_tab_mode == "chips":
                self.render_chips_view()

    def on_search_stock(self):
        code = self.txt_search.get().strip()
        if not code:
            return
        found = False
        for item_id in self.tree.get_children():
            vals = self.tree.item(item_id)["values"]
            if str(vals[0]) == code:
                self.tree.selection_set(item_id)
                self.tree.focus(item_id)
                self.tree.see(item_id)
                self.on_stock_row_selected()
                found = True
                break
        
        if not found:
            stocks = self.db.search_all_stocks(code, limit=1)
            name = code
            market = "tse"
            if stocks:
                name = stocks[0]["name"]
                market = stocks[0]["market"]

            self.current_stock_code = code
            self.current_stock_name = name
            self.current_stock_market = market
            self.lbl_intra_name.configure(text=f"{code} {name}")
            self.switch_view_mode("single")
            self.update_charts_for_current_stock()
            self.lbl_status.configure(text=f"已鎖定個股 {code} {name}")

    def add_current_to_watchlist(self):
        if not self.current_stock_code:
            messagebox.showinfo("提示", "請先選擇一檔股票！")
            return
        
        wl_name = "⭐ 自選觀察股"
        self.db.create_group(wl_name, category_type="custom")
        ok, msg = self.db.add_stock_to_group(wl_name, self.current_stock_code)
        if ok:
            messagebox.showinfo("成功", f"已成功將 {self.current_stock_code} {self.current_stock_name} 加入【⭐ 自選觀察股】！")
            self.reload_from_database()
        else:
            messagebox.showinfo("提示", msg)

    def on_refresh_rate_changed(self, event=None):
        val = self.cbo_refresh.get()
        if "5" in val:
            self.auto_refresh_sec = 5
        elif "10" in val:
            self.auto_refresh_sec = 10
        elif "30" in val:
            self.auto_refresh_sec = 30
        else:
            self.auto_refresh_sec = 0
        self.schedule_auto_refresh()

    def schedule_auto_refresh(self):
        if self.auto_refresh_job:
            self.after_cancel(self.auto_refresh_job)
            self.auto_refresh_job = None
        if self.auto_refresh_sec > 0:
            self.auto_refresh_job = self.after(self.auto_refresh_sec * 1000, self._auto_refresh_tick)

    def _auto_refresh_tick(self):
        self.refresh_group_quotes()
        if self.active_tab_mode == "grid":
            self.render_grid_view()
        self.schedule_auto_refresh()

    def on_stock_row_selected(self, event=None):
        selected = self.tree.selection()
        if not selected:
            return
        vals = self.tree.item(selected[0])["values"]
        code = str(vals[0])
        name = str(vals[1])
        
        if code != self.current_stock_code:
            self.current_stock_code = code
            self.current_stock_name = name
            stocks = self.all_groups_data.get(self.current_group_name, [])
            for s in stocks:
                if s["code"] == code:
                    self.current_stock_market = s.get("market", "tse")
                    break
            self.update_charts_for_current_stock()

    # ────────────────────────── 行情更新 ──────────────────────────
    def refresh_group_quotes(self, reset_stock=False):
        stocks = self.all_groups_data.get(self.current_group_name, [])
        if not stocks:
            self.tree.delete(*self.tree.get_children())
            return

        self.lbl_status.configure(text="更新報價中...", fg=COLOR_YELLOW)

        def worker():
            quotes = self.fetcher.fetch_group_quotes(stocks)
            self.after(0, lambda: self._update_table_quotes(quotes, reset_stock))

        threading.Thread(target=worker, daemon=True).start()

    def _update_table_quotes(self, quotes, reset_stock=False):
        self.quotes_cache.update(quotes)
        self.lbl_status.configure(text=f"最後更新: {datetime.datetime.now().strftime('%H:%M:%S')}", fg=COLOR_CYAN)

        stocks = self.all_groups_data.get(self.current_group_name, [])
        data_rows = []
        for s in stocks:
            c = s["code"]
            q = quotes.get(c, {})
            name = q.get("name") or s.get("name", c)
            price = q.get("price", 0.0)
            change = q.get("change", 0.0)
            change_pct = q.get("change_pct", 0.0)
            volume = q.get("volume", 0)
            high = q.get("high", 0.0)
            low = q.get("low", 0.0)
            data_rows.append({
                "code": c,
                "name": name,
                "price": price,
                "change": change,
                "change_pct": change_pct,
                "volume": volume,
                "high": high,
                "low": low
            })

        rev = self.sort_reverse
        col = self.sort_column
        if col in ["price", "change", "change_pct", "volume", "high", "low"]:
            data_rows.sort(key=lambda x: x[col], reverse=rev)
        else:
            data_rows.sort(key=lambda x: str(x[col]), reverse=rev)

        prev_selected_code = self.current_stock_code
        self.tree.delete(*self.tree.get_children())

        self.tree.tag_configure("up", foreground=COLOR_UP)
        self.tree.tag_configure("down", foreground=COLOR_DOWN)
        self.tree.tag_configure("flat", foreground=COLOR_FLAT)

        item_to_select = None
        for row in data_rows:
            tag = "flat"
            sign = ""
            if row["change"] > 0:
                tag = "up"
                sign = "+"
            elif row["change"] < 0:
                tag = "down"

            p_str = f"{row['price']:.2f}" if row['price'] > 0 else "-"
            chg_str = f"{sign}{row['change']:.2f}" if row['price'] > 0 else "-"
            pct_str = f"{sign}{row['change_pct']:.2f}%" if row['price'] > 0 else "-"
            vol_str = f"{row['volume']:,}" if row['volume'] > 0 else "-"
            hi_str = f"{row['high']:.2f}" if row['high'] > 0 else "-"
            lo_str = f"{row['low']:.2f}" if row['low'] > 0 else "-"

            item_id = self.tree.insert("", tk.END, values=(
                row["code"], row["name"], p_str, chg_str, pct_str, vol_str, hi_str, lo_str
            ), tags=(tag,))

            if reset_stock and item_to_select is None:
                item_to_select = item_id
            elif not reset_stock and row["code"] == prev_selected_code:
                item_to_select = item_id

        if item_to_select:
            self.tree.selection_set(item_to_select)
            self.tree.focus(item_to_select)
        elif self.tree.get_children() and reset_stock:
            first_id = self.tree.get_children()[0]
            self.tree.selection_set(first_id)
            self.tree.focus(first_id)
            vals = self.tree.item(first_id)["values"]
            self.current_stock_code = str(vals[0])
            self.current_stock_name = str(vals[1])
            self.update_charts_for_current_stock()

        if self.current_stock_code in quotes:
            cur_q = quotes[self.current_stock_code]
            self._update_top_info_label(cur_q)

    def sort_tree(self, col):
        if self.sort_column == col:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_column = col
            self.sort_reverse = True
        self.refresh_group_quotes()

    def _update_top_info_label(self, q):
        price = q.get("price", 0.0)
        chg = q.get("change", 0.0)
        pct = q.get("change_pct", 0.0)
        vol = q.get("volume", 0)
        hi = q.get("high", 0.0)
        lo = q.get("low", 0.0)
        op = q.get("open", 0.0)
        prev = q.get("prev_close", 0.0)

        color = COLOR_FLAT
        sign = ""
        if chg > 0:
            color = COLOR_UP
            sign = "+"
        elif chg < 0:
            color = COLOR_DOWN

        self.lbl_intra_name.configure(text=f"{q.get('code')} {q.get('name')}")
        self.lbl_intra_price.configure(text=f"{price:.2f}", fg=color)
        self.lbl_intra_diff.configure(text=f"{sign}{chg:.2f} ({sign}{pct:.2f}%)", fg=color)
        self.lbl_intra_ohlc.configure(
            text=f"總量: {vol:,} 張  |  開盤: {op:.2f}  最高: {hi:.2f}  最低: {lo:.2f}  昨收: {prev:.2f}"
        )

    # ────────────────────────── 圖表繪製 ──────────────────────────
    def update_charts_for_current_stock(self):
        if not self.current_stock_code:
            return
        self.update_intraday_chart_async()
        self.update_kline_chart_async()

    def update_intraday_chart_async(self):
        code = self.current_stock_code
        market = self.current_stock_market

        def worker():
            data = self.fetcher.fetch_intraday_data(code, market)
            self.after(0, lambda: self._draw_intraday_chart(data))

        threading.Thread(target=worker, daemon=True).start()

    def _draw_intraday_chart(self, data):
        self.ax_intra_price.clear()
        self.ax_intra_vol.clear()

        if not data or not data["closes"]:
            self.ax_intra_price.text(0.5, 0.5, "暫無當日分時資料", color=FG_MUTED, ha="center", va="center", transform=self.ax_intra_price.transAxes)
            self.canvas_intra.draw()
            return

        times = data["times"]
        closes = data["closes"]
        vols = data["volumes"]
        avg_prices = data["avg_prices"]
        prev_close = data["prev_close"]
        cur_price = closes[-1] if closes else prev_close

        line_color = COLOR_UP if cur_price >= prev_close else COLOR_DOWN
        self.ax_intra_price.plot(times, closes, color=line_color, lw=1.8, label="成交價")
        self.ax_intra_price.plot(times, avg_prices, color=COLOR_YELLOW, lw=1.1, linestyle="--", label="均價線")

        # 🔥 當日走勢嚴格以上下 10% (漲跌停限制) 為基準刻度
        if prev_close > 0:
            limit_up = prev_close * 1.10
            limit_down = prev_close * 0.90
            self.ax_intra_price.set_ylim(limit_down, limit_up)

            # 漲停線 (+10%)、平盤線 (0%)、跌停線 (-10%)
            self.ax_intra_price.axhline(limit_up, color="#ef4444", lw=0.7, linestyle="--", alpha=0.6)
            self.ax_intra_price.axhline(prev_close, color="#9ca3af", lw=0.8, linestyle=":")
            self.ax_intra_price.axhline(limit_down, color="#22c55e", lw=0.7, linestyle="--", alpha=0.6)

            # 標註刻度: -10%, -5%, 0%, +5%, +10%
            step5 = prev_close * 0.05
            yticks = [limit_down, prev_close - step5, prev_close, prev_close + step5, limit_up]
            self.ax_intra_price.set_yticks(yticks)
            self.ax_intra_price.set_yticklabels([f"{y:.2f}" for y in yticks])

            self.ax_intra_price.fill_between(times, closes, prev_close, where=[c >= prev_close for c in closes], color=COLOR_UP, alpha=0.15)
            self.ax_intra_price.fill_between(times, closes, prev_close, where=[c < prev_close for c in closes], color=COLOR_DOWN, alpha=0.15)

        if closes:
            max_p = max(closes)
            min_p = min(closes)
            max_idx = closes.index(max_p)
            min_idx = closes.index(min_p)
            self.ax_intra_price.scatter([times[max_idx]], [max_p], color=COLOR_UP, s=25, zorder=5)
            self.ax_intra_price.annotate(f"高 {max_p:.2f}", (times[max_idx], max_p), textcoords="offset points", xytext=(0, 4), ha="center", color=COLOR_UP, fontsize=8)
            self.ax_intra_price.scatter([times[min_idx]], [min_p], color=COLOR_DOWN, s=25, zorder=5)
            self.ax_intra_price.annotate(f"低 {min_p:.2f}", (times[min_idx], min_p), textcoords="offset points", xytext=(0, -12), ha="center", color=COLOR_DOWN, fontsize=8)

        self.ax_intra_price.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        self.ax_intra_price.grid(True, linestyle=":", color="#262833", alpha=0.8)
        self.ax_intra_price.tick_params(colors=FG_MUTED, labelsize=8)
        plt.setp(self.ax_intra_price.get_xticklabels(), visible=False)

        vol_colors = []
        for i in range(len(closes)):
            if i == 0:
                vol_colors.append(COLOR_UP if closes[i] >= prev_close else COLOR_DOWN)
            else:
                vol_colors.append(COLOR_UP if closes[i] >= closes[i-1] else COLOR_DOWN)

        width_days = 0.0006
        self.ax_intra_vol.bar(times, vols, width=width_days, color=vol_colors, alpha=0.85)
        self.ax_intra_vol.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        self.ax_intra_vol.grid(True, linestyle=":", color="#262833", alpha=0.8)
        self.ax_intra_vol.tick_params(colors=FG_MUTED, labelsize=8)
        self.ax_intra_vol.yaxis.set_major_locator(ticker.MaxNLocator(2))

        self.canvas_intra.draw()

    def update_kline_chart_async(self):
        code = self.current_stock_code
        market = self.current_stock_market
        period = self.kline_period

        def worker():
            df = self.fetcher.fetch_daily_kline(code, market, period)
            self.after(0, lambda: self._draw_kline_chart(df))

        threading.Thread(target=worker, daemon=True).start()

    def _draw_kline_chart(self, df):
        self.ax_kline.clear()
        self.ax_vol.clear()
        self.ax_ind1.clear()
        self.ax_ind2.clear()

        if self.ax_ind2_twin:
            self.ax_ind2_twin.remove()
            self.ax_ind2_twin = None

        if df is None or df.empty:
            self.ax_kline.text(0.5, 0.5, "暫無K線歷史資料", color=FG_MUTED, ha="center", va="center", transform=self.ax_kline.transAxes)
            self.canvas_tech.draw()
            return

        dates = df["date"].values
        opens = df["open"].values
        highs = df["high"].values
        lows = df["low"].values
        closes = df["close"].values
        volumes = df["volume"].values

        n = len(df)
        indices = np.arange(n)

        up_mask = closes >= opens
        down_mask = closes < opens

        # 1. 主圖 K線 (影線 + 實體)
        # 根據長週期自動調整線條粗細
        k_line_w = 1.1 if n < 300 else 0.7
        bar_w = 0.65 if n < 300 else (0.8 if n < 600 else 0.9)

        self.ax_kline.vlines(indices[up_mask], lows[up_mask], highs[up_mask], color=COLOR_UP, linewidth=k_line_w)
        self.ax_kline.vlines(indices[down_mask], lows[down_mask], highs[down_mask], color=COLOR_DOWN, linewidth=k_line_w)

        self.ax_kline.bar(indices[up_mask], (closes - opens)[up_mask], bottom=opens[up_mask],
                          color=COLOR_UP, width=bar_w, align="center", edgecolor=COLOR_UP)
        self.ax_kline.bar(indices[down_mask], (opens - closes)[down_mask], bottom=closes[down_mask],
                          color=COLOR_DOWN, width=bar_w, align="center", edgecolor=COLOR_DOWN)

        # 均線 MA5, MA10, MA20, MA60
        self.ax_kline.plot(indices, df["ma5"], color=COLOR_YELLOW, lw=1.0, label="MA5")
        self.ax_kline.plot(indices, df["ma10"], color=COLOR_CYAN, lw=1.0, label="MA10")
        self.ax_kline.plot(indices, df["ma20"], color=COLOR_PURPLE, lw=1.1, label="MA20")
        if df["ma60"].notna().any():
            self.ax_kline.plot(indices, df["ma60"], color="#4ade80", lw=1.1, label="MA60")

        # BBand 布林軌道線 (天數: 20, 上: 2.00, 下: 2.00)
        if self.show_bband and "bb_up" in df and df["bb_up"].notna().any():
            self.ax_kline.plot(indices, df["bb_up"], color=COLOR_BBAND, lw=1.1, linestyle="-", label="BB_UP(20,2)")
            self.ax_kline.plot(indices, df["bb_mid"], color="#e2e8f0", lw=0.8, linestyle="--", label="BB_MID(20)")
            self.ax_kline.plot(indices, df["bb_dn"], color="#ec4899", lw=1.1, linestyle="-", label="BB_DN(20,2)")
            self.ax_kline.fill_between(indices, df["bb_up"], df["bb_dn"], color=COLOR_BBAND, alpha=0.07)

        self.ax_kline.grid(True, linestyle=":", color="#262833", alpha=0.8)
        self.ax_kline.tick_params(colors=FG_MUTED, labelsize=8)
        plt.setp(self.ax_kline.get_xticklabels(), visible=False)

        # 2. 成交量圖 (Volume) + VMA5, VMA20
        vol_colors = np.where(up_mask, COLOR_UP, COLOR_DOWN)
        self.ax_vol.bar(indices, volumes, color=vol_colors, width=bar_w, alpha=0.85)
        self.ax_vol.plot(indices, df["vma5"], color=COLOR_YELLOW, lw=0.9, label="5日均量")
        self.ax_vol.plot(indices, df["vma20"], color=COLOR_PURPLE, lw=0.9, label="20日均量")

        self.ax_vol.grid(True, linestyle=":", color="#262833", alpha=0.8)
        self.ax_vol.tick_params(colors=FG_MUTED, labelsize=8)
        self.ax_vol.yaxis.set_major_locator(ticker.MaxNLocator(2))
        plt.setp(self.ax_vol.get_xticklabels(), visible=False)

        # 🔥 3. 副圖 1: 技術指標 (KD / MACD / RSI)
        ind1_mode = self.tech_indicator1
        if ind1_mode == "KD":
            self.ax_ind1.plot(indices, df["k"], color=COLOR_YELLOW, lw=1.1, label="K(9)")
            self.ax_ind1.plot(indices, df["d"], color=COLOR_CYAN, lw=1.1, label="D(9)")
            self.ax_ind1.axhline(80, color="#ef4444", lw=0.6, linestyle=":")
            self.ax_ind1.axhline(20, color="#10b981", lw=0.6, linestyle=":")
            self.ax_ind1.set_ylim(0, 100)
            self.ax_ind1.set_ylabel("KD(9)", color=COLOR_CYAN, fontsize=8)
        elif ind1_mode == "MACD":
            self.ax_ind1.plot(indices, df["dif"], color=COLOR_YELLOW, lw=1.1, label="DIF")
            self.ax_ind1.plot(indices, df["dea"], color=COLOR_CYAN, lw=1.1, label="DEA")
            osc = df["macd_osc"].values
            osc_colors = np.where(osc >= 0, COLOR_UP, COLOR_DOWN)
            self.ax_ind1.bar(indices, osc, color=osc_colors, width=bar_w, alpha=0.8)
            self.ax_ind1.axhline(0, color="#6b7280", lw=0.6, linestyle=":")
            self.ax_ind1.set_ylabel("MACD", color=COLOR_CYAN, fontsize=8)
        elif ind1_mode == "RSI":
            self.ax_ind1.plot(indices, df["rsi6"], color=COLOR_YELLOW, lw=1.1, label="RSI(6)")
            self.ax_ind1.plot(indices, df["rsi12"], color=COLOR_CYAN, lw=1.1, label="RSI(12)")
            self.ax_ind1.axhline(80, color="#ef4444", lw=0.6, linestyle=":")
            self.ax_ind1.axhline(20, color="#10b981", lw=0.6, linestyle=":")
            self.ax_ind1.set_ylim(0, 100)
            self.ax_ind1.set_ylabel("RSI", color=COLOR_CYAN, fontsize=8)

        self.ax_ind1.grid(True, linestyle=":", color="#262833", alpha=0.8)
        self.ax_ind1.tick_params(colors=FG_MUTED, labelsize=8)
        self.ax_ind1.yaxis.set_major_locator(ticker.MaxNLocator(2))
        plt.setp(self.ax_ind1.get_xticklabels(), visible=False)

        # 🔥 4. 副圖 2: 籌碼指標 (全部 / 外資 / 投信 / 融資 / 融券)
        ind2_mode = self.tech_indicator2
        if ind2_mode == "全部":
            # 籌碼全覽：以折線重疊外資累計、投信累計、融資餘額、融券餘額，讓四大籌碼動向一目了然
            f_cum = df["foreign_cum"].values
            t_cum = df["trust_cum"].values
            mp_bal = df["mp_bal"].values
            ss_bal = df["ss_bal"].values

            self.ax_ind2.plot(indices, f_cum, color="#f43f5e", lw=1.2, label="外資累計(張)")
            self.ax_ind2.plot(indices, t_cum, color=COLOR_CYAN, lw=1.2, label="投信累計(張)")
            self.ax_ind2.axhline(0, color="#6b7280", lw=0.6, linestyle=":")
            self.ax_ind2.set_ylabel("法人累計(張)", color="#f43f5e", fontsize=7)
            self.ax_ind2.tick_params(colors=FG_MUTED, labelsize=7)

            self.ax_ind2_twin = self.ax_ind2.twinx()
            self.ax_ind2_twin.plot(indices, mp_bal, color=COLOR_MARGIN, lw=1.1, linestyle="--", label="融資餘額(張)")
            self.ax_ind2_twin.plot(indices, ss_bal, color=COLOR_SHORT, lw=1.1, linestyle=":", label="融券餘額(張)")
            self.ax_ind2_twin.tick_params(colors=COLOR_MARGIN, labelsize=7)
            self.ax_ind2_twin.set_ylabel("資券餘額(張)", color=COLOR_MARGIN, fontsize=7)

            # 合併雙軸圖例顯示於右上
            lines1, labels1 = self.ax_ind2.get_legend_handles_labels()
            lines2, labels2 = self.ax_ind2_twin.get_legend_handles_labels()
            self.ax_ind2.legend(lines1 + lines2, labels1 + labels2, loc="upper left",
                                fontsize=7, facecolor=BG_CARD, edgecolor=BORDER_COLOR, labelcolor=FG_WHITE)

        elif ind2_mode == "外資":
            f_buy = df["foreign_buy"].values
            bar_colors = np.where(f_buy >= 0, COLOR_UP, COLOR_DOWN)
            self.ax_ind2.bar(indices, f_buy, color=bar_colors, width=bar_w, alpha=0.85, label="外資單日")
            self.ax_ind2.axhline(0, color="#6b7280", lw=0.6, linestyle=":")
            self.ax_ind2.set_ylabel("外資(張)", color="#e879f9", fontsize=8)

            self.ax_ind2_twin = self.ax_ind2.twinx()
            self.ax_ind2_twin.plot(indices, df["foreign_cum"], color="#f43f5e", lw=1.2, label="累計買賣超")
            self.ax_ind2_twin.tick_params(colors="#f43f5e", labelsize=7)
            self.ax_ind2_twin.set_ylabel("累計(張)", color="#f43f5e", fontsize=7)

        elif ind2_mode == "投信":
            t_buy = df["trust_buy"].values
            bar_colors = np.where(t_buy >= 0, COLOR_UP, COLOR_DOWN)
            self.ax_ind2.bar(indices, t_buy, color=bar_colors, width=bar_w, alpha=0.85, label="投信單日")
            self.ax_ind2.axhline(0, color="#6b7280", lw=0.6, linestyle=":")
            self.ax_ind2.set_ylabel("投信(張)", color="#e879f9", fontsize=8)

            self.ax_ind2_twin = self.ax_ind2.twinx()
            self.ax_ind2_twin.plot(indices, df["trust_cum"], color=COLOR_CYAN, lw=1.2, label="累計買賣超")
            self.ax_ind2_twin.tick_params(colors=COLOR_CYAN, labelsize=7)
            self.ax_ind2_twin.set_ylabel("累計(張)", color=COLOR_CYAN, fontsize=7)

        elif ind2_mode == "融資":
            mp_d = df["mp_diff"].values
            bar_colors = np.where(mp_d >= 0, COLOR_UP, COLOR_DOWN)
            self.ax_ind2.bar(indices, mp_d, color=bar_colors, width=bar_w, alpha=0.85, label="融資增減")
            self.ax_ind2.axhline(0, color="#6b7280", lw=0.6, linestyle=":")
            self.ax_ind2.set_ylabel("融資(張)", color=COLOR_MARGIN, fontsize=8)

            self.ax_ind2_twin = self.ax_ind2.twinx()
            self.ax_ind2_twin.plot(indices, df["mp_bal"], color=COLOR_MARGIN, lw=1.2, label="融資餘額")
            self.ax_ind2_twin.tick_params(colors=COLOR_MARGIN, labelsize=7)
            self.ax_ind2_twin.set_ylabel("餘額(張)", color=COLOR_MARGIN, fontsize=7)

        elif ind2_mode == "融券":
            ss_d = df["ss_diff"].values
            bar_colors = np.where(ss_d >= 0, COLOR_UP, COLOR_DOWN)
            self.ax_ind2.bar(indices, ss_d, color=bar_colors, width=bar_w, alpha=0.85, label="融券增減")
            self.ax_ind2.axhline(0, color="#6b7280", lw=0.6, linestyle=":")
            self.ax_ind2.set_ylabel("融券(張)", color=COLOR_SHORT, fontsize=8)

            self.ax_ind2_twin = self.ax_ind2.twinx()
            self.ax_ind2_twin.plot(indices, df["ss_bal"], color=COLOR_SHORT, lw=1.2, label="融券餘額")
            self.ax_ind2_twin.tick_params(colors=COLOR_SHORT, labelsize=7)
            self.ax_ind2_twin.set_ylabel("餘額(張)", color=COLOR_SHORT, fontsize=7)


        self.ax_ind2.grid(True, linestyle=":", color="#262833", alpha=0.8)
        self.ax_ind2.tick_params(colors=FG_MUTED, labelsize=8)
        self.ax_ind2.yaxis.set_major_locator(ticker.MaxNLocator(2))

        # 最底層 X 軸刻度標籤
        step = max(1, n // 8)
        tick_indices = list(range(0, n, step))
        if (n - 1) not in tick_indices:
            tick_indices.append(n - 1)

        # 根據週期格式化日期標籤 (長週期顯示 YYYY/MM，短週期顯示 MM/DD)
        if self.kline_period in ["3y", "5y", "1y"]:
            date_labels = [pd.to_datetime(dates[i]).strftime("%y/%m") for i in tick_indices]
        else:
            date_labels = [pd.to_datetime(dates[i]).strftime("%m/%d") for i in tick_indices]

        self.ax_ind2.set_xticks(tick_indices)
        self.ax_ind2.set_xticklabels(date_labels, rotation=0, color=FG_MUTED, fontsize=8)

        self.canvas_tech.draw()


if __name__ == "__main__":
    app = TaiwanStockApp()
    app.mainloop()

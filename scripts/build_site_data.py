"""
台股戰情室靜態網站資料建置與自動更新腳本
--------------------------------------------
產出以下靜態 JSON 供 GitHub Pages (`docs/`) 使用：
  - docs/data/rankings.json   三大法人合買 / 同賣排行榜 (1/3/5/10 日) + 融資融券
  - docs/data/groups.json     台股族群分類名單 (93 族群 / 1989 檔上市櫃個股)
  - docs/data/turnover.json   高周轉率、量能暴增、法人＋量強勢股、多周期量增比較
  - data_cache/twse_history.json.gz  滾動保留近 12 個交易日 TWSE 籌碼快取 (供 GitHub Actions 增量更新)

使用方式：
  python scripts/build_site_data.py --from-local      # 僅從本地 twse.db / stock_database.db 匯出
  python scripts/build_site_data.py --update-live     # 連線 TWSE/TPEx/Yahoo 更新最新籌碼與周轉率資料
  python scripts/build_site_data.py --update-turnover # 僅更新周轉率與量能暴增資料
"""

import argparse
import concurrent.futures
import datetime
import gzip
import json
import os
import re
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

try:
    import requests
except ImportError:
    requests = None

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DB = ROOT / "backend" / "twse.db"
STOCK_DB = ROOT / "stock_database.db"
CATEGORIES_FILE = ROOT / "stock_categories.json"
CACHE_DIR = ROOT / "data_cache"
HISTORY_GZ = CACHE_DIR / "twse_history.json.gz"
DOCS_DATA_DIR = ROOT / "docs" / "data"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
}

MAX_HISTORY_DAYS = 12
PERIODS = [1, 3, 5, 10]
MIN_TOTAL_BUY = 20
RANK_TOP_N = 80

TURNOVER_TOP_N = 80
MIN_TURNOVER_PCT = 0.5
MIN_VOL_MULTIPLE = 1.8
MIN_INST_BUY = 20
MAX_CANDIDATES = 80
MULTI_PERIODS = [("10日", 10), ("15日", 15), ("20日", 20), ("60日", 60)]
MULTI_PERIOD_CANDIDATES = 100
MIN_ANY_PERIOD_MULTIPLE = 1.5

STOCK_CODE_RE = re.compile(r"^[0-9A-Za-z]{4,6}$")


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


def load_categories() -> dict[str, str]:
    cats = {}
    if CATEGORIES_FILE.exists():
        try:
            with open(CATEGORIES_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                cats.update({str(k).strip(): str(v).strip() for k, v in raw.items()})
        except Exception as e:
            print(f"[categories] 讀取 stock_categories.json 失敗: {e}")

    if STOCK_DB.exists():
        try:
            conn = sqlite3.connect(STOCK_DB)
            cur = conn.cursor()
            for code, industry in cur.execute("SELECT code, industry FROM stocks").fetchall():
                code_s = str(code).strip()
                if code_s and industry and code_s not in cats:
                    cats[code_s] = str(industry).strip()
            conn.close()
        except Exception as e:
            print(f"[categories] 讀取 stock_database.db 失敗: {e}")
    return cats


# ─────────────────────────── 1. 族群分類匯出 ──────────────────────────────

def export_groups(categories: dict[str, str], inst_latest_map: dict[str, dict] | None = None) -> dict:
    """從 stock_database.db 匯出所有族群與個股清單至 docs/data/groups.json"""
    if not STOCK_DB.exists():
        print("[groups] 找不到 stock_database.db，略過。")
        return {}

    conn = sqlite3.connect(STOCK_DB)
    cur = conn.cursor()

    stocks_rows = cur.execute(
        "SELECT code, name, market, industry FROM stocks ORDER BY code"
    ).fetchall()
    stocks_map = {}
    for code, name, market, industry in stocks_rows:
        code_s = str(code).strip()
        stocks_map[code_s] = {
            "code": code_s,
            "name": str(name).strip(),
            "market": "上市" if str(market).lower() in ("tse", "twse", "上市") else "上櫃",
            "industry": str(industry).strip() if industry else categories.get(code_s, "未分類"),
        }

    # 統計每檔股票所屬的族群
    stock_groups_index = defaultdict(list)
    groups_rows = cur.execute(
        "SELECT group_name, category_type, sort_order FROM groups ORDER BY sort_order, group_name"
    ).fetchall()
    items_rows = cur.execute(
        "SELECT group_name, stock_code, sort_order FROM group_items ORDER BY group_name, sort_order"
    ).fetchall()
    conn.close()

    items_by_group = defaultdict(list)
    for gname, scode, _ in items_rows:
        gname_s = str(gname).strip()
        scode_s = str(scode).strip()
        items_by_group[gname_s].append(scode_s)

    groups_out = []
    for gname, ctype, _ in groups_rows:
        gname_s = str(gname).strip()
        display_name = gname_s.lstrip("? ").strip() or gname_s
        codes = items_by_group.get(gname_s, [])
        # 去重且保留順序
        seen = set()
        unique_codes = []
        for c in codes:
            if c not in seen and c in stocks_map:
                seen.add(c)
                unique_codes.append(c)
                stock_groups_index[c].append(display_name)
        if not unique_codes:
            continue
        groups_out.append({
            "name": display_name,
            "type": str(ctype or "custom").strip(),
            "count": len(unique_codes),
            "codes": unique_codes,
        })

    # 組裝個股陣列 (使用精簡格式減少檔案體積)
    stocks_out = []
    for code_s, info in sorted(stocks_map.items()):
        entry = {
            "c": code_s,
            "n": info["name"],
            "m": info["market"],
            "i": info["industry"],
            "g": stock_groups_index.get(code_s, []),
        }
        if inst_latest_map and code_s in inst_latest_map:
            inst = inst_latest_map[code_s]
            entry["fb"] = inst.get("foreign_buy", 0)
            entry["tb"] = inst.get("trust_buy", 0)
            entry["db"] = inst.get("dealer_buy", 0)
            entry["tot"] = inst.get("total_buy", 0)
        stocks_out.append(entry)

    payload = {
        "updated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "total_stocks": len(stocks_out),
        "total_groups": len(groups_out),
        "groups": groups_out,
        "stocks": stocks_out,
    }

    DOCS_DATA_DIR.mkdir(parents=True, exist_ok=True)
    out_path = DOCS_DATA_DIR / "groups.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    size_kb = out_path.stat().st_size / 1024
    print(f"[groups] 已輸出 {out_path.relative_to(ROOT)} ({len(groups_out)} 族群 / {len(stocks_out)} 檔, {size_kb:.1f} KB)")
    return payload


# ─────────────────────────── 2. 三大法人籌碼快取與排行 ──────────────────────────────

def load_history_cache() -> dict[str, list[dict]]:
    """讀取 data_cache/twse_history.json.gz；格式：{ 'YYYYMMDD': [ {id, n, f, t, d, tot, md, mb, sd, sb}, ... ] }"""
    if HISTORY_GZ.exists():
        try:
            with gzip.open(HISTORY_GZ, "rt", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception as e:
            print(f"[history] 讀取快取失敗: {e}")

    # 若無快取，嘗試從本地 backend/twse.db 匯入
    if BACKEND_DB.exists():
        print("[history] 從本地 backend/twse.db 初始化籌碼快取...")
        return import_history_from_sqlite()
    return {}


def import_history_from_sqlite() -> dict[str, list[dict]]:
    conn = sqlite3.connect(BACKEND_DB)
    cur = conn.cursor()
    dates = [
        r[0] for r in cur.execute(
            "SELECT DISTINCT date FROM institutional_daily_buy ORDER BY date DESC LIMIT ?",
            (MAX_HISTORY_DAYS,),
        ).fetchall()
    ]
    history = {}
    for d in dates:
        d_key = str(d).replace("-", "")
        rows = cur.execute(
            """
            SELECT stock_id, stock_name, foreign_buy, trust_buy, dealer_buy, total_buy,
                   margin_diff, margin_balance, short_diff, short_balance
            FROM institutional_daily_buy
            WHERE date = ?
            """,
            (d,),
        ).fetchall()
        items = []
        for r in rows:
            sid = str(r[0]).strip()
            # 僅保留一般 4~6 碼標的，避免權證膨脹快取檔案
            if not STOCK_CODE_RE.match(sid):
                continue
            items.append({
                "id": sid,
                "n": str(r[1]).strip(),
                "f": int(r[2] or 0),
                "t": int(r[3] or 0),
                "d": int(r[4] or 0),
                "tot": int(r[5] or 0),
                "md": int(r[6] or 0),
                "mb": int(r[7] or 0),
                "sd": int(r[8] or 0),
                "sb": int(r[9] or 0),
            })
        history[d_key] = items
    conn.close()
    save_history_cache(history)
    return history


def save_history_cache(history: dict[str, list[dict]]):
    # 僅保留最新 MAX_HISTORY_DAYS 個交易日
    sorted_dates = sorted(history.keys(), reverse=True)[:MAX_HISTORY_DAYS]
    trimmed = {d: history[d] for d in sorted_dates}
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with gzip.open(HISTORY_GZ, "wt", encoding="utf-8") as f:
        json.dump(trimmed, f, ensure_ascii=False, separators=(",", ":"))
    size_kb = HISTORY_GZ.stat().st_size / 1024
    print(f"[history] 已儲存 {HISTORY_GZ.relative_to(ROOT)} ({len(trimmed)} 交易日, {size_kb:.1f} KB)")


def fetch_twse_t86_and_margin(date_str: str) -> list[dict]:
    """抓取指定日期的 TWSE 三大法人 (T86) 與融資融券 (MI_MARGN)"""
    if requests is None:
        return []
    url_t86 = f"https://www.twse.com.tw/fund/T86?response=json&selectType=ALL&date={date_str}"
    try:
        r = requests.get(url_t86, headers=HEADERS, timeout=15)
        data = r.json()
        if data.get("stat") != "OK":
            return []
        fields = data.get("fields", [])
        rows = data.get("data", [])
        col_id = fields.index("證券代號")
        col_name = fields.index("證券名稱")
        col_foreign = fields.index("外陸資買賣超股數(不含外資自營商)")
        col_trust = fields.index("投信買賣超股數")
        col_dealer = fields.index("自營商買賣超股數")
        col_total = fields.index("三大法人買賣超股數")
    except Exception as e:
        print(f"[TWSE T86] {date_str} 失敗: {e}")
        return []

    margin_map = {}
    try:
        url_m = f"https://www.twse.com.tw/exchangeReport/MI_MARGN?response=json&selectType=ALL&date={date_str}"
        rm = requests.get(url_m, headers=HEADERS, timeout=15)
        dm = rm.json()
        if dm.get("stat") == "OK":
            tables = dm.get("tables", [])
            if len(tables) >= 2:
                for row in tables[1].get("data", []):
                    if len(row) < 13:
                        continue
                    sid = str(row[0]).strip()
                    margin_map[sid] = {
                        "md": clean_int(row[6]) - clean_int(row[5]),
                        "mb": clean_int(row[6]),
                        "sd": clean_int(row[12]) - clean_int(row[11]),
                        "sb": clean_int(row[12]),
                    }
    except Exception as e:
        print(f"[TWSE MARGIN] {date_str} 失敗: {e}")

    items = []
    for row in rows:
        if len(row) <= max(col_id, col_name, col_foreign, col_trust, col_dealer, col_total):
            continue
        sid = str(row[col_id]).strip()
        if not STOCK_CODE_RE.match(sid):
            continue
        m = margin_map.get(sid, {})
        items.append({
            "id": sid,
            "n": str(row[col_name]).strip(),
            "f": clean_int(row[col_foreign]) // 1000,
            "t": clean_int(row[col_trust]) // 1000,
            "d": clean_int(row[col_dealer]) // 1000,
            "tot": clean_int(row[col_total]) // 1000,
            "md": m.get("md", 0),
            "mb": m.get("mb", 0),
            "sd": m.get("sd", 0),
            "sb": m.get("sb", 0),
        })
    return items


def update_history_live(history: dict[str, list[dict]], days_to_check: int = 15) -> dict[str, list[dict]]:
    """增量補齊近期的 TWSE 交易日資料"""
    if requests is None:
        print("[history] 缺少 requests 套件，略過線上更新。")
        return history

    # 依台北時間判斷日期
    tw_now = datetime.datetime.utcnow() + datetime.timedelta(hours=8)
    d = tw_now.date()
    if tw_now.hour < 15 or (tw_now.hour == 15 and tw_now.minute < 15):
        d -= datetime.timedelta(days=1)

    checked = 0
    fetched = 0
    # 若快取為空則最多抓 10 天；若已有快取則只補最近缺漏的交易日
    target_new = 10 if not history else 5
    latest_cached = max(history.keys()) if history else ""

    while checked < days_to_check and fetched < target_new:
        if d.weekday() < 5:
            ds = d.strftime("%Y%m%d")
            if ds in history:
                if ds <= latest_cached and checked > 2:
                    break
            else:
                print(f"[history] 嘗試抓取 {ds} TWSE 籌碼資料...")
                items = fetch_twse_t86_and_margin(ds)
                if items:
                    history[ds] = items
                    fetched += 1
                    print(f"[history]   ✓ {ds} 成功取得 {len(items)} 檔")
                else:
                    print(f"[history]   - {ds} 無資料（休市或尚未公布）")
                time.sleep(1.2)
        d -= datetime.timedelta(days=1)
        checked += 1

    if fetched > 0:
        save_history_cache(history)
    return history


def compute_rankings(history: dict[str, list[dict]], categories: dict[str, str]) -> tuple[dict, dict[str, dict]]:
    """計算 1/3/5/10 日合買/同賣排行榜，並回傳 (rankings_payload, latest_inst_map)"""
    sorted_dates = sorted(history.keys(), reverse=True)
    if not sorted_dates:
        return {"date": None, "dates": [], "rankings": {}}, {}

    latest_date = sorted_dates[0]
    latest_inst_map = {
        item["id"]: {
            "foreign_buy": item["f"],
            "trust_buy": item["t"],
            "dealer_buy": item["d"],
            "total_buy": item["tot"],
        }
        for item in history[latest_date]
    }

    rankings_out = {}
    for period in PERIODS:
        valid_dates = sorted_dates[:period]
        agg = {}
        for d in valid_dates:
            for item in history[d]:
                sid = item["id"]
                if sid not in agg:
                    agg[sid] = {
                        "stock_id": sid,
                        "stock_name": item["n"],
                        "category": categories.get(sid, "未分類"),
                        "foreign_buy": 0,
                        "trust_buy": 0,
                        "dealer_buy": 0,
                        "total_buy": 0,
                        "margin_diff": 0,
                        "short_diff": 0,
                        "margin_balance": 0,
                        "short_balance": 0,
                    }
                rec = agg[sid]
                rec["foreign_buy"] += item["f"]
                rec["trust_buy"] += item["t"]
                rec["dealer_buy"] += item["d"]
                rec["total_buy"] += item["tot"]
                rec["margin_diff"] += item["md"]
                rec["short_diff"] += item["sd"]
                # 以最新日期 (第一筆遇到) 的餘額為準，若為 0 則保留較大值
                if item["mb"] > 0 and rec["margin_balance"] == 0:
                    rec["margin_balance"] = item["mb"]
                if item["sb"] > 0 and rec["short_balance"] == 0:
                    rec["short_balance"] = item["sb"]

        buy_list = [
            r for r in agg.values()
            if r["foreign_buy"] > 0 and r["trust_buy"] > 0 and r["dealer_buy"] > 0 and r["total_buy"] >= MIN_TOTAL_BUY
        ]
        buy_list.sort(key=lambda x: x["total_buy"], reverse=True)

        sell_list = [
            r for r in agg.values()
            if r["foreign_buy"] < 0 and r["trust_buy"] < 0 and r["dealer_buy"] < 0 and r["total_buy"] <= -MIN_TOTAL_BUY
        ]
        sell_list.sort(key=lambda x: x["total_buy"])

        rankings_out[str(period)] = {
            "buy": buy_list[:RANK_TOP_N],
            "sell": sell_list[:RANK_TOP_N],
            "buy_total": len(buy_list),
            "sell_total": len(sell_list),
            "dates_used": valid_dates,
        }

    payload = {
        "date": latest_date,
        "updated_at": (datetime.datetime.utcnow() + datetime.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M"),
        "available_dates": sorted_dates[:MAX_HISTORY_DAYS],
        "rankings": rankings_out,
    }
    DOCS_DATA_DIR.mkdir(parents=True, exist_ok=True)
    out_path = DOCS_DATA_DIR / "rankings.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    size_kb = out_path.stat().st_size / 1024
    print(f"[rankings] 已輸出 {out_path.relative_to(ROOT)} (基準日 {latest_date}, {size_kb:.1f} KB)")
    return payload, latest_inst_map


# ─────────────────────────── 3. 高周轉率 & 量能暴增計算 ──────────────────────────────

def get_latest_trading_date_live() -> tuple[str, str, str]:
    tw_now = datetime.datetime.utcnow() + datetime.timedelta(hours=8)
    d = tw_now.date()
    if tw_now.hour < 15 or (tw_now.hour == 15 and tw_now.minute < 30):
        d -= datetime.timedelta(days=1)
    for _ in range(12):
        if d.weekday() < 5:
            ds = d.strftime("%Y%m%d")
            try:
                r = requests.get(
                    f"https://www.twse.com.tw/exchangeReport/MI_INDEX?response=json&type=ALL&date={ds}",
                    headers=HEADERS,
                    timeout=8,
                )
                if r.json().get("stat") == "OK":
                    return ds, d.strftime("%Y/%m/%d"), f"{d.year - 1911}/{d.strftime('%m/%d')}"
            except Exception:
                pass
        d -= datetime.timedelta(days=1)
    return d.strftime("%Y%m%d"), d.strftime("%Y/%m/%d"), f"{d.year - 1911}/{d.strftime('%m/%d')}"


def fetch_shares_outstanding() -> dict[str, int]:
    shares_map = {}
    try:
        r = requests.get("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", headers=HEADERS, timeout=12)
        for item in r.json():
            sid = str(item.get("公司代號", "")).strip()
            raw = None
            for k in item.keys():
                if "已發行普通股數" in k or "發行股數" in k:
                    raw = item[k]
                    break
            if not raw:
                cap = item.get("實收資本額(元)")
                if cap:
                    shares_map[sid] = (clean_int(cap) // 10) // 1000
                    continue
            if sid and raw:
                s_lots = clean_int(raw) // 1000
                if s_lots > 0:
                    shares_map[sid] = s_lots
    except Exception as e:
        print(f"[turnover] TWSE 發行股數抓取失敗: {e}")

    try:
        r = requests.get("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O", headers=HEADERS, timeout=12)
        for item in r.json():
            sid = str(item.get("SecuritiesCompanyCode", "")).strip()
            raw = item.get("IssueShares")
            if not raw:
                cap = item.get("Paidin.Capital.NTDollars")
                if cap:
                    shares_map[sid] = (clean_int(cap) // 10) // 1000
                    continue
            if sid and raw:
                s_lots = clean_int(raw) // 1000
                if s_lots > 0:
                    shares_map[sid] = s_lots
    except Exception as e:
        print(f"[turnover] TPEx 發行股數抓取失敗: {e}")
    return shares_map


def fetch_twse_market(date_str: str) -> list[dict]:
    try:
        r = requests.get(
            f"https://www.twse.com.tw/exchangeReport/MI_INDEX?response=json&type=ALL&date={date_str}",
            headers=HEADERS,
            timeout=15,
        )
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
            if not (len(sid) in (4, 5) and sid.isdigit()):
                continue
            vol_lots = clean_int(r_item[2]) // 1000
            close_val = clean_float(r_item[8])
            chg_html = str(r_item[9])
            # r_item[10] 是「漲跌價差」(元)，需換算回昨收才能計算真正的漲跌幅 (%)
            chg_diff = abs(clean_float(r_item[10]))
            sign_text = re.sub(r"<[^>]+>", "", chg_html).strip()
            if "color:green" in chg_html or sign_text == "-":
                chg_diff = -chg_diff
            elif "color:red" in chg_html or sign_text == "+":
                chg_diff = chg_diff
            else:
                chg_diff = 0.0
            prev_close = close_val - chg_diff
            chg_pct = (chg_diff / prev_close * 100) if prev_close > 0 else 0.0
            if close_val > 0 and vol_lots > 0:
                stocks.append({
                    "stock_id": sid,
                    "stock_name": str(r_item[1]).strip(),
                    "market": "上市",
                    "close": close_val,
                    "change_pct": round(chg_pct, 2),
                    "volume": vol_lots,
                })
        return stocks
    except Exception as e:
        print(f"[turnover] TWSE 行情抓取失敗: {e}")
        return []


def fetch_tpex_market(date_slash: str) -> list[dict]:
    url = (
        "https://www.tpex.org.tw/web/stock/aftertrading/"
        f"otc_quotes_no1430/stk_wn1430_result.php?l=zh-tw&d={date_slash}&se=EW&o=json"
    )
    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
        data = r.json()
        tables = data.get("tables", [])
        if not tables:
            return []
        stocks = []
        for r_item in tables[0].get("data", []):
            if len(r_item) < 9:
                continue
            sid = str(r_item[0]).strip()
            if not (len(sid) in (4, 5) and sid.isdigit()):
                continue
            close_val = clean_float(r_item[2])
            chg_str = str(r_item[3]).replace(",", "").strip()
            vol_lots = clean_int(r_item[7]) // 1000
            try:
                chg_val = float(chg_str.lstrip("+"))
                prev_close = close_val - chg_val
                chg_pct = (chg_val / prev_close * 100) if prev_close > 0 else 0.0
            except ValueError:
                chg_pct = 0.0
            if close_val > 0 and vol_lots > 0:
                stocks.append({
                    "stock_id": sid,
                    "stock_name": str(r_item[1]).strip(),
                    "market": "上櫃",
                    "close": close_val,
                    "change_pct": round(chg_pct, 2),
                    "volume": vol_lots,
                })
        return stocks
    except Exception as e:
        print(f"[turnover] TPEx 行情抓取失敗: {e}")
        return []


def fetch_inst_cobuy_both(date_str: str, roc_date: str) -> dict[str, int]:
    co_buy_map = {}
    try:
        r = requests.get(
            f"https://www.twse.com.tw/fund/T86?response=json&selectType=ALL&date={date_str}",
            headers=HEADERS,
            timeout=15,
        )
        data = r.json()
        if data.get("stat") == "OK":
            fields = data.get("fields", [])
            col_id = fields.index("證券代號")
            col_f = fields.index("外陸資買賣超股數(不含外資自營商)")
            col_t = fields.index("投信買賣超股數")
            col_d = fields.index("自營商買賣超股數")
            col_tot = fields.index("三大法人買賣超股數")
            for row in data.get("data", []):
                sid = str(row[col_id]).strip()
                f_b = clean_int(row[col_f])
                t_b = clean_int(row[col_t])
                d_b = clean_int(row[col_d])
                tot_b = clean_int(row[col_tot]) // 1000
                if f_b > 0 and t_b > 0 and d_b > 0 and tot_b >= MIN_INST_BUY:
                    co_buy_map[sid] = tot_b
    except Exception as e:
        print(f"[turnover] TWSE 法人合買失敗: {e}")

    try:
        url_tpex = (
            "https://www.tpex.org.tw/web/stock/3insti/daily_trade/"
            f"3itrade_hedge_result.php?l=zh-tw&d={roc_date}&se=EW&t=D&o=json"
        )
        r = requests.get(url_tpex, headers=HEADERS, timeout=15)
        data = r.json()
        tables = data.get("tables", [])
        if tables:
            for row in tables[0].get("data", []):
                if len(row) < 24:
                    continue
                sid = str(row[0]).strip()
                f_b = clean_int(row[10])
                t_b = clean_int(row[13])
                d_b = clean_int(row[22])
                tot_b = clean_int(row[23]) // 1000
                if f_b > 0 and t_b > 0 and d_b > 0 and tot_b >= MIN_INST_BUY:
                    co_buy_map[sid] = tot_b
    except Exception as e:
        print(f"[turnover] TPEx 法人合買失敗: {e}")
    return co_buy_map


def fetch_stock_yf_vols(sid: str, market: str) -> dict:
    suffix = ".TW" if market == "上市" else ".TWO"
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sid}{suffix}?range=3mo&interval=1d"
    res = {"avg_5d": 0.0, "10日": 0.0, "15日": 0.0, "20日": 0.0, "60日": 0.0}
    try:
        r = requests.get(url, headers=HEADERS, timeout=6)
        chart = r.json()["chart"]["result"][0]
        raw_vols = chart["indicators"]["quote"][0].get("volume", [])
        vols_lots = [v / 1000 for v in raw_vols if v is not None and v > 0]
        if len(vols_lots) < 2:
            return res
        hist = vols_lots[:-1]
        if len(hist) >= 5:
            res["avg_5d"] = round(sum(hist[-5:]) / 5, 1)
        elif hist:
            res["avg_5d"] = round(sum(hist) / len(hist), 1)
        for label, days in MULTI_PERIODS:
            window = hist[-days:] if len(hist) >= days else hist
            if window:
                res[label] = round(sum(window) / len(window), 1)
    except Exception:
        pass
    return res


def build_turnover_live(categories: dict[str, str]) -> dict:
    """抓取最新上市櫃行情、發行股數、法人合買與 Yahoo 均量，產出 docs/data/turnover.json"""
    if requests is None:
        print("[turnover] 缺少 requests 套件，略過。")
        return {}

    date_str, date_slash, roc_date = get_latest_trading_date_live()
    print(f"[turnover] 基準交易日：{date_slash} ({roc_date})")

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        f_sh = ex.submit(fetch_shares_outstanding)
        f_tw = ex.submit(fetch_twse_market, date_str)
        f_tp = ex.submit(fetch_tpex_market, date_slash)
        f_in = ex.submit(fetch_inst_cobuy_both, date_str, roc_date)
        shares_map = f_sh.result()
        twse_stocks = f_tw.result()
        tpex_stocks = f_tp.result()
        co_buy_map = f_in.result()

    all_stocks = twse_stocks + tpex_stocks
    print(f"[turnover] 取得上市 {len(twse_stocks)} / 上櫃 {len(tpex_stocks)} 檔，發行股數 {len(shares_map)} 檔，法人合買 {len(co_buy_map)} 檔")

    if not all_stocks:
        print("[turnover] 未取得市場行情，保留現有檔案（若有）。")
        return {}

    # 1. 高周轉率
    turnover_results = []
    for s in all_stocks:
        sid = s["stock_id"]
        sh = shares_map.get(sid, 0)
        if sh > 0 and s["volume"] > 0:
            to_pct = round((s["volume"] / sh) * 100, 2)
            if to_pct >= MIN_TURNOVER_PCT:
                item = dict(s)
                item["category"] = categories.get(sid, "未分類")
                item["turnover_pct"] = to_pct
                item["shares_lots"] = sh
                turnover_results.append(item)
    turnover_results.sort(key=lambda x: x["turnover_pct"], reverse=True)
    top_turnover = turnover_results[:TURNOVER_TOP_N]

    # 2. 合併候選池：高周轉率前 40 + 成交量前 100
    cand_map = {s["stock_id"]: s for s in top_turnover[:MAX_CANDIDATES // 2]}
    vol_sorted = sorted(all_stocks, key=lambda x: x["volume"], reverse=True)
    for s in vol_sorted[:MULTI_PERIOD_CANDIDATES]:
        cand_map.setdefault(s["stock_id"], s)

    print(f"[turnover] 平行查詢 {len(cand_map)} 檔候選股歷史均量...")
    yf_cache = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        fut_map = {ex.submit(fetch_stock_yf_vols, s["stock_id"], s["market"]): s["stock_id"] for s in cand_map.values()}
        for fut in concurrent.futures.as_completed(fut_map):
            sid = fut_map[fut]
            try:
                yf_cache[sid] = fut.result()
            except Exception:
                pass

    # 2a. 成交量暴增 (5日)
    vol_surge = []
    for sid, s in cand_map.items():
        yf = yf_cache.get(sid)
        if not yf or yf["avg_5d"] <= 0:
            continue
        multiple = round(s["volume"] / yf["avg_5d"], 1)
        if multiple >= MIN_VOL_MULTIPLE:
            sh = shares_map.get(sid, 0)
            vol_surge.append({
                **s,
                "category": categories.get(sid, "未分類"),
                "avg_5d_vol": round(yf["avg_5d"]),
                "vol_multiple": multiple,
                "turnover_pct": round((s["volume"] / sh) * 100, 2) if sh > 0 else None,
            })
    vol_surge.sort(key=lambda x: x["vol_multiple"], reverse=True)
    top_vol_surge = vol_surge[:TURNOVER_TOP_N]

    # 3. 法人合買 ∩ (高周轉 OR 量暴增)
    to_ids = {s["stock_id"] for s in top_turnover}
    vs_ids = {s["stock_id"] for s in top_vol_surge}
    combined_src = {s["stock_id"]: s for s in top_turnover}
    for s in top_vol_surge:
        if s["stock_id"] in combined_src:
            combined_src[s["stock_id"]] = {**combined_src[s["stock_id"]], **s}
        else:
            combined_src[s["stock_id"]] = s

    inst_combined = []
    for sid, buy_lots in co_buy_map.items():
        if sid in combined_src:
            base = dict(combined_src[sid])
            sh = shares_map.get(sid, 0)
            inst_combined.append({
                **base,
                "category": categories.get(sid, "未分類"),
                "inst_total_buy": buy_lots,
                "in_turnover": sid in to_ids,
                "in_vol_surge": sid in vs_ids,
                "turnover_pct": base.get("turnover_pct") if base.get("turnover_pct") is not None else (
                    round((base["volume"] / sh) * 100, 2) if sh > 0 else None
                ),
            })
    inst_combined.sort(key=lambda x: x["inst_total_buy"], reverse=True)

    # 4. 多周期量增比較 (10/15/20/60日)
    multi_period = []
    for s in vol_sorted[:MULTI_PERIOD_CANDIDATES]:
        sid = s["stock_id"]
        yf = yf_cache.get(sid)
        if not yf:
            continue
        multiples = {}
        any_hit = False
        max_m = 0.0
        for label, _ in MULTI_PERIODS:
            avg_v = yf.get(label, 0.0)
            if avg_v > 0:
                m = round(s["volume"] / avg_v, 1)
                multiples[label] = m
                if m > max_m:
                    max_m = m
                if m >= MIN_ANY_PERIOD_MULTIPLE:
                    any_hit = True
            else:
                multiples[label] = None
        if any_hit:
            sh = shares_map.get(sid, 0)
            multi_period.append({
                **s,
                "category": categories.get(sid, "未分類"),
                "turnover_pct": round((s["volume"] / sh) * 100, 2) if sh > 0 else None,
                "m10": multiples["10日"],
                "m15": multiples["15日"],
                "m20": multiples["20日"],
                "m60": multiples["60日"],
                "max_m": max_m,
            })
    multi_period.sort(key=lambda x: x["max_m"], reverse=True)

    payload = {
        "date": date_str,
        "date_display": date_slash,
        "updated_at": (datetime.datetime.utcnow() + datetime.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M"),
        "market_count": len(all_stocks),
        "twse_count": len(twse_stocks),
        "tpex_count": len(tpex_stocks),
        "status": "ok",
        "turnover": top_turnover,
        "vol_surge": top_vol_surge,
        "inst_combined": inst_combined[:TURNOVER_TOP_N],
        "multi_period": multi_period[:TURNOVER_TOP_N],
    }

    DOCS_DATA_DIR.mkdir(parents=True, exist_ok=True)
    out_path = DOCS_DATA_DIR / "turnover.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    size_kb = out_path.stat().st_size / 1024
    print(
        f"[turnover] 已輸出 {out_path.relative_to(ROOT)} "
        f"(高周轉 {len(top_turnover)} / 量暴增 {len(top_vol_surge)} / 法人強勢 {len(inst_combined)} / 多周期 {len(multi_period)}, {size_kb:.1f} KB)"
    )
    return payload


def ensure_turnover_placeholder():
    """若 turnover.json 尚未存在，產生空結構避免前端 404"""
    out_path = DOCS_DATA_DIR / "turnover.json"
    if not out_path.exists():
        DOCS_DATA_DIR.mkdir(parents=True, exist_ok=True)
        payload = {
            "date": None,
            "date_display": "尚未抓取",
            "updated_at": (datetime.datetime.utcnow() + datetime.timedelta(hours=8)).strftime("%Y-%m-%d %H:%M"),
            "market_count": 0,
            "twse_count": 0,
            "tpex_count": 0,
            "status": "pending",
            "turnover": [],
            "vol_surge": [],
            "inst_combined": [],
            "multi_period": [],
        }
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        print(f"[turnover] 已建立佔位檔 {out_path.relative_to(ROOT)}")


def main():
    parser = argparse.ArgumentParser(description="台股戰情室靜態資料建置與更新腳本")
    parser.add_argument("--from-local", action="store_true", help="僅從本地資料庫匯出籌碼與族群資料")
    parser.add_argument("--update-live", action="store_true", help="連線更新籌碼與高周轉率資料")
    parser.add_argument("--update-turnover", action="store_true", help="僅連線更新高周轉率與量能暴增資料")
    args = parser.parse_args()

    categories = load_categories()
    history = load_history_cache()

    if args.update_live:
        history = update_history_live(history)

    _, latest_inst_map = compute_rankings(history, categories)
    export_groups(categories, latest_inst_map)

    if args.update_live or args.update_turnover:
        try:
            res = build_turnover_live(categories)
            if not res:
                ensure_turnover_placeholder()
        except Exception as e:
            print(f"[turnover] 更新失敗: {e}")
            ensure_turnover_placeholder()
    else:
        ensure_turnover_placeholder()


if __name__ == "__main__":
    main()

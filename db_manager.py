"""
台股全市場族群資料庫管理模組 (SQLite & 自訂分類引擎)
資料庫檔案: stock_database.db
功能：
  1. 儲存全市場上市櫃股票基本資料 (代碼、名稱、市場 tse/otc、官方產業別)
  2. 支援使用者自由建立、編輯、刪除分類族群 (概念題材、官方產業、個人自選)
  3. 支援股票與族群關聯管理 (加入、移除、自訂排序)
  4. 支援全市場股票快速模糊搜尋 (代碼、名稱、產業)
  5. 支援 CSV 匯入與匯出 (相容 Excel 外部編輯)
  6. 支援一鍵自官方更新全市場 2000+ 檔股票清單
"""

import sqlite3
import os
import csv
import json
import requests
from bs4 import BeautifulSoup

DB_PATH = "stock_database.db"
HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}


class StockDatabaseManager:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        self._init_db()
        # 若資料庫中沒有股票，則自動載入全市場預設資料
        if self.get_total_stock_count() == 0:
            self.init_default_data()
        self.normalize_group_sort_orders()

    def _get_conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_db(self):
        with self._get_conn() as conn:
            c = conn.cursor()
            # 1. 全市場股票檔
            c.execute("""
            CREATE TABLE IF NOT EXISTS stocks (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                market TEXT NOT NULL,
                industry TEXT
            )
            """)

            # 2. 族群分類主檔
            c.execute("""
            CREATE TABLE IF NOT EXISTS groups (
                group_name TEXT PRIMARY KEY,
                category_type TEXT DEFAULT 'concept',
                sort_order INTEGER DEFAULT 0
            )
            """)

            # 3. 族群明細成分股
            c.execute("""
            CREATE TABLE IF NOT EXISTS group_items (
                group_name TEXT,
                stock_code TEXT,
                sort_order INTEGER DEFAULT 0,
                PRIMARY KEY (group_name, stock_code),
                FOREIGN KEY (group_name) REFERENCES groups(group_name) ON DELETE CASCADE,
                FOREIGN KEY (stock_code) REFERENCES stocks(code) ON DELETE CASCADE
            )
            """)
            conn.commit()

    def get_total_stock_count(self):
        with self._get_conn() as conn:
            c = conn.cursor()
            c.execute("SELECT COUNT(*) FROM stocks")
            return c.fetchone()[0]

    # ────────────────────── 全市場股票同步 ──────────────────────
    def sync_all_market_stocks(self):
        """
        從 TWSE 與 TPEx 官方網站爬取完整上市與上櫃股票代號、簡稱與官方產業別
        """
        stocks_to_insert = []

        # 1. TWSE 上市證券
        try:
            url_twse = 'https://isin.twse.com.tw/isin/C_public.jsp?strMode=2'
            r = requests.get(url_twse, headers=HEADERS, timeout=12)
            text = r.content.decode('cp950', errors='ignore')
            soup = BeautifulSoup(text, 'html.parser')
            for row in soup.find_all('tr'):
                tds = row.find_all('td')
                if len(tds) >= 5:
                    txt = tds[0].text.strip()
                    parts = txt.split('\u3000')
                    if len(parts) == 2 and len(parts[0]) == 4 and parts[0].isdigit():
                        code, name = parts[0], parts[1].strip()
                        industry = tds[4].text.strip()
                        stocks_to_insert.append((code, name, 'tse', industry))
        except Exception as e:
            print(f"Error syncing TWSE: {e}")

        # 2. TPEx 上櫃證券
        try:
            url_tpex = 'https://isin.twse.com.tw/isin/C_public.jsp?strMode=4'
            r2 = requests.get(url_tpex, headers=HEADERS, timeout=12)
            text2 = r2.content.decode('cp950', errors='ignore')
            soup2 = BeautifulSoup(text2, 'html.parser')
            for row in soup2.find_all('tr'):
                tds = row.find_all('td')
                if len(tds) >= 5:
                    txt = tds[0].text.strip()
                    parts = txt.split('\u3000')
                    if len(parts) == 2 and len(parts[0]) == 4 and parts[0].isdigit():
                        code, name = parts[0], parts[1].strip()
                        industry = tds[4].text.strip()
                        stocks_to_insert.append((code, name, 'otc', industry))
        except Exception as e:
            print(f"Error syncing TPEx: {e}")

        if stocks_to_insert:
            with self._get_conn() as conn:
                c = conn.cursor()
                c.executemany("""
                INSERT OR REPLACE INTO stocks (code, name, market, industry)
                VALUES (?, ?, ?, ?)
                """, stocks_to_insert)
                conn.commit()
            return len(stocks_to_insert)
        return 0

    # ────────────────────── 預設資料初始化 ──────────────────────
    def init_default_data(self):
        """
        初始化全市場股票庫，並建立預設的概念族群與官方產業族群
        """
        # 1. 同步全市場股票
        cnt = self.sync_all_market_stocks()
        if cnt == 0:
            # 備援寫入常用核心股票
            fallback_stocks = [
                ("2330", "台積電", "tse", "半導體業"),
                ("2317", "鴻海", "tse", "其他電子業"),
                ("2454", "聯發科", "tse", "半導體業"),
                ("2382", "廣達", "tse", "電腦及週邊設備業"),
                ("3231", "緯創", "tse", "電腦及週邊設備業"),
                ("3008", "大立光", "tse", "光電業"),
                ("2603", "長榮", "tse", "航運業"),
                ("6274", "台燿", "otc", "電子零組件業"),
                ("3105", "穩懋", "otc", "半導體業"),
                ("8039", "台虹", "tse", "電子零組件業"),
                ("4958", "臻鼎-KY", "tse", "電子零組件業")
            ]
            with self._get_conn() as conn:
                conn.executemany("INSERT OR REPLACE INTO stocks VALUES (?, ?, ?, ?)", fallback_stocks)
                conn.commit()

        # 2. 匯入精選熱門概念題材族群 (包含用戶截圖指定族群)
        concept_groups = {
            "軟板指標": ["4958", "5321", "8039", "3254", "6269", "2402", "6153", "3321", "4939", "3390", "3645"],
            "連接器": ["3605", "2317", "8103", "2392", "3665", "2328", "6290", "5457", "6205", "3653", "6126", "3710", "2483", "3023", "6279", "3003", "3689", "3338"],
            "CCL 銅箔基板": ["8039", "6274", "8358", "1303", "5213", "5672", "4939", "1717", "3354", "2383"],
            "PCB 產業": ["2316", "3189", "5464", "6156", "2476", "6552", "5469", "3037", "3275", "2368", "4927", "2355", "6210", "5439", "6155", "6278", "8213", "2313"],
            "PCB 設備": ["4542", "3167", "6727", "3030", "3498", "6650", "4577", "3455", "6438", "2467", "3563"],
            "PA 砷化鎵": ["5222", "2455", "3105", "8086", "4971", "4991", "3081"],
            "分離式元件二極體": ["6573", "8255", "5425", "2481", "3675", "2434", "3317", "2302", "5435", "5299", "8261"],
            "LED 概念": ["6706", "8111", "6226", "4956", "2426", "6168", "3031", "6222", "3437", "2486", "6164", "3714", "2393", "4972", "3516", "3339", "5230"],
            "IC 設計": ["2454", "3006", "8299", "6485", "3529", "8054", "3034", "2379", "3443", "3661", "3035", "6533"],
            "記憶體與儲存": ["8277", "2337", "3135", "3260", "4967", "8271", "5289", "2451", "8088", "4973"],
            "AI 伺服器與散熱": ["2382", "3231", "6669", "2376", "2356", "3017", "3324", "2421", "2308", "8996"],
            "半導體晶圓設備": ["2330", "2303", "5347", "6770", "3711", "6488", "3583", "3131", "6187"],
            "航運與傳產重電": ["2603", "2609", "2615", "2618", "2610", "1519", "1513", "1504", "1503", "1609"],
            "⭐ 自選觀察股": ["2330", "2317", "2454", "2382", "3008", "2603"]
        }

        with self._get_conn() as conn:
            c = conn.cursor()
            order = 0
            for g_name, codes in concept_groups.items():
                c.execute("INSERT OR REPLACE INTO groups (group_name, category_type, sort_order) VALUES (?, 'concept', ?)", (g_name, order))
                item_order = 0
                for code in codes:
                    # 確保股票存在於 stocks 表
                    c.execute("SELECT code FROM stocks WHERE code = ?", (code,))
                    if c.fetchone():
                        c.execute("INSERT OR REPLACE INTO group_items (group_name, stock_code, sort_order) VALUES (?, ?, ?)", (g_name, code, item_order))
                        item_order += 1
                order += 1

            # 3. 根據官方產業別自動建立「官方產業族群」
            c.execute("SELECT DISTINCT industry FROM stocks WHERE industry IS NOT NULL AND industry != '' AND industry != '其他'")
            industries = [row[0] for row in c.fetchall()]
            for ind in sorted(industries):
                g_title = f"🏭 {ind}"
                c.execute("INSERT OR IGNORE INTO groups (group_name, category_type, sort_order) VALUES (?, 'official', ?)", (g_title, order))
                order += 1
                # 將該產業股票批量關聯進去
                c.execute("""
                INSERT OR IGNORE INTO group_items (group_name, stock_code, sort_order)
                SELECT ?, code, 0 FROM stocks WHERE industry = ?
                """, (g_title, ind))

            conn.commit()

    # ────────────────────── 族群查詢與維護 ──────────────────────
    def normalize_group_sort_orders(self):
        """確保資料庫中所有族群都有唯一且連續遞增的 sort_order 序號 (不改變原有排列)"""
        with self._get_conn() as conn:
            c = conn.cursor()
            c.execute("SELECT group_name FROM groups ORDER BY sort_order, rowid")
            rows = c.fetchall()
            for idx, (g_name,) in enumerate(rows):
                c.execute("UPDATE groups SET sort_order = ? WHERE group_name = ?", (idx, g_name))
            conn.commit()

    def update_groups_order(self, ordered_group_names, filter_type=None):
        """
        更新族群自訂排列順序 (sort_order)。
        若指定 filter_type，則更新該分類內族群的相對順序；
        若未指定或為全部族群，則直接依 ordered_group_names 依序給予 0, 1, 2, ...
        """
        if not ordered_group_names:
            return
        with self._get_conn() as conn:
            c = conn.cursor()
            if not filter_type:
                # 取得所有不在 ordered_group_names 中的其餘族群 (防呆確保不遺漏)
                c.execute("SELECT group_name FROM groups ORDER BY sort_order, rowid")
                all_existing = [r[0] for r in c.fetchall()]
                remaining = [g for g in all_existing if g not in ordered_group_names]
                full_order = list(ordered_group_names) + remaining
                for idx, g_name in enumerate(full_order):
                    c.execute("UPDATE groups SET sort_order = ? WHERE group_name = ?", (idx, g_name))
            else:
                # 針對特定分類篩選，取該分類原本佔用的 sort_orders 重新分派給新順序
                c.execute("SELECT group_name, sort_order FROM groups WHERE category_type = ? ORDER BY sort_order, rowid", (filter_type,))
                existing_rows = c.fetchall()
                if existing_rows:
                    existing_orders = sorted([r[1] for r in existing_rows])
                    if len(set(existing_orders)) < len(existing_orders):
                        base = min(existing_orders)
                        existing_orders = [base + i for i in range(len(existing_rows))]
                    for g_name, s_order in zip(ordered_group_names, existing_orders):
                        c.execute("UPDATE groups SET sort_order = ? WHERE group_name = ?", (s_order, g_name))
            conn.commit()

    def get_all_groups(self, filter_type=None):
        """
        取得所有族群名稱清單。filter_type: 'concept', 'official', None
        """
        with self._get_conn() as conn:
            c = conn.cursor()
            if filter_type:
                c.execute("SELECT group_name, category_type FROM groups WHERE category_type = ? ORDER BY sort_order, rowid", (filter_type,))
            else:
                c.execute("SELECT group_name, category_type FROM groups ORDER BY sort_order, rowid")
            return c.fetchall()

    def get_stocks_in_group(self, group_name):
        """
        取得特定族群下的所有股票列表
        回傳: [{"code": "2330", "name": "台積電", "market": "tse", "industry": "半導體業"}, ...]
        """
        with self._get_conn() as conn:
            c = conn.cursor()
            c.execute("""
            SELECT s.code, s.name, s.market, s.industry
            FROM group_items gi
            JOIN stocks s ON gi.stock_code = s.code
            WHERE gi.group_name = ?
            ORDER BY gi.sort_order, s.code
            """, (group_name,))
            rows = c.fetchall()
            return [{"code": r[0], "name": r[1], "market": r[2], "industry": r[3]} for r in rows]

    def search_all_stocks(self, keyword="", limit=100):
        """
        全市場股票檢索 (模糊搜尋代號或名稱)
        """
        with self._get_conn() as conn:
            c = conn.cursor()
            kw = f"%{keyword.strip()}%"
            c.execute("""
            SELECT code, name, market, industry
            FROM stocks
            WHERE code LIKE ? OR name LIKE ? OR industry LIKE ?
            ORDER BY code
            LIMIT ?
            """, (kw, kw, kw, limit))
            rows = c.fetchall()
            return [{"code": r[0], "name": r[1], "market": r[2], "industry": r[3]} for r in rows]

    def create_group(self, group_name, category_type='custom'):
        group_name = group_name.strip()
        if not group_name:
            return False, "族群名稱不可為空！"
        with self._get_conn() as conn:
            c = conn.cursor()
            c.execute("SELECT 1 FROM groups WHERE group_name = ?", (group_name,))
            if c.fetchone():
                return False, f"族群【{group_name}】已存在！"
            c.execute("SELECT COALESCE(MAX(sort_order), 0) + 1 FROM groups")
            next_order = c.fetchone()[0]
            c.execute("INSERT INTO groups (group_name, category_type, sort_order) VALUES (?, ?, ?)",
                      (group_name, category_type, next_order))
            conn.commit()
            return True, "建立成功！"

    def rename_group(self, old_name, new_name):
        new_name = new_name.strip()
        if not new_name:
            return False, "新族群名稱不可為空！"
        with self._get_conn() as conn:
            c = conn.cursor()
            c.execute("SELECT 1 FROM groups WHERE group_name = ?", (new_name,))
            if c.fetchone() and new_name != old_name:
                return False, f"族群名稱【{new_name}】已存在！"
            c.execute("UPDATE groups SET group_name = ? WHERE group_name = ?", (new_name, old_name))
            c.execute("UPDATE group_items SET group_name = ? WHERE group_name = ?", (new_name, old_name))
            conn.commit()
            return True, "重新命名成功！"

    def delete_group(self, group_name):
        with self._get_conn() as conn:
            c = conn.cursor()
            c.execute("DELETE FROM groups WHERE group_name = ?", (group_name,))
            conn.commit()
            return True, "已刪除族群！"

    def add_stock_to_group(self, group_name, stock_code):
        with self._get_conn() as conn:
            c = conn.cursor()
            # 檢查股票是否存在
            c.execute("SELECT code FROM stocks WHERE code = ?", (stock_code,))
            if not c.fetchone():
                return False, f"股票代碼【{stock_code}】在全市場資料庫中不存在！"
            # 檢查是否已在該族群中
            c.execute("SELECT 1 FROM group_items WHERE group_name = ? AND stock_code = ?", (group_name, stock_code))
            if c.fetchone():
                return False, f"股票【{stock_code}】已在族群中！"
            c.execute("SELECT COALESCE(MAX(sort_order), 0) + 1 FROM group_items WHERE group_name = ?", (group_name,))
            next_order = c.fetchone()[0]
            c.execute("INSERT INTO group_items (group_name, stock_code, sort_order) VALUES (?, ?, ?)",
                      (group_name, stock_code, next_order))
            conn.commit()
            return True, "新增成功！"

    def remove_stock_from_group(self, group_name, stock_code):
        with self._get_conn() as conn:
            c = conn.cursor()
            c.execute("DELETE FROM group_items WHERE group_name = ? AND stock_code = ?", (group_name, stock_code))
            conn.commit()
            return True, "已自族群移除！"

    # ────────────────────── CSV 匯入與匯出 ──────────────────────
    def export_to_csv(self, file_path):
        """
        將所有族群與成分股匯出為 CSV 檔，方便在 Excel 中自由編輯
        格式: 族群名稱, 股票代號, 股票名稱, 市場, 官方產業
        """
        try:
            with self._get_conn() as conn, open(file_path, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f)
                writer.writerow(["族群名稱", "股票代號", "股票名稱", "市場別", "官方產業別"])
                c = conn.cursor()
                c.execute("""
                SELECT g.group_name, s.code, s.name, s.market, s.industry
                FROM groups g
                LEFT JOIN group_items gi ON g.group_name = gi.group_name
                LEFT JOIN stocks s ON gi.stock_code = s.code
                ORDER BY g.sort_order, g.rowid, gi.sort_order, s.code
                """)
                for row in c.fetchall():
                    writer.writerow(row)
            return True, "匯出成功！"
        except Exception as e:
            return False, f"匯出失敗: {e}"

    def import_from_csv(self, file_path):
        """
        從 CSV 檔匯入族群分類 (可自動新建族群並加入成分股)
        """
        try:
            imported_count = 0
            with open(file_path, 'r', encoding='utf-8-sig') as f:
                reader = csv.reader(f)
                header = next(reader, None)
                with self._get_conn() as conn:
                    c = conn.cursor()
                    for row in reader:
                        if len(row) >= 2:
                            g_name = row[0].strip()
                            s_code = row[1].strip()
                            if not g_name or not s_code:
                                continue
                            # 確保族群存在
                            c.execute("INSERT OR IGNORE INTO groups (group_name, category_type) VALUES (?, 'custom')", (g_name,))
                            # 確保股票存在，若無則補充
                            if len(row) >= 3 and row[2].strip():
                                s_name = row[2].strip()
                                s_market = row[3].strip() if len(row) >= 4 and row[3].strip() else 'tse'
                                s_ind = row[4].strip() if len(row) >= 5 else ''
                                c.execute("INSERT OR IGNORE INTO stocks (code, name, market, industry) VALUES (?, ?, ?, ?)",
                                          (s_code, s_name, s_market, s_ind))
                            c.execute("INSERT OR IGNORE INTO group_items (group_name, stock_code) VALUES (?, ?)", (g_name, s_code))
                            imported_count += 1
                    conn.commit()
            return True, f"成功匯入 {imported_count} 筆成分股設定！"
        except Exception as e:
            return False, f"匯入失敗: {e}"

    def export_to_dict(self):
        """
        將資料庫匯出為相容現有程式的 dict 結構
        """
        res = {}
        for g_name, g_type in self.get_all_groups():
            stocks = self.get_stocks_in_group(g_name)
            res[g_name] = stocks
        return res

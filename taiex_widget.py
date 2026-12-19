import tkinter as tk
from tkinter import ttk
import requests
import threading
from bs4 import BeautifulSoup
import json
import os
import csv
import matplotlib
matplotlib.use('Agg')  # Use non-interactive backend for PyInstaller
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

WATCHLIST_FILE = "watchlist.json"
INDUSTRY_FILE = "industry.csv"


def load_watchlist():
    if os.path.exists(WATCHLIST_FILE):
        try:
            with open(WATCHLIST_FILE, 'r', encoding='utf-8') as f:
                data = json.load(f)
                # 兼容舊版本的清單格式 (如果是 list，直接轉為做多清單)
                if isinstance(data, list):
                    return {"long": data, "short": []}
                return data
        except:
            pass
    return {"long": ["2330", "2317", "2454"], "short": []}


def save_watchlist(watchlist):
    try:
        with open(WATCHLIST_FILE, 'w', encoding='utf-8') as f:
            json.dump(watchlist, f, ensure_ascii=False)
    except:
        pass


def load_industry_map():
    industry_map = {}
    if os.path.exists(INDUSTRY_FILE):
        try:
            with open(INDUSTRY_FILE, newline='', encoding='utf-8') as csvfile:
                reader = csv.reader(csvfile)
                for row in reader:
                    if len(row) >= 2:
                        symbol, industry = row[0].strip(), row[1].strip()
                        industry_map[symbol] = industry
        except Exception as e:
            print(f"Error loading industry map: {e}")
    return industry_map


def fetch_all_data(watchlist):
    data = {}
    headers = {'User-Agent': 'Mozilla/5.0'}

    # 1. Fetch TAIEX
    try:
        url = 'https://query1.finance.yahoo.com/v8/finance/chart/^TWII'
        r = requests.get(url, headers=headers, timeout=5)
        twii = r.json()['chart']['result'][0]
        meta = twii['meta']
        data['taiex'] = {
            'price': meta['regularMarketPrice'],
            'change': meta['regularMarketPrice'] - meta['chartPreviousClose'],
            'change_percent': (meta['regularMarketPrice'] - meta['chartPreviousClose']) / meta['chartPreviousClose'] * 100,
            'prev_close': meta['chartPreviousClose'],
            'closes': [c for c in twii['indicators']['quote'][0].get('close', []) if c is not None]
        }
    except Exception:
        data['taiex'] = None

    # 2. Fetch TAIEX Volume
    try:
        r = requests.get('https://mis.twse.com.tw/stock/data/mis_ohlc_TSE.txt', headers=headers, timeout=5)
        twse = r.json()
        v = float(twse['infoArray'][0]['v'])
        data['taiex_volume'] = v / 100
    except:
        data['taiex_volume'] = None

    # 3. Fetch OTC
    try:
        url = 'https://query1.finance.yahoo.com/v8/finance/chart/^TWOII'
        r = requests.get(url, headers=headers, timeout=5)
        meta = r.json()['chart']['result'][0]['meta']
        data['otc'] = {
            'price': meta['regularMarketPrice'],
            'change': meta['regularMarketPrice'] - meta['chartPreviousClose'],
            'change_percent': (meta['regularMarketPrice'] - meta['chartPreviousClose']) / meta['chartPreviousClose'] * 100
        }
    except:
        data['otc'] = None

    # 4. Fetch Futures
    try:
        r = requests.get('https://tw.stock.yahoo.com/quote/WTX%26', headers=headers, timeout=5)
        soup = BeautifulSoup(r.text, 'html.parser')
        price_elem = soup.find('span', class_=lambda c: c and 'Fz(32px)' in c)
        changes = soup.find_all('span', class_=lambda c: c and 'Fz(20px)' in c)
        price = float(price_elem.text.replace(',', ''))
        change_text = changes[0].text.replace(',', '')
        is_down = 'C($c-trend-down)' in changes[0].get('class', [])
        change_val = float(change_text.replace('▼', '').replace('△', '').replace('-', '').strip())
        if is_down:
            change_val = -change_val
        change_pct_text = changes[1].text.replace('(', '').replace('%)', '').strip()
        change_pct = float(change_pct_text.replace('▼', '').replace('△', '').replace('-', '').strip())
        if is_down:
            change_pct = -change_pct
        data['futures'] = {
            'price': price,
            'change': change_val,
            'change_percent': change_pct
        }
    except Exception:
        data['futures'] = None

    # 5. Fetch Watchlist (合併做多與做空的代號一起抓取)
    data['stocks'] = {}
    all_symbols = list(set(watchlist.get('long', []) + watchlist.get('short', [])))
    if all_symbols:
        try:
            queries = []
            for sym in all_symbols:
                queries.append(f"tse_{sym}.tw")
                queries.append(f"otc_{sym}.tw")
            chunk_size = 60
            for i in range(0, len(queries), chunk_size):
                chunk = queries[i:i+chunk_size]
                ex_ch_str = '|'.join(chunk)
                url = f"https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch={ex_ch_str}"
                r = requests.get(url, headers=headers, timeout=5)
                msg_array = r.json().get('msgArray', [])
                for item in msg_array:
                    if 'n' in item:
                        c = item.get('c', '')
                        n = item.get('n', '')
                        z = item.get('z', '-')
                        y = item.get('y', '-')
                        v = item.get('v', '-')  # 成交量
                        if z == '-' and item.get('trade') and item['trade'].get('z'):
                            z = item['trade']['z']
                        if z == '-' and item.get('pz'):
                            z = item['pz']
                        if z != '-' and y != '-':
                            z_f = float(z)
                            y_f = float(y)
                            change = z_f - y_f
                            change_pct = (change / y_f) * 100
                            volume = float(v) if v not in ('-', '') else 0
                            data['stocks'][c] = {
                                'symbol': c,
                                'name': n,
                                'price': z_f,
                                'change': change,
                                'change_percent': change_pct,
                                'volume': volume
                            }
                        else:
                            data['stocks'][c] = {
                                'symbol': c,
                                'name': n,
                                'price': 0,
                                'change': 0,
                                'change_percent': 0,
                                'volume': 0
                            }
        except Exception:
            pass
    return data


def draw_chart(canvas, data):
    canvas.delete("all")
    if not data or not data.get('taiex') or not data['taiex'].get('closes'):
        return
    closes = data['taiex']['closes']
    width = canvas.winfo_width()
    height = canvas.winfo_height()
    if width < 10 or height < 10:
        width = 260
        height = 80
    prev_close = data['taiex']['prev_close']
    min_val = min(min(closes), prev_close)
    max_val = max(max(closes), prev_close)
    if max_val == min_val:
        max_val += 10
        min_val -= 10
    y_range = max_val - min_val
    padding = 10
    usable_height = height - padding * 2
    def get_y(val):
        return height - padding - ((val - min_val) / y_range) * usable_height
    def get_x(index):
        total_points = 271 
        return (index / total_points) * width
    base_y = get_y(prev_close)
    canvas.create_line(0, base_y, width, base_y, fill="gray", dash=(4, 4))
    line_color = "red" if data['taiex']['change'] > 0 else "green" if data['taiex']['change'] < 0 else "black"
    points = []
    for i, c in enumerate(closes):
        points.append(get_x(i))
        points.append(get_y(c))
    if len(points) >= 4:
        canvas.create_line(*points, fill=line_color, width=2)
        last_x, last_y = points[-2], points[-1]
        r = 3
        canvas.create_oval(last_x - r, last_y - r, last_x + r, last_y + r, fill=line_color, outline=line_color)


def get_color(change):
    if change > 0: return "red"
    if change < 0: return "green"
    return "black"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("台股即時看盤")
        self.geometry("340x700")
        self.configure(bg="#f0f0f0")
        self.attributes("-topmost", True)
        self.watchlist = load_watchlist()
        self.industry_map = load_industry_map()
        if "long" not in self.watchlist: self.watchlist["long"] = []
        if "short" not in self.watchlist: self.watchlist["short"] = []
        self.setup_ui()
        self.update_ui_loop()

    def setup_ui(self):
        main_frame = tk.Frame(self, bg="#f0f0f0")
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        self.labels = {}
        tk.Label(main_frame, text="加權指數 (TAIEX)", font=("微軟正黑體", 11, "bold"), bg="#f0f0f0").pack()
        self.labels['taiex_price'] = tk.Label(main_frame, text="載入中...", font=("Arial", 16, "bold"), bg="#f0f0f0")
        self.labels['taiex_price'].pack()
        self.labels['taiex_change'] = tk.Label(main_frame, text="", font=("Arial", 10), bg="#f0f0f0")
        self.labels['taiex_change'].pack()
        self.labels['taiex_volume'] = tk.Label(main_frame, text="", font=("微軟正黑體", 10), bg="#f0f0f0", fg="#555")
        self.labels['taiex_volume'].pack()
        self.canvas = tk.Canvas(main_frame, width=300, height=80, bg="#ffffff", highlightthickness=1, highlightbackground="#cccccc")
        self.canvas.pack(pady=5, fill=tk.BOTH, expand=False)
        ttk.Separator(main_frame, orient='horizontal').pack(fill='x', pady=5)
        bottom_frame = tk.Frame(main_frame, bg="#f0f0f0")
        bottom_frame.pack(fill=tk.X)
        otc_frame = tk.Frame(bottom_frame, bg="#f0f0f0")
        otc_frame.pack(side=tk.LEFT, expand=True)
        tk.Label(otc_frame, text="櫃買指數", font=("微軟正黑體", 10, "bold"), bg="#f0f0f0").pack()
        self.labels['otc_price'] = tk.Label(otc_frame, text="--", font=("Arial", 12, "bold"), bg="#f0f0f0")
        self.labels['otc_price'].pack()
        self.labels['otc_change'] = tk.Label(otc_frame, text="--", font=("Arial", 9), bg="#f0f0f0")
        self.labels['otc_change'].pack()
        fut_frame = tk.Frame(bottom_frame, bg="#f0f0f0")
        fut_frame.pack(side=tk.RIGHT, expand=True)
        tk.Label(fut_frame, text="台指期近一", font=("微軟正黑體", 10, "bold"), bg="#f0f0f0").pack()
        self.labels['futures_price'] = tk.Label(fut_frame, text="--", font=("Arial", 12, "bold"), bg="#f0f0f0")
        self.labels['futures_price'].pack()
        self.labels['futures_change'] = tk.Label(fut_frame, text="--", font=("Arial", 9), bg="#f0f0f0")
        self.labels['futures_change'].pack()
        ttk.Separator(main_frame, orient='horizontal').pack(fill='x', pady=10)
        tk.Label(main_frame, text="自選股清單", font=("微軟正黑體", 11, "bold"), bg="#f0f0f0").pack(anchor="w")
        self.notebook = ttk.Notebook(main_frame)
        self.notebook.pack(fill=tk.BOTH, expand=True, pady=(5, 0))
        self.tab_long = tk.Frame(self.notebook, bg="#ffffff")
        self.tab_short = tk.Frame(self.notebook, bg="#ffffff")
        self.notebook.add(self.tab_long, text="🔴 做多清單")
        self.notebook.add(self.tab_short, text="🟢 做空清單")
        self.tree_long = self._create_treeview(self.tab_long)
        self.tree_short = self._create_treeview(self.tab_short)
        input_frame = tk.Frame(main_frame, bg="#f0f0f0")
        input_frame.pack(fill=tk.X, pady=10)
        self.symbol_var = tk.StringVar()
        self.symbol_entry = ttk.Entry(input_frame, textvariable=self.symbol_var, width=10)
        self.symbol_entry.pack(side=tk.LEFT, padx=5)
        ttk.Button(input_frame, text="新增", width=5, command=self.add_stock).pack(side=tk.LEFT)
        ttk.Button(input_frame, text="刪除選取", width=8, command=self.remove_stock).pack(side=tk.RIGHT)

    def _create_treeview(self, parent_frame):
        columns = ("name", "price", "change", "volume", "industry")
        tree = ttk.Treeview(parent_frame, columns=columns, show="headings", height=10)
        tree.heading("name", text="股票")
        tree.heading("price", text="股價")
        tree.heading("change", text="漲跌")
        tree.heading("volume", text="成交量")
        tree.heading("industry", text="產業別")
        tree.column("name", width=110)
        tree.column("price", width=70, anchor="e")
        tree.column("change", width=80, anchor="e")
        tree.column("volume", width=80, anchor="e")
        tree.column("industry", width=80, anchor="w")
        scrollbar = ttk.Scrollbar(parent_frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tree.tag_configure("red", foreground="red")
        tree.tag_configure("green", foreground="green")
        tree.tag_configure("black", foreground="black")
        tree.bind("<Double-1>", self._on_tree_double_click)
        return tree

    def _get_current_list_key_and_tree(self):
        current_tab_idx = self.notebook.index(self.notebook.select())
        if current_tab_idx == 0:
            return "long", self.tree_long
        else:
            return "short", self.tree_short

    def add_stock(self):
        sym = self.symbol_var.get().strip()
        list_key, _ = self._get_current_list_key_and_tree()
        if sym and sym not in self.watchlist[list_key]:
            self.watchlist[list_key].append(sym)
            save_watchlist(self.watchlist)
            self.symbol_var.set("")
            self.force_update()

    def remove_stock(self):
        list_key, current_tree = self._get_current_list_key_and_tree()
        selected = current_tree.selection()
        if not selected:
            return
        for item in selected:
            val = current_tree.item(item, "values")[0]
            try:
                sym = val.split('(')[1].split(')')[0]
                if sym in self.watchlist[list_key]:
                    self.watchlist[list_key].remove(sym)
            except:
                pass
        save_watchlist(self.watchlist)
        self.force_update()

    def force_update(self):
        threading.Thread(target=self._fetch_and_update, daemon=True).start()

    def _fetch_and_update(self):
        data = fetch_all_data(self.watchlist)
        self.after(0, lambda: self._apply_data(data))

    def _apply_data(self, data):
        if data.get('taiex'):
            price_text = f"{data['taiex']['price']:,.2f}"
            change_text = f"{data['taiex']['change']:+,.2f} ({data['taiex']['change_percent']:+.2f}%)"
            color = get_color(data['taiex']['change'])
            self.labels['taiex_price'].config(text=price_text, fg=color)
            self.labels['taiex_change'].config(text=change_text, fg=color)
            draw_chart(self.canvas, data)
        if data.get('taiex_volume'):
            self.labels['taiex_volume'].config(text=f"成交量: {data['taiex_volume']:,.0f} 億")
        if data.get('otc'):
            price_text = f"{data['otc']['price']:,.2f}"
            change_text = f"{data['otc']['change']:+,.2f} ({data['otc']['change_percent']:+.2f}%)"
            color = get_color(data['otc']['change'])
            self.labels['otc_price'].config(text=price_text, fg=color)
            self.labels['otc_change'].config(text=change_text, fg=color)
        if data.get('futures'):
            price_text = f"{data['futures']['price']:,.0f}"
            change_text = f"{data['futures']['change']:+,.0f} ({data['futures']['change_percent']:+.2f}%)"
            color = get_color(data['futures']['change'])
            self.labels['futures_price'].config(text=price_text, fg=color)
            self.labels['futures_change'].config(text=change_text, fg=color)
        def update_tree(tree, symbols_list):
            for item in tree.get_children():
                tree.delete(item)
            for sym in symbols_list:
                s = data.get('stocks', {}).get(sym)
                if not s:
                    tree.insert("", tk.END, values=(f"載入中({sym})", "-", "-", "-", "-"), tags=("black",))
                    continue
                name_str = f"{s['name']}({s['symbol']})"
                price_str = f"{s['price']:,.2f}" if s['price'] != 0 else "-"
                change_str = f"{s['change']:+,.2f} ({s['change_percent']:+.2f}%)" if s['price'] != 0 else "-"
                volume_str = f"{s['volume']:,.0f}" if s.get('volume') else "-"
                industry_str = self.industry_map.get(sym, "-")
                if s['price'] == 0:
                    tag = "black"
                else:
                    tag = "red" if s['change'] > 0 else "green" if s['change'] < 0 else "black"
                tree.insert("", tk.END, values=(name_str, price_str, change_str, volume_str, industry_str), tags=(tag,))
        update_tree(self.tree_long, self.watchlist['long'])
        update_tree(self.tree_short, self.watchlist['short'])

    def _on_tree_double_click(self, event):
        tree = event.widget
        selected = tree.selection()
        if not selected:
            return
        item = selected[0]
        values = tree.item(item, "values")
        try:
            symbol = values[0].split('(')[1].split(')')[0]
            self.show_price_volume_chart(symbol)
        except Exception as e:
            print(f"Error parsing symbol: {e}")

    def show_price_volume_chart(self, symbol):
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}.TW?range=1d&interval=5m"
        try:
            r = requests.get(url, timeout=5)
            result = r.json()['chart']['result'][0]
            timestamps = result['timestamp']
            price_data = result['indicators']['quote'][0].get('close', [])
            volume_data = result['indicators']['quote'][0].get('volume', [])
        except Exception as e:
            print(f"Failed to fetch intraday data for {symbol}: {e}")
            return
        fig = Figure(figsize=(6,4), dpi=100)
        ax_price = fig.add_subplot(2,1,1)
        ax_vol = fig.add_subplot(2,1,2, sharex=ax_price)
        ax_price.plot(timestamps, price_data, color='tab:blue')
        ax_price.set_title(f"{symbol} Price")
        ax_price.set_ylabel('Price')
        ax_vol.bar(timestamps, volume_data, width=200, color='tab:orange')
        ax_vol.set_ylabel('Volume')
        ax_vol.set_xlabel('Time')
        win = tk.Toplevel(self)
        win.title(f"{symbol} 價量圖")
        canvas = FigureCanvasTkAgg(fig, master=win)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    def update_ui_loop(self):
        self._fetch_and_update()
        self.after(10000, self.update_ui_loop)

if __name__ == "__main__":
    app = App()
    app.mainloop()

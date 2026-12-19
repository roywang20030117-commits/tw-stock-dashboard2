# 台股戰情室（GitHub Pages 靜態網站版）

整合台股籌碼、族群分類與高周轉率量能監控的純靜態網站，可免費部署於 **GitHub Pages**，並透過 **GitHub Actions** 在每個交易日收盤後自動更新資料。

## 功能一覽

1. **三大法人籌碼（`#chips`）**
   - 看多（合買）／看空（同賣）排行榜切換
   - 支援 單日、近 3 日、近 5 日、近 10 日 區間統計
   - 含外資、投信、自營商、三大法人合計、融資增減與餘額、融券增減與餘額
   - 榜單族群熱度分布條（點選可直接篩選）、搜尋、表頭排序
2. **族群分類瀏覽（`#groups`）**
   - 收錄上市櫃 1,989 檔個股、93 個族群（概念股 / 自訂 / 官方產業）
   - 支援族群篩選、市場篩選（上市 / 上櫃）、即時搜尋、並帶出最新一日三大法人買賣超
3. **高周轉率 & 量能暴增（`#turnover`）**
   - 高周轉率排行（門檻 ≥ 0.5%）
   - 成交量暴增排行（對比 5 日均量 ≥ 1.8x）
   - 法人＋量強勢股（三大合買 ∩ 高周轉 / 量暴增）
   - 多周期量增比較（10 / 15 / 20 / 60 日均量倍數）

## 目錄結構

- `docs/`：GitHub Pages 網站目錄（純 HTML / CSS / JS + `docs/data/*.json`）
- `scripts/build_site_data.py`：資料匯出與線上自動更新腳本
- `data_cache/twse_history.json.gz`：滾動保留近 12 個交易日的籌碼壓縮快取
- `.github/workflows/update-data.yml`：週一至週五台灣時間 16:30 自動更新排程

## 本機指令

```bash
# 僅從本地資料庫重新產生 docs/data/*.json
python scripts/build_site_data.py --from-local

# 連線抓取最新籌碼 + 高周轉率 / 量能暴增資料
python scripts/build_site_data.py --update-live

# 僅連線更新高周轉率與量能暴增資料
python scripts/build_site_data.py --update-turnover
```

> 本專案僅供資訊整理與研究參考，不構成任何投資建議。

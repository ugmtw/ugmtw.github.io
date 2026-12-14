# JP PRICE｜日本價・UNIQLO GU Salomon 台日比價

網站：https://ugmtw.github.io/

比較 UNIQLO、GU、Salomon 台灣官網與日本官網同一商品的價格，日本價格以即時匯率換算台幣，可切換是否扣除 10% 消費稅（觀光客免稅價）。

純靜態網站，放在 GitHub Pages；價格由 GitHub Actions 每天自動爬取並 commit 回 repo。

## 架構

```
scraper/scrape.py          爬蟲（只用 Python 標準函式庫）
scraper/cache/             日本商品編號對照快取（減少每次請求量）
docs/                      GitHub Pages 網站根目錄
docs/data/<品牌>.json      爬蟲輸出（uniqlo.json、gu.json、salomon.json），網站讀這些檔
.github/workflows/update.yml  每日排程
```

### 資料來源與配對方式

| 來源 | 端點 |
|---|---|
| 台灣商品 | `POST https://d.uniqlo.com/tw/p/search/products/by-description`（GU：`d.gu-global.com`） |
| 日本商品列表 | `GET https://www.uniqlo.com/jp/api/commerce/v5/ja/products`（GU：`www.gu-global.com`） |
| 日本商品詳情（取 `l1Ids`） | `GET .../products/{id}/price-groups/{group}/details` |
| 匯率 | `https://open.er-api.com/v6/latest/JPY`（網頁載入時也會抓即時匯率） |

台日同一商品的 6 碼編號常常不同（例如台灣 `489682` = 日本 `469742`）。日本商品詳情的 `l1Ids` 列出該商品在各地區用的編號，爬蟲用它來和台灣商品的編號配對。GU 與 UNIQLO 同屬迅銷集團，系統相同，只有網域不同，品牌設定在 `scraper/scrape.py` 的 `BRANDS`。

### Salomon

台灣 `salomon.com.tw`、日本 `salomon.jp` 都是 Shopify，用公開的 `/products.json?limit=250&page=N` 取全部商品。

兩邊都用 Salomon 官方貨號配對（`L` + 8 碼數字或 `LC` + 7 碼數字，例如 `L41086600` = 款式 `L410866` + 顏色 `00`）：

- 台灣：每個顏色是一件商品，網址就是貨號（`/products/l41086600`）。標籤裡也有貨號，但會連同款其他顏色一起列，所以只在網址不是貨號時才參考（先看圖片檔名）。
- 日本：每個尺寸的 SKU 是「貨號 + 尺寸碼」（`L41086600040`），取前 9 碼。

特價看 Shopify 的 `compare_at_price`（原價），沒有截止日；所有尺寸都賣完會標「缺貨」。日本限定清單不列日本也缺貨的商品。

只跑單一品牌：`python scraper/scrape.py gu`（或 `salomon`）。某個品牌失敗時會保留它上一次的資料，其他品牌照常更新。

MUJI 尚未加入：台灣官網（91APP）商品頁有 13 碼商品條碼可以和日本官網配對，但日本 MUJI 網路商店 2026 年 12 月暫停服務中，無法取得日本價格。

## 本機執行

```powershell
python scraper/scrape.py
python -m http.server 8000 -d docs
```

然後打開 http://localhost:8000 。

## 發佈新版本

網站有改動時（不含每天自動更新的價格資料），照這個流程：

1. 在本機改好並測試：`python -m http.server 8000 -d docs`，打開 http://localhost:8000 確認沒問題。
2. 更新版本號：

   ```powershell
   python scripts/bump_version.py patch
   ```

   小修正用 `patch`（1.3.0 → 1.3.1），新功能用 `minor`（1.3.0 → 1.4.0）。
3. commit 並 push，GitHub Pages 約 1 分鐘後更新。

### 為什麼要更新版本號

GitHub Pages 會讓瀏覽器快取網頁 10 分鐘，發佈後直接重新整理可能還是舊版。版本號一更新：

- `index.html` 引用的 `style.css?v=…`、`app.js?v=…` 網址會改變，瀏覽器一定會重新下載。
- 開著舊版網頁的人，網頁會用不快取的方式讀 `docs/version.json`，發現版本不同就自動換到新版；如果正在看，則顯示「有新版本，點這裡更新」。

頁尾會顯示目前版本號，可用來確認看到的是不是新版。

## 部署到 GitHub

1. 建立 repo 並 push。
2. Settings → Pages → Source 選 **Deploy from a branch**，Branch 選 `main`、資料夾選 `/docs`。
3. Settings → Actions → General → Workflow permissions 選 **Read and write permissions**。
4. Actions 分頁手動執行一次 **Update prices** 確認爬蟲能跑。

> 注意：GitHub Actions 的機器在美國，若 UNIQLO 官網封鎖資料中心 IP，排程會失敗。這時可改成在自己電腦執行爬蟲後 push，或使用 self-hosted runner。

## 免責聲明

本站為個人製作的比價工具，非 UNIQLO、GU、Salomon 官方網站。價格僅供參考，以官網與門市實際標價為準。請合理控制爬取頻率。

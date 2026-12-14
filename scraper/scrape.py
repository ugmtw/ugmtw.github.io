"""UNIQLO / GU / Salomon 台灣 / 日本 價格爬蟲。

只用 Python 標準函式庫，每個品牌輸出 docs/data/<品牌>.json 給靜態網站使用。
UNIQLO 與 GU 同屬迅銷集團，台灣、日本官網的系統結構相同，只有網址不同。
Salomon 台日官網都是 Shopify，另外處理（見 scrape_salomon）。

UNIQLO / GU 流程：
1. 抓台灣官網全商品（d.<網域>/tw 搜尋 API）
2. 抓日本官網全商品列表（commerce v5 API）
3. 抓日本每件商品詳情的 l1Ids（同一商品在各地區使用的編號），結果快取在 scraper/cache/
4. 用商品編號配對台日商品，加上特價資訊與 JPY→TWD 匯率，輸出 JSON

用法：
    python scraper/scrape.py            全部品牌
    python scraper/scrape.py gu         只跑 GU
    python scraper/scrape.py salomon    只跑 Salomon
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
TST = timezone(timedelta(hours=8))

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "docs" / "data"
CACHE_DIR = ROOT / "scraper" / "cache"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

RATE_API = "https://open.er-api.com/v6/latest/JPY"

CODE_RE = re.compile(r"\b(\d{6})\b")


@dataclass(frozen=True)
class Brand:
    key: str          # 輸出檔名 / 網站上的品牌代號
    name: str         # 顯示名稱
    site: str         # 官網網域，例如 https://www.uniqlo.com
    tw_api: str       # 台灣搜尋 API

    @property
    def tw_img_base(self) -> str:
        return f"{self.site}/tw"

    @property
    def tw_product_url(self) -> str:
        return f"{self.site}/tw/zh_TW/product-detail.html?productCode={{}}"

    @property
    def jp_api(self) -> str:
        return f"{self.site}/jp/api/commerce/v5/ja/products"

    @property
    def jp_product_url(self) -> str:
        return f"{self.site}/jp/ja/products/{{}}/{{}}"

    @property
    def cache_file(self) -> Path:
        return CACHE_DIR / f"{self.key}_jp_l1ids.json"

    @property
    def out_file(self) -> Path:
        return DATA_DIR / f"{self.key}.json"


BRANDS = {
    "uniqlo": Brand(
        key="uniqlo", name="UNIQLO", site="https://www.uniqlo.com",
        tw_api="https://d.uniqlo.com/tw/p/search/products/by-description",
    ),
    "gu": Brand(
        key="gu", name="GU", site="https://www.gu-global.com",
        tw_api="https://d.gu-global.com/tw/p/search/products/by-description",
    ),
}


def log(*args):
    print(*args, file=sys.stderr, flush=True)


def http(url: str, data: dict | None = None, origin: str | None = None,
         retries: int = 3, timeout: int = 30):
    headers = {"User-Agent": UA, "Accept": "application/json"}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    if origin:
        headers["Origin"] = origin
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=body, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            if attempt == retries - 1:
                raise
            log(f"  retry {attempt + 1} {url}: {e}")
            time.sleep(2 * (attempt + 1))


def md(ts: float, tz: timezone) -> str:
    """把截止時間（秒）轉成 M/D；結束時間常是隔天 00:00，所以先減 1 秒。"""
    d = datetime.fromtimestamp(ts - 1, tz)
    return f"{d.month}/{d.day}"


# ---------- 台灣 ----------

def fetch_tw(b: Brand) -> list[dict]:
    items, page, size = [], 1, 200
    while True:
        resp = http(b.tw_api, {
            "description": "",
            "pageInfo": {"page": page, "pageSize": size},
            "rank": "overall",
            "belongTo": "pc",
        }, origin=b.site)
        block = resp["resp"][0]
        batch = block.get("productList") or []
        items.extend(batch)
        total = block.get("productSum", 0)
        log(f"[{b.key}] TW page {page}: {len(items)}/{total}")
        if not batch or len(items) >= total:
            break
        page += 1
        time.sleep(0.5)
    return items


def tw_codes(p: dict) -> set[str]:
    """台灣商品可能對應多個 6 碼編號（不同顏色/年度），全部收集起來。"""
    codes = {p.get("code", "")}
    for s in p.get("styleText") or []:
        codes.update(CODE_RE.findall(s))
    codes.update(CODE_RE.findall(p.get("name", "")))
    return {c for c in codes if c}


def tw_sale(p: dict) -> dict | None:
    """官網只有兩種：期間限定（time_doptimal，時間到恢復原價）與降價（concessional_rate，永久調降）。

    要看 identity（商品的所有標籤），不能看 label：label 只是主打標籤，
    例如「網路獨家」「男女適用」的降價商品，label 不是 concessional_rate。
    """
    if not (p.get("originPrice") and p.get("minPrice") and p["originPrice"] > p["minPrice"]):
        return None
    tags = set(p.get("identity") or []) | {p.get("label")}
    if "time_doptimal" in tags:
        kind = "期間限定"
        end = p.get("timeLimitedEnd")
        if not end or end / 1000 < time.time():
            end = None
    else:
        # 降價商品常帶著已過期或無意義的 timeLimitedEnd，不顯示截止日
        kind, end = "降價", None
    return {"type": kind, "until": md(end / 1000, TST) if end else None}


# ---------- 日本 ----------

def fetch_jp_list(b: Brand, extra: str = "") -> list[dict]:
    items, offset, limit = [], 0, 100
    while True:
        url = f"{b.jp_api}?path=%2C%2C%2C&offset={offset}&limit={limit}&httpFailure=true{extra}"
        res = http(url)["result"]
        batch = res.get("items") or []
        items.extend(batch)
        total = res["pagination"]["total"]
        log(f"[{b.key}] JP{extra} offset {offset}: {len(items)}/{total}")
        if not batch or len(items) >= total:
            break
        offset += limit
        time.sleep(0.5)
    return items


def jp_detail_url(b: Brand, it: dict) -> str:
    return (f"{b.jp_api}/{it['productId']}/price-groups/{it['priceGroup']}"
            "/details?includeModelSize=false&httpFailure=true")


def fetch_jp_l1ids(b: Brand, items: list[dict]) -> dict[str, list[str]]:
    cache: dict[str, list[str]] = {}
    if b.cache_file.exists():
        cache = json.loads(b.cache_file.read_text(encoding="utf-8"))

    todo = [it for it in items if it["productId"] not in cache]
    log(f"[{b.key}] JP details: {len(items) - len(todo)} cached, {len(todo)} to fetch")

    def one(it):
        try:
            return it["productId"], http(jp_detail_url(b, it))["result"].get("l1Ids") or []
        except Exception as e:  # noqa: BLE001 — 單件失敗不影響整體
            log(f"  detail failed {it['productId']}: {e}")
            return it["productId"], None

    with ThreadPoolExecutor(max_workers=6) as ex:
        for i, (pid, ids) in enumerate(ex.map(one, todo), 1):
            if ids is not None:
                cache[pid] = ids
            if i % 200 == 0:
                log(f"  {i}/{len(todo)}")

    # 只保留目前還在架上的商品，避免快取無限長大
    live = {it["productId"] for it in items}
    cache = {k: v for k, v in cache.items() if k in live}
    b.cache_file.parent.mkdir(parents=True, exist_ok=True)
    b.cache_file.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return cache


def jp_price(it: dict) -> int:
    """目前售價（含稅日圓）。日本官網特價時 base 就是特價後價格，不提供原價。"""
    prices = it.get("prices") or {}
    promo = prices.get("promo")
    if promo and promo.get("value") is not None:
        return int(promo["value"])
    return int(prices["base"]["value"])


def fetch_jp_sales(b: Brand) -> dict[str, dict]:
    """回傳 {productId: {"type": ..., "until": "M/D" 或 None}}。"""
    sales: dict[str, dict] = {}
    for it in fetch_jp_list(b, "&flagCodes=discount"):
        sales[it["productId"]] = {"type": "降價", "until": None}

    limited = fetch_jp_list(b, "&flagCodes=limitedOffer")

    def until(it):
        try:
            flags = http(jp_detail_url(b, it))["result"]["representative"]["flags"]["priceFlags"]
            for f in flags:
                if f.get("code") != "limitedOffer":
                    continue
                # 以官網顯示文字為準，例如「12/17まで期間限定価格」
                m = re.match(r"(\d{1,2}/\d{1,2})まで", f.get("name", ""))
                if m:
                    return m.group(1)
                end = (f.get("effectiveTime") or {}).get("end")
                if end:
                    return md(end, JST)
        except Exception as e:  # noqa: BLE001
            log(f"  sale detail failed {it['productId']}: {e}")
        return None

    with ThreadPoolExecutor(max_workers=6) as ex:
        for it, u in zip(limited, ex.map(until, limited)):
            sales[it["productId"]] = {"type": "期間限定", "until": u}
    log(f"[{b.key}] JP sales: {len(sales)}")
    return sales


# 日本官網的性別分類，換成和台灣官網一致的中文
JP_GENDER = {
    "WOMEN": "女裝", "MEN": "男裝", "KIDS": "童裝", "BABY": "新生兒/嬰幼兒",
    "男女兼用": "男女適用", "ユニセックス": "男女適用",
}


def jp_image(it: dict) -> str:
    main = (it.get("images") or {}).get("main") or {}
    rep = it.get("representativeColorDisplayCode")
    if rep in main:
        return main[rep]["image"]
    for v in main.values():
        return v["image"]
    return ""


# ---------- 匯率 ----------

def fetch_rate() -> float:
    data = http(RATE_API)
    return float(data["rates"]["TWD"])


# ---------- 單一品牌 ----------

def scrape_brand(b: Brand, rate: float) -> None:
    tw = fetch_tw(b)
    jp = fetch_jp_list(b)
    l1ids = fetch_jp_l1ids(b, jp)
    jp_sales = fetch_jp_sales(b)

    # 建立「編號 → 日本商品」索引；自家 l1Id 優先
    jp_by_code: dict[str, dict] = {}
    for it in jp:
        jp_by_code.setdefault(it["l1Id"], it)
    for it in jp:
        for c in l1ids.get(it["productId"], []):
            jp_by_code.setdefault(c, it)

    products, seen = [], set()
    for p in tw:
        codes = tw_codes(p)
        # 先用台灣主編號，再試其他編號
        order = [p.get("code")] + sorted(codes - {p.get("code")})
        match = next((jp_by_code[c] for c in order if c in jp_by_code), None)
        if not match:
            continue
        key = (p.get("productCode"), match["productId"])
        if key in seen:
            continue
        seen.add(key)

        products.append({
            "code": p.get("code"),
            "name": p.get("name") or p.get("shortName"),
            "gender": p.get("gender") or "",
            "category": [c.get("name") for c in (p.get("levelOne") or [])][:3],
            "tw": {
                "price": int(p.get("minPrice") or 0),
                "maxPrice": int(p.get("maxPrice") or 0),
                "origin": int(p.get("originPrice") or 0),
                "sale": tw_sale(p),
                "url": b.tw_product_url.format(p.get("productCode")),
                "img": b.tw_img_base + p["mainPic"] if p.get("mainPic") else "",
            },
            "jp": {
                "id": match["productId"],
                "name": match.get("name", ""),
                "price": jp_price(match),
                "sale": jp_sales.get(match["productId"]),
                "url": b.jp_product_url.format(match["productId"], match.get("priceGroup", "00")),
                "img": jp_image(match),
            },
        })

    # 台灣官網找不到的日本商品（可能是日本限定、台灣只在門市賣，或台灣暫時下架）
    matched_jp = {x["jp"]["id"] for x in products}
    jp_only = []
    for it in jp:
        if it["productId"] in matched_jp:
            continue
        jp_only.append({
            "code": it["l1Id"],
            "name": it.get("name", ""),
            "gender": JP_GENDER.get(it.get("genderName"), it.get("genderName") or ""),
            "jp": {
                "id": it["productId"],
                "name": it.get("name", ""),
                "price": jp_price(it),
                "sale": jp_sales.get(it["productId"]),
                "url": b.jp_product_url.format(it["productId"], it.get("priceGroup", "00")),
                "img": jp_image(it),
            },
        })

    out = {
        "brand": b.key,
        "brandName": b.name,
        "updatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rate": {"JPY_TWD": rate, "source": "open.er-api.com"},
        "stats": {
            "tw": len(tw), "jp": len(jp), "matched": len(products),
            "twSale": sum(1 for x in products if x["tw"]["sale"]),
            "jpSale": sum(1 for x in products if x["jp"]["sale"]),
            "jpOnly": len(jp_only),
        },
        "products": products,
        "jpOnly": jp_only,
    }
    b.out_file.parent.mkdir(parents=True, exist_ok=True)
    b.out_file.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log(f"[{b.key}] Done: TW {len(tw)}, JP {len(jp)}, matched {len(products)}, JP only {len(jp_only)} → {b.out_file}")


# ---------- Salomon（Shopify） ----------
#
# 台灣 salomon.com.tw、日本 salomon.jp 都是 Shopify，用公開的 /products.json 取全部商品。
# 兩邊都用 Salomon 官方貨號（L + 8 碼數字或 LC + 7 碼數字，共 9 個字元，
# 例如 L41086600 = 款式 L410866 + 顏色 00）：
#   台灣：商品網址（handle）通常就是貨號；少數商品網址是英文名稱，改從圖片檔名或標籤找
#   日本：每個尺寸的 SKU 是「貨號 + 尺寸碼」，例如 L41086600040，前 9 碼就是貨號
# 同一個貨號 = 同款同色，用它配對台日商品。

SALOMON = {
    "key": "salomon", "name": "Salomon",
    "tw": "https://salomon.com.tw", "jp": "https://salomon.jp",
}
SALOMON_CODE = r"(?:L\d{8}|LC\d{7})"
SALOMON_CODE_RE = re.compile(SALOMON_CODE, re.I)
# 圖片檔名裡的貨號，例如 L47754200_0_GHO_xxx.jpg、salomon-L41086600-1.jpg
SALOMON_IMG_RE = re.compile(rf"[/-]({SALOMON_CODE})[_-]", re.I)


def norm_code(c: str) -> str:
    return c.upper()


def fetch_shopify(site: str, label: str) -> list[dict]:
    items, page = [], 1
    while True:
        batch = http(f"{site}/products.json?limit=250&page={page}", timeout=60)["products"]
        items.extend(batch)
        log(f"[salomon] {label} page {page}: {len(items)}")
        if not batch:
            break
        page += 1
        time.sleep(1)
    return items


def shopify_img(p: dict, width: int = 600) -> str:
    imgs = p.get("images") or []
    if not imgs:
        return ""
    src = imgs[0]["src"]
    return src + ("&" if "?" in src else "?") + f"width={width}"


def shopify_price(p: dict) -> tuple[int, int, int]:
    """（最低售價, 最高售價, 原價）。原價取 compare_at_price，沒有特價時等於售價。"""
    prices = [round(float(v["price"])) for v in p["variants"]]
    lo, hi = min(prices), max(prices)
    origin = max((round(float(v["compare_at_price"])) for v in p["variants"] if v.get("compare_at_price")),
                 default=0)
    return lo, hi, origin if origin > lo else lo


def salomon_tw_codes(p: dict) -> list[str]:
    """台灣商品的貨號。

    台灣每個顏色是一件商品，網址（handle）通常就是它的貨號；標籤裡除了自己，
    還會列出同款其他顏色的貨號，所以網址是貨號時只用網址。
    少數網址是英文名稱的商品，改用第一張圖片檔名裡的貨號，最後才看標籤。
    """
    if SALOMON_CODE_RE.fullmatch(p["handle"]):
        return [norm_code(p["handle"])]
    out: list[str] = []
    def add(c):
        c = norm_code(c)
        if c not in out:
            out.append(c)
    for img in (p.get("images") or [])[:1]:
        for c in SALOMON_IMG_RE.findall(img.get("src", "")):
            add(c)
    for t in p.get("tags") or []:
        if SALOMON_CODE_RE.fullmatch(t.strip()):
            add(t.strip())
    return out


def salomon_jp_codes(p: dict) -> list[str]:
    out: list[str] = []
    for v in p["variants"]:
        m = SALOMON_CODE_RE.match((v.get("sku") or "").strip())
        if m:
            c = norm_code(m.group(0))
            if c not in out:
                out.append(c)
    return out


def salomon_gender_tw(p: dict) -> str:
    tags = set(p.get("tags") or [])
    title = p.get("title", "")
    if "中性" in tags:
        return "中性"
    if "男款" in tags or title.endswith("- Men"):
        return "男款"
    if "女款" in tags or title.endswith("- Women"):
        return "女款"
    if "童款" in tags or "兒童" in tags:
        return "童款"
    return ""


def salomon_gender_jp(p: dict) -> str:
    tags = set(p.get("tags") or [])
    men, women = "メンズ" in tags, "ウィメンズ" in tags
    if "ユニセックス" in tags or (men and women):
        return "中性"
    if men:
        return "男款"
    if women:
        return "女款"
    if "キッズ" in tags or "ジュニア" in tags:
        return "童款"
    return ""


def salomon_sale(price: int, origin: int) -> dict | None:
    # Shopify 只有原價（compare_at_price）和售價，沒有截止日
    return {"type": "特價", "until": None} if origin > price else None


def scrape_salomon(rate: float) -> None:
    cfg = SALOMON
    tw = fetch_shopify(cfg["tw"], "TW")
    jp = fetch_shopify(cfg["jp"], "JP")

    def available(p):
        return any(v.get("available") for v in p["variants"])

    # 貨號 → 日本商品；同一貨號有多件時，有庫存的優先
    jp_by_code: dict[str, dict] = {}
    for p in sorted(jp, key=lambda p: not available(p)):
        for c in salomon_jp_codes(p):
            jp_by_code.setdefault(c, p)

    def jp_entry(p: dict, code: str) -> dict:
        lo, _, origin = shopify_price(p)
        return {
            "id": code,
            "name": p["title"].strip(),
            "price": lo,
            "origin": origin,
            "sale": salomon_sale(lo, origin),
            "soldOut": not available(p),
            "url": f"{cfg['jp']}/products/{p['handle']}",
            "img": shopify_img(p),
        }

    products, matched_jp = [], set()
    for p in tw:
        codes = salomon_tw_codes(p)
        code = next((c for c in codes if c in jp_by_code), None)
        if not code:
            continue
        j = jp_by_code[code]
        lo, hi, origin = shopify_price(p)
        name = re.sub(r"^Salomon\s+", "", p["title"], flags=re.I)
        products.append({
            "code": code,
            "name": name,
            "gender": salomon_gender_tw(p) or salomon_gender_jp(j),
            "category": [p.get("product_type")] if p.get("product_type") else [],
            "tw": {
                "price": lo, "maxPrice": hi, "origin": origin,
                "sale": salomon_sale(lo, origin),
                "soldOut": not available(p),
                "url": f"{cfg['tw']}/products/{p['handle']}",
                "img": shopify_img(p),
            },
            "jp": jp_entry(j, code),
        })
        matched_jp.add(j["id"])

    # 台灣官網沒有的日本商品；日本也缺貨的不列（OUTLET 有大量售完商品）
    jp_only = []
    for p in jp:
        if p["id"] in matched_jp or not available(p):
            continue
        codes = salomon_jp_codes(p)
        if not codes:
            continue
        jp_only.append({
            "code": codes[0],
            "name": p["title"].strip(),
            "gender": salomon_gender_jp(p),
            "jp": jp_entry(p, codes[0]),
        })

    out = {
        "brand": cfg["key"],
        "brandName": cfg["name"],
        "updatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rate": {"JPY_TWD": rate, "source": "open.er-api.com"},
        "stats": {
            "tw": len(tw), "jp": len(jp), "matched": len(products),
            "twSale": sum(1 for x in products if x["tw"]["sale"]),
            "jpSale": sum(1 for x in products if x["jp"]["sale"]),
            "jpOnly": len(jp_only),
        },
        "products": products,
        "jpOnly": jp_only,
    }
    path = DATA_DIR / f"{cfg['key']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log(f"[salomon] Done: TW {len(tw)}, JP {len(jp)}, matched {len(products)}, JP only {len(jp_only)} → {path}")


# ---------- 主程式 ----------

SCRAPERS = {
    **{k: (lambda rate, b=b: scrape_brand(b, rate)) for k, b in BRANDS.items()},
    "salomon": scrape_salomon,
}

def main():
    keys = sys.argv[1:] or list(SCRAPERS)
    unknown = [k for k in keys if k not in SCRAPERS]
    if unknown:
        sys.exit(f"未知品牌：{', '.join(unknown)}（可用：{', '.join(SCRAPERS)}）")

    rate = fetch_rate()
    log(f"JPY→TWD rate: {rate}")

    # 某個品牌失敗時保留它上一次的資料，其他品牌照常更新
    failed = []
    for k in keys:
        try:
            SCRAPERS[k](rate)
        except Exception as e:  # noqa: BLE001
            log(f"[{k}] FAILED: {e}")
            failed.append(k)
    if failed:
        sys.exit(f"失敗的品牌：{', '.join(failed)}")


if __name__ == "__main__":
    main()

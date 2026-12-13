"""UNIQLO 台灣 / 日本 價格爬蟲。

只用 Python 標準函式庫，輸出 docs/data/products.json 給靜態網站使用。

流程：
1. 抓台灣官網全商品（d.uniqlo.com 搜尋 API）
2. 抓日本官網全商品列表（commerce v5 API）
3. 抓日本每件商品詳情的 l1Ids（同一商品在各地區使用的編號），結果快取在 scraper/cache/
4. 用商品編號配對台日商品，抓 JPY→TWD 匯率，輸出 JSON
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_FILE = ROOT / "docs" / "data" / "products.json"
CACHE_FILE = ROOT / "scraper" / "cache" / "jp_l1ids.json"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

TW_SEARCH = "https://d.uniqlo.com/tw/p/search/products/by-description"
TW_IMG_BASE = "https://www.uniqlo.com/tw"
TW_PRODUCT_URL = "https://www.uniqlo.com/tw/zh_TW/product-detail.html?productCode={}"

JP_API = "https://www.uniqlo.com/jp/api/commerce/v5/ja/products"
JP_PRODUCT_URL = "https://www.uniqlo.com/jp/ja/products/{}/{}"

RATE_API = "https://open.er-api.com/v6/latest/JPY"

CODE_RE = re.compile(r"\b(\d{6})\b")


def log(*args):
    print(*args, file=sys.stderr, flush=True)


def http(url: str, data: dict | None = None, retries: int = 3, timeout: int = 30):
    headers = {"User-Agent": UA, "Accept": "application/json"}
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
        headers["Origin"] = "https://www.uniqlo.com"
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


# ---------- 台灣 ----------

def fetch_tw() -> list[dict]:
    items, page, size = [], 1, 200
    while True:
        resp = http(TW_SEARCH, {
            "description": "",
            "pageInfo": {"page": page, "pageSize": size},
            "rank": "overall",
            "belongTo": "pc",
        })
        block = resp["resp"][0]
        batch = block.get("productList") or []
        items.extend(batch)
        total = block.get("productSum", 0)
        log(f"TW page {page}: {len(items)}/{total}")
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


# ---------- 日本 ----------

def fetch_jp_list() -> list[dict]:
    items, offset, limit = [], 0, 100
    while True:
        url = f"{JP_API}?path=%2C%2C%2C&offset={offset}&limit={limit}&httpFailure=true"
        res = http(url)["result"]
        batch = res.get("items") or []
        items.extend(batch)
        total = res["pagination"]["total"]
        log(f"JP offset {offset}: {len(items)}/{total}")
        if not batch or len(items) >= total:
            break
        offset += limit
        time.sleep(0.5)
    return items


def fetch_jp_l1ids(items: list[dict]) -> dict[str, list[str]]:
    cache: dict[str, list[str]] = {}
    if CACHE_FILE.exists():
        cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))

    todo = [it for it in items if it["productId"] not in cache]
    log(f"JP details: {len(items) - len(todo)} cached, {len(todo)} to fetch")

    def one(it):
        url = (f"{JP_API}/{it['productId']}/price-groups/{it['priceGroup']}"
               "/details?includeModelSize=false&httpFailure=true")
        try:
            return it["productId"], http(url)["result"].get("l1Ids") or []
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
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return cache


def jp_price(it: dict) -> tuple[int, int]:
    """回傳 (目前售價, 原價)，皆為含稅日圓。"""
    prices = it.get("prices") or {}
    base = (prices.get("base") or {}).get("value")
    promo = (prices.get("promo") or {}).get("value") if prices.get("promo") else None
    now = promo if promo is not None else base
    return int(now), int(base)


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


# ---------- 主程式 ----------

def main():
    tw = fetch_tw()
    jp = fetch_jp_list()
    l1ids = fetch_jp_l1ids(jp)
    rate = fetch_rate()
    log(f"JPY→TWD rate: {rate}")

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

        jp_now, jp_base = jp_price(match)
        products.append({
            "code": p.get("code"),
            "name": p.get("name") or p.get("shortName"),
            "gender": p.get("gender") or "",
            "category": [c.get("name") for c in (p.get("levelOne") or [])][:3],
            "tw": {
                "price": int(p.get("minPrice") or 0),
                "maxPrice": int(p.get("maxPrice") or 0),
                "origin": int(p.get("originPrice") or 0),
                "url": TW_PRODUCT_URL.format(p.get("productCode")),
                "img": TW_IMG_BASE + p["mainPic"] if p.get("mainPic") else "",
            },
            "jp": {
                "id": match["productId"],
                "name": match.get("name", ""),
                "price": jp_now,
                "origin": jp_base,
                "url": JP_PRODUCT_URL.format(match["productId"], match.get("priceGroup", "00")),
                "img": jp_image(match),
            },
        })

    out = {
        "updatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "rate": {"JPY_TWD": rate, "source": "open.er-api.com"},
        "stats": {"tw": len(tw), "jp": len(jp), "matched": len(products)},
        "products": products,
    }
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log(f"Done: TW {len(tw)}, JP {len(jp)}, matched {len(products)} → {OUT_FILE}")


if __name__ == "__main__":
    main()

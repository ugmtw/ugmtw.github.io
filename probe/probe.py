"""臨時探測：抓 Salomon 台日完整商品清單（精簡），看能配對多少。測完會刪除。"""
import json, pathlib, sys, time, urllib.request

sys.path.insert(0, "scraper")
from scrape import UA

OUT = pathlib.Path("probe/out"); OUT.mkdir(parents=True, exist_ok=True)

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)

for host in ["salomon.com.tw", "salomon.jp"]:
    rows, log = [], []
    for page in range(1, 30):
        try:
            prods = get(f"https://{host}/products.json?limit=250&page={page}")["products"]
        except Exception as e:
            log.append(f"page {page}: {e!r}"); break
        log.append(f"page {page}: {len(prods)}")
        if not prods: break
        for p in prods:
            v = p["variants"]
            rows.append({"title": p["title"], "handle": p["handle"], "type": p.get("product_type"),
                         "tags": p.get("tags", [])[:15],
                         "skus": sorted({x.get("sku") or "" for x in v})[:6],
                         "prices": sorted({x["price"] for x in v}),
                         "compare": sorted({x.get("compare_at_price") or "" for x in v}),
                         "available": any(x.get("available") for x in v),
                         "image": (p.get("images") or [{}])[0].get("src")})
        time.sleep(3)
    (OUT / f"{host}.json").write_text(json.dumps({"log": log, "products": rows}, ensure_ascii=False, indent=0), encoding="utf-8")
    print(host, log)

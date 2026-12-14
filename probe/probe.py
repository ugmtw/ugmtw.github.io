"""臨時探測：從 GitHub Actions 測試 Salomon / HOKA 台日官網能不能抓。測完會刪除。"""
import json, pathlib, sys, time, urllib.error, urllib.request

sys.path.insert(0, "scraper")
from scrape import UA  # 和正式爬蟲用同一個 User-Agent

OUT = pathlib.Path("probe/out"); OUT.mkdir(parents=True, exist_ok=True)
URLS = [
    "https://salomon.com.tw/",
    "https://salomon.com.tw/products.json?limit=250&page=1",
    "https://salomon.com.tw/products/l41086600.js",
    "https://salomon.jp/",
    "https://salomon.jp/products.json?limit=250&page=1",
    "https://www.hoka.com/jp/",
]

report = []
for i, u in enumerate(URLS):
    r = {"url": u}
    try:
        req = urllib.request.Request(u, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read(); r.update(status=resp.status, final=resp.geturl())
    except urllib.error.HTTPError as e:
        body = e.read() or b""; r["status"] = e.code
    except Exception as e:
        r["error"] = repr(e)[:300]; report.append(r); continue
    text = body.decode("utf-8", "replace")
    r["bytes"] = len(body)
    r["challenge"] = "Verifying your connection" in text
    if u.endswith((".js",)) or "products.json" in u:
        try:
            d = json.loads(text)
            prods = d.get("products", [d])
            r["n_products"] = len(prods)
            r["sample"] = [{"title": p.get("title"), "handle": p.get("handle"),
                            "type": p.get("product_type") or p.get("type"),
                            "skus": [v.get("sku") for v in p.get("variants", [])[:3]],
                            "price": (p.get("variants") or [{}])[0].get("price")} for p in prods[:8]]
        except ValueError:
            pass
    (OUT / f"{i}.txt").write_text(text[:300000], encoding="utf-8")
    report.append(r)
    time.sleep(3)

(OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))

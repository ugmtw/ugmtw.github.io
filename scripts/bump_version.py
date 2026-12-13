"""更新網站版本號。

用法：
    python scripts/bump_version.py 1.4.0     指定版本
    python scripts/bump_version.py patch     1.3.0 → 1.3.1（小修正）
    python scripts/bump_version.py minor     1.3.0 → 1.4.0（新功能）
    python scripts/bump_version.py           只顯示目前版本

會同時更新：
    docs/version.json       線上網頁用來偵測新版
    docs/app.js             APP_VERSION
    docs/index.html         style.css / app.js 的 ?v= 參數與頁尾版本號
"""

import json
import re
import sys
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
VERSION_JSON = DOCS / "version.json"
APP_JS = DOCS / "app.js"
INDEX = DOCS / "index.html"


def current() -> str:
    return json.loads(VERSION_JSON.read_text(encoding="utf-8"))["version"]


def next_version(cur: str, arg: str) -> str:
    major, minor, patch = (int(x) for x in cur.split("."))
    if arg == "patch":
        return f"{major}.{minor}.{patch + 1}"
    if arg == "minor":
        return f"{major}.{minor + 1}.0"
    if arg == "major":
        return f"{major + 1}.0.0"
    if re.fullmatch(r"\d+\.\d+\.\d+", arg):
        return arg
    sys.exit(f"看不懂的版本：{arg}（請用 1.2.3、patch、minor 或 major）")


def sub_once(path: Path, pattern: str, repl: str, count: int = 1):
    text = path.read_text(encoding="utf-8")
    new, n = re.subn(pattern, repl, text)
    if n != count:
        sys.exit(f"{path.name}: 預期找到 {count} 處，實際 {n} 處，未修改任何檔案")
    return new


def main():
    cur = current()
    if len(sys.argv) < 2:
        print(f"目前版本：{cur}")
        return
    new = next_version(cur, sys.argv[1])

    # 先全部算好再寫入，任一檔案對不上就整個放棄
    app = sub_once(APP_JS, r'const APP_VERSION = "[^"]+";', f'const APP_VERSION = "{new}";')
    index = INDEX.read_text(encoding="utf-8")
    index, n1 = re.subn(r'(style\.css|app\.js)\?v=[^"]+"', rf'\1?v={new}"', index)
    index, n2 = re.subn(r'(<span id="ver">)[^<]+(</span>)', rf"\g<1>{new}\g<2>", index)
    if n1 != 2 or n2 != 1:
        sys.exit("index.html 的版本位置對不上，未修改任何檔案")

    APP_JS.write_text(app, encoding="utf-8")
    INDEX.write_text(index, encoding="utf-8")
    VERSION_JSON.write_text(json.dumps({"version": new}) + "\n", encoding="utf-8")
    print(f"版本 {cur} → {new}")


if __name__ == "__main__":
    main()

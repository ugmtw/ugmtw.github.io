(() => {
  // 版本號：用 scripts/bump_version.py 更新，請勿手動修改
  const APP_VERSION = "1.7.0";
  const PAGE = 48;
  const TAX = 1.1; // 日本價格皆含 10% 消費稅
  const $ = (id) => document.getElementById(id);

  const BRANDS = {
    uniqlo: { name: "UNIQLO", hint: "例如 HEATTECH、469742", color: "#e60012" },
    gu: { name: "GU", hint: "例如 牛仔褲、364634", color: "#0b2c6b" },
    salomon: { name: "Salomon", hint: "例如 XT-6、L41086600", color: "#111111" },
  };
  const BRAND_KEY = "uq-brand";
  const state = { brand: "uniqlo", data: null, all: [], rate: 0, rateSrc: "", liveRate: null, updatedAt: "", shown: PAGE };
  const cache = {}; // 已載入的品牌資料

  // 收藏存在瀏覽器 localStorage，以「台灣編號|日本編號」當 key。
  // UNIQLO 沿用最早的格式（沒有品牌前綴），其他品牌加上「品牌:」避免編號重複。
  const FAV_KEY = "uq-favs";
  const favs = new Set(JSON.parse(localStorage.getItem(FAV_KEY) || "[]"));
  const favPrefix = () => (state.brand === "uniqlo" ? "" : `${state.brand}:`);
  // 台灣官網沒有的商品用「jp|日本編號」
  const favId = (p) => `${favPrefix()}${p.tw ? p.code : "jp"}|${p.jp.id}`;
  const jpOnlyView = () => $("view").checked;
  const isBrandFav = (id) => (state.brand === "uniqlo" ? !id.includes(":") : id.startsWith(favPrefix()));
  const favCount = () => [...favs].filter(isBrandFav).length;
  const HEART = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s-7.5-4.6-9.6-9.3C.9 8.3 3 4.5 6.7 4.5c2.1 0 3.6 1.2 5.3 3.1 1.7-1.9 3.2-3.1 5.3-3.1 3.7 0 5.8 3.8 4.3 7.2C19.5 16.4 12 21 12 21z"/></svg>`;
  const saveFavs = () => localStorage.setItem(FAV_KEY, JSON.stringify([...favs]));

  const fmtTwd = (n) => "NT$" + Math.round(n).toLocaleString("zh-TW");
  const fmtJpy = (n) => "¥" + Math.round(n).toLocaleString("ja-JP");
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function jpTwd(p) {
    const yen = $("taxfree").checked ? p.jp.price / TAX : p.jp.price;
    return yen * state.rate;
  }

  // 正值 = 日本比較便宜（以台灣價格為基準的百分比）
  function saving(p) {
    const jp = jpTwd(p);
    return { abs: p.tw.price - jp, pct: (p.tw.price - jp) / p.tw.price };
  }

  function filtered() {
    const q = $("q").value.trim().toLowerCase();
    const g = $("gender").value;
    const onlyJp = $("onlyJp").checked;
    const sale = $("sale").value;
    const onlyFav = $("onlyFav").checked;
    let list = state.all.filter((p) => {
      if (onlyFav && !favs.has(favId(p))) return false;
      if (g && p.gender !== g) return false;
      if (q && !(`${p.name} ${p.jp.name} ${p.code} ${p.jp.id}`.toLowerCase().includes(q))) return false;
      const twSale = p.tw && p.tw.sale;
      if (onlyJp && p.tw && saving(p).abs <= 0) return false;
      if (sale === "any" && !twSale && !p.jp.sale) return false;
      if (sale === "tw" && !twSale) return false;
      if (sale === "jp" && !p.jp.sale) return false;
      if (sale === "none" && (twSale || p.jp.sale)) return false;
      return true;
    });
    const key = $("sort").value;
    if (jpOnlyView()) {
      // 沒有台灣價格可比：只能照日本價格排，其他排序維持日本官網的推薦順序
      if (key === "twAsc") list.sort((a, b) => a.jp.price - b.jp.price);
      if (key === "twDesc") list.sort((a, b) => b.jp.price - a.jp.price);
      return list;
    }
    const cmp = {
      jpcheap: (a, b) => saving(b).pct - saving(a).pct,
      twcheap: (a, b) => saving(a).pct - saving(b).pct,
      saveAbs: (a, b) => Math.abs(saving(b).abs) - Math.abs(saving(a).abs),
      twAsc: (a, b) => a.tw.price - b.tw.price,
      twDesc: (a, b) => b.tw.price - a.tw.price,
    }[key];
    // 任一邊官網缺貨（買不到）的排到最後，避免售完的出清商品佔滿前面
    const oos = (p) => (p.jp.soldOut || (p.tw && p.tw.soldOut) ? 1 : 0);
    return list.sort((a, b) => oos(a) - oos(b) || cmp(a, b));
  }

  // 官網缺貨（所有尺寸都賣完）
  const oosTag = (side) => (side && side.soldOut ? `<span class="oos">缺貨</span>` : "");

  // 日本原價（只有 Salomon 這類日本官網有標原價的品牌才有 origin），換算成台幣
  function jpStrike(p) {
    if (p.jp.origin === undefined) return "";
    const show = p.jp.origin > p.jp.price;
    const yen = $("taxfree").checked ? p.jp.origin / TAX : p.jp.origin;
    return `<span class="strike">${show ? fmtTwd(yen * state.rate) : ""}</span>`;
  }

  function saleTag(s) {
    if (!s) return "";
    if (!s.until) return `<span class="sale">${esc(s.type)}</span>`;
    // 窄卡片放不下「期間限定 至 12/18」，改顯示精簡版「限定至12/18」
    const shortType = s.type === "期間限定" ? "限定" : s.type;
    return `<span class="sale"><span class="long">${esc(s.type)} 至 ${esc(s.until)}</span><span class="short">${esc(shortType)}至${esc(s.until)}</span></span>`;
  }

  // 台灣官網沒有的日本商品
  function jpOnlyCard(p) {
    const jp = jpTwd(p);
    const jpYen = $("taxfree").checked ? `${fmtJpy(p.jp.price / TAX)} 免稅` : fmtJpy(p.jp.price);
    const fav = favs.has(favId(p));
    return `<article class="card">
      <button class="fav${fav ? " on" : ""}" data-fav="${esc(favId(p))}" aria-pressed="${fav}" aria-label="${fav ? "取消收藏" : "加入收藏"}">${HEART}</button>
      <img loading="lazy" src="${esc(p.jp.img)}" alt="${esc(p.name)}">
      <div class="body">
        <p class="name">${esc(p.name)}</p>
        <span class="code"><span>${esc(p.gender)}</span>・<span>日 ${esc(p.jp.id)}</span></span>
        <span class="badge na"><span class="long">日本限定</span><span class="short">日本限定</span></span>
        <div class="prices">
          <div class="side">
            <div class="lbl">台灣</div>
            <span class="none">官網未販售</span><span class="strike"></span>
          </div>
          <div class="side">
            <div class="lbl">日本${saleTag(p.jp.sale)}${oosTag(p.jp)}</div>
            <a href="${esc(p.jp.url)}" target="_blank" rel="noopener" class="win">≈ ${fmtTwd(jp)} <span class="yen">${jpYen}</span>${jpStrike(p)}</a>
          </div>
        </div>
      </div>
    </article>`;
  }

  function card(p) {
    if (!p.tw) return jpOnlyCard(p);
    const s = saving(p);
    const jp = jpTwd(p);
    const pct = Math.round(Math.abs(s.pct) * 100);
    let badge;
    // long = 一般版文字，short = 手機多欄時的精簡文字
    const b = (cls, long, short) => `<span class="badge ${cls}"><span class="long">${long}</span><span class="short">${short}</span></span>`;
    if (Math.abs(s.abs) < 10) badge = b("eq", "價格差不多", "差不多");
    else if (s.abs > 0) badge = b("jp", `日本便宜 ${pct}%（省 ${fmtTwd(s.abs)}）`, `日本 -${pct}%`);
    else badge = b("tw", `台灣便宜 ${pct}%（省 ${fmtTwd(-s.abs)}）`, `台灣 -${pct}%`);

    // 沒有原價時也輸出空的 strike，讓窄卡片每張都保留同樣的高度
    const twStrike = `<span class="strike">${p.tw.origin > p.tw.price ? fmtTwd(p.tw.origin) : ""}</span>`;
    const jpYen = $("taxfree").checked ? `${fmtJpy(p.jp.price / TAX)} 免稅` : fmtJpy(p.jp.price);

    const fav = favs.has(favId(p));
    return `<article class="card">
      <button class="fav${fav ? " on" : ""}" data-fav="${esc(favId(p))}" aria-pressed="${fav}" aria-label="${fav ? "取消收藏" : "加入收藏"}">${HEART}</button>
      <img loading="lazy" src="${esc(p.tw.img || p.jp.img)}" alt="${esc(p.name)}" onerror="this.onerror=null;this.src='${esc(p.jp.img)}'">
      <div class="body">
        <p class="name">${esc(p.name)}</p>
        <span class="code"><span>${esc(p.gender)}</span>・<span>台 ${esc(p.code)}</span>／<span>日 ${esc(p.jp.id)}</span></span>
        ${badge}
        <div class="prices">
          <div class="side">
            <div class="lbl">台灣${saleTag(p.tw.sale)}${oosTag(p.tw)}</div>
            <a href="${esc(p.tw.url)}" target="_blank" rel="noopener" class="${s.abs < 0 ? "win" : ""}">${fmtTwd(p.tw.price)}${twStrike}</a>
          </div>
          <div class="side">
            <div class="lbl">日本${saleTag(p.jp.sale)}${oosTag(p.jp)}</div>
            <a href="${esc(p.jp.url)}" target="_blank" rel="noopener" class="${s.abs > 0 ? "win" : ""}">≈ ${fmtTwd(jp)} <span class="yen">${jpYen}</span>${jpStrike(p)}</a>
          </div>
        </div>
      </div>
    </article>`;
  }

  function render() {
    const list = filtered();
    const page = list.slice(0, state.shown);
    $("grid").innerHTML = page.length ? page.map(card).join("") : `<div class="empty">${$("onlyFav").checked ? "還沒有收藏商品，點商品圖片右上角的 ♡ 就能收藏" : "找不到符合的商品"}</div>`;
    $("favCount").textContent = favCount();
    $("more").hidden = list.length <= state.shown;
    const upd = state.updatedAt ? new Date(state.updatedAt).toLocaleString("zh-TW", { hour12: false }) : "-";
    const head = jpOnlyView()
      ? `共 ${list.length} 件日本限定（台灣官網找不到，台灣門市可能仍有販售）`
      : `共 ${list.length} 件（日本較便宜 ${list.filter((p) => saving(p).abs > 0).length} 件）`;
    $("meta").textContent =
      `${head}・匯率 1 JPY = ${state.rate.toFixed(4)} TWD（${state.rateSrc}）・價格更新：${upd}`;
  }

  function reset() { state.shown = PAGE; render(); }

  async function liveRate() {
    try {
      const r = await fetch("https://open.er-api.com/v6/latest/JPY");
      const d = await r.json();
      if (d.result === "success" && d.rates && d.rates.TWD) return d.rates.TWD;
    } catch (_) { /* 失敗就用爬蟲當時的匯率 */ }
    return null;
  }

  async function loadBrand(brand) {
    if (!cache[brand]) {
      const res = await fetch(`data/${brand}.json`, { cache: "no-cache" });
      if (!res.ok) throw new Error(`${BRANDS[brand].name} 資料讀取失敗（${res.status}）`);
      cache[brand] = await res.json();
    }
    return cache[brand];
  }

  async function switchBrand(brand) {
    if (!BRANDS[brand]) brand = "uniqlo";
    state.brand = brand;
    localStorage.setItem(BRAND_KEY, brand);
    document.body.dataset.brand = brand;
    document.querySelector('meta[name="theme-color"]').content = BRANDS[brand].color;
    document.querySelectorAll("#brands [data-brand]").forEach((b) => {
      const on = b.dataset.brand === brand;
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", on);
    });
    $("q").placeholder = `搜尋 ${BRANDS[brand].name} 商品名稱或編號，${BRANDS[brand].hint}`;
    const u = new URL(location.href);
    u.searchParams.set("brand", brand);
    history.replaceState(null, "", u.toString());

    $("meta").textContent = "載入中…";
    const data = await loadBrand(brand);
    if (state.brand !== brand) return; // 載入途中又切換了品牌
    state.data = data;
    state.updatedAt = data.updatedAt;
    if (state.liveRate) { state.rate = state.liveRate; state.rateSrc = "即時"; }
    else { state.rate = data.rate.JPY_TWD; state.rateSrc = "價格更新時"; }

    applyView();
  }

  // 「台日比價」或「日本限定」：換資料來源、排序選項與性別選單
  function applyView() {
    if (!state.data) return;
    const jpOnly = jpOnlyView();
    state.all = jpOnly ? state.data.jpOnly || [] : state.data.products;
    const sortKeep = $("sort").value;
    $("sort").innerHTML = (jpOnly ? SORT_JP_ONLY : SORT_COMPARE).map(([v, t]) => `<option value="${v}">${t}</option>`).join("");
    $("sort").value = [...$("sort").options].some((o) => o.value === sortKeep) ? sortKeep : $("sort").options[0].value;
    $("onlyJp").disabled = jpOnly;
    $("onlyJp").closest(".chk").classList.toggle("off", jpOnly);
    $("sale").querySelector('[value="tw"]').hidden = jpOnly;
    if (jpOnly && $("sale").value === "tw") $("sale").value = "";

    // 各品牌的性別分類不同，切換時重建選單（原本選的若還存在就保留）
    const keep = $("gender").value;
    const genders = [...new Set(state.all.map((p) => p.gender).filter(Boolean))];
    $("gender").innerHTML = `<option value="">全部</option>` + genders.map((g) => `<option>${esc(g)}</option>`).join("");
    $("gender").value = genders.includes(keep) ? keep : "";
    reset();
  }

  const SORT_COMPARE = [
    ["jpcheap", "日本省最多（%）"], ["twcheap", "台灣省最多（%）"], ["saveAbs", "價差金額（大→小）"],
    ["twAsc", "台灣價格（低→高）"], ["twDesc", "台灣價格（高→低）"],
  ];
  const SORT_JP_ONLY = [["rec", "日本官網推薦順序"], ["twAsc", "日本價格（低→高）"], ["twDesc", "日本價格（高→低）"]];

  async function init() {
    const params = new URLSearchParams(location.search);
    if (params.get("view") === "jponly") $("view").checked = true;
    const q = params.get("q");
    if (q) $("q").value = q;
    await switchBrand(params.get("brand") || localStorage.getItem(BRAND_KEY) || "uniqlo");

    const live = await liveRate();
    if (live) { state.liveRate = live; state.rate = live; state.rateSrc = "即時"; render(); }
  }

  $("brands").addEventListener("click", (e) => {
    const b = e.target.closest("[data-brand]");
    if (!b || b.dataset.brand === state.brand) return;
    switchBrand(b.dataset.brand).catch((err) => { $("meta").textContent = err.message; });
  });

  let t;
  $("q").addEventListener("input", () => { clearTimeout(t); t = setTimeout(reset, 150); });
  ["gender", "sort", "sale", "taxfree", "onlyJp", "onlyFav"].forEach((id) => $(id).addEventListener("change", reset));
  $("view").addEventListener("change", () => {
    const u = new URL(location.href);
    if (jpOnlyView()) u.searchParams.set("view", "jponly"); else u.searchParams.delete("view");
    history.replaceState(null, "", u.toString());
    applyView();
  });
  // 手機每排顯示幾個（記在瀏覽器）
  const COLS_KEY = "uq-cols";
  $("cols").value = localStorage.getItem(COLS_KEY) || "3";
  $("grid").dataset.cols = $("cols").value;
  $("cols").addEventListener("change", () => {
    $("grid").dataset.cols = $("cols").value;
    localStorage.setItem(COLS_KEY, $("cols").value);
  });

  $("grid").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-fav]");
    if (!btn) return;
    const id = btn.dataset.fav;
    if (favs.has(id)) favs.delete(id); else favs.add(id);
    saveFavs();
    if ($("onlyFav").checked) { render(); return; }
    const on = favs.has(id);
    btn.classList.toggle("on", on);
    btn.setAttribute("aria-pressed", on);
    btn.setAttribute("aria-label", on ? "取消收藏" : "加入收藏");
    $("favCount").textContent = favCount();
  });
  $("more").addEventListener("click", () => { state.shown += PAGE; render(); });

  // ---------- 分享與加到主畫面 ----------
  const SHARE_TEXT = "JP PRICE｜日本價：UNIQLO、GU、Salomon 台灣 vs 日本官網價格，換算台幣比一比";
  // 分享出去的網址只帶品牌，不帶版本、搜尋等參數
  const shareUrl = () => `${location.origin}${location.pathname}?brand=${state.brand}`;
  const isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const isStandalone = () => matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  let installEvent = null; // Android / 電腦 Chrome 的安裝提示
  window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); installEvent = e; });
  window.addEventListener("appinstalled", () => { installEvent = null; toast("已加到主畫面"); });

  let toastTimer;
  function toast(msg) {
    $("toast").textContent = msg;
    $("toast").hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { $("toast").hidden = true; }, 2200);
  }

  function openSheet() {
    $("copyUrl").textContent = shareUrl();
    $("doShare").hidden = !navigator.share;
    $("doInstall").hidden = isStandalone(); // 已經從主畫面打開就不用再加
    $("iosGuide").hidden = true;
    $("otherGuide").hidden = true;
    $("sheet").hidden = false;
  }
  const closeSheet = () => { $("sheet").hidden = true; };

  async function copyLink() {
    try {
      await navigator.clipboard.writeText(shareUrl());
    } catch (_) {
      const t = document.createElement("textarea");
      t.value = shareUrl(); document.body.appendChild(t); t.select();
      document.execCommand("copy"); t.remove();
    }
    closeSheet();
    toast("已複製連結");
  }

  $("shareBtn").addEventListener("click", openSheet);
  $("sheetClose").addEventListener("click", closeSheet);
  $("sheet").addEventListener("click", (e) => { if (e.target === $("sheet")) closeSheet(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("sheet").hidden) closeSheet(); });
  $("doCopy").addEventListener("click", copyLink);
  $("doShare").addEventListener("click", async () => {
    try {
      await navigator.share({ title: "JP PRICE｜日本價", text: SHARE_TEXT, url: shareUrl() });
      closeSheet();
    } catch (err) {
      if (err && err.name === "AbortError") return; // 使用者自己取消
      copyLink();
    }
  });
  $("doInstall").addEventListener("click", async () => {
    if (installEvent) {
      installEvent.prompt();
      const { outcome } = await installEvent.userChoice;
      installEvent = null;
      if (outcome === "accepted") closeSheet();
      return;
    }
    // iPhone 不開放網站直接安裝，只能教使用者手動加
    $("iosGuide").hidden = !isIOS;
    $("otherGuide").hidden = isIOS;
  });

  // ---------- 下拉更新 ----------
  // 一般瀏覽器本來就能下拉重新整理；從主畫面打開（沒有網址列）時 iPhone 不支援，所以自己做。
  // 網址加 ?ptr 可在一般瀏覽器測試。
  if (isStandalone() || new URLSearchParams(location.search).has("ptr")) {
    const PULL = 70; // 拉超過這個距離放開就更新
    const ptr = $("ptr");
    let startY = null, dist = 0;
    const setPull = (d) => {
      dist = d;
      ptr.style.transform = `translate(-50%, ${Math.min(d, 110) - 60}px)`;
      ptr.style.opacity = Math.min(d / PULL, 1);
      ptr.classList.toggle("ready", d >= PULL);
      $("ptrText").textContent = d >= PULL ? "放開更新" : "下拉更新";
    };
    window.addEventListener("touchstart", (e) => {
      startY = window.scrollY <= 0 && $("sheet").hidden ? e.touches[0].clientY : null;
    }, { passive: true });
    window.addEventListener("touchmove", (e) => {
      if (startY === null) return;
      const d = (e.touches[0].clientY - startY) * 0.55; // 加點阻力，手感比較像原生
      if (d > 0 && window.scrollY <= 0) setPull(d); else if (dist) setPull(0);
    }, { passive: true });
    window.addEventListener("touchend", () => {
      if (startY === null) return;
      startY = null;
      if (dist >= PULL) {
        ptr.classList.add("loading");
        $("ptrText").textContent = "更新中…";
        ptr.style.transform = "translate(-50%, 20px)";
        // 重新載入會一併檢查新版本、重新讀價格資料
        setTimeout(() => location.reload(), 250);
      } else {
        setPull(0);
      }
    });
  }

  // ---------- 新版偵測 ----------
  // GitHub Pages 會讓瀏覽器快取網頁 10 分鐘，發佈新版後重新整理可能還是舊版。
  // 這裡用不快取的方式讀 version.json，版本不同就換到帶 ?v=新版本 的網址，
  // 新網址不在快取裡，瀏覽器一定會重新下載網頁與 app.js / style.css。
  async function latestVersion() {
    try {
      const r = await fetch(`version.json?t=${Date.now()}`, { cache: "no-store" });
      return (await r.json()).version;
    } catch (_) {
      return null;
    }
  }

  function gotoVersion(v) {
    const u = new URL(location.href);
    if (u.searchParams.get("v") === v) return false; // 已經試過，避免 CDN 還沒更新時無限重整
    u.searchParams.set("v", v);
    location.replace(u.toString());
    return true;
  }

  async function checkVersion(auto) {
    const v = await latestVersion();
    if (!v || v === APP_VERSION) return;
    if (auto) gotoVersion(v);
    else $("newver").hidden = false; // 使用者正在看的時候不要突然重整，改成顯示提示
  }

  $("ver").textContent = APP_VERSION;

  // 頁尾顯示累計瀏覽次數（GoatCounter 公開計數）；讀不到就不顯示
  fetch("https://ugmtw.goatcounter.com/counter/TOTAL.json")
    .then((r) => (r.ok ? r.json() : Promise.reject()))
    .then((d) => {
      if (!d.count || d.count === "0") return;
      $("viewCount").textContent = d.count;
      $("views").hidden = false;
    })
    .catch(() => {});
  $("newver").addEventListener("click", async () => {
    const v = await latestVersion();
    if (!v || !gotoVersion(v)) location.reload();
  });
  // 手機切回這個分頁時也檢查一次
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") checkVersion(false);
  });
  checkVersion(true);

  init().catch((e) => { $("meta").textContent = "資料載入失敗：" + e.message; });
})();

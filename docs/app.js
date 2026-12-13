(() => {
  const PAGE = 48;
  const TAX = 1.1; // 日本價格皆含 10% 消費稅
  const $ = (id) => document.getElementById(id);

  const state = { all: [], rate: 0, rateSrc: "", updatedAt: "", shown: PAGE };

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
    let list = state.all.filter((p) => {
      if (g && p.gender !== g) return false;
      if (q && !(`${p.name} ${p.jp.name} ${p.code} ${p.jp.id}`.toLowerCase().includes(q))) return false;
      if (onlyJp && saving(p).abs <= 0) return false;
      if (sale === "any" && !p.tw.sale && !p.jp.sale) return false;
      if (sale === "tw" && !p.tw.sale) return false;
      if (sale === "jp" && !p.jp.sale) return false;
      if (sale === "none" && (p.tw.sale || p.jp.sale)) return false;
      return true;
    });
    const key = $("sort").value;
    const cmp = {
      jpcheap: (a, b) => saving(b).pct - saving(a).pct,
      twcheap: (a, b) => saving(a).pct - saving(b).pct,
      saveAbs: (a, b) => Math.abs(saving(b).abs) - Math.abs(saving(a).abs),
      twAsc: (a, b) => a.tw.price - b.tw.price,
      twDesc: (a, b) => b.tw.price - a.tw.price,
    }[key];
    return list.sort(cmp);
  }

  function saleTag(s) {
    if (!s) return "";
    return `<span class="sale">${esc(s.type)}${s.until ? " 至 " + esc(s.until) : ""}</span>`;
  }

  function card(p) {
    const s = saving(p);
    const jp = jpTwd(p);
    const pct = Math.round(Math.abs(s.pct) * 100);
    let badge;
    if (Math.abs(s.abs) < 10) badge = `<span class="badge eq">價格差不多</span>`;
    else if (s.abs > 0) badge = `<span class="badge jp">日本便宜 ${pct}%（省 ${fmtTwd(s.abs)}）</span>`;
    else badge = `<span class="badge tw">台灣便宜 ${pct}%（省 ${fmtTwd(-s.abs)}）</span>`;

    const twStrike = p.tw.origin > p.tw.price ? `<span class="strike">${fmtTwd(p.tw.origin)}</span>` : "";
    const jpYen = $("taxfree").checked ? `${fmtJpy(p.jp.price / TAX)} 免稅` : fmtJpy(p.jp.price);

    return `<article class="card">
      <img loading="lazy" src="${esc(p.tw.img || p.jp.img)}" alt="${esc(p.name)}" onerror="this.onerror=null;this.src='${esc(p.jp.img)}'">
      <div class="body">
        <p class="name">${esc(p.name)}</p>
        <span class="code">${esc(p.gender)}・台 ${esc(p.code)}／日 ${esc(p.jp.id)}</span>
        ${badge}
        <div class="prices">
          <span class="lbl">台灣</span>
          <a href="${esc(p.tw.url)}" target="_blank" rel="noopener" class="${s.abs < 0 ? "win" : ""}">${fmtTwd(p.tw.price)}${twStrike}</a>${saleTag(p.tw.sale)}
          <span class="lbl">日本</span>
          <a href="${esc(p.jp.url)}" target="_blank" rel="noopener" class="${s.abs > 0 ? "win" : ""}">≈ ${fmtTwd(jp)} <span class="yen">${jpYen}</span></a>${saleTag(p.jp.sale)}
        </div>
      </div>
    </article>`;
  }

  function render() {
    const list = filtered();
    const page = list.slice(0, state.shown);
    $("grid").innerHTML = page.length ? page.map(card).join("") : `<div class="empty">找不到符合的商品</div>`;
    $("more").hidden = list.length <= state.shown;
    const cheaperJp = list.filter((p) => saving(p).abs > 0).length;
    const upd = state.updatedAt ? new Date(state.updatedAt).toLocaleString("zh-TW", { hour12: false }) : "-";
    $("meta").textContent =
      `共 ${list.length} 件（日本較便宜 ${cheaperJp} 件）・匯率 1 JPY = ${state.rate.toFixed(4)} TWD（${state.rateSrc}）・價格更新：${upd}`;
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

  async function init() {
    const res = await fetch("data/products.json", { cache: "no-cache" });
    const data = await res.json();
    state.all = data.products;
    state.rate = data.rate.JPY_TWD;
    state.rateSrc = "價格更新時";
    state.updatedAt = data.updatedAt;

    const genders = [...new Set(state.all.map((p) => p.gender).filter(Boolean))];
    $("gender").insertAdjacentHTML("beforeend", genders.map((g) => `<option>${esc(g)}</option>`).join(""));

    const q = new URLSearchParams(location.search).get("q");
    if (q) $("q").value = q;
    render();

    const live = await liveRate();
    if (live) { state.rate = live; state.rateSrc = "即時"; render(); }
  }

  let t;
  $("q").addEventListener("input", () => { clearTimeout(t); t = setTimeout(reset, 150); });
  ["gender", "sort", "sale", "taxfree", "onlyJp"].forEach((id) => $(id).addEventListener("change", reset));
  $("more").addEventListener("click", () => { state.shown += PAGE; render(); });

  init().catch((e) => { $("meta").textContent = "資料載入失敗：" + e.message; });
})();

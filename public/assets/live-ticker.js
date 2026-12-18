(() => {
  "use strict";

  const INDEX_META = [
    { code: "sh000001", name: "上证指数" },
    { code: "sz399001", name: "深证成指" },
    { code: "sz399006", name: "创业板指" },
    { code: "sh000688", name: "科创50" },
  ];
  const CODES = INDEX_META.map((x) => x.code);
  const INTERVAL_MS = 5000;

  let timer = null;
  let inflight = false;
  let lastGoodQuotes = null;

  function formatBjHms(date = new Date()) {
    return new Intl.DateTimeFormat("zh-CN", {
      timeZone: "Asia/Shanghai",
      hour12: false,
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    }).format(date);
  }

  function isTradingHoursBj(date = new Date()) {
    const parts = new Intl.DateTimeFormat("en-GB", {
      timeZone: "Asia/Shanghai",
      weekday: "short",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).formatToParts(date);
    const map = Object.fromEntries(parts.map((p) => [p.type, p.value]));
    if (map.weekday === "Sat" || map.weekday === "Sun") return false;
    const hm = Number(`${map.hour}${map.minute}`);
    return (hm >= 925 && hm <= 1135) || (hm >= 1255 && hm <= 1505);
  }

  function removeLegacyBottomBar() {
    document
      .querySelectorAll("#live-ticker-bar, .live-ticker-bar")
      .forEach((el) => el.remove());
  }

  function findIndexCards() {
    const candidates = Array.from(document.querySelectorAll("section, div, article")).filter((el) => {
      if (el.closest("#live-ticker-bar, .live-ticker-bar")) return false;
      const text = (el.textContent || "").trim();
      const matchedNames = INDEX_META.filter((m) => text.startsWith(m.name));
      return matchedNames.length === 1 && el.children.length >= 2 && el.children.length <= 6;
    });

    const map = new Map();
    for (const meta of INDEX_META) {
      const card = candidates.find((el) => (el.textContent || "").trim().startsWith(meta.name));
      if (card) map.set(meta.code, card);
    }
    return map;
  }

  function formatPrice(val) {
    return val.toLocaleString("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  }

  function applyQuotesToCards(quotes, hms, modeLabel) {
    removeLegacyBottomBar();
    const cards = findIndexCards();

    for (const meta of INDEX_META) {
      const card = cards.get(meta.code);
      if (!card) continue;

      const q = quotes && quotes[meta.code];
      if (!q || !Number.isFinite(q.price)) continue;

      const sign = q.pct > 0 ? "+" : "";
      const pctText = `${sign}${q.pct.toFixed(2)}%`;
      const color = q.pct > 0 ? "#f87171" : q.pct < 0 ? "#4ade80" : "#cbd5e1";

      // 优先更新卡片内已有的主价格/涨跌幅节点（兼容常见结构）
      const priceEl =
        card.querySelector("[data-price], .price, .value, h2, h3, strong") ||
        card.children[1];
      const pctEl =
        card.querySelector("[data-pct], .pct, .change, small") ||
        card.children[2];

      if (priceEl && priceEl.children.length === 0) {
        priceEl.textContent = formatPrice(q.price);
        priceEl.style.color = color;
      }
      if (pctEl && pctEl.children.length === 0) {
        pctEl.textContent = pctText;
        pctEl.style.color = color;
      }

      // 卡片内只保留 1 行轻量实时戳，不改外层风控锁死
      let tag = card.querySelector(`[data-live-stamp="${meta.code}"]`);
      if (!tag) {
        tag = document.createElement("div");
        tag.dataset.liveStamp = meta.code;
        tag.style.cssText =
          "margin-top:4px;font-size:11px;opacity:0.8;font-variant-numeric:tabular-nums;";
        card.appendChild(tag);
      }
      tag.textContent = `${modeLabel} ${hms}`;
      tag.style.color = color;
    }
  }

  function parseTencentGlobals() {
    const out = {};
    for (const code of CODES) {
      const raw = window[`v_${code}`];
      if (typeof raw !== "string" || !raw) continue;
      const parts = raw.split("~");
      if (parts.length < 33) continue;
      const price = Number(parts[3]);
      const prev = Number(parts[4]);
      let pct = Number(parts[32]);
      if (!Number.isFinite(pct) && prev > 0 && price > 0) {
        pct = ((price - prev) / prev) * 100;
      }
      if (Number.isFinite(price) && price > 0) {
        out[code] = { price, pct: Number.isFinite(pct) ? pct : 0 };
      }
    }
    return out;
  }

  function fetchOnce(force = false) {
    removeLegacyBottomBar();
    if (inflight) return;

    const hms = formatBjHms();
    const trading = isTradingHoursBj();

    // 盘中按 5s 轮询；盘外/后台若 force=true 仍可拉一次最新报价，否则保留末值
    if (!force && (document.hidden || !trading)) {
      if (lastGoodQuotes) {
        applyQuotesToCards(lastGoodQuotes, hms, "末值");
      }
      return;
    }

    inflight = true;
    const script = document.createElement("script");
    const url = `https://qt.gtimg.cn/q=${CODES.join(",")}&_=${Date.now()}`;
    let settled = false;

    const cleanup = () => {
      inflight = false;
      clearTimeout(timeoutId);
      script.remove();
    };

    const timeoutId = window.setTimeout(() => {
      if (settled) return;
      settled = true;
      cleanup();
      if (lastGoodQuotes) applyQuotesToCards(lastGoodQuotes, hms, "缓存");
    }, 6000);

    script.src = url;
    script.async = true;

    script.onload = () => {
      if (settled) return;
      settled = true;
      const quotes = parseTencentGlobals();
      cleanup();
      if (!Object.keys(quotes).length) {
        if (lastGoodQuotes) applyQuotesToCards(lastGoodQuotes, hms, "缓存");
        return;
      }
      lastGoodQuotes = quotes;
      applyQuotesToCards(quotes, hms, "LIVE");
    };

    script.onerror = () => {
      if (settled) return;
      settled = true;
      cleanup();
      if (lastGoodQuotes) applyQuotesToCards(lastGoodQuotes, hms, "缓存");
    };

    document.head.appendChild(script);
  }

  function boot() {
    removeLegacyBottomBar();
    fetchOnce(true);
    if (timer) clearInterval(timer);
    timer = window.setInterval(() => fetchOnce(false), INTERVAL_MS);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) fetchOnce(true);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }
})();
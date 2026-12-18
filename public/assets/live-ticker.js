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

  function cleanupArtifacts() {
    document
      .querySelectorAll("#live-ticker-bar, .live-ticker-bar")
      .forEach((el) => el.remove());

    // 清理之前挂错位置、没有 data-live-stamp 的孤立 LIVE 节点
    document.querySelectorAll("body *").forEach((el) => {
      if (el.children.length === 0 && !el.hasAttribute("data-live-stamp")) {
        const t = (el.textContent || "").trim();
        if (/^LIVE\s+\d{2}:\d{2}:\d{2}$/.test(t)) {
          el.remove();
        }
      }
    });
  }

  function findIndexCards() {
    const map = new Map();
    const all = Array.from(document.querySelectorAll("section, div, article, li"));

    for (const meta of INDEX_META) {
      // 优先找包含该指数名称且面积/文本较紧凑的卡片（排除整页/整行大容器）
      const candidates = all.filter((el) => {
        if (el.closest("#live-ticker-bar, .live-ticker-bar")) return false;
        const text = (el.textContent || "").trim();
        if (!text.includes(meta.name)) return false;
        const otherCount = INDEX_META.filter(
          (m) => m.code !== meta.code && text.includes(m.name)
        ).length;
        if (otherCount > 0) return false;
        const rect = el.getBoundingClientRect();
        return rect.width > 80 && rect.width < 600 && rect.height > 40 && rect.height < 260;
      });

      candidates.sort(
        (a, b) =>
          a.getBoundingClientRect().width * a.getBoundingClientRect().height -
          b.getBoundingClientRect().width * b.getBoundingClientRect().height
      );

      if (candidates[0]) {
        map.set(meta.code, candidates[0]);
      }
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
    cleanupArtifacts();
    const cards = findIndexCards();

    for (const meta of INDEX_META) {
      const card = cards.get(meta.code);
      if (!card) continue;

      const q = quotes && quotes[meta.code];
      if (!q || !Number.isFinite(q.price)) continue;

      const sign = q.pct > 0 ? "+" : "";
      const pctText = `${sign}${q.pct.toFixed(2)}%`;
      const color = q.pct > 0 ? "#f87171" : q.pct < 0 ? "#4ade80" : "#cbd5e1";

      // 逐个文本节点/叶子节点更新点位与涨跌幅，避免误改 MISSING 标签
      const leaves = Array.from(card.querySelectorAll("*")).filter(
        (el) => el.children.length === 0 && !el.hasAttribute("data-live-stamp")
      );

      const priceLeaf = leaves.find((el) =>
        /^\d{1,3}(,\d{3})*\.\d{2}$/.test((el.textContent || "").trim())
      );
      const pctLeaf = leaves.find((el) =>
        /^[+-]?\d+(\.\d+)?%$/.test((el.textContent || "").trim())
      );

      if (priceLeaf) {
        priceLeaf.textContent = formatPrice(q.price);
        priceLeaf.style.color = color;
      }
      if (pctLeaf) {
        pctLeaf.textContent = pctText;
        pctLeaf.style.color = color;
      }

      // 每张卡片只保留 1 个专属 stamp，先删同卡旧 stamp 防重复
      card.querySelectorAll("[data-live-stamp]").forEach((n) => n.remove());
      const tag = document.createElement("div");
      tag.dataset.liveStamp = meta.code;
      tag.style.cssText =
        "margin-top:4px;font-size:11px;opacity:0.85;font-variant-numeric:tabular-nums;";
      tag.textContent = `${modeLabel} ${hms}`;
      tag.style.color = color;
      card.appendChild(tag);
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
    cleanupArtifacts();
    if (inflight) return;

    const hms = formatBjHms();
    const trading = isTradingHoursBj();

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
    cleanupArtifacts();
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
(() => {
  "use strict";

  const INDEX_META = [
    { code: "sh000001", name: "上证指数" },
    { code: "sz399001", name: "深证成指" },
    { code: "sz399006", name: "创业板指" },
    { code: "sh000688", name: "科创50" },
  ];
  const CODES = INDEX_META.map((x) => x.code);
  const INTERVAL_MS = 20000;

  let timer = null;
  let inflight = false;
  let lastGoodQuotes = null;

  function formatBjTime(date = new Date()) {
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

  function ensureBarDom() {
    let bar = document.getElementById("live-ticker-bar");
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "live-ticker-bar";
      bar.className = "live-ticker-bar";
      bar.setAttribute("data-readonly", "true");

      const badge = document.createElement("span");
      badge.id = "live-ticker-badge";
      badge.className = "live-ticker-badge";
      badge.dataset.state = "idle";
      badge.textContent = "LIVE 只读 · 未接入风控";

      const meta = document.createElement("span");
      meta.id = "live-ticker-meta";
      meta.className = "live-ticker-meta";
      meta.textContent = "等待刷新";

      const items = document.createElement("div");
      items.id = "live-ticker-items";
      items.className = "live-ticker-items";
      for (const item of INDEX_META) {
        const chip = document.createElement("span");
        chip.className = "live-ticker-chip";
        chip.dataset.liveQuote = item.code;
        chip.dataset.pct = "flat";
        chip.textContent = `${item.name} —`;
        items.appendChild(chip);
      }

      const btn = document.createElement("button");
      btn.id = "live-ticker-refresh";
      btn.type = "button";
      btn.className = "live-ticker-btn";
      btn.textContent = "刷新盘中指数";

      bar.append(badge, items, meta, btn);

      const lockBanner = document.querySelector('[class*="lock"], [id*="lock"]');
      const anchor =
        (lockBanner && lockBanner.parentElement) ||
        document.querySelector("header") ||
        document.body.firstElementChild;
      if (anchor && anchor.parentElement) {
        anchor.insertAdjacentElement("afterend", bar);
      } else {
        document.body.prepend(bar);
      }
    }
    return bar;
  }

  function setStatus(text, state = "live") {
    ensureBarDom();
    const badge = document.getElementById("live-ticker-badge");
    const meta = document.getElementById("live-ticker-meta");
    if (badge) badge.dataset.state = state;
    if (meta) meta.textContent = text;
  }

  function renderQuotes(quotes, labelSuffix = "") {
    ensureBarDom();
    for (const item of INDEX_META) {
      const q = quotes[item.code];
      const chip = document.querySelector(`#live-ticker-items [data-live-quote="${item.code}"]`);
      if (!chip) continue;

      if (!q || !Number.isFinite(q.price)) {
        chip.textContent = `${item.name} —`;
        chip.dataset.pct = "flat";
        continue;
      }

      const sign = q.pct > 0 ? "+" : "";
      chip.textContent = `${item.name} ${q.price.toFixed(2)} (${sign}${q.pct.toFixed(2)}%)${labelSuffix}`;
      chip.dataset.pct = q.pct > 0 ? "up" : q.pct < 0 ? "down" : "flat";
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
        out[code] = {
          name: parts[1] || code,
          price,
          pct: Number.isFinite(pct) ? pct : 0,
          source: "tencent_qt",
          mode: "live",
        };
      }
    }
    return out;
  }

  function fetchOnce(force = false) {
    ensureBarDom();
    if (inflight) return;

    const t = formatBjTime();
    if (!force && (document.hidden || !isTradingHoursBj())) {
      if (lastGoodQuotes) {
        renderQuotes(lastGoodQuotes, " · 末值");
      }
      setStatus(`非盘中/后台暂停 · ${t} BJT（不影响锁死）`, "idle");
      return;
    }

    inflight = true;
    setStatus(`拉取中 · ${t} BJT`, "idle");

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
      if (lastGoodQuotes) {
        renderQuotes(lastGoodQuotes, " · 缓存");
      }
      setStatus(`超时 · 保留快照与锁死 · ${formatBjTime()} BJT`, "degraded");
    }, 8000);

    script.src = url;
    script.async = true;

    script.onload = () => {
      if (settled) return;
      settled = true;
      const quotes = parseTencentGlobals();
      cleanup();
      if (Object.keys(quotes).length === 0) {
        if (lastGoodQuotes) {
          renderQuotes(lastGoodQuotes, " · 缓存");
        }
        setStatus(`解析为空 · 保留快照与锁死 · ${formatBjTime()} BJT`, "degraded");
        return;
      }
      lastGoodQuotes = quotes;
      renderQuotes(quotes, "");
      setStatus(`盘中只读 · ${formatBjTime()} BJT（不影响风控锁死）`, "live");
    };

    script.onerror = () => {
      if (settled) return;
      settled = true;
      cleanup();
      if (lastGoodQuotes) {
        renderQuotes(lastGoodQuotes, " · 缓存");
      }
      setStatus(`拉取失败 · 保留快照与锁死 · ${formatBjTime()} BJT`, "degraded");
    };

    document.head.appendChild(script);
  }

  function boot() {
    ensureBarDom();
    const btn = document.getElementById("live-ticker-refresh");
    if (btn && !btn.dataset.bound) {
      btn.dataset.bound = "1";
      btn.addEventListener("click", () => fetchOnce(true));
    }
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) fetchOnce(false);
    });
    fetchOnce(false);
    if (timer) clearInterval(timer);
    timer = window.setInterval(() => fetchOnce(false), INTERVAL_MS);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }

  window.addEventListener("beforeunload", () => {
    if (timer) clearInterval(timer);
  });
})();
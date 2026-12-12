(function () {
  const FACTOR_CN = {
    chg_zone: "涨跌区间",
    amount: "成交额",
    valuation: "估值",
    ma_trend: "均线趋势",
    overnight_gap: "隔夜跳空",
    intraday_hold: "日内承接",
    vol_price: "量价配合"
  };

  let curCode = "";
  let curName = "";
  let curTab = "min"; // min | day | week | month
  let styleInjected = false;

  function ensureStyles() {
    if (styleInjected) return;
    styleInjected = true;
    const style = document.createElement("style");
    style.id = "guanlan-quote-modal-style";
    style.textContent = `
      #qmOverlay {
        position: fixed; inset: 0; z-index: 9999;
        background: rgba(3, 7, 18, 0.82); backdrop-filter: blur(5px);
        display: none; align-items: center; justify-content: center; padding: 16px;
        font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
      }
      #qmOverlay.open { display: flex; }
      #qmCard {
        width: 100%; max-width: 820px;
        background: linear-gradient(180deg, #11192e 0%, #0b101d 100%);
        border: 1px solid rgba(56, 189, 248, 0.35); border-radius: 14px;
        padding: 18px 20px; color: #f1f5f9;
        box-shadow: 0 24px 64px rgba(0, 0, 0, 0.72);
        font-variant-numeric: tabular-nums;
      }
      .qm-top { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 12px; }
      .qm-title-wrap { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
      .qm-title { font-size: 16px; font-weight: 700; color: #f8fafc; }
      .qm-code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12.5px; color: #94a3b8; }
      .qm-quote { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 13px; }
      .qm-up { color: #f43f5e; }
      .qm-dn { color: #10b981; }
      .qm-close {
        background: rgba(30, 41, 59, 0.9); border: 1px solid rgba(148, 163, 184, 0.25);
        color: #cbd5e1; border-radius: 8px; padding: 5px 12px; font-size: 12px; cursor: pointer;
      }
      .qm-close:hover { border-color: #38bdf8; color: #fff; }
      .qm-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 10px; flex-wrap: wrap; }
      .qm-tabs { display: flex; gap: 6px; }
      .qm-tab {
        background: rgba(15, 23, 42, 0.85); border: 1px solid rgba(148, 163, 184, 0.16);
        color: #94a3b8; border-radius: 7px; padding: 4px 12px; font-size: 12px; cursor: pointer;
      }
      .qm-tab.active { background: rgba(56, 189, 248, 0.16); border-color: #38bdf8; color: #38bdf8; font-weight: 600; }
      .qm-hud { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11.5px; color: #94a3b8; }
      .qm-stage {
        position: relative; height: 270px;
        background: rgba(6, 10, 20, 0.85); border: 1px solid rgba(148, 163, 184, 0.14);
        border-radius: 10px; overflow: hidden;
      }
      .qm-msg { height: 100%; display: flex; align-items: center; justify-content: center; color: #64748b; font-size: 12.5px; }
      .qm-factors {
        margin-top: 12px; padding-top: 12px; border-top: 1px solid rgba(148, 163, 184, 0.12);
        display: flex; flex-wrap: wrap; gap: 7px; align-items: center;
      }
      .qm-ftag {
        background: rgba(15, 23, 42, 0.9); border: 1px solid rgba(148, 163, 184, 0.16);
        border-radius: 6px; padding: 3px 9px; font-size: 11.5px; color: #cbd5e1;
      }
      .qm-ftag b { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; color: #38bdf8; }
    `;
    document.head.appendChild(style);
  }

  function ensureModalDom() {
    ensureStyles();
    let overlay = document.getElementById("qmOverlay");
    if (overlay) return overlay;

    overlay = document.createElement("div");
    overlay.id = "qmOverlay";
    overlay.innerHTML = `
      <div id="qmCard">
        <div class="qm-top">
          <div class="qm-title-wrap">
            <span class="qm-title" id="qmTitle">--</span>
            <span class="qm-code" id="qmCode">--</span>
            <span class="qm-quote" id="qmQuote"></span>
          </div>
          <button type="button" class="qm-close" id="qmCloseBtn">关闭</button>
        </div>
        <div class="qm-toolbar">
          <div class="qm-tabs" id="qmTabs">
            <button type="button" class="qm-tab active" data-tab="min">分时</button>
            <button type="button" class="qm-tab" data-tab="day">日K</button>
            <button type="button" class="qm-tab" data-tab="week">周K</button>
            <button type="button" class="qm-tab" data-tab="month">月K</button>
          </div>
          <div class="qm-hud" id="qmHud">移动鼠标查看明细</div>
        </div>
        <div class="qm-stage" id="qmStage"><div class="qm-msg">加载行情中...</div></div>
        <div class="qm-factors" id="qmFactors"></div>
      </div>
    `;
    document.body.appendChild(overlay);

    overlay.addEventListener("click", (e) => {
      if (e.target === overlay) closeModal();
    });
    document.getElementById("qmCloseBtn").addEventListener("click", closeModal);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && overlay.classList.contains("open")) closeModal();
    });

    document.querySelectorAll("#qmTabs .qm-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#qmTabs .qm-tab").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        curTab = btn.dataset.tab || "min";
        loadAndRenderChart();
      });
    });

    return overlay;
  }

  function closeModal() {
    const overlay = document.getElementById("qmOverlay");
    if (overlay) overlay.classList.remove("open");
  }

  function toEmSecid(code) {
    const c = String(code || "").trim();
    const mkt = (c.startsWith("6") || c.startsWith("5") || c.startsWith("9")) ? "1" : "0";
    return `${mkt}.${c}`;
  }

  function toQtCode(code) {
    const c = String(code || "").trim();
    return (c.startsWith("6") || c.startsWith("5") || c.startsWith("9")) ? `sh${c}` : `sz${c}`;
  }

  function fetchJsonp(url, cbParam = "cb") {
    return new Promise((resolve, reject) => {
      const cbName = `__qm_cb_${Date.now()}_${Math.floor(Math.random() * 10000)}`;
      const script = document.createElement("script");
      const timer = setTimeout(() => {
        cleanup();
        reject(new Error("timeout"));
      }, 7000);

      function cleanup() {
        clearTimeout(timer);
        if (script.parentNode) script.parentNode.removeChild(script);
        try { delete window[cbName]; } catch (_) { window[cbName] = undefined; }
      }

      window[cbName] = (data) => {
        cleanup();
        resolve(data);
      };

      const sep = url.includes("?") ? "&" : "?";
      script.src = `${url}${sep}${cbParam}=${cbName}`;
      script.onerror = () => {
        cleanup();
        reject(new Error("script error"));
      };
      document.head.appendChild(script);
    });
  }

  function loadScriptTag(url) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = url;
      s.onload = () => { s.remove(); resolve(); };
      s.onerror = () => { s.remove(); reject(new Error("err")); };
      document.head.appendChild(s);
    });
  }

  function findStockItem(code) {
    const state = window.APP_STATE || {};
    const lists = [
      state.review && state.review.items,
      state.snapshot && state.snapshot.items
    ];
    for (const arr of lists) {
      if (Array.isArray(arr)) {
        const hit = arr.find((x) => String(x.code) === String(code));
        if (hit) return hit;
      }
    }
    return null;
  }

  function renderFactors(code) {
    const box = document.getElementById("qmFactors");
    if (!box) return;
    const item = findStockItem(code);
    const parts = [];
    if (item && item.q_score !== undefined) {
      parts.push(`<span class="qm-ftag">综合分 <b>${Number(item.q_score).toFixed(1)}</b></span>`);
    }
    if (item && item.stop_price !== undefined) {
      parts.push(`<span class="qm-ftag">止损线 <b>${Number(item.stop_price).toFixed(2)}</b></span>`);
    }
    const fs = item && item.factor_scores;
    if (fs && typeof fs === "object") {
      Object.entries(fs).forEach(([k, v]) => {
        parts.push(`<span class="qm-ftag">${FACTOR_CN[k] || k} <b>${v}</b></span>`);
      });
    }
    box.innerHTML = parts.length ? parts.join("") : `<span class="qm-hud">数据源：东方财富公开分时与复权 K 线</span>`;
  }

  function renderMinuteSvg(points, prevClose) {
    const stage = document.getElementById("qmStage");
    const hud = document.getElementById("qmHud");
    if (!points.length) {
      stage.innerHTML = `<div class="qm-msg">暂无分时数据</div>`;
      return;
    }

    const w = 780, h = 270, padL = 48, padR = 16, padT = 18, padB = 26;
    const plotW = w - padL - padR, plotH = h - padT - padB;
    const prices = points.map((p) => p.price);
    const base = prevClose || prices[0];
    const maxDelta = Math.max(0.01, ...prices.map((p) => Math.abs(p - base)));
    const minP = base - maxDelta * 1.15;
    const maxP = base + maxDelta * 1.15;
    const spanP = Math.max(0.005, maxP - minP);

    const xAt = (i) => padL + (i / Math.max(1, points.length - 1)) * plotW;
    const yAt = (p) => padT + plotH - ((p - minP) / spanP) * plotH;

    let dLine = "";
    let dArea = "";
    points.forEach((pt, i) => {
      const x = xAt(i).toFixed(1);
      const y = yAt(pt.price).toFixed(1);
      dLine += `${i === 0 ? "M" : " L"}${x},${y}`;
      dArea += `${i === 0 ? "M" : " L"}${x},${y}`;
    });
    dArea += ` L${xAt(points.length - 1).toFixed(1)},${(padT + plotH).toFixed(1)} L${xAt(0).toFixed(1)},${(padT + plotH).toFixed(1)} Z`;

    const last = points[points.length - 1];
    const chgPct = base > 0 ? ((last.price - base) / base) * 100 : 0;
    const strokeCol = chgPct >= 0 ? "#f43f5e" : "#10b981";
    const fillCol = chgPct >= 0 ? "rgba(244,63,94,0.16)" : "rgba(16,185,129,0.16)";

    stage.innerHTML = `
      <svg id="qmSvg" viewBox="0 0 ${w} ${h}" width="100%" height="100%">
        <line x1="${padL}" y1="${yAt(base).toFixed(1)}" x2="${w - padR}" y2="${yAt(base).toFixed(1)}" stroke="rgba(148,163,184,0.28)" stroke-dasharray="4,4"/>
        <text x="${padL - 6}" y="${(yAt(maxP) + 4).toFixed(1)}" fill="#64748b" font-size="10" text-anchor="end">${maxP.toFixed(2)}</text>
        <text x="${padL - 6}" y="${(yAt(base) + 4).toFixed(1)}" fill="#94a3b8" font-size="10" text-anchor="end">${base.toFixed(2)}</text>
        <text x="${padL - 6}" y="${(yAt(minP) + 4).toFixed(1)}" fill="#64748b" font-size="10" text-anchor="end">${minP.toFixed(2)}</text>
        <path d="${dArea}" fill="${fillCol}"/>
        <path d="${dLine}" fill="none" stroke="${strokeCol}" stroke-width="1.8"/>
        <line id="qmCrossX" x1="0" y1="${padT}" x2="0" y2="${padT + plotH}" stroke="rgba(255,255,255,0.35)" stroke-dasharray="2,2" style="display:none"/>
        <circle id="qmDot" cx="0" cy="0" r="3.5" fill="#fff" style="display:none"/>
      </svg>
    `;

    if (hud) {
      hud.textContent = `最新 ${last.price.toFixed(2)} (${chgPct >= 0 ? "+" : ""}${chgPct.toFixed(2)}%) · 时间 ${last.time}`;
    }

    const svg = document.getElementById("qmSvg");
    const crossX = document.getElementById("qmCrossX");
    const dot = document.getElementById("qmDot");
    svg.addEventListener("mousemove", (ev) => {
      const rect = svg.getBoundingClientRect();
      const relX = ((ev.clientX - rect.left) / rect.width) * w;
      const idx = Math.max(0, Math.min(points.length - 1, Math.round(((relX - padL) / plotW) * (points.length - 1))));
      const pt = points[idx];
      const px = xAt(idx);
      const py = yAt(pt.price);
      const dPct = base > 0 ? ((pt.price - base) / base) * 100 : 0;
      crossX.setAttribute("x1", px.toFixed(1));
      crossX.setAttribute("x2", px.toFixed(1));
      crossX.style.display = "block";
      dot.setAttribute("cx", px.toFixed(1));
      dot.setAttribute("cy", py.toFixed(1));
      dot.style.display = "block";
      if (hud) {
        hud.textContent = `${pt.time} · 价格 ${pt.price.toFixed(2)} (${dPct >= 0 ? "+" : ""}${dPct.toFixed(2)}%) · 量 ${pt.vol}`;
      }
    });
    svg.addEventListener("mouseleave", () => {
      crossX.style.display = "none";
      dot.style.display = "none";
    });
  }

  function renderKlineSvg(bars) {
    const stage = document.getElementById("qmStage");
    const hud = document.getElementById("qmHud");
    if (!bars.length) {
      stage.innerHTML = `<div class="qm-msg">暂无 K 线数据</div>`;
      return;
    }

    const w = 780, h = 270, padL = 48, padR = 16, padT = 18, padB = 26;
    const plotW = w - padL - padR, plotH = h - padT - padB;
    const lows = bars.map((b) => b.low);
    const highs = bars.map((b) => b.high);
    const minP = Math.min(...lows);
    const maxP = Math.max(...highs);
    const spanP = Math.max(0.01, maxP - minP);
    const step = plotW / bars.length;
    const candleW = Math.max(2.5, Math.min(9, step * 0.62));

    const yAt = (p) => padT + plotH - ((p - minP) / spanP) * plotH;
    const xAt = (i) => padL + i * step + step * 0.5;

    const candles = bars.map((b, i) => {
      const isUp = b.close >= b.open;
      const col = isUp ? "#f43f5e" : "#10b981";
      const cx = xAt(i).toFixed(1);
      const yHigh = yAt(b.high).toFixed(1);
      const yLow = yAt(b.low).toFixed(1);
      const yTop = yAt(Math.max(b.open, b.close)).toFixed(1);
      const bodyH = Math.max(1.5, Math.abs(yAt(b.open) - yAt(b.close))).toFixed(1);
      return `
        <line x1="${cx}" y1="${yHigh}" x2="${cx}" y2="${yLow}" stroke="${col}" stroke-width="1.1"/>
        <rect x="${(xAt(i) - candleW / 2).toFixed(1)}" y="${yTop}" width="${candleW.toFixed(1)}" height="${bodyH}" fill="${col}"/>
      `;
    }).join("");

    stage.innerHTML = `
      <svg id="qmSvg" viewBox="0 0 ${w} ${h}" width="100%" height="100%">
        <text x="${padL - 6}" y="${(yAt(maxP) + 4).toFixed(1)}" fill="#64748b" font-size="10" text-anchor="end">${maxP.toFixed(2)}</text>
        <text x="${padL - 6}" y="${(yAt(minP) + 4).toFixed(1)}" fill="#64748b" font-size="10" text-anchor="end">${minP.toFixed(2)}</text>
        ${candles}
        <line id="qmCrossX" x1="0" y1="${padT}" x2="0" y2="${padT + plotH}" stroke="rgba(255,255,255,0.35)" stroke-dasharray="2,2" style="display:none"/>
      </svg>
    `;

    const last = bars[bars.length - 1];
    if (hud) {
      hud.textContent = `${last.date} · 开 ${last.open.toFixed(2)} 高 ${last.high.toFixed(2)} 低 ${last.low.toFixed(2)} 收 ${last.close.toFixed(2)}`;
    }

    const svg = document.getElementById("qmSvg");
    const crossX = document.getElementById("qmCrossX");
    svg.addEventListener("mousemove", (ev) => {
      const rect = svg.getBoundingClientRect();
      const relX = ((ev.clientX - rect.left) / rect.width) * w;
      const idx = Math.max(0, Math.min(bars.length - 1, Math.floor((relX - padL) / step)));
      const b = bars[idx];
      const cx = xAt(idx);
      crossX.setAttribute("x1", cx.toFixed(1));
      crossX.setAttribute("x2", cx.toFixed(1));
      crossX.style.display = "block";
      if (hud) {
        hud.textContent = `${b.date} · 开 ${b.open.toFixed(2)} 高 ${b.high.toFixed(2)} 低 ${b.low.toFixed(2)} 收 ${b.close.toFixed(2)}`;
      }
    });
    svg.addEventListener("mouseleave", () => {
      crossX.style.display = "none";
    });
  }

  async function loadAndRenderChart() {
    if (!curCode) return;
    const stage = document.getElementById("qmStage");
    if (stage) stage.innerHTML = `<div class="qm-msg">正在拉取行情...</div>`;

    const secid = toEmSecid(curCode);
    try {
      if (curTab === "min") {
        const res = await fetchJsonp(
          `https://push2.eastmoney.com/api/qt/stock/trends2/get?secid=${secid}&fields1=f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11,f12,f13&fields2=f51,f52,f53,f54,f55,f56,f57,f58&iscr=0&iscca=0&ndays=1`,
          "cb"
        );
        const d = res && res.data;
        const preClose = d ? Number(d.preClose || 0) : 0;
        const lines = (d && Array.isArray(d.trends)) ? d.trends : [];
        const pts = lines.map((line) => {
          const p = String(line).split(",");
          return {
            time: (p[0] || "").slice(11) || p[0] || "",
            price: Number(p[2] || 0),
            vol: Number(p[5] || 0)
          };
        }).filter((pt) => pt.price > 0);
        renderMinuteSvg(pts, preClose);
      } else {
        const kltMap = { day: "101", week: "102", month: "103" };
        const klt = kltMap[curTab] || "101";
        const res = await fetchJsonp(
          `https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=${secid}&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61&klt=${klt}&fqt=1&end=20500101&lmt=80`,
          "cb"
        );
        const klines = (res && res.data && Array.isArray(res.data.klines)) ? res.data.klines : [];
        const bars = klines.map((row) => {
          const cols = String(row).split(",");
          return {
            date: cols[0] || "",
            open: Number(cols[1] || 0),
            close: Number(cols[2] || 0),
            high: Number(cols[3] || 0),
            low: Number(cols[4] || 0)
          };
        }).filter((b) => b.close > 0);
        renderKlineSvg(bars);
      }
    } catch (_) {
      if (stage) stage.innerHTML = `<div class="qm-msg">行情接口暂不可用，请稍后重试</div>`;
    }
  }

  window.__openGuanlanChart = function (code, name) {
    if (!code) return;
    curCode = String(code).trim();
    curName = String(name || curCode).trim();
    curTab = "min";

    const overlay = ensureModalDom();
    document.getElementById("qmTitle").textContent = curName;
    document.getElementById("qmCode").textContent = curCode;
    document.getElementById("qmQuote").textContent = "";
    document.querySelectorAll("#qmTabs .qm-tab").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === "min");
    });

    renderFactors(curCode);
    overlay.classList.add("open");
    loadAndRenderChart();

    const qtCode = toQtCode(curCode);
    loadScriptTag(`https://qt.gtimg.cn/q=s_${qtCode}&_=${Date.now()}`).then(() => {
      const raw = window[`v_s_${qtCode}`];
      if (!raw) return;
      const parts = String(raw).split("~");
      const price = Number(parts[3]);
      const pct = Number(parts[5]);
      const qEl = document.getElementById("qmQuote");
      if (qEl && !Number.isNaN(price) && price > 0) {
        const cls = pct >= 0 ? "qm-up" : "qm-dn";
        qEl.className = `qm-quote ${cls}`;
        qEl.textContent = `${price.toFixed(2)} (${pct >= 0 ? "+" : ""}${pct.toFixed(2)}%)`;
      }
    }).catch(() => {});
  };
})();

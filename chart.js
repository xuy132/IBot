(function () {
  let currentCode = "";
  let currentName = "";
  let currentTf = "min";

  function toSecid(code) {
    const c = String(code).trim();
    if (/^(6|5|9)/.test(c)) return `1.${c}`;
    return `0.${c}`;
  }

  function loadJsonp(url, cbName, timeoutMs = 6000) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      const timer = setTimeout(() => { cleanup(); reject(new Error("timeout")); }, timeoutMs);
      function cleanup() {
        clearTimeout(timer);
        delete window[cbName];
        if (s.parentNode) s.parentNode.removeChild(s);
      }
      window[cbName] = (data) => { cleanup(); resolve(data); };
      s.onerror = () => { cleanup(); reject(new Error("error")); };
      s.src = `${url}${url.includes("?") ? "&" : "?"}cb=${cbName}&_=${Date.now()}`;
      document.body.appendChild(s);
    });
  }

  async function drawSeries() {
    const stage = document.getElementById("chartStage");
    stage.innerHTML = `<div style="padding:24px;color:var(--text-3)">正在加载行情数据...</div>`;
    const secid = toSecid(currentCode);

    try {
      if (currentTf === "min") {
        const cb = `gl_min_${Date.now()}`;
        const data = await loadJsonp(
          `https://push2.eastmoney.com/api/qt/stock/trends2/get?secid=${secid}&fields1=f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11,f12,f13&fields2=f51,f52,f53,f54,f55,f56,f57,f58&iscr=0&ndays=1`,
          cb
        );
        const trends = data?.data?.trends || [];
        const preClose = Number(data?.data?.preClose || 0);
        renderMinuteSvg(trends, preClose);
      } else {
        const kltMap = { day: 101, week: 102, month: 103 };
        const cb = `gl_k_${Date.now()}`;
        const data = await loadJsonp(
          `https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=${secid}&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61&klt=${kltMap[currentTf] || 101}&fqt=1&end=20500101&lmt=120`,
          cb
        );
        const klines = data?.data?.klines || [];
        renderKlineSvg(klines);
      }
    } catch (_) {
      stage.innerHTML = `<div style="padding:24px;color:var(--text-3)">行情接口暂不可用，请稍后重试</div>`;
    }
  }

  function renderMinuteSvg(trends, preClose) {
    const stage = document.getElementById("chartStage");
    if (!trends.length) {
      stage.innerHTML = `<div style="padding:24px;color:var(--text-3)">暂无分时数据</div>`;
      return;
    }
    const pts = trends.map((row) => {
      const p = row.split(",");
      return { time: p[0], price: Number(p[2]), avg: Number(p[7] || p[2]) };
    });
    const prices = pts.flatMap((x) => [x.price, x.avg]).filter(Boolean);
    if (preClose > 0) prices.push(preClose);
    const minV = Math.min(...prices);
    const maxV = Math.max(...prices);
    const span = Math.max(0.01, maxV - minV);
    const w = 780;
    const h = 280;

    const toX = (i) => ((i / Math.max(1, pts.length - 1)) * (w - 24) + 12).toFixed(1);
    const toY = (v) => (h - 20 - ((v - minV) / span) * (h - 40)).toFixed(1);

    const pricePath = pts.map((d, i) => `${i === 0 ? "M" : "L"}${toX(i)},${toY(d.price)}`).join(" ");
    const avgPath = pts.map((d, i) => `${i === 0 ? "M" : "L"}${toX(i)},${toY(d.avg)}`).join(" ");

    stage.innerHTML = `
      <svg viewBox="0 0 ${w} ${h}" width="100%" height="100%">
        <path d="${avgPath}" fill="none" stroke="#fbbf24" stroke-width="1.3" opacity="0.85" />
        <path d="${pricePath}" fill="none" stroke="#38bdf8" stroke-width="1.8" />
      </svg>
    `;
    document.getElementById("chartHud").textContent = `最新分时 ${pts[pts.length - 1].time} · 现价 ${pts[pts.length - 1].price.toFixed(2)}`;
  }

  function renderKlineSvg(klines) {
    const stage = document.getElementById("chartStage");
    if (!klines.length) {
      stage.innerHTML = `<div style="padding:24px;color:var(--text-3)">暂无 K 线数据</div>`;
      return;
    }
    const bars = klines.map((row) => {
      const p = row.split(",");
      return { date: p[0], open: Number(p[1]), close: Number(p[2]), high: Number(p[3]), low: Number(p[4]), chg: p[8] };
    });
    const minL = Math.min(...bars.map((b) => b.low));
    const maxH = Math.max(...bars.map((b) => b.high));
    const span = Math.max(0.01, maxH - minL);
    const w = 780;
    const h = 280;
    const step = (w - 24) / bars.length;
    const bw = Math.max(2, Math.min(9, step * 0.65));
    const toY = (v) => (h - 20 - ((v - minL) / span) * (h - 40)).toFixed(1);

    const svgBars = bars.map((b, i) => {
      const cx = (12 + i * step + step / 2).toFixed(1);
      const col = b.close >= b.open ? "#fb7185" : "#34d399";
      const top = toY(Math.max(b.open, b.close));
      const bot = toY(Math.min(b.open, b.close));
      const bh = Math.max(1.5, Math.abs(Number(bot) - Number(top)));
      return `
        <line x1="${cx}" y1="${toY(b.high)}" x2="${cx}" y2="${toY(b.low)}" stroke="${col}" stroke-width="1" />
        <rect x="${(Number(cx) - bw / 2).toFixed(1)}" y="${top}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}" fill="${col}" />
      `;
    }).join("");

    stage.innerHTML = `<svg viewBox="0 0 ${w} ${h}" width="100%" height="100%">${svgBars}</svg>`;
    const last = bars[bars.length - 1];
    document.getElementById("chartHud").textContent = `${last.date} · 收盘 ${last.close.toFixed(2)} · 涨跌 ${last.chg || "--"}%`;
  }

  window.__openGuanlanChart = function (code, name) {
    currentCode = code;
    currentName = name || code;
    document.getElementById("chartStockTitle").textContent = `${currentName} (${currentCode})`;
    document.getElementById("chartStockQuote").textContent = `周期 · ${currentTf.toUpperCase()}`;
    document.getElementById("chartModal").style.display = "flex";
    drawSeries();
  };

  document.querySelectorAll(".modal-actions .tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".modal-actions .tab-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      currentTf = btn.dataset.tf || "min";
      document.getElementById("chartStockQuote").textContent = `周期 · ${currentTf.toUpperCase()}`;
      drawSeries();
    });
  });

  document.getElementById("btnCloseChart").addEventListener("click", () => {
    document.getElementById("chartModal").style.display = "none";
  });
})();

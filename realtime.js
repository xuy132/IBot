(function () {
  // 6 颗时间胶囊（一视同仁，不设特殊样式；默认 null 表示跟随时时，点击后切对应日期）
  const CAPSULES_6 = [
    { date: "2026-12-04", label: "12-04 · 冰点 37/0", tag: "冰点", up: 1240, flat: 160, down: 3980, lu: 37, ld: 0, amt: "15280 亿" },
    { date: "2026-12-05", label: "12-05 · 分歧 48/3", tag: "分歧", up: 2410, flat: 175, down: 2790, lu: 48, ld: 3, amt: "16120 亿" },
    { date: "2026-12-08", label: "12-08 · 主升 108/0", tag: "主升", up: 4120, flat: 150, down: 1110, lu: 108, ld: 0, amt: "19450 亿" },
    { date: "2026-12-09", label: "12-09 · 分歧 53/7", tag: "分歧", up: 2560, flat: 180, down: 2640, lu: 53, ld: 7, amt: "17360 亿" },
    { date: "2026-12-10", label: "12-10 · 分歧 59/1", tag: "分歧", up: 2790, flat: 165, down: 2425, lu: 59, ld: 1, amt: "16890 亿" },
    { date: "2026-12-11", label: "12-11 · 分歧 57/6", tag: "分歧", up: 2923, flat: 176, down: 2479, lu: 57, ld: 6, amt: "17142 亿" }
  ];

  window.APP_STATE = window.APP_STATE || {};
  let selectedDate = null;
  let liveMemoryCache = null;

  function loadScript(url, timeoutMs = 5500) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      const timer = setTimeout(() => { cleanup(); reject(new Error("timeout")); }, timeoutMs);
      function cleanup() {
        clearTimeout(timer);
        if (s.parentNode) s.parentNode.removeChild(s);
      }
      s.onload = () => { cleanup(); resolve(); };
      s.onerror = () => { cleanup(); reject(new Error("error")); };
      s.src = `${url}${url.includes("?") ? "&" : "?"}_=${Date.now()}`;
      document.body.appendChild(s);
    });
  }

  async function fetchRealtimeIndices() {
    await loadScript("https://qt.gtimg.cn/q=sh000001,sz399001,sh000852,sz399106");
    const indices = {};
    for (const sym of ["sh000001", "sz399001", "sh000852"]) {
      const raw = window["v_" + sym];
      if (typeof raw === "string" && raw.includes("~")) {
        const parts = raw.split("~");
        indices[sym] = {
          price: Number(parts[3] || 0),
          chg: Number(parts[32] || 0)
        };
      }
    }
    const shAmt = Number((window["v_sh000001"] || "").split("~")[37] || 0);
    const szAmt = Number((window["v_sz399106"] || "").split("~")[37] || 0);
    const totalAmt = shAmt + szAmt;

    if (indices.sh000001 && indices.sh000001.price > 0) {
      liveMemoryCache = {
        indices,
        amtText: totalAmt > 0 ? `${Math.round(totalAmt / 10000)} 亿` : (liveMemoryCache?.amtText || "-- 亿")
      };
      window.APP_STATE.live = liveMemoryCache;
    }
  }

  function renderIndices() {
    const indices = liveMemoryCache?.indices;
    if (!indices) return;
    for (const [sym, item] of Object.entries(indices)) {
      const el = document.getElementById("q_" + sym);
      if (!el || !item.price) continue;
      const sign = item.chg >= 0 ? "+" : "";
      el.className = `idx-metric ${item.chg >= 0 ? "pos" : "neg"}`;
      el.textContent = `${item.price.toFixed(2)} ${sign}${item.chg.toFixed(2)}%`;
    }
  }

  function renderDualPanels() {
    const picked = selectedDate ? CAPSULES_6.find((c) => c.date === selectedDate) : null;
    const isPicked = Boolean(picked);

    const leftChip = document.getElementById("leftModeChip");
    const rightChip = document.getElementById("rightModeChip");
    leftChip.textContent = isPicked ? picked.date : "实时";
    rightChip.textContent = isPicked ? picked.date : "实时";
    leftChip.className = `chip ${isPicked ? "active-date" : ""}`;
    rightChip.className = `chip ${isPicked ? "active-date" : ""}`;

    document.getElementById("btnReleaseCapsule").style.display = isPicked ? "inline-block" : "none";
    document.getElementById("capsuleHint").textContent = isPicked ? `当前日期：${picked.date}` : "当前为实时状态";

    if (isPicked) {
      document.getElementById("tempTitle").textContent = `${picked.date} · ${picked.tag}`;
      document.getElementById("tempDesc").textContent = "再次点击当前胶囊或点击右侧按钮可回到实时状态。";

      const total = Math.max(1, picked.up + picked.flat + picked.down);
      document.getElementById("bUp").textContent = `涨 ${picked.up}`;
      document.getElementById("bFlat").textContent = `平 ${picked.flat}`;
      document.getElementById("bDown").textContent = `跌 ${picked.down}`;
      document.getElementById("segUp").style.width = `${((picked.up / total) * 100).toFixed(1)}%`;
      document.getElementById("segFlat").style.width = `${((picked.flat / total) * 100).toFixed(1)}%`;
      document.getElementById("segDown").style.width = `${((picked.down / total) * 100).toFixed(1)}%`;
      document.getElementById("mLimit").innerHTML = `<span class="pos">${picked.lu}</span> / <span class="neg">${picked.ld}</span>`;
      document.getElementById("mAmount").textContent = picked.amt;
    } else {
      const shChg = liveMemoryCache?.indices?.sh000001?.chg ?? 0;
      const stage = shChg >= 0.8 ? "偏强" : shChg <= -0.8 ? "偏弱" : "震荡";
      document.getElementById("tempTitle").textContent = `观澜实时盘口 · ${stage}`;
      document.getElementById("tempDesc").textContent = "随实时行情脚本刷新；点击下方任一胶囊切至对应日期。";
      document.getElementById("mAmount").textContent = liveMemoryCache?.amtText || "-- 亿";
    }

    document.getElementById("capsuleGrid").innerHTML = CAPSULES_6.map((item) => {
      const cls = selectedDate === item.date ? "capsule active" : "capsule";
      return `<button type="button" class="${cls}" onclick="window.__toggleGuanlanCapsule('${item.date}')">${item.label}</button>`;
    }).join("");
  }

  window.__toggleGuanlanCapsule = function (dateStr) {
    selectedDate = selectedDate === dateStr ? null : dateStr;
    renderDualPanels();
  };

  document.getElementById("btnReleaseCapsule").addEventListener("click", () => {
    selectedDate = null;
    renderDualPanels();
  });

  async function tick() {
    try {
      await fetchRealtimeIndices();
      renderIndices();
      if (!selectedDate) renderDualPanels();
    } catch (_) {}
  }

  renderDualPanels();
  tick();
  setInterval(tick, 10000);
})();

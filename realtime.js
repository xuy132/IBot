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
  let liveCache = null;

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

  async function fetchIndices() {
    await loadScript("https://qt.gtimg.cn/q=sh000001,sz399001,sh000852,sz399106");
    const indices = {};
    for (const sym of ["sh000001", "sz399001", "sh000852"]) {
      const raw = window["v_" + sym];
      if (typeof raw === "string" && raw.includes("~")) {
        const p = raw.split("~");
        indices[sym] = { price: Number(p[3] || 0), chg: Number(p[32] || 0) };
      }
    }
    const shAmt = Number((window["v_sh000001"] || "").split("~")[37] || 0);
    const szAmt = Number((window["v_sz399106"] || "").split("~")[37] || 0);
    const sumAmt = shAmt + szAmt;

    if (indices.sh000001 && indices.sh000001.price > 0) {
      liveCache = {
        ...(liveCache || {}),
        indices,
        amtText: sumAmt > 0 ? `${Math.round(sumAmt / 10000)} 亿` : (liveCache?.amtText || "-- 亿")
      };
    }
  }

  async function fetchMarketBreadthAndLimit() {
    const cbName = `gl_breadth_${Date.now()}`;
    const res = await loadJsonp(
      "https://push2.eastmoney.com/api/qt/ulist.np/get?fltt=2&invt=2&fields=f104,f105,f106,f152&secids=1.000001,0.399001",
      cbName
    );
    const diff = res?.data?.diff || [];
    let up = 0, down = 0, flat = 0;
    for (const row of diff) {
      up += Number(row.f104 || 0);
      down += Number(row.f105 || 0);
      flat += Number(row.f106 || 0);
    }

    const cbUp = `gl_lu_${Date.now()}`;
    const cbDn = `gl_ld_${Date.now() + 1}`;
    const [luRes, ldRes] = await Promise.allSettled([
      loadJsonp("https://push2ex.eastmoney.com/getTopicZTPool?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt&Pageindex=1&pagesize=1&sort=fbt%3Aasc", cbUp),
      loadJsonp("https://push2ex.eastmoney.com/getTopicZTPool?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.dtgc&Pageindex=1&pagesize=1&sort=fbt%3Aasc", cbDn)
    ]);

    const luTotal = luRes.status === "fulfilled" ? Number(luRes.value?.data?.total ?? NaN) : NaN;
    const ldTotal = ldRes.status === "fulfilled" ? Number(ldRes.value?.data?.total ?? NaN) : NaN;

    liveCache = {
      ...(liveCache || {}),
      up: up > 0 ? up : (liveCache?.up ?? null),
      down: down > 0 ? down : (liveCache?.down ?? null),
      flat: flat > 0 ? flat : (liveCache?.flat ?? null),
      lu: Number.isFinite(luTotal) && luTotal > 0 ? luTotal : (liveCache?.lu ?? null),
      ld: Number.isFinite(ldTotal) ? ldTotal : (liveCache?.ld ?? null)
    };
    window.APP_STATE.live = liveCache;
  }

  function renderIndices() {
    const indices = liveCache?.indices;
    if (!indices) return;
    for (const [sym, item] of Object.entries(indices)) {
      const el = document.getElementById("q_" + sym);
      if (!el || !item.price) continue;
      const sign = item.chg >= 0 ? "+" : "";
      el.className = `idx-metric ${item.chg >= 0 ? "pos" : "neg"}`;
      el.textContent = `${item.price.toFixed(2)} ${sign}${item.chg.toFixed(2)}%`;
    }
  }

  function applyBreadthView(up, flat, down, lu, ld, amt) {
    const u = Number.isFinite(Number(up)) ? Number(up) : null;
    const f = Number.isFinite(Number(flat)) ? Number(flat) : null;
    const d = Number.isFinite(Number(down)) ? Number(down) : null;

    document.getElementById("bUp").textContent = u !== null ? `涨 ${u}` : "涨 --";
    document.getElementById("bFlat").textContent = f !== null ? `平 ${f}` : "平 --";
    document.getElementById("bDown").textContent = d !== null ? `跌 ${d}` : "跌 --";

    if (u !== null && f !== null && d !== null) {
      const tot = Math.max(1, u + f + d);
      document.getElementById("segUp").style.width = `${((u / tot) * 100).toFixed(1)}%`;
      document.getElementById("segFlat").style.width = `${((f / tot) * 100).toFixed(1)}%`;
      document.getElementById("segDown").style.width = `${((d / tot) * 100).toFixed(1)}%`;
    }

    const luStr = lu !== null && lu !== undefined ? `<span class="pos">${lu}</span>` : "--";
    const ldStr = ld !== null && ld !== undefined ? `<span class="neg">${ld}</span>` : "--";
    document.getElementById("mLimit").innerHTML = `${luStr} / ${ldStr}`;
    document.getElementById("mAmount").textContent = amt || "-- 亿";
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
    document.getElementById("capsuleHint").textContent = isPicked ? picked.date : "实时";

    if (isPicked) {
      document.getElementById("tempTitle").textContent = `${picked.date} · ${picked.tag}`;
      document.getElementById("tempDesc").textContent = "再次点击当前胶囊或点击右侧按钮回到实时。";
      applyBreadthView(picked.up, picked.flat, picked.down, picked.lu, picked.ld, picked.amt);
    } else {
      const shChg = liveCache?.indices?.sh000001?.chg ?? 0;
      const stage = shChg >= 0.8 ? "偏强" : shChg <= -0.8 ? "偏弱" : "震荡";
      document.getElementById("tempTitle").textContent = `实时盘口 · ${stage}`;
      document.getElementById("tempDesc").textContent = "点击下方任一胶囊切换日期。";
      applyBreadthView(
        liveCache?.up ?? null,
        liveCache?.flat ?? null,
        liveCache?.down ?? null,
        liveCache?.lu ?? null,
        liveCache?.ld ?? null,
        liveCache?.amtText ?? "-- 亿"
      );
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

  async function tickFast() {
    try {
      await fetchIndices();
      renderIndices();
      if (!selectedDate) renderDualPanels();
    } catch (_) {}
  }

  async function tickSlow() {
    try {
      await fetchMarketBreadthAndLimit();
      if (!selectedDate) renderDualPanels();
    } catch (_) {}
  }

  renderDualPanels();
  tickFast();
  tickSlow();
  setInterval(tickFast, 10000);
  setInterval(tickSlow, 30000);
})();

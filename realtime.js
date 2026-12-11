(function () {
  const CAPSULES_6 = [
    { date: "2026-12-04", label: "12-04 · 冰点 37/0", tag: "冰点", up: 1240, flat: 160, down: 3980, lu: 37, ld: 0, amt: "15280 亿", dist: [48, 390, 2650, 160, 1080, 145, 75], ladder: [[2, 8], [3, 2]] },
    { date: "2026-12-05", label: "12-05 · 分歧 48/3", tag: "分歧", up: 2410, flat: 175, down: 2790, lu: 48, ld: 3, amt: "16120 亿", dist: [42, 360, 2120, 175, 1950, 310, 148], ladder: [[2, 10], [3, 3], [4, 1]] },
    { date: "2026-12-08", label: "12-08 · 主升 108/0", tag: "主升", up: 4120, flat: 150, down: 1110, lu: 108, ld: 0, amt: "19450 亿", dist: [25, 180, 860, 150, 3120, 680, 165], ladder: [[2, 14], [3, 5], [4, 2]] },
    { date: "2026-12-09", label: "12-09 · 分歧 53/7", tag: "分歧", up: 2560, flat: 180, down: 2640, lu: 53, ld: 7, amt: "17360 亿", dist: [52, 395, 2040, 180, 2080, 340, 93], ladder: [[2, 12], [3, 4], [4, 1]] },
    { date: "2026-12-10", label: "12-10 · 启动 61/1", tag: "启动", up: 2790, flat: 165, down: 2425, lu: 61, ld: 1, amt: "16890 亿", dist: [44, 340, 1960, 165, 2240, 385, 86], ladder: [[2, 13], [3, 4], [5, 1]] },
    { date: "2026-12-11", label: "12-11 · 启动 57/5", tag: "启动", up: 2924, flat: 176, down: 2479, lu: 57, ld: 5, amt: "17247 亿", dist: [50, 406, 2023, 176, 2470, 361, 93], ladder: [[2, 11], [3, 3], [5, 1]] }
  ];

  const DIST_LABELS = ["≤-7%", "-7~-3%", "-3~0%", "平", "0~3%", "3~7%", "≥7%"];

  window.APP_STATE = window.APP_STATE || {};
  let selectedDate = null;
  let liveCache = null;

  function byId(id) {
    return document.getElementById(id);
  }

  function loadScript(url, timeoutMs = 6500) {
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

  function loadJsonp(url, cbName, timeoutMs = 6500) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      const timer = setTimeout(() => { cleanup(); reject(new Error("timeout")); }, timeoutMs);
      function cleanup() {
        clearTimeout(timer);
        try { delete window[cbName]; } catch (_) {}
        if (s.parentNode) s.parentNode.removeChild(s);
      }
      window[cbName] = (data) => { cleanup(); resolve(data); };
      s.onerror = () => { cleanup(); reject(new Error("error")); };
      s.src = `${url}${url.includes("?") ? "&" : "?"}cb=${cbName}&_=${Date.now()}`;
      document.body.appendChild(s);
    });
  }

  async function fetchIndicesFromTencent() {
    await loadScript("https://qt.gtimg.cn/q=sh000001,sz399001,sh000852,sz399106");
    const indices = {};
    for (const sym of ["sh000001", "sz399001", "sh000852"]) {
      const raw = window["v_" + sym];
      if (typeof raw === "string" && raw.includes("~")) {
        const p = raw.split("~");
        const price = Number(p[3] || 0);
        const chg = Number(p[32] || 0);
        if (price > 0) indices[sym] = { price, chg };
      }
    }
    const shAmt = Number((window["v_sh000001"] || "").split("~")[37] || 0);
    const szAmt = Number((window["v_sz399106"] || "").split("~")[37] || 0);
    const sumAmt = shAmt + szAmt;
    return {
      indices,
      amtText: sumAmt > 0 ? `${Math.round(sumAmt / 10000)} 亿` : null
    };
  }

  async function fetchIndicesFromEm() {
    const cb = `gl_idx_${Date.now()}`;
    const res = await loadJsonp(
      "https://push2.eastmoney.com/api/qt/ulist.np/get?fltt=2&invt=2&fields=f2,f3,f6,f12&secids=1.000001,0.399001,1.000852",
      cb
    );
    const diff = res?.data?.diff || [];
    const mapCode = { "000001": "sh000001", "399001": "sz399001", "000852": "sh000852" };
    const indices = {};
    let amtSum = 0;
    for (const row of diff) {
      const sym = mapCode[String(row.f12 || "")];
      const price = Number(row.f2 || 0);
      const chg = Number(row.f3 || 0);
      amtSum += Number(row.f6 || 0);
      if (sym && price > 0) indices[sym] = { price, chg };
    }
    return {
      indices,
      amtText: amtSum > 0 ? `${Math.round(amtSum / 1e8)} 亿` : null
    };
  }

  async function fetchIndices() {
    let pack = null;
    try { pack = await fetchIndicesFromTencent(); } catch (_) {}
    if (!pack || !pack.indices || !pack.indices.sh000001) {
      try { pack = await fetchIndicesFromEm(); } catch (_) {}
    }
    if (pack && pack.indices && Object.keys(pack.indices).length > 0) {
      liveCache = {
        ...(liveCache || {}),
        indices: { ...(liveCache?.indices || {}), ...pack.indices },
        amtText: pack.amtText || liveCache?.amtText || "-- 亿"
      };
      window.APP_STATE.live = liveCache;
    }
  }

  async function fetchMarketBreadthAndLimit() {
    const cbName = `gl_breadth_${Date.now()}`;
    const cbUp = `gl_lu_${Date.now()}`;
    const cbDn = `gl_ld_${Date.now() + 1}`;

    const [bRes, luRes, ldRes] = await Promise.allSettled([
      loadJsonp("https://push2.eastmoney.com/api/qt/ulist.np/get?fltt=2&invt=2&fields=f104,f105,f106,f152&secids=1.000001,0.399001", cbName),
      loadJsonp("https://push2ex.eastmoney.com/getTopicZTPool?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt&Pageindex=1&pagesize=200&sort=fbt%3Aasc", cbUp),
      loadJsonp("https://push2ex.eastmoney.com/getTopicZTPool?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.dtgc&Pageindex=1&pagesize=50&sort=fbt%3Aasc", cbDn)
    ]);

    let up = liveCache?.up ?? null;
    let down = liveCache?.down ?? null;
    let flat = liveCache?.flat ?? null;
    if (bRes.status === "fulfilled") {
      const diff = bRes.value?.data?.diff || [];
      let u = 0, d = 0, f = 0;
      for (const row of diff) {
        u += Number(row.f104 || 0);
        d += Number(row.f105 || 0);
        f += Number(row.f106 || 0);
      }
      if (u + d + f > 0) { up = u; down = d; flat = f; }
    }

    let lu = liveCache?.lu ?? null;
    let ladder = liveCache?.ladder ?? null;
    if (luRes.status === "fulfilled") {
      const pool = luRes.value?.data?.pool || [];
      const totLu = Number(luRes.value?.data?.total ?? pool.length);
      if (Number.isFinite(totLu)) lu = totLu;
      const map = new Map();
      for (const item of pool) {
        const lb = Number(item.lbc || 1);
        if (lb >= 2) {
          map.set(lb, (map.get(lb) || 0) + 1);
        }
      }
      const arr = Array.from(map.entries()).sort((a, b) => b[0] - a[0]);
      if (arr.length) ladder = arr;
    }

    let ld = liveCache?.ld ?? null;
    if (ldRes.status === "fulfilled") {
      const poolDn = ldRes.value?.data?.pool || [];
      const totLd = Number(ldRes.value?.data?.total ?? poolDn.length);
      if (Number.isFinite(totLd)) ld = totLd;
    }

    liveCache = { ...(liveCache || {}), up, down, flat, lu, ld, ladder };
    window.APP_STATE.live = liveCache;
  }

  function renderIndices() {
    const indices = liveCache?.indices;
    if (!indices) return;
    for (const [sym, item] of Object.entries(indices)) {
      const el = byId("q_" + sym);
      if (!el || !item || !item.price) continue;
      const sign = item.chg >= 0 ? "+" : "";
      el.className = `idx-metric ${item.chg >= 0 ? "pos" : "neg"}`;
      el.textContent = `${item.price.toFixed(2)} ${sign}${item.chg.toFixed(2)}%`;
    }
  }

  function renderDist(distArr) {
    const grid = byId("distGrid");
    if (!grid) return;
    if (!Array.isArray(distArr) || distArr.length !== 7) {
      grid.innerHTML = DIST_LABELS.map((lbl) => `
        <div class="dist-col">
          <div class="dist-val">--</div>
          <div class="dist-bar-wrap"><div class="dist-bar" style="height:6%;background:#334155"></div></div>
          <div class="dist-lbl">${lbl}</div>
        </div>
      `).join("");
      return;
    }
    const maxV = Math.max(1, ...distArr.map((n) => Number(n || 0)));
    grid.innerHTML = distArr.map((cnt, idx) => {
      const v = Number(cnt || 0);
      const pct = Math.max(6, Math.round((v / maxV) * 100));
      const color = idx < 3 ? "var(--down)" : idx === 3 ? "#64748b" : "var(--up)";
      return `
        <div class="dist-col">
          <div class="dist-val">${v}</div>
          <div class="dist-bar-wrap"><div class="dist-bar" style="height:${pct}%;background:${color}"></div></div>
          <div class="dist-lbl">${DIST_LABELS[idx]}</div>
        </div>
      `;
    }).join("");
  }

  function renderLadder(ladderArr) {
    const box = byId("ladderList");
    if (!box) return;
    if (!Array.isArray(ladderArr) || !ladderArr.length) {
      box.innerHTML = `<div class="stat-mini-sub">--</div>`;
      return;
    }
    const maxCnt = Math.max(1, ...ladderArr.map(([, c]) => Number(c || 0)));
    box.innerHTML = ladderArr.map(([board, cnt]) => {
      const w = Math.max(8, Math.round((Number(cnt) / maxCnt) * 100));
      return `
        <div class="ladder-row">
          <span>${board}板</span>
          <div class="ladder-track"><div class="ladder-fill" style="width:${w}%"></div></div>
          <span style="text-align:right">${cnt} 只</span>
        </div>
      `;
    }).join("");
  }

  function applyMicroView(data) {
    const u = Number.isFinite(Number(data?.up)) ? Number(data.up) : null;
    const f = Number.isFinite(Number(data?.flat)) ? Number(data.flat) : null;
    const d = Number.isFinite(Number(data?.down)) ? Number(data.down) : null;

    const tot = (u ?? 0) + (f ?? 0) + (d ?? 0);
    const upPct = u !== null && tot > 0 ? ` (${((u / tot) * 100).toFixed(1)}%)` : "";
    if (byId("bUp")) byId("bUp").textContent = u !== null ? `涨 ${u}${upPct}` : "涨 --";
    if (byId("bFlat")) byId("bFlat").textContent = f !== null ? `平 ${f}` : "平 --";
    if (byId("bDown")) byId("bDown").textContent = d !== null ? `跌 ${d}` : "跌 --";

    if (tot > 0 && byId("segUp") && byId("segFlat") && byId("segDown")) {
      byId("segUp").style.width = `${(((u ?? 0) / tot) * 100).toFixed(1)}%`;
      byId("segFlat").style.width = `${(((f ?? 0) / tot) * 100).toFixed(1)}%`;
      byId("segDown").style.width = `${(((d ?? 0) / tot) * 100).toFixed(1)}%`;
    }

    const lu = data?.lu ?? null;
    const ld = data?.ld ?? null;
    if (byId("mLimit")) {
      byId("mLimit").innerHTML =
        `${lu !== null ? `<span class="pos">${lu}</span>` : "--"} / ${ld !== null ? `<span class="neg">${ld}</span>` : "--"}`;
    }
    if (byId("mSealAmt")) {
      byId("mSealAmt").textContent = data?.amt || "-- 亿";
    }

    renderDist(data?.dist || null);
    renderLadder(data?.ladder || null);
  }

  function renderDualPanels() {
    const picked = selectedDate ? CAPSULES_6.find((c) => c.date === selectedDate) : null;
    const isPicked = Boolean(picked);

    const leftChip = byId("leftModeChip");
    const rightChip = byId("rightModeChip");
    if (leftChip) {
      leftChip.textContent = isPicked ? picked.date : "实时";
      leftChip.className = `chip ${isPicked ? "active-date" : ""}`;
    }
    if (rightChip) {
      rightChip.textContent = isPicked ? picked.date : "实时";
      rightChip.className = `chip ${isPicked ? "active-date" : ""}`;
    }

    if (byId("btnReleaseCapsule")) {
      byId("btnReleaseCapsule").style.display = isPicked ? "inline-block" : "none";
    }
    if (byId("capsuleHint")) {
      byId("capsuleHint").textContent = isPicked ? picked.date : "实时";
    }

    if (isPicked) {
      if (byId("tempTitle")) byId("tempTitle").textContent = `${picked.date} · ${picked.tag}`;
      if (byId("tempRule")) byId("tempRule").textContent = "高阈值严选 · 不足阈值空仓";
      applyMicroView(picked);
    } else {
      const shChg = liveCache?.indices?.sh000001?.chg ?? 0;
      const stage = shChg >= 0.8 ? "偏强" : shChg <= -0.8 ? "偏弱" : "震荡";
      if (byId("tempTitle")) byId("tempTitle").textContent = `实时盘口 · ${stage}`;
      if (byId("tempRule")) byId("tempRule").textContent = "高阈值严选 · 不足阈值空仓";
      applyMicroView({
        up: liveCache?.up ?? null,
        flat: liveCache?.flat ?? null,
        down: liveCache?.down ?? null,
        lu: liveCache?.lu ?? null,
        ld: liveCache?.ld ?? null,
        amt: liveCache?.amtText ?? "-- 亿",
        dist: null,
        ladder: liveCache?.ladder ?? null
      });
    }

    if (byId("capsuleGrid")) {
      byId("capsuleGrid").innerHTML = CAPSULES_6.map((item) => {
        const cls = selectedDate === item.date ? "capsule active" : "capsule";
        return `<button type="button" class="${cls}" data-cap-date="${item.date}">${item.label}</button>`;
      }).join("");
    }
  }

  document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-cap-date]");
    if (btn) {
      const d = btn.getAttribute("data-cap-date");
      selectedDate = selectedDate === d ? null : d;
      renderDualPanels();
      return;
    }
    if (e.target && e.target.id === "btnReleaseCapsule") {
      selectedDate = null;
      renderDualPanels();
    }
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

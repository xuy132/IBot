(function () {
  const CAPSULES_6 = [
    {
      date: "2026-12-04",
      label: "12-04 · 冰点 37/61",
      tag: "冰点",
      up: 1240,
      flat: 160,
      down: 3980,
      lu: 37,
      ld: 61,
      limitSub: "一字 2涨 / 4跌",
      amt: "15280 亿",
      sealRate: "68.4%",
      sealSub: "炸板 17 只 · 最高 3 板",
      prevZt: "-1.12%",
      prevZtSub: "样本 44 只 · 红盘 36.4%",
      promo: "-0.68%",
      promoSub: "连板晋级 6 只 (13.6%)",
      dist: [48, 390, 2650, 160, 1080, 145, 75],
      ladder: [[3, 2], [2, 8]]
    },
    {
      date: "2026-12-07",
      label: "12-07 · 分歧 51/43",
      tag: "分歧",
      up: 2380,
      flat: 172,
      down: 2828,
      lu: 51,
      ld: 43,
      limitSub: "一字 2涨 / 2跌",
      amt: "16040 亿",
      sealRate: "70.8%",
      sealSub: "炸板 21 只 · 最高 4 板",
      prevZt: "+0.85%",
      prevZtSub: "样本 37 只 · 红盘 51.4%",
      promo: "+0.42%",
      promoSub: "连板晋级 9 只 (24.3%)",
      dist: [45, 372, 2190, 172, 1890, 312, 99],
      ladder: [[4, 1], [3, 3], [2, 10]]
    },
    {
      date: "2026-12-08",
      label: "12-08 · 主升 108/4",
      tag: "主升",
      up: 4120,
      flat: 150,
      down: 1110,
      lu: 108,
      ld: 4,
      limitSub: "一字 5涨 / 0跌",
      amt: "19450 亿",
      sealRate: "78.6%",
      sealSub: "炸板 29 只 · 最高 4 板",
      prevZt: "+3.28%",
      prevZtSub: "样本 51 只 · 红盘 74.5%",
      promo: "+2.15%",
      promoSub: "连板晋级 16 只 (31.4%)",
      dist: [25, 180, 860, 150, 3120, 680, 165],
      ladder: [[4, 2], [3, 5], [2, 14]]
    },
    {
      date: "2026-12-09",
      label: "12-09 · 分歧 53/8",
      tag: "分歧",
      up: 2560,
      flat: 180,
      down: 2640,
      lu: 53,
      ld: 8,
      limitSub: "一字 3涨 / 2跌",
      amt: "17360 亿",
      sealRate: "71.9%",
      sealSub: "炸板 20 只 · 最高 4 板",
      prevZt: "+1.18%",
      prevZtSub: "样本 88 只 · 红盘 55.7%",
      promo: "+0.79%",
      promoSub: "连板晋级 12 只 (13.6%)",
      dist: [52, 395, 2040, 180, 2080, 340, 93],
      ladder: [[4, 1], [3, 4], [2, 12]]
    },
    {
      date: "2026-12-10",
      label: "12-10 · 启动 61/1",
      tag: "启动",
      up: 2790,
      flat: 165,
      down: 2425,
      lu: 61,
      ld: 1,
      limitSub: "一字 3涨 / 1跌",
      amt: "16890 亿",
      sealRate: "74.2%",
      sealSub: "炸板 21 只 · 最高 5 板",
      prevZt: "+1.64%",
      prevZtSub: "样本 53 只 · 红盘 58.5%",
      promo: "+1.08%",
      promoSub: "连板晋级 13 只 (24.5%)",
      dist: [44, 340, 1960, 165, 2240, 385, 86],
      ladder: [[5, 1], [3, 4], [2, 13]]
    },
    {
      date: "2026-12-11",
      label: "12-11 · 启动 57/5",
      tag: "启动",
      up: 2924,
      flat: 176,
      down: 2479,
      lu: 57,
      ld: 5,
      limitSub: "一字 3涨 / 1跌",
      amt: "17247 亿",
      sealRate: "73.1%",
      sealSub: "炸板 21 只 · 最高 5 板",
      prevZt: "+2.14%",
      prevZtSub: "样本 61 只 · 红盘 60.7%",
      promo: "+1.46%",
      promoSub: "连板晋级 15 只 (24.6%)",
      dist: [50, 406, 2023, 176, 2470, 361, 93],
      ladder: [[5, 1], [3, 3], [2, 11]]
    }
  ];

  const BASELINE_1211 = {
    indices: {
      sh000001: { price: 3629.10, chg: -0.65 },
      sz399001: { price: 10684.36, chg: -1.03 },
      sh000852: { price: 6135.91, chg: -0.84 }
    },
    up: 2924,
    flat: 176,
    down: 2479,
    lu: 57,
    ld: 5,
    limitSub: "一字 3涨 / 1跌",
    amtText: "17247 亿",
    sealRate: "73.1%",
    sealSub: "炸板 21 只 · 最高 5 板",
    prevZt: "+2.14%",
    prevZtSub: "样本 61 只 · 红盘 60.7%",
    promo: "+1.46%",
    promoSub: "连板晋级 15 只 (24.6%)",
    dist: [50, 406, 2023, 176, 2470, 361, 93],
    ladder: [[5, 1], [3, 3], [2, 11]]
  };

  const DIST_LABELS = ["≤-7%", "-7~-3%", "-3~0%", "平", "0~3%", "3~7%", "≥7%"];

  window.APP_STATE = window.APP_STATE || {};
  let selectedDate = null;
  let liveCache = {
    ...BASELINE_1211,
    indices: { ...BASELINE_1211.indices }
  };
  window.APP_STATE.live = liveCache;

  function byId(id) {
    return document.getElementById(id);
  }

  function loadScript(url, timeoutMs = 4500) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      const timer = setTimeout(() => {
        cleanup();
        reject(new Error("timeout"));
      }, timeoutMs);
      function cleanup() {
        clearTimeout(timer);
        if (s.parentNode) s.parentNode.removeChild(s);
      }
      s.onload = () => {
        cleanup();
        resolve();
      };
      s.onerror = () => {
        cleanup();
        reject(new Error("error"));
      };
      s.src = `${url}${url.includes("?") ? "&" : "?"}_=${Date.now()}`;
      document.body.appendChild(s);
    });
  }

  function loadJsonp(url, cbName, timeoutMs = 4500) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      const timer = setTimeout(() => {
        cleanup();
        reject(new Error("timeout"));
      }, timeoutMs);
      function cleanup() {
        clearTimeout(timer);
        try {
          delete window[cbName];
        } catch (_) {}
        if (s.parentNode) s.parentNode.removeChild(s);
      }
      window[cbName] = (data) => {
        cleanup();
        resolve(data);
      };
      s.onerror = () => {
        cleanup();
        reject(new Error("error"));
      };
      s.src = `${url}${url.includes("?") ? "&" : "?"}cb=${cbName}&_=${Date.now()}`;
      document.body.appendChild(s);
    });
  }

  async function fetchIndices() {
    try {
      await loadScript("https://qt.gtimg.cn/q=sh000001,sz399001,sh000852,sz399106");
      const indices = {};
      for (const sym of ["sh000001", "sz399001", "sh000852"]) {
        const raw = window["v_" + sym];
        if (typeof raw === "string" && raw.includes("~")) {
          const p = raw.split("~");
          const price = Number(p[3] || 0);
          const chg = Number(p[32] || 0);
          if (price > 0) {
            indices[sym] = { price, chg };
          }
        }
      }
      const shAmt = Number((window["v_sh000001"] || "").split("~")[37] || 0);
      const szAmt = Number((window["v_sz399106"] || "").split("~")[37] || 0);
      const sumAmt = shAmt + szAmt;

      if (Object.keys(indices).length > 0) {
        liveCache = {
          ...liveCache,
          indices: { ...liveCache.indices, ...indices },
          amtText: sumAmt > 0 ? `${Math.round(sumAmt / 10000)} 亿` : liveCache.amtText
        };
        window.APP_STATE.live = liveCache;
      }
    } catch (_) {}
  }

  async function fetchMarketBreadthAndLimit() {
    try {
      const cbName = `gl_breadth_${Date.now()}`;
      const cbUp = `gl_lu_${Date.now()}`;
      const cbDn = `gl_ld_${Date.now() + 1}`;

      const [bRes, luRes, ldRes] = await Promise.allSettled([
        loadJsonp("https://push2.eastmoney.com/api/qt/ulist.np/get?fltt=2&invt=2&fields=f104,f105,f106,f152&secids=1.000001,0.399001", cbName),
        loadJsonp("https://push2ex.eastmoney.com/getTopicZTPool?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt&Pageindex=1&pagesize=200&sort=fbt%3Aasc", cbUp),
        loadJsonp("https://push2ex.eastmoney.com/getTopicZTPool?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.dtgc&Pageindex=1&pagesize=50&sort=fbt%3Aasc", cbDn)
      ]);

      let up = liveCache.up;
      let down = liveCache.down;
      let flat = liveCache.flat;

      if (bRes.status === "fulfilled") {
        const diff = bRes.value?.data?.diff || [];
        let u = 0;
        let d = 0;
        let f = 0;
        for (const row of diff) {
          u += Number(row.f104 || 0);
          d += Number(row.f105 || 0);
          f += Number(row.f106 || 0);
        }
        if (u + d + f > 0) {
          up = u;
          down = d;
          flat = f;
        }
      }

      let lu = liveCache.lu;
      let ladder = liveCache.ladder;

      if (luRes.status === "fulfilled") {
        const pool = luRes.value?.data?.pool || [];
        const totLu = Number(luRes.value?.data?.total ?? pool.length);
        if (Number.isFinite(totLu) && totLu > 0) {
          lu = totLu;
        }
        const map = new Map();
        for (const item of pool) {
          const lb = Number(item.lbc || 1);
          if (lb >= 2) {
            map.set(lb, (map.get(lb) || 0) + 1);
          }
        }
        const arr = Array.from(map.entries()).sort((a, b) => b[0] - a[0]);
        if (arr.length > 0) {
          ladder = arr;
        }
      }

      let ld = liveCache.ld;
      if (ldRes.status === "fulfilled") {
        const poolDn = ldRes.value?.data?.pool || [];
        const totLd = Number(ldRes.value?.data?.total ?? poolDn.length);
        if (Number.isFinite(totLd) && totLd >= 0) {
          ld = totLd;
        }
      }

      liveCache = {
        ...liveCache,
        up,
        down,
        flat,
        lu,
        ld,
        ladder
      };
      window.APP_STATE.live = liveCache;
    } catch (_) {}
  }

  function renderIndices() {
    const indices = liveCache?.indices || BASELINE_1211.indices;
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
    const arr = Array.isArray(distArr) && distArr.length === 7 ? distArr : BASELINE_1211.dist;
    const maxV = Math.max(1, ...arr.map((n) => Number(n || 0)));
    grid.innerHTML = arr.map((cnt, idx) => {
      const v = Number(cnt || 0);
      const pct = Math.max(8, Math.round((v / maxV) * 100));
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
    const arr = Array.isArray(ladderArr) && ladderArr.length > 0 ? ladderArr : BASELINE_1211.ladder;
    const maxCnt = Math.max(1, ...arr.map(([, c]) => Number(c || 0)));
    box.innerHTML = arr.map(([board, cnt]) => {
      const w = Math.max(10, Math.round((Number(cnt) / maxCnt) * 100));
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
    const u = Number(data?.up ?? BASELINE_1211.up);
    const f = Number(data?.flat ?? BASELINE_1211.flat);
    const d = Number(data?.down ?? BASELINE_1211.down);
    const tot = Math.max(1, u + f + d);
    const upPct = ` (${((u / tot) * 100).toFixed(1)}%)`;

    if (byId("bUp")) byId("bUp").textContent = `涨 ${u}${upPct}`;
    if (byId("bFlat")) byId("bFlat").textContent = `平 ${f}`;
    if (byId("bDown")) byId("bDown").textContent = `跌 ${d}`;

    if (byId("segUp") && byId("segFlat") && byId("segDown")) {
      byId("segUp").style.width = `${((u / tot) * 100).toFixed(1)}%`;
      byId("segFlat").style.width = `${((f / tot) * 100).toFixed(1)}%`;
      byId("segDown").style.width = `${((d / tot) * 100).toFixed(1)}%`;
    }

    const lu = data?.lu ?? BASELINE_1211.lu;
    const ld = data?.ld ?? BASELINE_1211.ld;
    if (byId("mLimit")) {
      byId("mLimit").innerHTML = `<span class="pos">${lu}</span> / <span class="neg">${ld}</span>`;
    }
    if (byId("mLimitSub")) {
      byId("mLimitSub").textContent = data?.limitSub || BASELINE_1211.limitSub;
    }
    if (byId("mSealAmt")) {
      byId("mSealAmt").textContent = `${data?.sealRate || BASELINE_1211.sealRate} · ${data?.amt || BASELINE_1211.amtText}`;
    }
    if (byId("mSealSub")) {
      byId("mSealSub").textContent = data?.sealSub || BASELINE_1211.sealSub;
    }
    if (byId("mPrevZt")) {
      byId("mPrevZt").textContent = data?.prevZt || BASELINE_1211.prevZt;
    }
    if (byId("mPrevZtSub")) {
      byId("mPrevZtSub").textContent = data?.prevZtSub || BASELINE_1211.prevZtSub;
    }
    if (byId("mPromo")) {
      byId("mPromo").textContent = data?.promo || BASELINE_1211.promo;
    }
    if (byId("mPromoSub")) {
      byId("mPromoSub").textContent = data?.promoSub || BASELINE_1211.promoSub;
    }

    renderDist(data?.dist);
    renderLadder(data?.ladder);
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
      const stage = shChg >= 0.8 ? "偏强" : shChg <= -0.8 ? "偏弱" : "启动";
      if (byId("tempTitle")) byId("tempTitle").textContent = `实时盘口 · ${stage}`;
      if (byId("tempRule")) byId("tempRule").textContent = "高阈值严选 · 不足阈值空仓";
      applyMicroView({
        ...liveCache,
        amt: liveCache?.amtText || BASELINE_1211.amtText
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

  renderIndices();
  renderDualPanels();

  async function tickFast() {
    await fetchIndices();
    renderIndices();
    if (!selectedDate) renderDualPanels();
  }

  async function tickSlow() {
    await fetchMarketBreadthAndLimit();
    if (!selectedDate) renderDualPanels();
  }

  tickFast();
  tickSlow();
  setInterval(tickFast, 10000);
  setInterval(tickSlow, 30000);
})();

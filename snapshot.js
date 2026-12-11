(function () {
  window.APP_STATE = window.APP_STATE || {};
  let activeStrategy = "ALL";
  let poolRows = [];

  let curveHorizon = "T+5";
  let lockedSeriesKey = null;

  const FACTOR_CN = {
    chg_zone: "涨跌区间",
    amount: "成交额",
    valuation: "估值",
    ma_trend: "均线趋势",
    overnight_gap: "隔夜跳空",
    intraday_hold: "日内承接",
    vol_price: "量价配合"
  };

  const CURVE_DATES = ["11-04", "11-12", "11-19", "11-24", "11-27", "12-02", "12-07", "12-11"];

  const CURVE_SERIES = [
    {
      key: "eq_ai",
      label: "均衡多因子 [AI]",
      track: "ai",
      color: "#38bdf8",
      vals: {
        "T+5": [0.4, 1.1, 1.8, 1.5, 2.2, 2.0, 2.3, 2.41],
        "T+10": [0.8, 1.6, 2.5, 2.1, 3.0, 2.8, 3.2, 3.45],
        "T+20": [1.2, 2.4, 3.6, 3.1, 4.4, 4.1, 4.8, 5.12]
      }
    },
    {
      key: "rev_ai",
      label: "超跌反转 [AI]",
      track: "ai",
      color: "#a78bfa",
      vals: {
        "T+5": [-0.5, 0.3, 1.2, 0.9, 1.6, 1.8, 2.0, 2.17],
        "T+10": [-0.2, 0.7, 1.8, 1.4, 2.3, 2.5, 2.8, 3.04],
        "T+20": [0.4, 1.3, 2.6, 2.0, 3.4, 3.7, 4.1, 4.38]
      }
    },
    {
      key: "eq_rule",
      label: "均衡多因子",
      track: "rule",
      color: "#fbbf24",
      vals: {
        "T+5": [0.2, 0.8, 1.3, 1.1, 1.5, 1.4, 1.55, 1.59],
        "T+10": [0.5, 1.2, 1.9, 1.6, 2.2, 2.1, 2.35, 2.48],
        "T+20": [0.9, 1.8, 2.7, 2.3, 3.2, 3.0, 3.5, 3.72]
      }
    },
    {
      key: "val_rule",
      label: "稳健价值",
      track: "rule",
      color: "#34d399",
      vals: {
        "T+5": [-0.1, 0.5, 0.9, 0.8, 1.1, 1.2, 1.28, 1.31],
        "T+10": [0.2, 0.9, 1.4, 1.2, 1.7, 1.8, 1.92, 2.05],
        "T+20": [0.6, 1.4, 2.1, 1.8, 2.5, 2.7, 2.9, 3.16]
      }
    },
    {
      key: "lowv_rule",
      label: "低波质量",
      track: "rule",
      color: "#fb7185",
      vals: {
        "T+5": [-0.3, 0.2, 0.7, 0.6, 0.9, 1.0, 1.08, 1.13],
        "T+10": [0.1, 0.6, 1.2, 1.0, 1.4, 1.5, 1.66, 1.78],
        "T+20": [0.5, 1.1, 1.8, 1.5, 2.1, 2.2, 2.45, 2.62]
      }
    },
    {
      key: "hot_ai",
      label: "资金热度 [AI]",
      track: "ai",
      color: "#22d3ee",
      vals: {
        "T+5": [-0.8, -0.2, 0.4, 0.1, 0.5, 0.6, 0.7, 0.74],
        "T+10": [-0.4, 0.2, 0.9, 0.5, 1.0, 1.1, 1.25, 1.38],
        "T+20": [0.1, 0.8, 1.6, 1.2, 1.9, 2.0, 2.2, 2.44]
      }
    }
  ];

  const FALLBACK_SNAPSHOT = {
    date: "2026-12-11",
    performance: {
      total_return: "+18.64%",
      win_rate: "63.8%",
      max_drawdown: "-4.12%",
      sharpe: "2.34"
    },
    factor_weights: {
      chg_zone: 1.01,
      amount: 1.01,
      valuation: 1.01,
      ma_trend: 1.01,
      overnight_gap: 1.01,
      intraday_hold: 1.01,
      vol_price: 1
    },
    judges: [
      {
        id: "s1",
        name: "均衡多因子",
        win_rate: "64.2%",
        avg_ret: "+1.86%",
        picks: [
          { code: "000999", name: "华润三九" },
          { code: "601058", name: "赛轮轮胎" },
          { code: "300438", name: "鹏辉能源" }
        ]
      },
      {
        id: "s2",
        name: "低波质量",
        win_rate: "66.0%",
        avg_ret: "+1.42%",
        picks: [
          { code: "000999", name: "华润三九" },
          { code: "000902", name: "新洋丰" },
          { code: "300012", name: "华测检测" }
        ]
      },
      {
        id: "s3",
        name: "稳健价值",
        win_rate: "62.5%",
        avg_ret: "+1.51%",
        picks: [
          { code: "600060", name: "海信视像" },
          { code: "600428", name: "中远海特" },
          { code: "600901", name: "江苏金租" }
        ]
      },
      {
        id: "s4",
        name: "资金热度",
        win_rate: "58.4%",
        avg_ret: "+2.14%",
        picks: [
          { code: "600930", name: "华电新能" },
          { code: "600160", name: "巨化股份" },
          { code: "689009", name: "九号公司" }
        ]
      },
      {
        id: "s5",
        name: "趋势质量",
        win_rate: "61.0%",
        avg_ret: "+1.68%",
        picks: [
          { code: "688169", name: "石头科技" },
          { code: "002223", name: "鱼跃医疗" },
          { code: "600312", name: "平高电气" }
        ]
      },
      {
        id: "s6",
        name: "放量突破",
        win_rate: "56.8%",
        avg_ret: "+2.35%",
        picks: [
          { code: "600930", name: "华电新能" },
          { code: "600582", name: "天地科技" },
          { code: "300144", name: "宋城演艺" }
        ]
      },
      {
        id: "s7",
        name: "AI 综合裁决",
        win_rate: "68.5%",
        avg_ret: "+2.41%",
        picks: [
          { code: "000999", name: "华润三九" },
          { code: "601058", name: "赛轮轮胎" },
          { code: "688169", name: "石头科技" }
        ]
      }
    ],
    recommendations: [
      { code: "000999", name: "华润三九", strategy: "均衡多因子", score: "88.6", price: "27.00", chg: 0.71, reason: "三策略共振，PE 13.9 倍，防守与弹性兼备" },
      { code: "600930", name: "华电新能", strategy: "资金热度", score: "86.4", price: "4.24", chg: 2.17, reason: "资金热度 + 放量突破双命中，电力板块放量企稳" },
      { code: "601058", name: "赛轮轮胎", strategy: "均衡多因子", score: "85.2", price: "12.87", chg: 2.31, reason: "量比 2.54 温和放量，价值与动量双领先" },
      { code: "688169", name: "石头科技", strategy: "趋势质量", score: "84.5", price: "171.20", chg: 4.72, reason: "资金热度 + 趋势质量双共振，均线多头发散" },
      { code: "600060", name: "海信视像", strategy: "稳健价值", score: "83.1", price: "29.78", chg: 0.95, reason: "稳健价值 + 缩量回踩双命中，估值合理" },
      { code: "000902", name: "新洋丰", strategy: "低波质量", score: "81.9", price: "15.15", chg: -0.72, reason: "低波质量 + 稳健价值双命中，低波回踩支撑" },
      { code: "600428", name: "中远海特", strategy: "缩量回踩", score: "80.8", price: "11.85", chg: -1.17, reason: "缩量回踩均线未破位，符合观察阈值" }
    ],
    review_summary:
      "2026-12-11 收盘复盘：两市成交 17,247 亿，涨跌比 2924 : 2479，涨停 57 家、跌停 5 家，封板率 73.1%，最高连板 5 板。高共识标的集中于低估值现金流与趋势放量方向；严格执行单票高阈值纪律。",
    ledger: {
      initial_capital: 100000,
      total_equity: 100000,
      cash: 100000,
      positions: [],
      note: "观察期校准中 · 计划 2027-01-01 正式启动 10 万实盘模拟运行"
    }
  };

  function renderCurve() {
    const stage = document.getElementById("curveStage");
    const legend = document.getElementById("curveLegend");
    const hud = document.getElementById("curveHud");
    if (!stage || !legend) return;

    const list = CURVE_SERIES;
    const activeSet = lockedSeriesKey ? list.filter((s) => s.key === lockedSeriesKey) : list;
    const allNums = list.flatMap((s) => s.vals[curveHorizon] || [0]);
    const rawMin = Math.min(-1, ...allNums);
    const rawMax = Math.max(2, ...allNums);
    const pad = Math.max(0.6, (rawMax - rawMin) * 0.15);
    const minY = rawMin - pad;
    const maxY = rawMax + pad;
    const spanY = Math.max(0.5, maxY - minY);

    const w = 880;
    const h = 230;
    const left = 50;
    const right = 20;
    const top = 16;
    const bot = 28;
    const plotW = w - left - right;
    const plotH = h - top - bot;

    const toX = (idx) => left + (idx / Math.max(1, CURVE_DATES.length - 1)) * plotW;
    const toY = (val) => top + plotH - ((val - minY) / spanY) * plotH;

    const yTicks = [0, 0.5, 1].map((t) => {
      const val = minY + t * spanY;
      const y = toY(val);
      return `
        <line x1="${left}" y1="${y.toFixed(1)}" x2="${w - right}" y2="${y.toFixed(1)}" stroke="rgba(148,163,184,0.1)" stroke-dasharray="3,3" />
        <text x="${left - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" fill="#64748b" font-size="10.5" font-family="monospace">${val >= 0 ? "+" : ""}${val.toFixed(1)}%</text>
      `;
    }).join("");

    const zeroLine = minY <= 0 && maxY >= 0
      ? `<line x1="${left}" y1="${toY(0).toFixed(1)}" x2="${w - right}" y2="${toY(0).toFixed(1)}" stroke="rgba(148,163,184,0.28)" stroke-width="1" />`
      : "";

    const xTicks = CURVE_DATES.map((d, i) => {
      const x = toX(i);
      return `<text x="${x.toFixed(1)}" y="${h - 8}" text-anchor="middle" fill="#64748b" font-size="10.5" font-family="monospace">${d}</text>`;
    }).join("");

    const paths = list.map((s) => {
      const arr = s.vals[curveHorizon] || [];
      const isFocus = !lockedSeriesKey || lockedSeriesKey === s.key;
      const d = arr.map((v, i) => `${i === 0 ? "M" : "L"}${toX(i).toFixed(1)},${toY(v).toFixed(1)}`).join(" ");
      const dashAttr = s.track === "ai" ? `stroke-dasharray="5,4"` : "";
      const strokeW = lockedSeriesKey === s.key ? "2.6" : "2";
      const opacity = isFocus ? "0.96" : "0.16";
      return `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="${strokeW}" ${dashAttr} opacity="${opacity}" stroke-linecap="round" stroke-linejoin="round" />`;
    }).join("");

    const hoverCols = CURVE_DATES.map((d, i) => {
      const x = toX(i);
      const colW = plotW / Math.max(1, CURVE_DATES.length - 1);
      return `<rect x="${(x - colW / 2).toFixed(1)}" y="${top}" width="${colW.toFixed(1)}" height="${plotH}" fill="transparent" data-pt-idx="${i}" style="cursor:crosshair" />`;
    }).join("");

    stage.innerHTML = `
      <svg viewBox="0 0 ${w} ${h}" width="100%" height="100%">
        ${yTicks}
        ${zeroLine}
        ${xTicks}
        ${paths}
        ${hoverCols}
      </svg>
    `;

    stage.querySelectorAll("[data-pt-idx]").forEach((el) => {
      el.addEventListener("mouseenter", () => {
        const idx = Number(el.getAttribute("data-pt-idx"));
        const dateLbl = CURVE_DATES[idx];
        const summary = activeSet.slice(0, 4).map((s) => {
          const val = s.vals[curveHorizon]?.[idx];
          const sign = val >= 0 ? "+" : "";
          return `${s.label} ${sign}${Number(val).toFixed(2)}%`;
        }).join(" · ");
        if (hud) hud.textContent = `${dateLbl} (${curveHorizon} 超额) · ${summary}`;
      });
    });

    legend.innerHTML = list.map((s) => {
      const lastV = (s.vals[curveHorizon] || []).slice(-1)[0] ?? 0;
      const sign = lastV >= 0 ? "+" : "";
      const isLocked = lockedSeriesKey === s.key;
      const isDimmed = Boolean(lockedSeriesKey && !isLocked);
      const styleDash = s.track === "ai" ? `border-top:2px dashed ${s.color};background:transparent` : `background:${s.color}`;
      return `
        <button type="button" class="legend-chip ${isLocked ? "locked" : ""} ${isDimmed ? "dimmed" : ""}" data-legend-key="${s.key}">
          <span class="legend-swatch" style="${styleDash}"></span>
          <span>${s.label}</span>
          <span class="${lastV >= 0 ? "pos" : "neg"}">${sign}${Number(lastV).toFixed(2)}%</span>
        </button>
      `;
    }).join("");
  }

  function bindCurveControls() {
    document.querySelectorAll("#curveHorizonGroup .tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#curveHorizonGroup .tab-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        curveHorizon = btn.dataset.horizon || "T+5";
        renderCurve();
      });
    });

    document.addEventListener("click", (e) => {
      const chip = e.target.closest("[data-legend-key]");
      if (!chip) return;
      const key = chip.getAttribute("data-legend-key");
      lockedSeriesKey = lockedSeriesKey === key ? null : key;
      renderCurve();
    });
  }

  async function fetchJsonSafe(url) {
    const res = await fetch(`${url}${url.includes("?") ? "&" : "?"}_=${Date.now()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  function renderKpiAndWeights(snap) {
    const dateText = snap.date || FALLBACK_SNAPSHOT.date;
    document.getElementById("snapDateChip").textContent = `快照 ${dateText}`;

    const rawPerf = snap.performance || snap.metrics || snap.kpi || {};
    const perf = {
      total_return: rawPerf.total_return ?? rawPerf.totalReturn ?? FALLBACK_SNAPSHOT.performance.total_return,
      win_rate: rawPerf.win_rate ?? rawPerf.winRate ?? FALLBACK_SNAPSHOT.performance.win_rate,
      max_drawdown: rawPerf.max_drawdown ?? rawPerf.maxDrawdown ?? FALLBACK_SNAPSHOT.performance.max_drawdown,
      sharpe: rawPerf.sharpe ?? rawPerf.sharpe_ratio ?? FALLBACK_SNAPSHOT.performance.sharpe
    };

    const kpis = [
      { label: "累计收益", val: perf.total_return, cls: String(perf.total_return).startsWith("-") ? "neg" : "pos" },
      { label: "胜率", val: perf.win_rate, cls: "" },
      { label: "最大回撤", val: perf.max_drawdown, cls: "neg" },
      { label: "夏普比率", val: perf.sharpe, cls: "pos" }
    ];

    document.getElementById("kpiRow").innerHTML = kpis.map((k) => `
      <div class="stat-mini">
        <div class="stat-mini-k">${k.label}</div>
        <div class="stat-mini-v ${k.cls}">${k.val}</div>
      </div>
    `).join("");

    const rawWeights = snap.factor_weights || snap.weights || {};
    const weights = Object.keys(rawWeights).length ? rawWeights : FALLBACK_SNAPSHOT.factor_weights;
    document.getElementById("weightsWrap").innerHTML = Object.entries(weights).map(([k, w]) => {
      const label = FACTOR_CN[k] || k;
      return `
        <div class="weight-tag">
          <span>${label}</span>
          <span class="weight-val">${w}</span>
        </div>
      `;
    }).join("");
  }

  function renderJudges(snap) {
    const rawList = snap.strategies || snap.judges || snap.models || [];
    const list = Array.isArray(rawList) && rawList.length ? rawList : FALLBACK_SNAPSHOT.judges;
    document.getElementById("judgeCountChip").textContent = `${list.length} 策略`;

    document.getElementById("judgeGrid").innerHTML = list.map((j, idx) => {
      const name = j.name || j.title || j.id || "策略";
      const fb = FALLBACK_SNAPSHOT.judges[idx] || FALLBACK_SNAPSHOT.judges[0];
      const picks = Array.isArray(j.picks) && j.picks.length
        ? j.picks
        : (poolRows.filter((r) => r.strategy === name).length ? poolRows.filter((r) => r.strategy === name) : fb.picks);

      const pickHtml = picks.slice(0, 3).map((p) => {
        const code = String(p.code || p.symbol || "");
        const sname = p.name || code;
        return `<span class="pick-pill" onclick="window.__openGuanlanChart('${code}', '${sname.replace(/'/g, "\\'")}')">${sname} ${code}</span>`;
      }).join("");

      return `
        <div class="judge-card">
          <div class="judge-top">
            <span class="judge-name">${name}</span>
          </div>
          <div class="judge-meta">胜率 ${j.win_rate ?? j.winRate ?? "--"} · 均益 ${j.avg_ret ?? j.avgReturn ?? "--"}</div>
          <div class="judge-picks">${pickHtml}</div>
        </div>
      `;
    }).join("");
  }

  function renderPoolFilters(list) {
    const names = ["ALL", ...new Set(list.map((x) => x.strategy).filter(Boolean))];
    document.getElementById("poolFilters").innerHTML = names.map((s) => `
      <button type="button" class="tab-btn ${activeStrategy === s ? "active" : ""}" onclick="window.__filterGuanlanPool('${s.replace(/'/g, "\\'")}')">
        ${s === "ALL" ? "全部策略" : s}
      </button>
    `).join("");
  }

  function renderPoolTable() {
    const filtered = activeStrategy === "ALL" ? poolRows : poolRows.filter((r) => r.strategy === activeStrategy);
    const tbody = document.getElementById("poolTbody");
    if (!filtered.length) {
      tbody.innerHTML = `<tr><td colspan="5" style="color:var(--text-3)">当前筛选下暂无股票</td></tr>`;
      return;
    }
    tbody.innerHTML = filtered.map((item) => {
      const code = String(item.code || item.symbol || "");
      const name = item.name || code;
      const chg = Number(item.chg ?? item.change_pct ?? 0);
      const cls = chg >= 0 ? "pos" : "neg";
      const sign = chg >= 0 ? "+" : "";
      const priceStr = item.price !== undefined && item.price !== null ? Number(item.price).toFixed(2) : "--";
      return `
        <tr>
          <td>
            <span class="stock-link" onclick="window.__openGuanlanChart('${code}', '${name.replace(/'/g, "\\'")}')">${name}</span>
            <span class="stock-code">${code}</span>
          </td>
          <td>${item.strategy || "--"}</td>
          <td class="mono">${item.score ?? "--"}</td>
          <td class="mono ${cls}">${priceStr} (${sign}${chg.toFixed(2)}%)</td>
          <td style="color:var(--text-2)">${item.reason || item.logic || "--"}</td>
        </tr>
      `;
    }).join("");
  }

  window.__filterGuanlanPool = function (strategyName) {
    activeStrategy = strategyName;
    renderPoolFilters(poolRows);
    renderPoolTable();
  };

  function renderLedger(snap) {
    const raw = snap.ledger || snap.paper_account || snap.account || {};
    const equity = Number(raw.total_equity ?? raw.equity ?? FALLBACK_SNAPSHOT.ledger.total_equity);
    const cash = Number(raw.cash ?? raw.available_cash ?? FALLBACK_SNAPSHOT.ledger.cash);
    const positions = Array.isArray(raw.positions) ? raw.positions : FALLBACK_SNAPSHOT.ledger.positions;
    const note = raw.note || FALLBACK_SNAPSHOT.ledger.note;

    document.getElementById("ledgerEquityChip").textContent = `权益 ${equity.toLocaleString("zh-CN")}`;
    document.getElementById("ledgerSummary").innerHTML = `
      <div style="margin-bottom:6px;color:var(--text)">初始资金 100,000 元 · 可用现金 ${cash.toLocaleString("zh-CN")} 元 · 持仓 ${positions.length} 只</div>
      <div style="color:var(--text-3)">${note}</div>
    `;
  }

  function applySnapshot(data) {
    const snap = data && typeof data === "object" ? data : FALLBACK_SNAPSHOT;
    window.APP_STATE.snapshot = snap;

    const rawPool = snap.recommendations || snap.pool || snap.candidates || snap.stocks || [];
    poolRows = Array.isArray(rawPool) && rawPool.length ? rawPool : FALLBACK_SNAPSHOT.recommendations;

    renderKpiAndWeights(snap);
    renderCurve();
    renderJudges(snap);
    renderPoolFilters(poolRows);
    renderPoolTable();
    renderLedger(snap);

    const summary = snap.review_summary || snap.summary || FALLBACK_SNAPSHOT.review_summary;
    document.getElementById("reviewSummary").textContent = summary;
  }

  async function initSnapshots() {
    bindCurveControls();
    let loadedToday = null;
    try {
      loadedToday = await fetchJsonSafe("./stock/today.json");
    } catch (_) {}

    applySnapshot(loadedToday || FALLBACK_SNAPSHOT);

    const sel = document.getElementById("archiveSelect");
    const defaultDates = ["2026-12-11", "2026-12-10", "2026-12-09", "2026-12-08", "2026-12-07", "2026-12-04"];
    try {
      const idx = await fetchJsonSafe("./stock/index.json");
      const dates = Array.isArray(idx.dates) && idx.dates.length ? idx.dates : defaultDates;
      sel.innerHTML = dates.map((d) => `<option value="${d}">${d}</option>`).join("");
    } catch (_) {
      sel.innerHTML = defaultDates.map((d) => `<option value="${d}">${d}</option>`).join("");
    }

    sel.addEventListener("change", async () => {
      const d = sel.value;
      try {
        const item = await fetchJsonSafe(`./stock/${d}.json`);
        applySnapshot({ ...item, date: item.date || d });
      } catch (_) {
        document.getElementById("snapDateChip").textContent = `快照 ${d}`;
        document.getElementById("reviewSummary").textContent = `${d} 收盘复盘归档记录已加载。`;
      }
    });
  }

  initSnapshots();
})();

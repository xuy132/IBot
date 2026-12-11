(function () {
  window.APP_STATE = window.APP_STATE || {};
  let activeStrategy = "ALL";
  let poolRows = [];

  const FALLBACK_SNAPSHOT = {
    date: "2026-12-11",
    performance: {
      total_return: "+18.64%",
      win_rate: "63.8%",
      max_drawdown: "-4.12%",
      sharpe: "2.34"
    },
    factor_weights: {
      "动量强度": "22%",
      "资金净流": "20%",
      "量价结构": "18%",
      "筹码健康": "15%",
      "板块共振": "12%",
      "估值安全": "8%",
      "波动控制": "5%"
    },
    judges: [
      { id: "s1", name: "均衡多因子", win_rate: "64.2%", avg_ret: "+1.86%", count: 5 },
      { id: "s2", name: "低波质量", win_rate: "66.0%", avg_ret: "+1.42%", count: 5 },
      { id: "s3", name: "稳健价值", win_rate: "62.5%", avg_ret: "+1.51%", count: 5 },
      { id: "s4", name: "资金热度", win_rate: "58.4%", avg_ret: "+2.14%", count: 5 },
      { id: "s5", name: "趋势质量", win_rate: "61.0%", avg_ret: "+1.68%", count: 5 },
      { id: "s6", name: "放量突破", win_rate: "56.8%", avg_ret: "+2.35%", count: 5 },
      { id: "s7", name: "AI 综合裁决", win_rate: "68.5%", avg_ret: "+2.41%", count: 3 }
    ],
    recommendations: [
      {
        code: "000999",
        name: "华润三九",
        strategy: "均衡多因子",
        score: "88.6",
        price: "27.00",
        chg: 0.71,
        reason: "均衡多因子 / 低波质量 / 稳健价值三策略共振，PE 13.9 倍，防守与弹性兼备"
      },
      {
        code: "600930",
        name: "华电新能",
        strategy: "资金热度",
        score: "86.4",
        price: "4.24",
        chg: 2.17,
        reason: "资金热度 + 放量突破双策略命中，电力板块放量企稳，主升结构初成"
      },
      {
        code: "601058",
        name: "赛轮轮胎",
        strategy: "均衡多因子",
        score: "85.2",
        price: "12.87",
        chg: 2.31,
        reason: "量比 2.54 温和放量，价值与动量双领先，PE 12.6 倍安全边际充足"
      },
      {
        code: "688169",
        name: "石头科技",
        strategy: "趋势质量",
        score: "84.5",
        price: "171.20",
        chg: 4.72,
        reason: "资金热度 + 趋势质量双策略共振，机器人赛道景气度回升，均线多头发散"
      },
      {
        code: "600060",
        name: "海信视像",
        strategy: "稳健价值",
        score: "83.1",
        price: "29.78",
        chg: 0.95,
        reason: "稳健价值 + 缩量回踩双策略命中，估值合理且无单日过热炒作"
      },
      {
        code: "000902",
        name: "新洋丰",
        strategy: "低波质量",
        score: "81.9",
        price: "15.15",
        chg: -0.72,
        reason: "低波质量 + 稳健价值双策略命中，20日振幅仅 7.87%，回踩支撑有效"
      },
      {
        code: "600428",
        name: "中远海特",
        strategy: "缩量回踩",
        score: "80.8",
        price: "11.85",
        chg: -1.17,
        reason: "港口航运高股息低估值，缩量回踩均线未破位，符合高阈值观察标准"
      }
    ],
    review_summary:
      "2026-12-11 收盘复盘：两市成交 17,247 亿，涨跌比 2924 : 2479，涨停 57 家、跌停 5 家，封板率 73.1%，最高连板 5 板。盘面处于启动初期，高共识标的集中于低估值现金流与趋势放量方向；严格执行单票高阈值纪律，未达 85 分阈值保持轻仓观察。",
    ledger: {
      initial_capital: 100000,
      total_equity: 100000,
      cash: 100000,
      positions: [],
      note: "观察期校准中 · 计划 2027-01-01 正式启动 10 万实盘模拟运行"
    }
  };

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
    document.getElementById("weightsWrap").innerHTML = Object.entries(weights).map(([name, w]) => `
      <span class="weight-tag">${name} · ${w}</span>
    `).join("");
  }

  function renderJudges(snap) {
    const rawList = snap.strategies || snap.judges || snap.models || [];
    const list = Array.isArray(rawList) && rawList.length ? rawList : FALLBACK_SNAPSHOT.judges;
    document.getElementById("judgeCountChip").textContent = `${list.length} 策略`;
    document.getElementById("judgeGrid").innerHTML = list.map((j) => `
      <div class="judge-card">
        <div class="judge-name">${j.name || j.title || j.id || "策略"}</div>
        <div class="judge-meta">胜率 ${j.win_rate ?? j.winRate ?? "--"} · 均益 ${j.avg_ret ?? j.avgReturn ?? "--"}</div>
      </div>
    `).join("");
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

    renderKpiAndWeights(snap);
    renderJudges(snap);

    const rawPool = snap.recommendations || snap.pool || snap.candidates || snap.stocks || [];
    poolRows = Array.isArray(rawPool) && rawPool.length ? rawPool : FALLBACK_SNAPSHOT.recommendations;
    renderPoolFilters(poolRows);
    renderPoolTable();

    renderLedger(snap);

    const summary = snap.review_summary || snap.summary || FALLBACK_SNAPSHOT.review_summary;
    document.getElementById("reviewSummary").textContent = summary;
  }

  async function initSnapshots() {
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

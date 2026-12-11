(function () {
  window.APP_STATE = window.APP_STATE || {};
  let activeStrategy = "ALL";
  let poolRows = [];

  async function fetchJsonSafe(url) {
    const res = await fetch(`${url}${url.includes("?") ? "&" : "?"}_=${Date.now()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  function renderKpiAndWeights(snap) {
    document.getElementById("snapDateChip").textContent = snap.date ? `快照 ${snap.date}` : "快照就绪";
    const perf = snap.performance || {};
    const kpis = [
      { label: "累计收益", val: perf.total_return ?? "--" },
      { label: "胜率", val: perf.win_rate ?? "--" },
      { label: "最大回撤", val: perf.max_drawdown ?? "--" },
      { label: "夏普比率", val: perf.sharpe ?? "--" }
    ];
    document.getElementById("kpiRow").innerHTML = kpis.map((k) => `
      <div class="stat-mini">
        <div class="stat-mini-k">${k.label}</div>
        <div class="stat-mini-v">${k.val}</div>
      </div>
    `).join("");

    const weights = snap.factor_weights || {};
    document.getElementById("weightsWrap").innerHTML = Object.entries(weights).map(([name, w]) => `
      <span class="weight-tag">${name}: ${w}</span>
    `).join("") || `<span class="weight-tag">7维多因子矩阵</span>`;
  }

  function renderJudges(judges) {
    const list = Array.isArray(judges) ? judges : [];
    document.getElementById("judgeCountChip").textContent = `${list.length} 策略`;
    document.getElementById("judgeGrid").innerHTML = list.map((j) => `
      <div class="judge-card">
        <div class="judge-name">${j.name || j.id || "策略"}</div>
        <div class="judge-meta">胜率 ${j.win_rate ?? "--"} · 均益 ${j.avg_ret ?? "--"}</div>
      </div>
    `).join("") || `<div class="muted-box">暂无裁判席数据</div>`;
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
      const code = String(item.code || "");
      const name = item.name || code;
      const chg = Number(item.chg ?? 0);
      const cls = chg >= 0 ? "pos" : "neg";
      const sign = chg >= 0 ? "+" : "";
      return `
        <tr>
          <td>
            <span class="stock-link" onclick="window.__openGuanlanChart('${code}', '${name.replace(/'/g, "\\'")}')">${name}</span>
            <span class="stock-code">${code}</span>
          </td>
          <td>${item.strategy || "--"}</td>
          <td class="mono">${item.score ?? "--"}</td>
          <td class="mono ${cls}">${item.price ?? "--"} (${sign}${chg.toFixed(2)}%)</td>
          <td style="color:var(--text-2)">${item.reason || "--"}</td>
        </tr>
      `;
    }).join("");
  }

  window.__filterGuanlanPool = function (strategyName) {
    activeStrategy = strategyName;
    renderPoolFilters(poolRows);
    renderPoolTable();
  };

  function renderLedger(ledger) {
    const l = ledger || {};
    const equity = Number(l.total_equity ?? 100000);
    document.getElementById("ledgerEquityChip").textContent = `权益 ${equity.toLocaleString("zh-CN")}`;
    const posCount = Array.isArray(l.positions) ? l.positions.length : 0;
    document.getElementById("ledgerSummary").innerHTML = `
      <div>初始资金 100,000 元 · 可用现金 ${Number(l.cash ?? 100000).toLocaleString("zh-CN")} 元 · 持仓 ${posCount} 只</div>
    `;
  }

  async function initSnapshots() {
    try {
      const today = await fetchJsonSafe("./stock/today.json");
      window.APP_STATE.snapshot = today;
      renderKpiAndWeights(today);
      renderJudges(today.strategies || today.judges || []);
      poolRows = Array.isArray(today.recommendations) ? today.recommendations : (today.pool || []);
      renderPoolFilters(poolRows);
      renderPoolTable();
      renderLedger(today.ledger || today.paper_account || {});
      document.getElementById("reviewSummary").textContent = today.review_summary || `${today.date || "当日"} 收盘复盘已就绪。`;
    } catch (_) {
      document.getElementById("snapDateChip").textContent = "快照未挂载";
      renderPoolTable();
      renderLedger({});
    }

    try {
      const idx = await fetchJsonSafe("./stock/index.json");
      const dates = Array.isArray(idx.dates) ? idx.dates : [];
      const sel = document.getElementById("archiveSelect");
      if (dates.length) {
        sel.innerHTML = dates.map((d) => `<option value="${d}">${d}</option>`).join("");
        sel.addEventListener("change", async () => {
          try {
            const item = await fetchJsonSafe(`./stock/${sel.value}.json`);
            document.getElementById("reviewSummary").textContent = item.review_summary || `${sel.value} 归档记录`;
          } catch (_) {}
        });
      }
    } catch (_) {}
  }

  initSnapshots();
})();

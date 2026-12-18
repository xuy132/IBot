import { fmtNum, fmtPct, pctClass } from "./guard.js";

export function renderLedgerSummary(container, ledger = {}, signal = {}) {
  if (!container) return;
  const st = ledger.state || {};
  const equity = ledger.equity ?? 50000;
  const cash = ledger.cash ?? 50000;
  const dd = ledger.drawdown ?? 0;
  const pos = ledger.positions || [];
  const advice = (signal.position_advice || {}).level || "—";
  const pillClass =
    advice === "空仓" ? "pill-empty" :
    advice === "试错" ? "pill-try" :
    advice === "积极" ? "pill-agg" : "pill-normal";

  container.innerHTML = `
    <div class="card-title">
      <span>5万账本 · 10日作战</span>
      <span class="pill ${pillClass}">${advice}</span>
    </div>
    <div class="grid-2">
      <div class="metric">
        <div class="label">总权益</div>
        <div class="value tabular">¥ ${fmtNum(equity, 2)}</div>
        <div class="sub">现金 ¥ ${fmtNum(cash, 2)}</div>
      </div>
      <div class="metric">
        <div class="label">回撤 / 持仓数</div>
        <div class="value tabular ${pctClass(-dd * 100)}">${fmtPct(-dd * 100)} <span class="muted">/</span> ${pos.length}/2</div>
        <div class="sub">连续亏笔 ${st.consecutive_loss_trades ?? 0} · 隔离 ${st.selector_quarantine ? "是" : "否"}</div>
      </div>
    </div>
    ${st.quarantine_reason ? `<div style="margin-top:10px;font-size:12px;color:var(--danger)">隔离原因：${st.quarantine_reason}</div>` : ""}
    <div style="margin-top:14px">
      <div class="card-title" style="margin-bottom:8px"><span>当前持仓（含10日倒计时）</span></div>
      ${renderPositions(pos, st.force_exit_codes || [])}
    </div>
  `;
}

function renderPositions(pos, forceExit) {
  if (!pos.length) return `<div class="muted">空仓</div>`;
  const set = new Set(forceExit || []);
  const rows = pos.map((p) => {
    const force = set.has(p.code) || p.exit_reason;
    return `<tr class="clickable" data-code="${p.code}" data-name="${p.name || ""}">
      <td>${p.name || p.code}</td>
      <td class="tabular">${p.hold_days ?? "—"}日</td>
      <td class="tabular">${p.days_left != null ? "T-" + p.days_left : "—"}</td>
      <td class="tabular ${pctClass((p.unrealized_pct || 0) * 100)}">${fmtPct((p.unrealized_pct || 0) * 100)}</td>
      <td>${force ? `<span class="badge badge-lock">${p.exit_reason || "FORCE"}</span>` : "—"}</td>
    </tr>`;
  });
  return `<table class="data">
    <thead><tr><th>标的</th><th>持仓</th><th>剩余</th><th>浮盈</th><th>状态</th></tr></thead>
    <tbody>${rows.join("")}</tbody>
  </table>`;
}

export function renderClosedTrades(container, ledger = {}) {
  if (!container) return;
  const closed = (ledger.closed_trades || []).slice().reverse().slice(0, 20);
  if (!closed.length) {
    container.innerHTML = `<div class="card-title">历史账本</div><div class="muted">暂无已平仓记录</div>`;
    return;
  }
  const rows = closed.map((t) => {
    const pnl = t.net_pnl ?? 0;
    return `<tr>
      <td>${t.name || t.code}</td>
      <td class="tabular">${t.entry_date || "—"} → ${t.exit_date || "—"}</td>
      <td class="tabular">${t.hold_days ?? "—"}</td>
      <td class="tabular ${pctClass(pnl)}">${fmtNum(pnl, 2)}</td>
      <td>${t.exit_reason || "—"}</td>
    </tr>`;
  });
  container.innerHTML = `
    <div class="card-title">历史账本（最近20笔）</div>
    <table class="data">
      <thead><tr><th>标的</th><th>区间</th><th>天数</th><th>净盈亏</th><th>原因</th></tr></thead>
      <tbody>${rows.join("")}</tbody>
    </table>`;
}

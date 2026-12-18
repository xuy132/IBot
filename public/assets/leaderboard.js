import { fidelityBadge } from "./guard.js";

export function renderSignalPanel(container, signal = {}) {
  if (!container) return;
  const advice = signal.position_advice || {};
  const cands = signal.candidates || [];
  const flags = signal.risk_flags || [];
  const regime = signal.market_regime || "未知";

  const rows = cands.map((c) => {
    return `<tr class="clickable" data-code="${c.code || ""}" data-name="${c.name || ""}">
      <td>${c.name || "—"}</td>
      <td class="tabular">${c.code || "—"}</td>
      <td>${c.action || "—"}</td>
      <td>${c.reason || "—"}</td>
      <td class="tabular">${c.stop_loss_pct != null ? (c.stop_loss_pct * 100).toFixed(1) + "%" : "—"}</td>
      <td class="tabular">T+${c.time_stop_days ?? 10}</td>
    </tr>`;
  });

  container.innerHTML = `
    <div class="card-title">
      <span>信号与候选 · ${regime}</span>
      ${signal.data_verified ? fidelityBadge("eod") : fidelityBadge("missing")}
    </div>
    <div class="grid-2" style="margin-bottom:12px">
      <div class="metric">
        <div class="label">仓位建议</div>
        <div class="value" style="font-size:18px">${advice.level || "—"}</div>
        <div class="sub">${advice.note || ""}</div>
      </div>
      <div class="metric">
        <div class="label">允许持仓上限</div>
        <div class="value tabular">${advice.max_positions ?? "—"}</div>
        <div class="sub">现金比例 ${advice.cash_ratio != null ? (advice.cash_ratio * 100).toFixed(0) + "%" : "—"}</div>
      </div>
    </div>
    <div class="buy-window">
      ${cands.length ? `<table class="data">
        <thead><tr><th>名称</th><th>代码</th><th>动作</th><th>理由</th><th>止损</th><th>时限</th></tr></thead>
        <tbody>${rows.join("")}</tbody>
      </table>` : `<div class="muted">无候选（或已锁死）</div>`}
    </div>
    <div style="margin-top:12px;font-size:13px;color:var(--text-secondary);line-height:1.6">
      ${signal.ai_summary || ""}
    </div>
    ${flags.length ? `<div style="margin-top:8px;font-size:11px;color:var(--warning)">风险标记：${flags.join(" · ")}</div>` : ""}
    <div class="fidelity-row">
      <span>model: ${signal.model || "—"}</span>
      <span>as_of: ${signal.as_of || "—"}</span>
      <span>cached: ${signal.cached ? "yes" : "no"}</span>
    </div>
  `;
}

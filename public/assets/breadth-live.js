import { fmtNum, fmtPct, fidelityBadge } from "./guard.js";

function cell(v) {
  return v === null || v === undefined || Number.isNaN(v) ? "—" : fmtNum(v, 0);
}

export function renderBreadth(container, snap = {}) {
  if (!container) return;
  const b = snap.breadth || {};
  const mode = b.mode || snap.mode || "missing";
  const asOf = b.as_of || snap.as_of || "—";
  const prev = snap.prev_limit_up_performance || {};
  const prevNote =
    prev.mode === "provisional" || prev.mode === "missing"
      ? `<span class="badge badge-warn">${(prev.mode || "missing").toUpperCase()}</span> 样本 ${prev.sample_size ?? "—"} · ${prev.note || "盘中未定稿"}`
      : `<span class="badge badge-ok">EOD</span> 样本 ${prev.sample_size ?? "—"}`;

  container.innerHTML = `
    <div class="card-title">
      <span>微观盘面与情绪分布</span>
      ${fidelityBadge(mode)}
    </div>
    <div class="grid-2">
      <div class="metric">
        <div class="label">上涨 / 下跌 / 平</div>
        <div class="value tabular">${cell(b.up_count)} <span class="muted">/</span> ${cell(b.down_count)} <span class="muted">/</span> ${cell(b.flat_count)}</div>
      </div>
      <div class="metric">
        <div class="label">涨停 / 跌停</div>
        <div class="value tabular"><span class="up">${cell(b.limit_up_count)}</span> <span class="muted">/</span> <span class="down">${cell(b.limit_down_count)}</span></div>
      </div>
      <div class="metric">
        <div class="label">两市成交额</div>
        <div class="value tabular">${b.total_amount != null ? (Number(b.total_amount) / 1e8).toFixed(0) + " 亿" : "—"}</div>
      </div>
      <div class="metric">
        <div class="label">昨涨停表现</div>
        <div class="sub" style="margin-top:6px">${prevNote}</div>
      </div>
    </div>
    <div class="fidelity-row">
      <span>source: ${b.source || snap.source || "—"}</span>
      <span>as_of: ${asOf}</span>
      <span>mode: ${mode}</span>
    </div>
    <div style="margin-top:14px">
      <div class="card-title" style="margin-bottom:8px"><span>连板梯队（Top）</span></div>
      ${renderLadder(snap.board_ladder || [])}
    </div>
  `;
}

function renderLadder(list) {
  if (!list.length) return `<div class="muted">—</div>`;
  const rows = list.slice(0, 12).map((x) => {
    return `<tr class="clickable" data-code="${x.code || ""}" data-name="${x.name || ""}">
      <td>${x.name || "—"}</td>
      <td class="tabular">${x.code || "—"}</td>
      <td class="tabular">${x.board_count ?? "—"}板</td>
      <td class="tabular up">${x.pct != null ? Number(x.pct).toFixed(2) + "%" : "—"}</td>
    </tr>`;
  });
  return `<table class="data"><thead><tr><th>名称</th><th>代码</th><th>连板</th><th>涨幅</th></tr></thead><tbody>${rows.join("")}</tbody></table>`;
}

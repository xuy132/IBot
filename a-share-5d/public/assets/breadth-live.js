/**
 * breadth-live.js — 微观盘面与情绪分布动静双轨 + provisional 徽章
 */
(function (global) {
  "use strict";

  function render(snap, liveOverlay) {
    const el = document.getElementById("breadth-panel");
    if (!el) return;
    const b = (snap && snap.breadth) || {};
    const zt = (snap && snap.zt_summary) || {};
    const isFinal = b.is_final !== false && (!liveOverlay || liveOverlay.is_final);
    const mode = (liveOverlay && liveOverlay.mode) || b.mode || "eod";
    const asOf = (liveOverlay && liveOverlay.as_of) || b.as_of || "—";

    const up = (liveOverlay && liveOverlay.up != null) ? liveOverlay.up : b.up;
    const down = (liveOverlay && liveOverlay.down != null) ? liveOverlay.down : b.down;
    const flat = (liveOverlay && liveOverlay.flat != null) ? liveOverlay.flat : b.flat;
    const amount = (liveOverlay && liveOverlay.total_amount_yi != null)
      ? liveOverlay.total_amount_yi
      : b.total_amount_yi;
    const limitUp = b.limit_up_non_st != null ? b.limit_up_non_st : zt.limit_up;

    const total = (up || 0) + (down || 0) + (flat || 0) || 1;
    const upPct = ((up || 0) / total) * 100;
    const downPct = ((down || 0) / total) * 100;
    const flatPct = ((flat || 0) / total) * 100;

    let badge = mode === "live" ? "live" : mode === "eod" ? "eod" : "stale";
    let provisional = "";
    if (!isFinal) {
      badge = "provisional";
      provisional =
        '<span class="badge provisional">PROVISIONAL / 盘中未定稿</span>';
    }

    el.innerHTML =
      '<div class="card">' +
      '<div class="card-header"><div class="card-title">微观盘面 · 情绪分布</div>' +
      '<div><span class="badge ' +
      badge +
      '">' +
      badge.toUpperCase() +
      "</span> " +
      provisional +
      "</div></div>" +
      '<div class="grid-3">' +
      '<div class="stat"><div class="stat-label">上涨</div><div class="stat-value up tabular">' +
      (up != null ? up : "—") +
      "</div></div>" +
      '<div class="stat"><div class="stat-label">下跌</div><div class="stat-value down tabular">' +
      (down != null ? down : "—") +
      "</div></div>" +
      '<div class="stat"><div class="stat-label">平盘</div><div class="stat-value tabular">' +
      (flat != null ? flat : "—") +
      "</div></div>" +
      '<div class="stat"><div class="stat-label">非ST涨停</div><div class="stat-value tabular">' +
      (limitUp != null ? limitUp : "—") +
      "</div></div>" +
      '<div class="stat"><div class="stat-label">两市成交额</div><div class="stat-value tabular">' +
      (amount != null ? Number(amount).toFixed(0) + " 亿" : "—") +
      "</div></div>" +
      '<div class="stat"><div class="stat-label">as_of</div><div class="stat-value" style="font-size:12px;font-weight:400;color:var(--text-dim)">' +
      asOf +
      "</div></div>" +
      "</div>" +
      '<div class="breadth-row">' +
      '<div class="breadth-up" style="width:' +
      upPct +
      '%"></div>' +
      '<div class="breadth-flat" style="width:' +
      flatPct +
      '%"></div>' +
      '<div class="breadth-down" style="width:' +
      downPct +
      '%"></div>' +
      "</div>" +
      '<div style="font-size:11px;color:var(--text-muted);margin-top:4px">昨涨停 ' +
      (zt.previous_limit_up != null ? zt.previous_limit_up : "—") +
      " · 炸板 " +
      (zt.zhaban != null ? zt.zhaban : "—") +
      " · 跌停 " +
      (zt.ditin != null ? zt.ditin : "—") +
      (isFinal ? "" : " · <strong>样本/盘中估算，非最终日结</strong>") +
      "</div></div>";
  }

  global.BreadthLive = { render: render };
})(typeof window !== "undefined" ? window : this);

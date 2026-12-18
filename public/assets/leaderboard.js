/**
 * leaderboard.js — 候选策略排行 + 三态排雷合并 + 竞价偏离门控
 */
(function (global) {
  "use strict";

  function fmt(n) {
    if (n == null || isNaN(n)) return "—";
    return Number(n).toFixed(2);
  }

  function mergeStatus(cand, premarket) {
    const list = (premarket && premarket.candidates_checked) || [];
    const hit = list.find(function (x) {
      return String(x.code) === String(cand.code);
    });
    if (hit) {
      return {
        status: hit.status || cand.status,
        reasons: hit.reasons || [],
        manual: !!hit.manual_check,
      };
    }
    return { status: cand.status || "PENDING_PREMARKET", reasons: [], manual: false };
  }

  function statusBadge(st) {
    if (st === "CLEARED_FOR_AUCTION") return '<span class="badge live">CLEARED</span>';
    if (st === "REJECTED_PREMARKET") return '<span class="badge locked">REJECTED</span>';
    if (st === "MANUAL_CHECK_REQUIRED") return '<span class="badge provisional">MANUAL</span>';
    if (st === "AUCTION_INVALIDATED") return '<span class="badge stale">AUCTION_INVALID</span>';
    return '<span class="badge eod">PENDING</span>';
  }

  function render(signal, premarket, liveOpens) {
    const el = document.getElementById("leaderboard-panel");
    if (!el) return;
    const locked = global.Guard && global.Guard.isLocked();
    const cands = (signal && signal.candidates) || [];
    const ai = (signal && signal.ai_review) || {};

    let html =
      '<div class="card"><div class="card-header"><div class="card-title">策略排行 · STRONG_PULLBACK_5D</div>' +
      "<div>" +
      (signal && signal.market_gate_ok === false
        ? '<span class="badge locked">GATE_OFF</span>'
        : '<span class="badge live">GATE_OK</span>') +
      "</div></div>";

    if (ai.summary) {
      html +=
        '<div style="font-size:12px;color:var(--text-dim);margin-bottom:10px;line-height:1.5">' +
        ai.summary +
        (ai.sector_concentration_warning
          ? " · <span style=\"color:var(--orange)\">" + ai.sector_concentration_warning + "</span>"
          : "") +
        "</div>";
    }

    if (!cands.length) {
      html += '<div class="empty">今日无候选（空仓避险或门控休眠）</div></div>';
      el.innerHTML = html;
      return;
    }

    html +=
      '<table class="data"><thead><tr>' +
      "<th>代码</th><th>名称</th><th>参考买入</th><th>止盈</th><th>止损</th><th>Alpha</th><th>排雷</th><th>AI</th>" +
      "</tr></thead><tbody>";

    cands.forEach(function (c) {
      const m = mergeStatus(c, premarket);
      let st = m.status;
      // 竞价偏离门控（若有 live open）
      if (liveOpens && liveOpens[c.code] != null && st === "CLEARED_FOR_AUCTION") {
        const open = liveOpens[c.code];
        const ref = c.entry_ref_price;
        const sl = c.stop_loss_price;
        if (ref != null && (open >= ref * 1.045 || open <= sl)) {
          st = "AUCTION_INVALIDATED";
        }
      }
      const showBuy = !locked && (st === "CLEARED_FOR_AUCTION" || st === "PENDING_PREMARKET");
      html +=
        "<tr>" +
        '<td class="code" data-code="' +
        c.code +
        '">' +
        c.code +
        "</td>" +
        "<td>" +
        (c.name || "") +
        "</td>" +
        '<td class="tabular" data-requires-trade>' +
        (showBuy ? fmt(c.entry_ref_price) : "—") +
        "</td>" +
        '<td class="tabular up">' +
        fmt(c.take_profit_price) +
        "</td>" +
        '<td class="tabular down">' +
        fmt(c.stop_loss_price) +
        "</td>" +
        '<td class="tabular">' +
        fmt(c.alpha_score) +
        "</td>" +
        "<td>" +
        statusBadge(st) +
        (m.reasons && m.reasons.length
          ? '<div style="font-size:10px;color:var(--text-muted)">' + m.reasons[0] + "</div>"
          : "") +
        "</td>" +
        "<td style=\"font-size:11px;max-width:160px;color:var(--text-dim)\">" +
        (c.ai_risk_level || "") +
        (c.ai_note ? " · " + c.ai_note : "") +
        "</td>" +
        "</tr>";
    });
    html += "</tbody></table></div>";
    el.innerHTML = html;

    el.querySelectorAll(".code").forEach(function (node) {
      node.addEventListener("click", function () {
        if (global.KlineModal) global.KlineModal.open(node.getAttribute("data-code"));
      });
    });

    if (global.Guard) global.Guard.applyLock();
  }

  global.Leaderboard = { render: render };
})(typeof window !== "undefined" ? window : this);

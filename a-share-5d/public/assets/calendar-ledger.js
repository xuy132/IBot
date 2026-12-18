/**
 * calendar-ledger.js — 5日作战日历 + 移动保本盾牌 + 一键复制战报 + 交割账本 + 超额收益曲线
 */
(function (global) {
  "use strict";

  let chart = null;

  function fmt(n, d) {
    if (n == null || isNaN(n)) return "—";
    return Number(n).toFixed(d != null ? d : 2);
  }

  function pnlClass(v) {
    if (v > 0) return "up";
    if (v < 0) return "down";
    return "";
  }

  function renderAccount(ledger) {
    const el = document.getElementById("account-stats");
    if (!el || !ledger) return;
    const s = ledger.stats || {};
    const nav = s.nav != null ? s.nav : ledger.nav != null ? ledger.nav : ledger.cash;
    const ret = s.return_pct != null ? s.return_pct : 0;
    const wr =
      s.winrate != null
        ? (s.winrate * 100).toFixed(0) + "% (" + (s.wins || 0) + "/" + ((s.wins || 0) + (s.losses || 0)) + ")"
        : "—";
    const allow = ledger.allow_trade && !ledger.selector_quarantine;
    el.innerHTML =
      '<div class="grid-3">' +
      '<div class="stat"><div class="stat-label">净资产</div><div class="stat-value tabular">' +
      fmt(nav) +
      '</div></div>' +
      '<div class="stat"><div class="stat-label">累计收益</div><div class="stat-value tabular ' +
      pnlClass(ret) +
      '">' +
      (ret > 0 ? "+" : "") +
      fmt(ret) +
      "%</div></div>" +
      '<div class="stat"><div class="stat-label">可用现金</div><div class="stat-value tabular">' +
      fmt(ledger.cash) +
      "</div></div>" +
      '<div class="stat"><div class="stat-label">已平仓胜率</div><div class="stat-value tabular">' +
      wr +
      "</div></div>" +
      '<div class="stat"><div class="stat-label">持仓数</div><div class="stat-value tabular">' +
      (ledger.position_count != null ? ledger.position_count : (ledger.positions || []).length) +
      " / 2</div></div>" +
      '<div class="stat"><div class="stat-label">交易许可</div><div class="stat-value" style="font-size:14px">' +
      (allow
        ? '<span class="badge live">ALLOW_TRADE</span>'
        : '<span class="badge locked">QUARANTINE_LOCKED</span>') +
      "</div></div></div>";
  }

  function renderPositions(ledger) {
    const el = document.getElementById("positions-table");
    if (!el) return;
    const pos = ledger.positions || [];
    if (!pos.length) {
      el.innerHTML = '<div class="empty">当前空仓</div>';
      return;
    }
    let html =
      '<table class="data"><thead><tr>' +
      "<th>代码</th><th>名称</th><th>成本</th><th>现价</th><th>浮盈%</th><th>持有</th><th>防线</th><th>止盈/止损</th>" +
      "</tr></thead><tbody>";
    pos.forEach(function (p) {
      const cost = p.cost_price;
      const last = p.last_close != null ? p.last_close : cost;
      const pnlPct = cost ? ((last - cost) / cost) * 100 : 0;
      const hold = (p.hold_days != null ? p.hold_days : 0) + " / 5";
      const armed = p.breakeven_armed;
      const chip = armed
        ? '<span class="hold-chip armed">🛡 保本已激活</span>'
        : '<span class="hold-chip">初始止损中</span>';
      const exitHint = p.pending_exit_reason
        ? '<div style="font-size:11px;color:var(--orange)">明日离场: ' + p.pending_exit_reason + "</div>"
        : "";
      html +=
        "<tr>" +
        '<td class="code" data-code="' +
        p.code +
        '">' +
        p.code +
        "</td>" +
        "<td>" +
        (p.name || "") +
        "</td>" +
        '<td class="tabular">' +
        fmt(cost) +
        "</td>" +
        '<td class="tabular">' +
        fmt(last) +
        "</td>" +
        '<td class="tabular ' +
        pnlClass(pnlPct) +
        '">' +
        (pnlPct > 0 ? "+" : "") +
        fmt(pnlPct) +
        "%</td>" +
        '<td class="tabular">T+' +
        hold +
        "</td>" +
        "<td>" +
        chip +
        exitHint +
        "</td>" +
        '<td class="tabular" style="font-size:12px">TP ' +
        fmt(p.take_profit_price) +
        " / SL " +
        fmt(p.stop_loss_price) +
        "</td>" +
        "</tr>";
    });
    html += "</tbody></table>";
    el.innerHTML = html;
    el.querySelectorAll(".code").forEach(function (node) {
      node.addEventListener("click", function () {
        if (global.KlineModal) global.KlineModal.open(node.getAttribute("data-code"));
      });
    });
  }

  function renderClosed(ledger) {
    const el = document.getElementById("closed-table");
    if (!el) return;
    const closed = (ledger.closed_trades || []).filter(function (t) {
      return t.side === "SELL";
    });
    if (!closed.length) {
      el.innerHTML = '<div class="empty">暂无已平仓交割</div>';
      return;
    }
    let html =
      '<table class="data"><thead><tr>' +
      "<th>日期</th><th>代码</th><th>方向</th><th>价格</th><th>净盈亏</th><th>原因</th>" +
      "</tr></thead><tbody>";
    closed
      .slice()
      .reverse()
      .slice(0, 30)
      .forEach(function (t) {
        html +=
          "<tr>" +
          "<td>" +
          (t.exit_date || "") +
          "</td>" +
          '<td class="code" data-code="' +
          t.code +
          '">' +
          t.code +
          "</td>" +
          "<td>SELL</td>" +
          '<td class="tabular">' +
          fmt(t.price) +
          "</td>" +
          '<td class="tabular ' +
          pnlClass(t.net_pnl) +
          '">' +
          fmt(t.net_pnl) +
          "</td>" +
          "<td style=\"font-size:11px\">" +
          (t.reason || "") +
          "</td>" +
          "</tr>";
      });
    html += "</tbody></table>";
    el.innerHTML = html;
  }

  function renderEquity(ledger) {
    const el = document.getElementById("equity-chart");
    if (!el || typeof echarts === "undefined") return;
    // 简化：用 closed 累计构造净值曲线
    const closed = (ledger.closed_trades || []).filter(function (t) {
      return t.side === "SELL";
    });
    const points = [{ date: "init", nav: ledger.initial_capital || 50000 }];
    let nav = ledger.initial_capital || 50000;
    closed.forEach(function (t) {
      nav += Number(t.net_pnl || 0);
      points.push({ date: t.exit_date || "", nav: Math.round(nav * 100) / 100 });
    });
    if (ledger.nav != null) {
      points.push({ date: ledger.last_trade_date || "now", nav: ledger.nav });
    }
    if (!chart) chart = echarts.init(el);
    chart.setOption({
      backgroundColor: "transparent",
      grid: { left: 48, right: 16, top: 24, bottom: 28 },
      xAxis: {
        type: "category",
        data: points.map(function (p) { return p.date; }),
        axisLabel: { color: "#6B7280", fontSize: 10 },
        axisLine: { lineStyle: { color: "rgba(255,255,255,0.08)" } },
      },
      yAxis: {
        type: "value",
        scale: true,
        axisLabel: { color: "#6B7280", fontSize: 10 },
        splitLine: { lineStyle: { color: "rgba(255,255,255,0.06)" } },
      },
      series: [
        {
          type: "line",
          data: points.map(function (p) { return p.nav; }),
          smooth: true,
          symbol: "circle",
          symbolSize: 6,
          lineStyle: { width: 2, color: "#5B8DEF" },
          itemStyle: { color: "#5B8DEF" },
          areaStyle: {
            color: {
              type: "linear",
              x: 0, y: 0, x2: 0, y2: 1,
              colorStops: [
                { offset: 0, color: "rgba(91,141,239,0.25)" },
                { offset: 1, color: "rgba(91,141,239,0)" },
              ],
            },
          },
        },
      ],
      tooltip: { trigger: "axis" },
    });
  }

  function buildReportText(ledger, signal, premarket) {
    const s = ledger.stats || {};
    const allow = ledger.allow_trade && !ledger.selector_quarantine;
    const lines = [];
    lines.push("【5万实盘作战锦囊 · 战报摘要】");
    lines.push("交易日: " + (ledger.last_trade_date || signal.trade_date || "—"));
    lines.push(
      "净资产: " +
        fmt(s.nav != null ? s.nav : ledger.nav) +
        " | 累计收益: " +
        fmt(s.return_pct) +
        "% | 现金: " +
        fmt(ledger.cash)
    );
    lines.push(
      "胜率: " +
        (s.winrate != null
          ? (s.winrate * 100).toFixed(0) + "% (" + (s.wins || 0) + "胜/" + (s.losses || 0) + "负)"
          : "—") +
        " | 许可: " +
        (allow ? "ALLOW_TRADE" : "QUARANTINE_LOCKED")
    );
    lines.push("");
    lines.push("— 持仓动态 —");
    const pos = ledger.positions || [];
    if (!pos.length) lines.push("空仓");
    pos.forEach(function (p) {
      const last = p.last_close != null ? p.last_close : p.cost_price;
      const pnl = p.cost_price ? ((last - p.cost_price) / p.cost_price) * 100 : 0;
      lines.push(
        p.code +
          " " +
          (p.name || "") +
          " 成本" +
          fmt(p.cost_price) +
          " 浮盈" +
          (pnl > 0 ? "+" : "") +
          fmt(pnl) +
          "% T+" +
          (p.hold_days || 0) +
          "/5 " +
          (p.breakeven_armed ? "保本已激活" : "初始止损中") +
          (p.pending_exit_reason ? " → 明日离场 " + p.pending_exit_reason : "")
      );
    });
    lines.push("");
    lines.push("— 明日锦囊计划 —");
    if (!allow) {
      lines.push("空仓观望 / 熔断锁死");
    } else {
      const checked = (premarket && premarket.candidates_checked) || [];
      const cands = (signal && signal.candidates) || [];
      let any = false;
      cands.forEach(function (c) {
        const pr = checked.find(function (x) { return x.code === c.code; });
        const st = pr ? pr.status : c.status;
        if (st === "REJECTED_PREMARKET" || st === "AUCTION_INVALIDATED") return;
        if (global.Guard && global.Guard.isLocked()) return;
        any = true;
        lines.push(
          c.code +
            " " +
            (c.name || "") +
            " 参考买入 " +
            fmt(c.entry_ref_price) +
            " 止盈 " +
            fmt(c.take_profit_price) +
            " 止损 " +
            fmt(c.stop_loss_price) +
            (c.ai_note ? " | " + c.ai_note : "")
        );
      });
      if (!any) lines.push("空仓观望 / 无有效候选");
    }
    return lines.join("\n");
  }

  function copyReport(ledger, signal, premarket) {
    if (global.Guard && global.Guard.isLocked()) {
      // 仍允许复制账户状态，但不含隐藏买入价（buildReportText 已处理）
    }
    const text = buildReportText(ledger, signal, premarket);
    function fallback() {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
      } catch (e) {}
      document.body.removeChild(ta);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).catch(fallback);
    } else {
      fallback();
    }
    const btn = document.getElementById("btn-copy-report");
    if (btn) {
      const old = btn.innerHTML;
      btn.classList.add("copied");
      btn.innerHTML = "已复制 ✓";
      setTimeout(function () {
        btn.classList.remove("copied");
        btn.innerHTML = old;
      }, 2000);
    }
  }

  function render(ledger, signal, premarket) {
    renderAccount(ledger);
    renderPositions(ledger);
    renderClosed(ledger);
    renderEquity(ledger);
    const btn = document.getElementById("btn-copy-report");
    if (btn) {
      btn.onclick = function () {
        copyReport(ledger, signal, premarket);
      };
    }
  }

  global.CalendarLedger = { render: render, copyReport: copyReport };
})(typeof window !== "undefined" ? window : this);

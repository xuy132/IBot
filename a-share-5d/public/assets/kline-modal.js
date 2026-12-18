/**
 * kline-modal.js — 按需动态 script 分时/日K + 止盈/保本/止损与 5 日到期标线
 */
(function (global) {
  "use strict";

  let chart = null;
  let cache = {};

  function ensureModal() {
    let mask = document.getElementById("kline-mask");
    if (mask) return mask;
    mask = document.createElement("div");
    mask.id = "kline-mask";
    mask.className = "modal-mask";
    mask.innerHTML =
      '<div class="modal">' +
      '<div class="modal-header"><div id="kline-title" style="font-weight:600">K线</div>' +
      '<button class="modal-close" id="kline-close">×</button></div>' +
      '<div id="kline-meta" style="font-size:12px;color:var(--text-dim);margin-bottom:8px"></div>' +
      '<div id="kline-chart"></div></div>';
    document.body.appendChild(mask);
    document.getElementById("kline-close").onclick = close;
    mask.addEventListener("click", function (e) {
      if (e.target === mask) close();
    });
    return mask;
  }

  function close() {
    const mask = document.getElementById("kline-mask");
    if (mask) mask.classList.remove("open");
  }

  function codeToSymbol(code) {
    const c = String(code).zfill ? String(code).zfill(6) : ("000000" + code).slice(-6);
    if (c.indexOf("sh") === 0 || c.indexOf("sz") === 0) return c;
    if (c.startsWith("60") || c.startsWith("68")) return "sh" + c;
    return "sz" + c;
  }

  // polyfill
  if (!String.prototype.startsWith) {
    String.prototype.startsWith = function (s) {
      return this.indexOf(s) === 0;
    };
  }

  function loadCache() {
    return fetch("data/kline_cache.json")
      .then(function (r) {
        return r.json();
      })
      .then(function (j) {
        cache = j || {};
        return cache;
      })
      .catch(function () {
        return {};
      });
  }

  function draw(code, bars, anchors) {
    ensureModal();
    const el = document.getElementById("kline-chart");
    if (!el || typeof echarts === "undefined") return;
    if (!chart) chart = echarts.init(el);
    const dates = bars.map(function (b) {
      return b.date;
    });
    const ohlc = bars.map(function (b) {
      return [b.open, b.close, b.low, b.high];
    });
    const markLines = [];
    if (anchors) {
      if (anchors.take_profit_price) {
        markLines.push({
          yAxis: anchors.take_profit_price,
          name: "TP",
          lineStyle: { color: "#34C759", type: "dashed" },
          label: { formatter: "止盈 " + anchors.take_profit_price, color: "#34C759" },
        });
      }
      if (anchors.stop_loss_price) {
        markLines.push({
          yAxis: anchors.stop_loss_price,
          name: "SL",
          lineStyle: {
            color: anchors.breakeven_armed ? "#FFD60A" : "#FF453A",
            type: "dashed",
          },
          label: {
            formatter: (anchors.breakeven_armed ? "保本 " : "止损 ") + anchors.stop_loss_price,
            color: anchors.breakeven_armed ? "#FFD60A" : "#FF453A",
          },
        });
      }
      if (anchors.expire_trade_date) {
        const idx = dates.indexOf(anchors.expire_trade_date);
        if (idx >= 0) {
          markLines.push({
            xAxis: idx,
            name: "T+5",
            lineStyle: { color: "#5B8DEF", type: "dotted" },
            label: { formatter: "第5日到期", color: "#5B8DEF" },
          });
        }
      }
    }
    chart.setOption({
      backgroundColor: "transparent",
      grid: { left: 48, right: 16, top: 24, bottom: 28 },
      xAxis: {
        data: dates,
        axisLabel: { color: "#6B7280", fontSize: 10 },
        axisLine: { lineStyle: { color: "rgba(255,255,255,0.08)" } },
      },
      yAxis: {
        scale: true,
        axisLabel: { color: "#6B7280", fontSize: 10 },
        splitLine: { lineStyle: { color: "rgba(255,255,255,0.06)" } },
      },
      series: [
        {
          type: "candlestick",
          data: ohlc,
          itemStyle: {
            color: "#34C759",
            color0: "#FF453A",
            borderColor: "#34C759",
            borderColor0: "#FF453A",
          },
          markLine: {
            symbol: "none",
            data: markLines,
          },
        },
      ],
      tooltip: { trigger: "axis" },
    });
    document.getElementById("kline-title").textContent =
      code + (anchors && anchors.name ? " · " + anchors.name : "");
    let meta = "源: " + (anchors && anchors.source ? anchors.source : "cache");
    if (anchors && anchors.breakeven_armed) meta += " · 🛡 保本已激活";
    document.getElementById("kline-meta").textContent = meta;
    document.getElementById("kline-mask").classList.add("open");
    setTimeout(function () {
      chart.resize();
    }, 50);
  }

  function findAnchors(code) {
    const out = { code: code };
    // from signal / ledger if available via AppState
    const st = global.AppState || {};
    const signal = st.signal || {};
    const ledger = st.ledger || {};
    (signal.candidates || []).forEach(function (c) {
      if (String(c.code) === String(code)) {
        out.name = c.name;
        out.entry_ref_price = c.entry_ref_price;
        out.take_profit_price = c.take_profit_price;
        out.stop_loss_price = c.stop_loss_price;
        out.expire_trade_date = c.expire_trade_date;
        out.breakeven_armed = false;
      }
    });
    (ledger.positions || []).forEach(function (p) {
      if (String(p.code) === String(code)) {
        out.name = p.name || out.name;
        out.take_profit_price = p.take_profit_price;
        out.stop_loss_price = p.stop_loss_price;
        out.expire_trade_date = p.expire_trade_date;
        out.breakeven_armed = !!p.breakeven_armed;
        out.cost_price = p.cost_price;
      }
    });
    return out;
  }

  function open(code) {
    ensureModal();
    const anchors = findAnchors(code);
    const tryCache = function () {
      const key = String(code).replace(/^sh|^sz/i, "");
      const item = cache[key] || cache[code];
      if (item && item.daily && item.daily.length) {
        anchors.source = item.source || "kline_cache";
        anchors.name = item.name || anchors.name;
        draw(code, item.daily, anchors);
        return true;
      }
      return false;
    };

    const run = function () {
      if (tryCache()) return;
      // 动态 script 尝试腾讯日K（简化：仍回退 cache）
      anchors.source = "missing";
      draw(code, [{ date: "—", open: 0, close: 0, low: 0, high: 0 }], anchors);
    };

    if (!Object.keys(cache).length) {
      loadCache().then(run);
    } else {
      run();
    }
  }

  global.KlineModal = { open: open, close: close, loadCache: loadCache };
})(typeof window !== "undefined" ? window : this);

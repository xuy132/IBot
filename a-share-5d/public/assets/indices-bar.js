/**
 * indices-bar.js — 顶部四大指数动态实时条
 * 交易时段每 5s 动态 script 刷新，非交易时段回退 EOD 基线
 */
(function (global) {
  "use strict";

  const SYMBOLS = ["sh000001", "sz399001", "sz399006", "sh000852"];
  const NAMES = {
    sh000001: "上证",
    sz399001: "深成",
    sz399006: "创业",
    sh000852: "中证1000",
  };

  let timer = null;
  let mode = "eod";
  let snapshot = null;

  function isTradingSession() {
    try {
      const now = new Date(
        new Date().toLocaleString("en-US", { timeZone: "Asia/Shanghai" })
      );
      const h = now.getHours();
      const m = now.getMinutes();
      const mins = h * 60 + m;
      // 09:15 - 15:05
      return mins >= 9 * 60 + 15 && mins <= 15 * 60 + 5;
    } catch (e) {
      return false;
    }
  }

  function render(data, badge) {
    const el = document.getElementById("indices-bar");
    if (!el) return;
    const parts = SYMBOLS.map(function (sym) {
      const d = data[sym] || {};
      const name = d.name || NAMES[sym] || sym;
      const price = d.price != null ? d.price : d.close;
      const pct = d.pct_chg;
      const cls = pct > 0 ? "up" : pct < 0 ? "down" : "";
      const priceStr = price != null ? Number(price).toFixed(2) : "—";
      const pctStr =
        pct != null ? (pct > 0 ? "+" : "") + Number(pct).toFixed(2) + "%" : "—";
      return (
        '<div class="idx-item">' +
        '<span class="idx-name">' +
        name +
        "</span>" +
        '<span class="idx-val tabular">' +
        priceStr +
        "</span>" +
        '<span class="idx-pct tabular ' +
        cls +
        '">' +
        pctStr +
        "</span>" +
        '<span class="badge ' +
        badge +
        '">' +
        badge.toUpperCase() +
        "</span>" +
        "</div>"
      );
    });
    el.innerHTML = parts.join("");
  }

  function fromSnapshot(snap) {
    snapshot = snap;
    const indices = (snap && snap.indices) || {};
    const data = {};
    SYMBOLS.forEach(function (sym) {
      const i = indices[sym] || {};
      data[sym] = {
        name: i.name,
        price: i.close,
        close: i.close,
        pct_chg: i.pct_chg,
      };
    });
    const badge =
      snap && snap.mode === "eod" ? "eod" : snap && !snap.data_verified ? "stale" : "eod";
    render(data, badge);
  }

  function tick() {
    if (!isTradingSession()) {
      mode = "eod";
      if (snapshot) fromSnapshot(snapshot);
      return;
    }
    if (!global.LiveScriptLoader) return;
    global.LiveScriptLoader.loadQuotes(SYMBOLS)
      .then(function (q) {
        mode = "live";
        const data = {};
        SYMBOLS.forEach(function (sym) {
          data[sym] = q[sym] || {};
        });
        render(data, "live");
      })
      .catch(function () {
        mode = "stale";
        if (snapshot) fromSnapshot(snapshot);
      });
  }

  function start(snap) {
    fromSnapshot(snap || {});
    if (timer) clearInterval(timer);
    tick();
    timer = setInterval(tick, 5000);
  }

  function stop() {
    if (timer) clearInterval(timer);
    timer = null;
  }

  global.IndicesBar = { start: start, stop: stop, fromSnapshot: fromSnapshot };
})(typeof window !== "undefined" ? window : this);

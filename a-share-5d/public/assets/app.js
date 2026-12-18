/**
 * app.js — 主控路由与前后端状态合并协调
 */
(function (global) {
  "use strict";

  const AppState = {
    signal: null,
    market: null,
    ledger: null,
    premarket: null,
  };
  global.AppState = AppState;

  function fetchJSON(path) {
    return fetch(path + "?t=" + Date.now())
      .then(function (r) {
        if (!r.ok) throw new Error(path + " " + r.status);
        return r.json();
      })
      .catch(function (e) {
        console.warn(e);
        return null;
      });
  }

  function switchTab(name) {
    document.querySelectorAll(".tab").forEach(function (t) {
      t.classList.toggle("active", t.getAttribute("data-tab") === name);
    });
    document.querySelectorAll(".panel").forEach(function (p) {
      p.classList.toggle("active", p.id === "panel-" + name);
    });
  }

  function mergeAndRender() {
    const market = AppState.market || {};
    const signal = AppState.signal || {};
    const ledger = AppState.ledger || {};
    const premarket = AppState.premarket || {};

    // Guard
    if (global.Guard) {
      global.Guard.updateFromData({
        data_verified: market.data_verified !== false && signal.data_verified !== false,
        allow_trade: ledger.allow_trade !== false && signal.allow_trade !== false,
        selector_quarantine: !!ledger.selector_quarantine,
      });
    }

    if (global.IndicesBar) global.IndicesBar.start(market);
    if (global.BreadthLive) global.BreadthLive.render(market, null);
    if (global.Leaderboard) global.Leaderboard.render(signal, premarket, null);
    if (global.CalendarLedger) global.CalendarLedger.render(ledger, signal, premarket);

    // 交易日展示
    const td = document.getElementById("trade-date-label");
    if (td) {
      td.textContent =
        (signal.trade_date || market.trade_date || "—") +
        (market.is_final ? " · EOD" : "");
    }
  }

  function boot() {
    // tabs
    document.querySelectorAll(".tab").forEach(function (t) {
      t.addEventListener("click", function () {
        switchTab(t.getAttribute("data-tab"));
      });
    });
    switchTab("leaderboard");

    Promise.all([
      fetchJSON("data/market_snapshot.json"),
      fetchJSON("data/signal.json"),
      fetchJSON("data/ledger_state.json"),
      fetchJSON("data/premarket_report.json"),
    ]).then(function (arr) {
      AppState.market = arr[0];
      AppState.signal = arr[1];
      AppState.ledger = arr[2];
      AppState.premarket = arr[3];
      mergeAndRender();
      if (global.KlineModal) global.KlineModal.loadCache();
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})(typeof window !== "undefined" ? window : this);

/**
 * guard.js — 全局真值校验与熔断锁死横幅控制器
 */
(function (global) {
  "use strict";

  let state = {
    data_verified: true,
    allow_trade: true,
    selector_quarantine: false,
    lockReason: "",
  };

  function applyLock() {
    const banner = document.getElementById("lock-banner");
    const locked = !state.data_verified || !state.allow_trade || state.selector_quarantine;
    if (banner) {
      if (locked) {
        let msg = [];
        if (!state.data_verified) msg.push("数据未验证 (data_verified=false)");
        if (state.selector_quarantine) msg.push("选股器隔离 SELECTOR_QUARANTINE");
        if (!state.allow_trade) msg.push("交易许可已关闭 allow_trade=false");
        if (state.lockReason) msg.push(state.lockReason);
        banner.textContent = "🔒 系统锁死 — " + msg.join(" · ") + " — 买入窗口已隐藏";
        banner.classList.add("visible");
      } else {
        banner.classList.remove("visible");
        banner.textContent = "";
      }
    }
    document.querySelectorAll("[data-requires-trade]").forEach(function (el) {
      if (locked) el.classList.add("hidden-buy");
      else el.classList.remove("hidden-buy");
    });
    document.body.classList.toggle("system-locked", locked);
  }

  function updateFromData(payload) {
    if (!payload) return;
    if (typeof payload.data_verified === "boolean") state.data_verified = payload.data_verified;
    if (typeof payload.allow_trade === "boolean") state.allow_trade = payload.allow_trade;
    if (typeof payload.selector_quarantine === "boolean") state.selector_quarantine = payload.selector_quarantine;
    if (payload.lockReason) state.lockReason = payload.lockReason;
    applyLock();
  }

  function isLocked() {
    return !state.data_verified || !state.allow_trade || state.selector_quarantine;
  }

  function getState() {
    return Object.assign({}, state);
  }

  global.Guard = {
    updateFromData: updateFromData,
    applyLock: applyLock,
    isLocked: isLocked,
    getState: getState,
  };
})(typeof window !== "undefined" ? window : this);

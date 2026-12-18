/**
 * 前端只读守卫：锁死态由 signal / ledger 决定，不在前端重算第二套风控。
 */
export function isLocked(signal, ledger) {
  if (!signal) return { locked: true, reason: "无信号文件" };
  if (signal.data_verified === false) {
    return { locked: true, reason: signal.fail_reason || "data_verified=false" };
  }
  if (signal.allow_trade === false) {
    return { locked: true, reason: "allow_trade=false" };
  }
  const st = (ledger && ledger.state) || {};
  if (st.selector_quarantine) {
    return { locked: true, reason: st.quarantine_reason || "选股器隔离" };
  }
  if (st.allow_trade === false) {
    return { locked: true, reason: "账本禁止交易" };
  }
  return { locked: false, reason: null };
}

export function renderLockBanner(el, lock) {
  if (!el) return;
  if (lock.locked) {
    el.classList.add("visible");
    el.innerHTML = `<span class="icon">🔒</span><span>交易锁死：${escapeHtml(lock.reason || "未知原因")}。买入价格窗已隐藏。</span>`;
  } else {
    el.classList.remove("visible");
    el.innerHTML = "";
  }
}

export function applyBuyWindowLock(root, locked) {
  root.querySelectorAll(".buy-window").forEach((n) => {
    n.classList.toggle("locked", locked);
    n.classList.toggle("hidden", locked);
  });
}

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function fidelityBadge(mode, asOf) {
  const m = (mode || "missing").toLowerCase();
  if (m === "eod" || m === "final") return `<span class="badge badge-ok">EOD</span>`;
  if (m === "live") return `<span class="badge badge-live">LIVE</span>`;
  if (m === "stale") return `<span class="badge badge-stale">STALE</span>`;
  if (m === "provisional") return `<span class="badge badge-warn">PROVISIONAL</span>`;
  return `<span class="badge badge-lock">MISSING</span>`;
}

export function fmtNum(v, digits = 2) {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  return Number(v).toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function fmtPct(v, digits = 2) {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  const n = Number(v);
  const sign = n > 0 ? "+" : "";
  return sign + n.toFixed(digits) + "%";
}

export function pctClass(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return "flat";
  if (v > 0) return "up";
  if (v < 0) return "down";
  return "flat";
}

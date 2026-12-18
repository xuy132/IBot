import { isLocked, renderLockBanner, applyBuyWindowLock } from "./guard.js";
import { renderIndicesBar, tryLiveIndices } from "./indices-bar.js";
import { renderBreadth } from "./breadth-live.js";
import { renderLedgerSummary, renderClosedTrades } from "./calendar-ledger.js";
import { renderSignalPanel } from "./leaderboard.js";
import { openKlineModal, bindKlineUI } from "./kline-modal.js";

const DATA = {
  snap: null,
  signal: null,
  ledger: null,
};

async function loadJSON(path) {
  const r = await fetch(path + "?t=" + Date.now(), { cache: "no-store" });
  if (!r.ok) throw new Error(path + " " + r.status);
  return r.json();
}

function bindTabs() {
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
      document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
      tab.classList.add("active");
      const id = tab.dataset.panel;
      document.getElementById(id)?.classList.add("active");
    });
  });
}

function bindStockClicks(root) {
  root.addEventListener("click", (e) => {
    const tr = e.target.closest("tr.clickable");
    if (!tr) return;
    const code = tr.dataset.code;
    const name = tr.dataset.name;
    if (!code) return;
    // 从 signal candidates 取止损信息
    const cand = (DATA.signal?.candidates || []).find((c) => c.code === code) || {};
    const pos = (DATA.ledger?.positions || []).find((p) => p.code === code) || {};
    openKlineModal(code, name, {
      stop_loss_pct: cand.stop_loss_pct ?? -0.05,
      time_stop_days: cand.time_stop_days ?? 10,
      exit_reason: pos.exit_reason,
    });
  });
}

function renderAll() {
  const lock = isLocked(DATA.signal, DATA.ledger);
  renderLockBanner(document.getElementById("lock-banner"), lock);
  applyBuyWindowLock(document, lock.locked);

  renderIndicesBar(document.getElementById("indices-bar"), DATA.snap?.indices || {}, DATA.snap || {});
  renderBreadth(document.getElementById("panel-breadth"), DATA.snap || {});
  renderSignalPanel(document.getElementById("panel-signal"), DATA.signal || {});
  renderLedgerSummary(document.getElementById("panel-ledger"), DATA.ledger || {}, DATA.signal || {});
  renderClosedTrades(document.getElementById("panel-history"), DATA.ledger || {});

  // meta footer
  const meta = document.getElementById("meta-line");
  if (meta) {
    meta.textContent = `trade_date=${DATA.snap?.trade_date || "—"} · verified=${DATA.snap?.data_verified} · signal_as_of=${DATA.signal?.as_of || "—"}`;
  }
}

async function boot() {
  bindTabs();
  bindKlineUI();
  bindStockClicks(document.body);

  try {
    const [snap, signal, ledger] = await Promise.all([
      loadJSON("./data/market_snapshot.json"),
      loadJSON("./data/signal.json"),
      loadJSON("./data/ledger.json"),
    ]);
    DATA.snap = snap;
    DATA.signal = signal;
    DATA.ledger = ledger;
  } catch (e) {
    console.error(e);
    document.getElementById("lock-banner").classList.add("visible");
    document.getElementById("lock-banner").textContent =
      "数据加载失败：请确认 public/data 下 JSON 是否由 Actions 正确生成";
  }

  renderAll();

  // 盘中尝试 live 指数覆盖（若有 indices_live.json）
  setInterval(async () => {
    const live = await tryLiveIndices("./data/indices_live.json");
    if (live && live.indices) {
      renderIndicesBar(document.getElementById("indices-bar"), live.indices, live);
    }
  }, 60_000);
}

boot();

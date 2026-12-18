/**
 * 个股抽屉：分时/日/周/月切换占位 + 止盈止损/10日到期线标注。
 * 纯静态部署下，K线数据需同源或 CORS 许可；此处提供结构与 ECharts 骨架。
 */
let chart = null;
let currentCode = null;

export function openKlineModal(code, name, meta = {}) {
  const mask = document.getElementById("kline-mask");
  const title = document.getElementById("kline-title");
  const anchors = document.getElementById("kline-anchors");
  if (!mask || !title) return;
  currentCode = code;
  title.textContent = `${name || ""} ${code || ""}`;
  const stop = meta.stop_loss_pct != null ? (meta.stop_loss_pct * 100).toFixed(1) + "%" : "—";
  const tstop = meta.time_stop_days ?? 10;
  anchors.innerHTML = `
    <span class="badge badge-lock">硬止损 ${stop}</span>
    <span class="badge badge-warn">时间止损 T+${tstop}</span>
    ${meta.exit_reason ? `<span class="badge badge-lock">${meta.exit_reason}</span>` : ""}
  `;
  mask.classList.add("open");
  switchPeriod("day");
}

export function closeKlineModal() {
  const mask = document.getElementById("kline-mask");
  if (mask) mask.classList.remove("open");
  if (chart) {
    chart.dispose();
    chart = null;
  }
}

export function switchPeriod(period) {
  document.querySelectorAll(".kline-tabs button").forEach((b) => {
    b.classList.toggle("active", b.dataset.period === period);
  });
  const el = document.getElementById("kline-chart");
  if (!el || typeof echarts === "undefined") return;
  if (chart) chart.dispose();
  chart = echarts.init(el, "dark");
  // 无同源K线接口时展示占位，避免伪造走势
  chart.setOption({
    backgroundColor: "transparent",
    title: {
      text: currentCode ? `${currentCode} · ${period.toUpperCase()}` : "",
      subtext: "K线需接入同源数据源；禁止用随机数伪造走势",
      left: "center",
      top: "middle",
      textStyle: { color: "#9AA0A6", fontSize: 14, fontWeight: 500 },
      subtextStyle: { color: "#5F6368", fontSize: 12 },
    },
    grid: { left: 48, right: 16, top: 24, bottom: 32 },
  });
}

export function bindKlineUI() {
  document.getElementById("kline-close")?.addEventListener("click", closeKlineModal);
  document.getElementById("kline-mask")?.addEventListener("click", (e) => {
    if (e.target.id === "kline-mask") closeKlineModal();
  });
  document.querySelectorAll(".kline-tabs button").forEach((b) => {
    b.addEventListener("click", () => switchPeriod(b.dataset.period));
  });
}

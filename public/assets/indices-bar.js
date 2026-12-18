import { fmtNum, fmtPct, pctClass, fidelityBadge } from "./guard.js";

const CODE_ORDER = ["sh000001", "sz399001", "sz399006", "sh000688"];

export function renderIndicesBar(container, indices = {}, meta = {}) {
  if (!container) return;
  const items = CODE_ORDER.map((code) => {
    const d = indices[code] || {};
    const pct = d.pct;
    const cls = pctClass(pct);
    const mode = d.mode || meta.mode || "missing";
    return `
      <div class="idx-card">
        <div class="name">${d.name || code}</div>
        <div class="price tabular ${cls}">${fmtNum(d.price, 2)}</div>
        <div class="pct tabular ${cls}">${fmtPct(pct)}</div>
        <div class="meta">${fidelityBadge(mode)} <span>${d.as_of ? d.as_of.slice(11, 16) : "—"}</span></div>
      </div>`;
  });
  container.innerHTML = items.join("");
}

/** 盘中可选：定时拉取同目录 live 覆盖文件（若存在） */
export async function tryLiveIndices(url = "./data/indices_live.json") {
  try {
    const r = await fetch(url + "?t=" + Date.now(), { cache: "no-store" });
    if (!r.ok) return null;
    return await r.json();
  } catch {
    return null;
  }
}

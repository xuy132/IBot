(function () {
  window.APP_STATE = window.APP_STATE || { viewingDate: null };

  function hasVal(v) {
    return v !== undefined && v !== null && String(v).trim() !== "";
  }

  function fmtPct(v, digits = 2) {
    if (!hasVal(v)) return "--";
    const num = Number(v);
    if (Number.isNaN(num)) return String(v);
    return `${num > 0 ? "+" : ""}${num.toFixed(digits)}%`;
  }

  function loadScriptJsonp(url) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = url;
      s.onload = () => { s.remove(); resolve(); };
      s.onerror = () => { s.remove(); reject(new Error("jsonp failed")); };
      document.head.appendChild(s);
    });
  }

  // 公用渲染函数：连板高度 + 连板梯队横向条（realtime.js 与 snapshot.js 共用）
  window.__renderLimitUpLadder = function (microOrHist) {
    const badgeEl = document.getElementById("ladderMaxBadge");
    const listEl = document.getElementById("ladderList");
    if (!badgeEl || !listEl) return;

    const m = microOrHist || {};
    const rawLadder = Array.isArray(m.ladder)
      ? m.ladder
      : (Array.isArray(m.limit_up_ladder) ? m.limit_up_ladder : []);

    let tiers = [];
    if (Array.isArray(rawLadder)) {
      tiers = rawLadder
        .map((row) => {
          if (!row || typeof row !== "object") return null;
          const b = hasVal(row.boards)
            ? Number(row.boards)
            : Number(String(row.label || "").replace(/\D+/g, ""));
          const c = hasVal(row.count) ? Number(row.count) : NaN;
          if (Number.isNaN(b) || b < 2 || Number.isNaN(c) || c <= 0) return null;
          return { boards: b, label: row.label || `${b}板`, count: Math.round(c) };
        })
        .filter(Boolean);
    } else if (rawLadder && typeof rawLadder === "object") {
      tiers = Object.entries(rawLadder)
        .map(([k, v]) => {
          const b = Number(String(k).replace(/\D+/g, ""));
          const c = hasVal(v) ? Number(v) : NaN;
          if (Number.isNaN(b) || b < 2 || Number.isNaN(c) || c <= 0) return null;
          return { boards: b, label: `${b}板`, count: Math.round(c) };
        })
        .filter(Boolean);
    }

    tiers.sort((a, b) => b.boards - a.boards);

    const rawMax = hasVal(m.max_board)
      ? Number(m.max_board)
      : (hasVal(m.max_limit_up_boards) ? Number(m.max_limit_up_boards) : NaN);
    const maxBoard = !Number.isNaN(rawMax) && rawMax > 0
      ? Math.round(rawMax)
      : (tiers.length ? tiers[0].boards : null);

    badgeEl.textContent = maxBoard ? `最高 ${maxBoard} 板` : "最高 -- 板";

    if (!tiers.length) {
      listEl.innerHTML = `<div class="ladder-empty">暂无连板梯队数据</div>`;
      return;
    }

    const peakCount = Math.max(1, ...tiers.map((t) => t.count));
    listEl.innerHTML = tiers
      .map((t) => {
        const widthPct = Math.max(12, Math.min(100, Math.round((t.count / peakCount) * 100)));
        return `
          <div class="ladder-row">
            <span class="ladder-lbl">${t.label}</span>
            <div class="ladder-track">
              <div class="ladder-fill" style="width:${widthPct}%"></div>
            </div>
            <span class="ladder-cnt">${t.count} 只</span>
          </div>
        `;
      })
      .join("");
  };

  function renderLiveMicroPanel(breadth, ms, labelDate) {
    if (window.APP_STATE.viewingDate) return;

    const rDate = document.getElementById("regimeDateChip");
    const mDate = document.getElementById("microDateChip");
    const fDate = document.getElementById("breadthFooterDate");
    const rMain = document.getElementById("regimeMain");

    const m = ms || {};
    if (rDate) rDate.textContent = `${labelDate} · 实时`;
    if (mDate) mDate.textContent = `${labelDate} · 实时`;
    if (fDate) fDate.textContent = `${labelDate} · 实时轮询 10s`;
    if (rMain) {
      const tag = m.regime_tag ? ` · ${m.regime_tag}` : " · 实时盘口";
      rMain.textContent = `${labelDate}${tag}`;
    }

    const barEl = document.getElementById("breadthBar");
    const metaEl = document.getElementById("breadthMeta");
    const bucketEl = document.getElementById("bucketBox");

    if (breadth && Number(breadth.total) > 0) {
      const total = Number(breadth.total);
      const upC = Number(breadth.up_count || 0);
      const flatC = Number(breadth.flat_count || 0);
      const dnC = Number(breadth.down_count || 0);
      const upPct = (upC / total) * 100;
      const flatPct = (flatC / total) * 100;
      const dnPct = (dnC / total) * 100;

      if (barEl) {
        barEl.innerHTML = `
          <div style="width:${upPct.toFixed(1)}%;background:var(--up)"></div>
          <div style="width:${flatPct.toFixed(1)}%;background:#64748b"></div>
          <div style="width:${dnPct.toFixed(1)}%;background:var(--dn)"></div>
        `;
      }
      if (metaEl) {
        metaEl.innerHTML = `
          <span class="pos">涨 ${upC} (${breadth.up_ratio_pct ?? upPct.toFixed(1)}%)</span>
          <span style="color:var(--text-3)">平 ${flatC}</span>
          <span class="neg">跌 ${dnC}</span>
        `;
      }
      if (bucketEl && Array.isArray(breadth.buckets)) {
        const maxB = Math.max(1, ...breadth.buckets.map((b) => Number(b.count) || 0));
        bucketEl.innerHTML = breadth.buckets.map((b) => {
          const h = Math.max(4, Math.round(((Number(b.count) || 0) / maxB) * 62));
          return `
            <div class="bucket-col">
              <div class="bucket-num">${b.count ?? "--"}</div>
              <div class="bucket-bar" style="height:${h}px;background:${b.color || "#64748b"}"></div>
              <div class="bucket-lbl">${b.label}</div>
            </div>
          `;
        }).join("");
      }
    }

    const microEl = document.getElementById("microGrid");
    if (microEl) {
      const maxBoardText = hasVal(m.max_board) ? `最高 ${m.max_board} 板` : "最高 -- 板";
      const zrSampleText = hasVal(m.zr_sample) ? `${m.zr_sample} 只` : "-- 只";
      const zrRedText = hasVal(m.zr_red_rate) ? `${m.zr_red_rate}%` : "--";
      const promCntText = hasVal(m.promoted_cnt) ? `${m.promoted_cnt} 只` : "-- 只";
      const promRateText = hasVal(m.promote_rate) ? `${m.promote_rate}%` : "--";

      microEl.innerHTML = `
        <div class="micro-cell">
          <div class="micro-k">非 ST 涨停 / 跌停</div>
          <div class="micro-v"><span class="pos">${m.non_st_lu ?? "--"}</span> / <span class="neg">${m.non_st_ld ?? "--"}</span></div>
          <div class="micro-sub">一字 ${m.one_word_up ?? "--"}涨 / ${m.one_word_dn ?? "--"}跌</div>
        </div>
        <div class="micro-cell">
          <div class="micro-k">封板率 / 两市成交额</div>
          <div class="micro-v">${hasVal(m.seal_rate_pct) ? m.seal_rate_pct + "%" : "--"} · ${hasVal(m.total_amount_yi) ? m.total_amount_yi + " 亿" : "--"}</div>
          <div class="micro-sub">炸板 ${m.zb_count ?? "--"} 只 · ${maxBoardText}</div>
        </div>
        <div class="micro-cell">
          <div class="micro-k">昨涨停今日均表现</div>
          <div class="micro-v ${Number(m.zr_avg_pct) >= 0 ? "pos" : "neg"}">${fmtPct(m.zr_avg_pct, 2)}</div>
          <div class="micro-sub">样本 ${zrSampleText} · 红盘 ${zrRedText}</div>
        </div>
        <div class="micro-cell">
          <div class="micro-k">昨涨停早盘 / 晋级率</div>
          <div class="micro-v ${Number(m.zr_open_avg_pct) >= 0 ? "pos" : "neg"}">${fmtPct(m.zr_open_avg_pct, 2)}</div>
          <div class="micro-sub">连板晋级 ${promCntText} (${promRateText})</div>
        </div>
      `;
    }

    if (typeof window.__renderLimitUpLadder === "function") {
      window.__renderLimitUpLadder(m);
    }
  }

  async function refreshLiveIndicesAndTop() {
    if (window.APP_STATE.viewingDate) return;

    const todayStr = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });

    try {
      await loadScriptJsonp(`https://qt.gtimg.cn/q=s_sh000001,s_sz399001,s_sh000852&_=${Date.now()}`);
      const map = {
        sh000001: window.v_s_sh000001,
        sz399001: window.v_s_sz399001,
        sh000852: window.v_s_sh000852
      };
      Object.entries(map).forEach(([sym, raw]) => {
        if (!raw) return;
        const parts = String(raw).split("~");
        const price = Number(parts[3]);
        const chgPct = Number(parts[5]);
        const el = document.getElementById(`idx-${sym}`);
        if (el && !Number.isNaN(price) && price > 0) {
          el.className = `idx-val ${chgPct >= 0 ? "pos" : "neg"}`;
          el.textContent = `${price.toFixed(2)} ${chgPct > 0 ? "+" : ""}${chgPct.toFixed(2)}%`;
        }
      });
    } catch (_) {}

    try {
      const snap = window.APP_STATE.snapshot || await (await fetch(`./stock/today.json?_=${Date.now()}`, { cache: "no-store" })).json();
      const rev = window.APP_STATE.review || null;
      const src = (rev && rev.date === todayStr && rev.breadth) ? rev : snap;
      const breadth = src && src.breadth ? src.breadth : null;
      const ms = src && src.micro_sentiment ? src.micro_sentiment : null;
      renderLiveMicroPanel(breadth, ms, todayStr);
    } catch (_) {
      renderLiveMicroPanel(null, null, todayStr);
    }
  }

  window.__forceRealtimeRefresh = refreshLiveIndicesAndTop;
  refreshLiveIndicesAndTop();
  setInterval(refreshLiveIndicesAndTop, 10000);
})();

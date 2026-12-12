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
      s.onload = () => {
        s.remove();
        resolve();
      };
      s.onerror = () => {
        s.remove();
        reject(new Error("jsonp failed"));
      };
      document.head.appendChild(s);
    });
  }

  async function fetchJsonNoStore(url) {
    const res = await fetch(`${url}${url.includes("?") ? "&" : "?"}_=${Date.now()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  function findLatestValidHistory(histList) {
    if (!Array.isArray(histList) || !histList.length) return null;
    for (let i = histList.length - 1; i >= 0; i--) {
      const item = histList[i];
      if (item && (hasVal(item.up_count) || hasVal(item.lu))) {
        return item;
      }
    }
    return histList[histList.length - 1] || null;
  }

  // 公用渲染函数：连板高度 + 连板梯队横向条（realtime.js 与 snapshot.js 共用）
  window.__renderLimitUpLadder = function (microOrHist) {
    const badgeEl = document.getElementById("ladderMaxBadge");
    const listEl = document.getElementById("ladderBody") || document.getElementById("ladderList");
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
      const emptyMsg = maxBoard === 1
        ? "当日全市场均为首板，暂无2板及以上连板梯队"
        : "暂无2板及以上连板梯队数据";
      listEl.innerHTML = `<div style="color:var(--text-3);font-size:12px">${emptyMsg}</div>`;
      return;
    }

    const peakCount = Math.max(1, ...tiers.map((t) => t.count));
    listEl.innerHTML = tiers
      .map((t) => {
        const widthPct = Math.max(12, Math.min(100, Math.round((t.count / peakCount) * 100)));
        return `
          <div class="ladder-row">
            <span style="color:var(--text);font-weight:600">${t.label}</span>
            <div class="ladder-bar-wrap">
              <div class="ladder-bar-fill" style="width:${widthPct}%"></div>
            </div>
            <span class="mono" style="text-align:right;color:var(--text-2)">${t.count} 只</span>
          </div>
        `;
      })
      .join("");
  };

  function renderLiveMicroPanel(breadth, ms, dayRec, labelDate) {
    if (window.APP_STATE.viewingDate) return;

    const d = dayRec || {};
    const m = { ...(ms || {}) };
    const fallbackDate = d.date || labelDate;

    const rDate = document.getElementById("regimeDateChip");
    const mDate = document.getElementById("microDateChip");
    const fDate = document.getElementById("breadthFooterDate");
    const rMain = document.getElementById("regimeMain");

    const tagText = m.regime_tag || d.tag || "";
    if (rDate) rDate.textContent = `${labelDate} · 实时`;
    if (mDate) mDate.textContent = d.date && d.date !== labelDate ? `底座 ${d.date}` : `${labelDate} · 实时`;
    if (fDate) fDate.textContent = `${labelDate} · 实时轮询 10s`;
    if (rMain) {
      if (d.date && d.date !== labelDate) {
        rMain.textContent = `情绪底座 ${d.date}${tagText ? " · " + tagText : ""}`;
      } else {
        rMain.textContent = `${fallbackDate}${tagText ? " · " + tagText : " · 实时盘口"}`;
      }
    }

    let effBreadth = breadth;
    if ((!effBreadth || Number(effBreadth.total) <= 0) && hasVal(d.up_count) && hasVal(d.down_count)) {
      const upC = Number(d.up_count || 0);
      const dnC = Number(d.down_count || 0);
      const flC = Number(d.flat_count || 0);
      effBreadth = {
        total: upC + dnC + flC,
        up_count: upC,
        down_count: dnC,
        flat_count: flC,
        up_ratio_pct: d.up_ratio_pct,
        buckets: Array.isArray(d.buckets) ? d.buckets : []
      };
    }

    const barEl = document.getElementById("breadthBar");
    const metaEl = document.getElementById("breadthMeta");
    const bucketEl = document.getElementById("bucketBox");

    if (effBreadth && Number(effBreadth.total) > 0) {
      const total = Number(effBreadth.total);
      const upC = Number(effBreadth.up_count || 0);
      const flatC = Number(effBreadth.flat_count || 0);
      const dnC = Number(effBreadth.down_count || 0);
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
          <span class="pos">涨 ${upC} (${effBreadth.up_ratio_pct ?? upPct.toFixed(1)}%)</span>
          <span style="color:var(--text-3)">平 ${flatC}</span>
          <span class="neg">跌 ${dnC}</span>
        `;
      }
      if (bucketEl && Array.isArray(effBreadth.buckets)) {
        const maxB = Math.max(1, ...effBreadth.buckets.map((b) => Number(b.count) || 0));
        bucketEl.innerHTML = effBreadth.buckets
          .map((b) => {
            const h = Math.max(4, Math.round(((Number(b.count) || 0) / maxB) * 62));
            return `
              <div class="bucket-col">
                <div class="bucket-num">${b.count ?? "--"}</div>
                <div class="bucket-bar" style="height:${h}px;background:${b.color || "#64748b"}"></div>
                <div class="bucket-lbl">${b.label}</div>
              </div>
            `;
          })
          .join("");
      }
    }

    const nonStLu = hasVal(m.non_st_lu) ? m.non_st_lu : d.lu;
    const nonStLd = hasVal(m.non_st_ld) ? m.non_st_ld : d.ld;
    const sealRate = hasVal(m.seal_rate_pct) ? m.seal_rate_pct : d.seal_rate_pct;
    const amountYi = hasVal(m.total_amount_yi) ? m.total_amount_yi : d.turnover_yi;
    const zbCount = hasVal(m.zb_count) ? m.zb_count : d.broken_limit_count;
    const maxBoardVal = hasVal(m.max_board) ? m.max_board : d.max_limit_up_boards;

    const zrAvg = hasVal(m.zr_avg_pct) ? m.zr_avg_pct : d.zr_avg_pct;
    const zrSample = hasVal(m.zr_sample) ? m.zr_sample : d.zr_sample_count;
    const zrRed = hasVal(m.zr_red_rate) ? m.zr_red_rate : d.zr_red_rate_pct;
    const zrOpen = hasVal(m.zr_open_avg_pct) ? m.zr_open_avg_pct : d.zr_open_avg_pct;
    const promCnt = hasVal(m.promoted_cnt) ? m.promoted_cnt : d.promoted_count;
    const promRate = hasVal(m.promote_rate) ? m.promote_rate : d.promote_rate_pct;

    const microEl = document.getElementById("microGrid");
    if (microEl) {
      const maxBoardText = hasVal(maxBoardVal) ? `最高 ${maxBoardVal} 板` : "最高 -- 板";
      const zrSampleText = hasVal(zrSample) ? `${zrSample} 只` : "-- 只";
      const zrRedText = hasVal(zrRed) ? `${zrRed}%` : "--";
      const promCntText = hasVal(promCnt) ? `${promCnt} 只` : "-- 只";
      const promRateText = hasVal(promRate) ? `${promRate}%` : "--";

      microEl.innerHTML = `
        <div class="micro-cell">
          <div class="micro-k">非 ST 涨停 / 跌停</div>
          <div class="micro-v"><span class="pos">${nonStLu ?? "--"}</span> / <span class="neg">${nonStLd ?? "--"}</span></div>
          <div class="micro-sub">一字 ${m.one_word_up ?? "--"}涨 / ${m.one_word_dn ?? "--"}跌</div>
        </div>
        <div class="micro-cell">
          <div class="micro-k">封板率 / 两市成交额</div>
          <div class="micro-v">${hasVal(sealRate) ? sealRate + "%" : "--"} · ${hasVal(amountYi) ? amountYi + " 亿" : "--"}</div>
          <div class="micro-sub">炸板 ${zbCount ?? "--"} 只 · ${maxBoardText}</div>
        </div>
        <div class="micro-cell">
          <div class="micro-k">昨涨停今日均表现</div>
          <div class="micro-v ${Number(zrAvg) >= 0 ? "pos" : "neg"}">${fmtPct(zrAvg, 2)}</div>
          <div class="micro-sub">样本 ${zrSampleText} · 红盘 ${zrRedText}</div>
        </div>
        <div class="micro-cell">
          <div class="micro-k">昨涨停早盘 / 晋级率</div>
          <div class="micro-v ${Number(zrOpen) >= 0 ? "pos" : "neg"}">${fmtPct(zrOpen, 2)}</div>
          <div class="micro-sub">连板晋级 ${promCntText} (${promRateText})</div>
        </div>
      `;
    }

    const ladderVal = (Array.isArray(m.ladder) && m.ladder.length)
      ? m.ladder
      : (Array.isArray(d.limit_up_ladder) ? d.limit_up_ladder : []);

    if (typeof window.__renderLimitUpLadder === "function") {
      window.__renderLimitUpLadder({
        ...m,
        max_board: maxBoardVal,
        ladder: ladderVal
      });
    }
  }

  async function refreshLiveIndicesAndTop() {
    if (window.APP_STATE.viewingDate) return;

    const todayStr = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
    const liveIndices = {};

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
          liveIndices[sym] = { price, chg_pct: chgPct };
        }
      });

      if (Object.keys(liveIndices).length && typeof window.__renderStyleSpread === "function") {
        window.__renderStyleSpread(liveIndices);
      }
    } catch (_) {}

    try {
      const snap = window.APP_STATE.snapshot || await fetchJsonNoStore("./stock/today.json");
      const rev = window.APP_STATE.review || null;

      let histList = [];
      try {
        const fetchedHist = await fetchJsonNoStore("./stock/sentiment_history.json");
        if (Array.isArray(fetchedHist)) histList = fetchedHist;
      } catch (_) {}

      const src = (rev && rev.date === todayStr && rev.breadth) ? rev : snap;
      const breadth = src && src.breadth ? src.breadth : null;
      const ms = src && src.micro_sentiment ? src.micro_sentiment : null;
      const latestDay = findLatestValidHistory(histList);

      renderLiveMicroPanel(breadth, ms, latestDay, todayStr);
    } catch (_) {
      renderLiveMicroPanel(null, null, null, todayStr);
    }
  }

  window.__forceRealtimeRefresh = refreshLiveIndicesAndTop;
  refreshLiveIndicesAndTop();
  setInterval(refreshLiveIndicesAndTop, 10000);
})();

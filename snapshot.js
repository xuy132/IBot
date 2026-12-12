(function () {
  window.APP_STATE = window.APP_STATE || { viewingDate: null };

  let activeStrategy = "ALL";
  let activePattern = "ALL";
  let poolRows = [];
  let currentSnap = null;
  let currentReview = null;
  let currentPerf = null;
  let currentRadar = null;
  let currentLedger = null;
  let perfHorizon = "T+5";
  let perfTopOnly = true;
  let trackSpreadMode = "excess"; // "excess" | "avg"
  let sentimentHistory = [];
  let modalCode = "";
  let modalPeriod = "min";

  const STRATEGY_COLORS = {
    "顺势承接": "#38bdf8",
    "均衡多因子": "#f43f5e",
    "资金热度": "#f59e0b",
    "放量突破": "#a855f7",
    "缩量回踩": "#10b981",
    "稳健价值": "#06b6d4"
  };
  const FALLBACK_PALETTE = ["#38bdf8", "#f43f5e", "#f59e0b", "#10b981", "#a855f7", "#ec4899", "#eab308"];

  const FACTOR_CN = {
    chg_zone: "涨跌区间",
    amount: "成交额",
    valuation: "估值",
    ma_trend: "均线趋势",
    overnight_gap: "隔夜跳空",
    intraday_hold: "日内承接",
    vol_price: "量价配合"
  };

  function getStrategyColor(name, idx = 0) {
    return STRATEGY_COLORS[name] || FALLBACK_PALETTE[idx % FALLBACK_PALETTE.length];
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  async function fetchJsonSafe(url) {
    const res = await fetch(`${url}${url.includes("?") ? "&" : "?"}_=${Date.now()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  function hasVal(v) {
    return v !== undefined && v !== null && String(v).trim() !== "";
  }

  function toNum(v) {
    if (!hasVal(v)) return null;
    const n = Number(v);
    return Number.isNaN(n) ? null : n;
  }

  function fmtPct(v, digits = 2) {
    if (!hasVal(v)) return "--";
    const num = Number(v);
    if (Number.isNaN(num)) return String(v);
    return `${num > 0 ? "+" : ""}${num.toFixed(digits)}%`;
  }

  function fmtNum(v, digits = 2) {
    if (!hasVal(v)) return "--";
    const num = Number(v);
    return Number.isNaN(num) ? String(v) : num.toFixed(digits);
  }

  function fmtMoney(v) {
    const n = toNum(v);
    if (n === null) return "--";
    return n.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function getHistorySeries(snap, review) {
    if (Array.isArray(sentimentHistory) && sentimentHistory.length) return sentimentHistory;
    const ms = (review && review.micro_sentiment) || (snap && snap.micro_sentiment) || {};
    return Array.isArray(ms.recent_days) ? ms.recent_days : [];
  }

  function findDayRecord(dateStr, snap, review) {
    const list = getHistorySeries(snap, review);
    if (!list.length) return null;
    if (dateStr) {
      const exact = list.find((d) => d && d.date === dateStr);
      if (exact) return exact;
    }
    for (let i = list.length - 1; i >= 0; i--) {
      if (list[i] && (hasVal(list[i].up_count) || hasVal(list[i].lu))) {
        return list[i];
      }
    }
    return list[list.length - 1] || null;
  }

  window.__renderStyleSpread = function (indicesObj) {
    const idx = indicesObj || (currentSnap && currentSnap.indices) || {};
    const sh = idx.sh000001 || {};
    const zz1000 = idx.sh000852 || {};
    const shChg = toNum(sh.chg_pct);
    const zzChg = toNum(zz1000.chg_pct);

    const badgeEl = document.getElementById("styleSpreadBadge");
    const markerEl = document.getElementById("styleSpreadMarker");
    const largeEl = document.getElementById("styleLargeLeg");
    const smallEl = document.getElementById("styleSmallLeg");
    const diffEl = document.getElementById("styleSpreadDiff");

    if (largeEl) largeEl.textContent = `← 大盘权重(上证) ${fmtPct(shChg, 2)}`;
    if (smallEl) smallEl.textContent = `题材小盘(中证1000) ${fmtPct(zzChg, 2)} →`;

    if (shChg === null || zzChg === null) {
      if (badgeEl) {
        badgeEl.className = "style-spread-badge";
        badgeEl.textContent = "等待指数行情";
      }
      if (diffEl) diffEl.textContent = "剪刀差 --";
      if (markerEl) markerEl.style.left = "50%";
      return;
    }

    const spread = Number((zzChg - shChg).toFixed(2));
    const clamped = Math.max(-2.5, Math.min(2.5, spread));
    const posPct = 50 + (clamped / 2.5) * 42;

    if (markerEl) {
      markerEl.style.left = `${posPct.toFixed(1)}%`;
      markerEl.style.background = spread > 0.35 ? "#fb7185" : spread < -0.35 ? "#fbbf24" : "#38bdf8";
    }
    if (diffEl) {
      diffEl.textContent = `剪刀差 ${spread > 0 ? "+" : ""}${spread.toFixed(2)}%`;
    }
    if (badgeEl) {
      if (spread > 0.35) {
        badgeEl.className = "style-spread-badge small";
        badgeEl.textContent = `小盘题材占优 (${spread > 0 ? "+" : ""}${spread.toFixed(2)}%)`;
      } else if (spread < -0.35) {
        badgeEl.className = "style-spread-badge large";
        badgeEl.textContent = `大盘权重占优 (${spread.toFixed(2)}%)`;
      } else {
        badgeEl.className = "style-spread-badge";
        badgeEl.textContent = `大小盘均衡 (${spread > 0 ? "+" : ""}${spread.toFixed(2)}%)`;
      }
    }
  };

  window.__renderLimitUpLadder = function (msData) {
    const maxBadge = document.getElementById("ladderMaxBadge");
    const bodyEl = document.getElementById("ladderBody");
    const maxB = msData && hasVal(msData.max_board) ? msData.max_board : null;
    const ladder = msData && Array.isArray(msData.ladder) ? msData.ladder : [];

    if (maxBadge) {
      maxBadge.textContent = maxB !== null ? `最高 ${maxB} 板` : "最高 -- 板";
    }
    if (!bodyEl) return;

    if (!ladder.length) {
      bodyEl.innerHTML = `<div style="color:var(--text-3);font-size:12px">${maxB === 1 ? "当日全市场均为首板，暂无2板及以上连板梯队" : "暂无2板及以上连板梯队数据"}</div>`;
      return;
    }

    const maxCnt = Math.max(1, ...ladder.map((x) => Number(x.count) || 0));
    bodyEl.innerHTML = ladder.map((tier) => {
      const cnt = Number(tier.count) || 0;
      const pct = Math.max(10, Math.round((cnt / maxCnt) * 100));
      return `
        <div class="ladder-row">
          <span style="color:var(--text);font-weight:600">${tier.label || tier.boards + "板"}</span>
          <div class="ladder-bar-wrap"><div class="ladder-bar-fill" style="width:${pct}%"></div></div>
          <span class="mono" style="text-align:right;color:var(--text-2)">${cnt} 只</span>
        </div>
      `;
    }).join("");
  };

  function renderBreadthAndBuckets(breadth) {
    const barEl = document.getElementById("breadthBar");
    const metaEl = document.getElementById("breadthMeta");
    const bucketEl = document.getElementById("bucketBox");

    if (!breadth || !hasVal(breadth.total) || Number(breadth.total) <= 0) {
      if (barEl) barEl.innerHTML = "";
      if (metaEl) metaEl.innerHTML = `<span>涨 --</span><span>平 --</span><span>跌 --</span>`;
      if (bucketEl) bucketEl.innerHTML = "";
      return;
    }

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

  function renderMicroAndLadder(msObj, dayRec) {
    const m = { ...(msObj || {}) };
    const d = dayRec || {};

    const maxBoardVal = hasVal(m.max_board) ? m.max_board : d.max_limit_up_boards;
    const ladderVal = (Array.isArray(m.ladder) && m.ladder.length)
      ? m.ladder
      : (Array.isArray(d.limit_up_ladder) ? d.limit_up_ladder : []);

    const nonStLu = hasVal(m.non_st_lu) ? m.non_st_lu : d.lu;
    const nonStLd = hasVal(m.non_st_ld) ? m.non_st_ld : d.ld;
    const sealRate = hasVal(m.seal_rate_pct) ? m.seal_rate_pct : d.seal_rate_pct;
    const amountYi = hasVal(m.total_amount_yi) ? m.total_amount_yi : d.turnover_yi;
    const zbCount = hasVal(m.zb_count) ? m.zb_count : d.broken_limit_count;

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

    window.__renderLimitUpLadder({
      ...m,
      max_board: maxBoardVal,
      ladder: ladderVal
    });
  }

  function renderTopPanels(snap, review, isHistorical) {
    const viewDate = window.APP_STATE.viewingDate;
    const activeData = review || snap || {};
    const targetDate = isHistorical ? viewDate : (activeData.date || "");
    const dayRec = findDayRecord(targetDate, snap, review);
    const indices = (snap && snap.indices) || {};

    ["sh000001", "sz399001", "sh000852"].forEach((sym) => {
      const el = document.getElementById(`idx-${sym}`);
      const item = indices[sym];
      if (!el || !item || !hasVal(item.price)) return;
      const chg = Number(item.chg_pct || 0);
      el.className = `idx-val ${chg >= 0 ? "pos" : "neg"}`;
      el.textContent = `${Number(item.price).toFixed(2)} ${fmtPct(chg, 2)}`;
    });

    window.__renderStyleSpread(indices);

    const displayDate = targetDate || (dayRec && dayRec.date) || "--";
    const tagStr = (dayRec && dayRec.tag)
      || (activeData.micro_sentiment && activeData.micro_sentiment.regime_tag)
      || "";

    const rDate = document.getElementById("regimeDateChip");
    const mDate = document.getElementById("microDateChip");
    const fDate = document.getElementById("breadthFooterDate");
    const rMain = document.getElementById("regimeMain");

    if (isHistorical) {
      if (rDate) rDate.textContent = `历史 ${displayDate}`;
      if (mDate) mDate.textContent = `历史 ${displayDate}`;
      if (fDate) fDate.textContent = `历史快照 · ${displayDate}`;
      if (rMain) rMain.textContent = `${displayDate}${tagStr ? " · " + tagStr : ""}`;
    } else {
      const baseTag = dayRec && dayRec.date ? `情绪底座 ${dayRec.date}${tagStr ? " · " + tagStr : ""}` : "实时盘口";
      if (rDate) rDate.textContent = `${displayDate} · 实时`;
      if (mDate) mDate.textContent = dayRec && dayRec.date ? `归档 ${dayRec.date}` : `${displayDate} · 实时`;
      if (fDate) fDate.textContent = `${displayDate} · 实时轮询 10s`;
      if (rMain) rMain.textContent = baseTag;
    }

    let breadth = activeData.breadth || (snap && snap.breadth) || null;
    if ((!breadth || !hasVal(breadth.total)) && dayRec && hasVal(dayRec.up_count) && hasVal(dayRec.down_count)) {
      const upC = Number(dayRec.up_count || 0);
      const dnC = Number(dayRec.down_count || 0);
      const flC = Number(dayRec.flat_count || 0);
      breadth = {
        total: upC + dnC + flC,
        up_count: upC,
        down_count: dnC,
        flat_count: flC,
        up_ratio_pct: dayRec.up_ratio_pct,
        buckets: Array.isArray(dayRec.buckets) ? dayRec.buckets : []
      };
    } else if (isHistorical && dayRec && hasVal(dayRec.up_count)) {
      const upC = Number(dayRec.up_count || 0);
      const dnC = Number(dayRec.down_count || 0);
      const flC = Number(dayRec.flat_count || 0);
      breadth = {
        total: upC + dnC + flC,
        up_count: upC,
        down_count: dnC,
        flat_count: flC,
        up_ratio_pct: dayRec.up_ratio_pct,
        buckets: Array.isArray(dayRec.buckets) ? dayRec.buckets : []
      };
    }

    renderBreadthAndBuckets(breadth);
    const ms = activeData.micro_sentiment || (snap && snap.micro_sentiment) || {};
    renderMicroAndLadder(ms, dayRec);
  }

  function renderRecentPills(snap, review) {
    const pillsWrap = document.getElementById("recentDaysPills");
    if (!pillsWrap) return;
    const recent = getHistorySeries(snap, review);
    const activeD = window.APP_STATE.viewingDate || "";
    pillsWrap.innerHTML = recent.slice(-6).map((d) => {
      const isCur = d.date === activeD;
      const luLd = hasVal(d.lu) || hasVal(d.ld) ? ` ${d.lu ?? "--"}/${d.ld ?? "--"}` : "";
      return `<button type="button" class="day-pill ${isCur ? "active" : ""}" data-hist-date="${d.date}">${d.mmdd || d.date.slice(5)} · ${d.tag || "--"}${luLd}</button>`;
    }).join("");
    pillsWrap.querySelectorAll("[data-hist-date]").forEach((btn) => {
      btn.addEventListener("click", () => switchToHistoryDate(btn.getAttribute("data-hist-date")));
    });
  }

  function renderStrategyBenchmark() {
    const metaSub = document.getElementById("perfMetaSub");
    const chartWrap = document.getElementById("perfChartWrap");
    const legendEl = document.getElementById("perfLegend");
    const rankListEl = document.getElementById("perfRankList");
    const scopeBtn = document.getElementById("perfScopeBtn");
    if (!chartWrap || !legendEl || !rankListEl) return;

    document.querySelectorAll("#perfHorizonTabs .tab-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.horizon === perfHorizon);
    });
    if (scopeBtn) {
      scopeBtn.classList.toggle("active", perfTopOnly);
      scopeBtn.textContent = perfTopOnly ? "Top 3" : "全部策略";
    }

    if (!currentPerf || !currentPerf.horizons || !currentPerf.horizons[perfHorizon]) {
      if (metaSub) metaSub.textContent = "等待生成 stock/strategy_perf.json";
      chartWrap.innerHTML = `<div class="perf-empty">暂无策略强弱统计文件，运行一次盘后流水线即可自动生成。</div>`;
      legendEl.innerHTML = "";
      rankListEl.innerHTML = "";
      renderTrackSpreadChart(null);
      return;
    }

    const winDays = currentPerf.rolling_window_days || 60;
    const snapCnt = currentPerf.snapshot_count || 0;
    const dr = currentPerf.date_range || {};
    const hData = currentPerf.horizons[perfHorizon];
    const leaderboard = Array.isArray(hData.leaderboard) ? hData.leaderboard : [];
    const seriesMap = hData.series || {};

    if (metaSub) {
      const rangeStr = dr.start && dr.end ? `${dr.start} ~ ${dr.end}` : "累计归档中";
      metaSub.textContent = `近${winDays}交易日滚动 · 已归档 ${snapCnt} 期 (${rangeStr}) · 窗口 ${perfHorizon}`;
    }

    const topNames = leaderboard.slice(0, 3).map((x) => x.strategy);
    let visibleNames = perfTopOnly ? [...topNames] : leaderboard.map((x) => x.strategy);
    if (activeStrategy !== "ALL" && !visibleNames.includes(activeStrategy)) {
      visibleNames.push(activeStrategy);
    }

    const allDatesSet = new Set();
    visibleNames.forEach((sName) => {
      const pts = Array.isArray(seriesMap[sName]) ? seriesMap[sName] : [];
      pts.forEach((p) => { if (p && p.date) allDatesSet.add(p.date); });
    });
    const allDates = Array.from(allDatesSet).sort();

    if (allDates.length === 0) {
      const needMore = perfHorizon === "T+1" ? 2 : perfHorizon === "T+5" ? 6 : 11;
      chartWrap.innerHTML = `
        <div class="perf-empty">
          当前已归档 <b>${snapCnt}</b> 个交易日快照，<b>${perfHorizon}</b> 窗口需累计至少 <b>${needMore}</b> 个交易日才会产生首笔到期样本。<br/>
          下个交易日收盘自动归档后，此处将实时绘制各策略累计收益与超额走势曲线。
        </div>
      `;
    } else {
      const W = 540;
      const H = 148;
      const padL = 40;
      const padR = 14;
      const padT = 14;
      const padB = 22;
      const plotW = W - padL - padR;
      const plotH = H - padT - padB;

      const useExcess = visibleNames.some((sName) =>
        (seriesMap[sName] || []).some((p) => p.cum_excess_pct !== null && p.cum_excess_pct !== undefined)
      );

      let minY = 0;
      let maxY = 0;
      const parsedLines = visibleNames.map((sName, idx) => {
        const pts = Array.isArray(seriesMap[sName]) ? seriesMap[sName] : [];
        const byDate = new Map(pts.map((p) => [p.date, p]));
        const coords = [];
        allDates.forEach((dStr, dIdx) => {
          const p = byDate.get(dStr);
          if (!p) return;
          const rawVal = useExcess && p.cum_excess_pct !== null && p.cum_excess_pct !== undefined
            ? Number(p.cum_excess_pct)
            : Number(p.cum_return_pct ?? 0);
          if (Number.isFinite(rawVal)) {
            minY = Math.min(minY, rawVal);
            maxY = Math.max(maxY, rawVal);
            coords.push({ dIdx, date: dStr, val: rawVal, point: p });
          }
        });
        return {
          strategy: sName,
          color: getStrategyColor(sName, idx),
          coords
        };
      });

      const spanY = Math.max(1.0, maxY - minY);
      minY -= spanY * 0.12;
      maxY += spanY * 0.12;

      const xOf = (dIdx) => {
        if (allDates.length === 1) return padL + plotW / 2;
        return padL + (dIdx / (allDates.length - 1)) * plotW;
      };
      const yOf = (val) => padT + ((maxY - val) / (maxY - minY)) * plotH;

      const gridSvg = [maxY, 0, minY].map((yv) => {
        const yy = yOf(yv);
        const isZero = Math.abs(yv) < 1e-6;
        return `
          <line x1="${padL}" y1="${yy.toFixed(1)}" x2="${W - padR}" y2="${yy.toFixed(1)}"
                stroke="${isZero ? "rgba(148,163,184,0.34)" : "rgba(148,163,184,0.10)"}"
                stroke-dasharray="${isZero ? "3,3" : "2,4"}" stroke-width="1" />
          <text x="${padL - 5}" y="${(yy + 3).toFixed(1)}" text-anchor="end" fill="#64748b" font-size="9.5" font-family="ui-monospace,monospace">
            ${yv >= 0 ? "+" : ""}${yv.toFixed(1)}%
          </text>
        `;
      }).join("");

      const xLabelsSvg = (() => {
        const idxs = allDates.length === 1 ? [0] : [0, Math.floor((allDates.length - 1) / 2), allDates.length - 1];
        const uniq = Array.from(new Set(idxs));
        return uniq.map((i) => `
          <text x="${xOf(i).toFixed(1)}" y="${H - 5}" text-anchor="middle" fill="#64748b" font-size="9.5" font-family="ui-monospace,monospace">
            ${allDates[i].slice(5)}
          </text>
        `).join("");
      })();

      const linesSvg = parsedLines.map((line) => {
        if (!line.coords.length) return "";
        const isLocked = activeStrategy !== "ALL";
        const isHighlighted = !isLocked || activeStrategy === line.strategy;
        const opacity = isHighlighted ? 1 : 0.22;
        const strokeW = activeStrategy === line.strategy ? 2.6 : 1.9;
        const pathD = line.coords
          .map((c, idx) => `${idx === 0 ? "M" : "L"}${xOf(c.dIdx).toFixed(1)},${yOf(c.val).toFixed(1)}`)
          .join(" ");
        const dots = line.coords.map((c) => `
          <circle cx="${xOf(c.dIdx).toFixed(1)}" cy="${yOf(c.val).toFixed(1)}" r="${activeStrategy === line.strategy ? 3.4 : 2.5}"
                  fill="${line.color}" opacity="${opacity}">
            <title>${escapeHtml(line.strategy)} · ${c.date}：单日均值 ${fmtPct(c.point.avg_return_pct, 2)}，累计${useExcess ? "超额" : "收益"} ${fmtPct(c.val, 2)}（样本 ${c.point.sample_count} 只）</title>
          </circle>
        `).join("");
        return `
          <g style="transition:opacity 0.2s ease">
            <path d="${pathD}" fill="none" stroke="${line.color}" stroke-width="${strokeW}" stroke-linecap="round" stroke-linejoin="round" opacity="${opacity}" />
            ${dots}
          </g>
        `;
      }).join("");

      chartWrap.innerHTML = `
        <svg viewBox="0 0 ${W} ${H}" class="perf-svg" role="img" aria-label="近60日多策略收益走势图">
          ${gridSvg}
          ${xLabelsSvg}
          ${linesSvg}
        </svg>
        <div class="perf-chart-caption">口径：${useExcess ? "累计跑赢基准超额收益 (%)" : "累计单期平均收益 (%)"} · 悬停节点看单日明细</div>
      `;
    }

    legendEl.innerHTML = visibleNames.map((sName, idx) => {
      const color = getStrategyColor(sName, idx);
      const isAct = activeStrategy === sName;
      return `
        <button type="button" class="perf-legend-item ${isAct ? "active" : ""}" onclick="window.__filterGuanlanPool('${escapeHtml(sName)}')">
          <span class="perf-dot" style="background:${color}"></span>
          <span>${escapeHtml(sName)}</span>
        </button>
      `;
    }).join("");

    rankListEl.innerHTML = leaderboard.map((row, idx) => {
      const sName = row.strategy;
      const color = getStrategyColor(sName, idx);
      const n = Number(row.evaluated_samples || 0);
      const hasSamples = n > 0;
      const primaryPct = row.excess_return_pct !== null && row.excess_return_pct !== undefined
        ? Number(row.excess_return_pct)
        : (row.avg_return_pct !== null && row.avg_return_pct !== undefined ? Number(row.avg_return_pct) : null);
      const metricLabel = row.excess_return_pct !== null && row.excess_return_pct !== undefined ? "超额" : "均幅";
      const valCls = primaryPct === null ? "" : primaryPct >= 0 ? "pos" : "neg";
      const isAct = activeStrategy === sName;

      const detailText = hasSamples
        ? `胜率 ${fmtNum(row.win_rate_pct, 1)}% · 盈亏比 ${row.payoff_ratio ?? "--"} · 样本 ${n}笔`
        : `本期命中 ${row.latest_hits ?? 0} 只 · 待到期验证`;

      const rightText = hasSamples
        ? `${metricLabel} ${fmtPct(primaryPct, 2)}`
        : "待验证";

      return `
        <div class="perf-rank-row ${isAct ? "active" : ""}" onclick="window.__filterGuanlanPool('${escapeHtml(sName)}')" title="点击锁定该策略并过滤下方精选池">
          <div class="perf-rank-left">
            <span class="perf-rank-no">${row.rank ?? "-"}</span>
            <span class="perf-dot" style="background:${color}"></span>
            <span class="perf-rank-name">${escapeHtml(sName)}</span>
          </div>
          <div class="perf-rank-mid">${detailText}</div>
          <div class="perf-rank-right mono ${valCls}">${rightText}</div>
        </div>
      `;
    }).join("");

    renderTrackSpreadChart(hData);
  }

  function renderTrackSpreadChart(hData) {
    const subEl = document.getElementById("trackSpreadSub");
    const wrapEl = document.getElementById("trackSpreadChartWrap");
    const listEl = document.getElementById("trackSpreadSummaryList");
    if (!wrapEl || !listEl) return;

    document.querySelectorAll("#trackModeTabs .tab-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tmode === trackSpreadMode);
    });

    if (!hData) {
      if (subEl) subEl.textContent = "等待生成 strategy_perf.json 统计序列";
      wrapEl.innerHTML = `<div class="perf-empty">暂无分赛道扩展均值与超额收益序列。</div>`;
      listEl.innerHTML = "";
      return;
    }

    const leaderboard = Array.isArray(hData.leaderboard) ? hData.leaderboard : [];
    const seriesMap = hData.series || {};
    const topNames = leaderboard.slice(0, 3).map((x) => x.strategy);
    let visibleNames = perfTopOnly ? [...topNames] : leaderboard.map((x) => x.strategy);
    if (activeStrategy !== "ALL" && !visibleNames.includes(activeStrategy)) {
      visibleNames.push(activeStrategy);
    }

    const modeLabel = trackSpreadMode === "excess" ? "相对基准超额收益 (%)" : "扩展期单期/累计均幅 (%)";
    if (subEl) {
      subEl.textContent = `${perfHorizon} 窗口 · ${modeLabel} · 点击策略可联动高亮`;
    }

    const allDatesSet = new Set();
    visibleNames.forEach((sName) => {
      (seriesMap[sName] || []).forEach((p) => { if (p && p.date) allDatesSet.add(p.date); });
    });
    const allDates = Array.from(allDatesSet).sort();

    if (allDates.length === 0) {
      wrapEl.innerHTML = `<div class="perf-empty"><b>${perfHorizon}</b> 窗口尚无到期样本，累计满周期后自动绘制各赛道均值与超额走势。</div>`;
    } else {
      const W = 460;
      const H = 136;
      const padL = 38;
      const padR = 12;
      const padT = 12;
      const padB = 20;
      const plotW = W - padL - padR;
      const plotH = H - padT - padB;

      let minY = 0;
      let maxY = 0;
      const lines = visibleNames.map((sName, idx) => {
        const pts = Array.isArray(seriesMap[sName]) ? seriesMap[sName] : [];
        const byDate = new Map(pts.map((p) => [p.date, p]));
        const coords = [];
        allDates.forEach((dStr, dIdx) => {
          const p = byDate.get(dStr);
          if (!p) return;
          const v = trackSpreadMode === "excess"
            ? Number(p.cum_excess_pct ?? p.excess_pct ?? p.avg_return_pct ?? 0)
            : Number(p.cum_return_pct ?? p.avg_return_pct ?? 0);
          if (Number.isFinite(v)) {
            minY = Math.min(minY, v);
            maxY = Math.max(maxY, v);
            coords.push({ dIdx, date: dStr, val: v, point: p });
          }
        });
        return { strategy: sName, color: getStrategyColor(sName, idx), coords };
      });

      const spanY = Math.max(1.0, maxY - minY);
      minY -= spanY * 0.14;
      maxY += spanY * 0.14;

      const xOf = (dIdx) => allDates.length === 1 ? padL + plotW / 2 : padL + (dIdx / (allDates.length - 1)) * plotW;
      const yOf = (val) => padT + ((maxY - val) / (maxY - minY)) * plotH;

      const gridSvg = [maxY, 0, minY].map((yv) => {
        const yy = yOf(yv);
        const isZero = Math.abs(yv) < 1e-6;
        return `
          <line x1="${padL}" y1="${yy.toFixed(1)}" x2="${W - padR}" y2="${yy.toFixed(1)}"
                stroke="${isZero ? "rgba(148,163,184,0.34)" : "rgba(148,163,184,0.10)"}"
                stroke-dasharray="${isZero ? "3,3" : "2,4"}" stroke-width="1" />
          <text x="${padL - 5}" y="${(yy + 3).toFixed(1)}" text-anchor="end" fill="#64748b" font-size="9" font-family="ui-monospace,monospace">
            ${yv >= 0 ? "+" : ""}${yv.toFixed(1)}%
          </text>
        `;
      }).join("");

      const xLabelsSvg = (() => {
        const idxs = allDates.length === 1 ? [0] : [0, Math.floor((allDates.length - 1) / 2), allDates.length - 1];
        return Array.from(new Set(idxs)).map((i) => `
          <text x="${xOf(i).toFixed(1)}" y="${H - 4}" text-anchor="middle" fill="#64748b" font-size="9" font-family="ui-monospace,monospace">
            ${allDates[i].slice(5)}
          </text>
        `).join("");
      })();

      const linesSvg = lines.map((line) => {
        if (!line.coords.length) return "";
        const isLocked = activeStrategy !== "ALL";
        const opacity = !isLocked || activeStrategy === line.strategy ? 1 : 0.22;
        const strokeW = activeStrategy === line.strategy ? 2.5 : 1.85;
        const pathD = line.coords
          .map((c, idx) => `${idx === 0 ? "M" : "L"}${xOf(c.dIdx).toFixed(1)},${yOf(c.val).toFixed(1)}`)
          .join(" ");
        const dots = line.coords.map((c) => `
          <circle cx="${xOf(c.dIdx).toFixed(1)}" cy="${yOf(c.val).toFixed(1)}" r="2.5" fill="${line.color}" opacity="${opacity}">
            <title>${escapeHtml(line.strategy)} · ${c.date}：${modeLabel} ${fmtPct(c.val, 2)}（单日均幅 ${fmtPct(c.point.avg_return_pct, 2)}）</title>
          </circle>
        `).join("");
        return `<g><path d="${pathD}" fill="none" stroke="${line.color}" stroke-width="${strokeW}" stroke-linecap="round" stroke-linejoin="round" opacity="${opacity}" />${dots}</g>`;
      }).join("");

      wrapEl.innerHTML = `
        <svg viewBox="0 0 ${W} ${H}" class="perf-svg" role="img" aria-label="分赛道扩展均值超额走势图">
          ${gridSvg}
          ${xLabelsSvg}
          ${linesSvg}
        </svg>
        <div class="perf-chart-caption">当前指标：${modeLabel} · 与左侧强弱榜联动</div>
      `;
    }

    listEl.innerHTML = leaderboard.slice(0, 6).map((row, idx) => {
      const sName = row.strategy;
      const color = getStrategyColor(sName, idx);
      const avgVal = row.avg_return_pct !== null && row.avg_return_pct !== undefined ? Number(row.avg_return_pct) : null;
      const exVal = row.excess_return_pct !== null && row.excess_return_pct !== undefined ? Number(row.excess_return_pct) : null;
      const showVal = trackSpreadMode === "excess" ? exVal : avgVal;
      const valCls = showVal === null ? "" : showVal >= 0 ? "pos" : "neg";
      const isAct = activeStrategy === sName;
      return `
        <div class="perf-rank-row ${isAct ? "active" : ""}" onclick="window.__filterGuanlanPool('${escapeHtml(sName)}')">
          <div class="perf-rank-left">
            <span class="perf-dot" style="background:${color}"></span>
            <span class="perf-rank-name">${escapeHtml(sName)}</span>
          </div>
          <div class="perf-rank-mid">均值 ${avgVal !== null ? fmtPct(avgVal, 2) : "--"} · 超额 ${exVal !== null ? fmtPct(exVal, 2) : "--"}</div>
          <div class="perf-rank-right mono ${valCls}">${showVal !== null ? fmtPct(showVal, 2) : "--"}</div>
        </div>
      `;
    }).join("");
  }

  function buildMiniKlineSvg(bars) {
    if (!Array.isArray(bars) || bars.length < 2) {
      return `<div class="radar-kline-empty">暂无20日K线序列</div>`;
    }
    const W = 230;
    const H = 68;
    const padX = 6;
    const padY = 6;
    const plotW = W - padX * 2;
    const plotH = H - padY * 2;

    let minP = Infinity;
    let maxP = -Infinity;
    bars.forEach((b) => {
      minP = Math.min(minP, Number(b.l));
      maxP = Math.max(maxP, Number(b.h));
    });
    if (!Number.isFinite(minP) || !Number.isFinite(maxP) || maxP <= minP) {
      minP *= 0.98;
      maxP *= 1.02;
    }
    const span = Math.max(1e-4, maxP - minP);
    const yOf = (p) => padY + ((maxP - p) / span) * plotH;
    const stepW = plotW / bars.length;
    const bodyW = Math.max(3, Math.min(7, stepW * 0.62));

    const maPoints = [];
    bars.forEach((b, idx) => {
      const start = Math.max(0, idx - 4);
      const slice = bars.slice(start, idx + 1);
      const avg = slice.reduce((acc, cur) => acc + Number(cur.c), 0) / slice.length;
      const cx = padX + (idx + 0.5) * stepW;
      maPoints.push(`${idx === 0 ? "M" : "L"}${cx.toFixed(1)},${yOf(avg).toFixed(1)}`);
    });

    const candlesSvg = bars.map((b, idx) => {
      const o = Number(b.o);
      const c = Number(b.c);
      const h = Number(b.h);
      const l = Number(b.l);
      const isUp = c >= o;
      const color = isUp ? "#f43f5e" : "#10b981";
      const cx = padX + (idx + 0.5) * stepW;
      const yHigh = yOf(h);
      const yLow = yOf(l);
      const yTop = yOf(Math.max(o, c));
      const yBot = yOf(Math.min(o, c));
      const rectH = Math.max(1.5, yBot - yTop);
      return `
        <line x1="${cx.toFixed(1)}" y1="${yHigh.toFixed(1)}" x2="${cx.toFixed(1)}" y2="${yLow.toFixed(1)}" stroke="${color}" stroke-width="1" />
        <rect x="${(cx - bodyW / 2).toFixed(1)}" y="${yTop.toFixed(1)}" width="${bodyW.toFixed(1)}" height="${rectH.toFixed(1)}" fill="${color}" rx="0.6" />
      `;
    }).join("");

    return `
      <svg viewBox="0 0 ${W} ${H}" class="radar-svg" role="img" aria-label="20日迷你K线">
        <line x1="${padX}" y1="${(H / 2).toFixed(1)}" x2="${W - padX}" y2="${(H / 2).toFixed(1)}" stroke="rgba(148,163,184,0.1)" stroke-dasharray="2,3" />
        ${candlesSvg}
        <path d="${maPoints.join(" ")}" fill="none" stroke="#38bdf8" stroke-width="1.15" opacity="0.85" />
      </svg>
    `;
  }

  function renderPatternRadar() {
    const metaEl = document.getElementById("radarMetaSub");
    const tabsEl = document.getElementById("radarPatternTabs");
    const gridEl = document.getElementById("radarCardsGrid");
    if (!tabsEl || !gridEl) return;

    if (!currentRadar || !Array.isArray(currentRadar.items)) {
      if (metaEl) metaEl.textContent = "等待生成 stock/pattern_radar.json（运行一次工作流即可自动扫描）";
      tabsEl.innerHTML = "";
      gridEl.innerHTML = `<div class="perf-empty" style="grid-column:1/-1">暂无图像形态雷达快照，执行一次盘后/盘前流水线即可自动识别箱体突破、双底突破、20日线缩量回踩、单阳不破与红三兵。</div>`;
      return;
    }

    const items = currentRadar.items;
    const tabsData = Array.isArray(currentRadar.pattern_tabs) ? currentRadar.pattern_tabs : [];
    const scanned = currentRadar.scanned_count ?? items.length;
    const matched = currentRadar.matched_count ?? items.length;

    if (metaEl) {
      metaEl.textContent = `快照 ${currentRadar.snapshot_date || "--"} · 扫描 ${scanned} 只 · 形态命中 ${matched} 只 · 蓝线为5日均线`;
    }

    const allTabs = [
      { key: "ALL", name: "全部形态", count: items.length },
      ...tabsData,
      { key: "trend_align", name: "多头排列蓄势", count: items.filter((x) => (x.patterns || []).some((p) => p.key === "trend_align")).length }
    ];

    tabsEl.innerHTML = allTabs
      .filter((t) => t.key === "ALL" || t.count > 0 || ["box_breakout", "double_bottom", "ma20_pullback", "single_yang_hold", "three_white_soldiers"].includes(t.key))
      .map((t) => `
        <button type="button" class="tab-btn ${activePattern === t.key ? "active" : ""}" onclick="window.__filterGuanlanPattern('${escapeHtml(t.key)}')">
          ${escapeHtml(t.name)} <span class="mono" style="opacity:0.78">(${t.count})</span>
        </button>
      `).join("");

    const filtered = activePattern === "ALL"
      ? items
      : items.filter((it) => Array.isArray(it.patterns) && it.patterns.some((p) => p.key === activePattern));

    if (!filtered.length) {
      gridEl.innerHTML = `<div class="perf-empty" style="grid-column:1/-1">当前过滤条件下暂无命中标的，可切换其他形态标签查看。</div>`;
      return;
    }

    gridEl.innerHTML = filtered.slice(0, 8).map((it) => {
      const code = escapeHtml(it.code);
      const name = escapeHtml(it.name || it.code);
      const chg = Number(it.day_chg_pct || 0);
      const chgCls = chg >= 0 ? "pos" : "neg";
      const chipPct = Math.max(0, Math.min(100, Number(it.overhead_chip_pct ?? 0)));
      const chipCls = chipPct <= 20 ? "light" : chipPct <= 45 ? "mid" : "heavy";
      const chipLabel = chipPct <= 20 ? "上方轻抛压" : chipPct <= 45 ? "上方抛压适中" : "上方套牢偏重";
      const tagsHtml = (it.patterns || [])
        .map((p) => `<span class="radar-tag">${escapeHtml(p.name)}</span>`)
        .join("");

      return `
        <div class="radar-card" onclick="window.__openGuanlanChart('${code}', '${name}')">
          <div class="radar-card-head">
            <div>
              <span class="stock-link">${name}</span>
              <span class="stock-code">${code}</span>
            </div>
            <div class="mono ${chgCls}" style="font-weight:700;font-size:12px">
              ${fmtNum(it.close, 2)} (${fmtPct(chg, 2)})
            </div>
          </div>

          <div class="radar-tags-row">
            ${tagsHtml || `<span class="badge">${escapeHtml(it.strategy || "--")}</span>`}
            ${hasVal(it.q_score) ? `<span class="radar-score mono">${Number(it.q_score).toFixed(1)}分</span>` : ""}
          </div>

          <div class="radar-kline-box">
            ${buildMiniKlineSvg(it.mini_kline_20d)}
          </div>

          <div class="radar-chip-meter">
            <div class="radar-chip-head">
              <span>上方套牢筹码：<b>${chipPct.toFixed(1)}%</b></span>
              <span class="radar-chip-state ${chipCls}">${chipLabel}</span>
            </div>
            <div class="radar-chip-track">
              <div class="radar-chip-fill ${chipCls}" style="width:${chipPct.toFixed(1)}%"></div>
            </div>
          </div>
        </div>
      `;
    }).join("");
  }

  window.__filterGuanlanPattern = function (patternKey) {
    activePattern = activePattern === patternKey && patternKey !== "ALL" ? "ALL" : patternKey;
    renderPatternRadar();
  };

  function renderSecondLayer(snap, review, items) {
    const dateVal = (review && review.date) || (snap && snap.date) || "--";
    const sessionTag = snap && snap.report_session ? ` · ${snap.report_session}` : "";
    const chipEl = document.getElementById("snapDateChip");
    if (chipEl) chipEl.textContent = `快照 ${dateVal}${sessionTag}`;

    const winrate = review && hasVal(review.winrate_pct) ? `${Number(review.winrate_pct).toFixed(1)}%` : "--";
    const poolAvg = review && hasVal(review.pool_avg_pct) ? fmtPct(review.pool_avg_pct, 2) : "--";
    const candTotal = snap && snap.all_candidates_summary
      ? Object.values(snap.all_candidates_summary).reduce((a, b) => a + (Number(b) || 0), 0)
      : null;

    const kpiRow = document.getElementById("kpiRow");
    if (kpiRow) {
      kpiRow.innerHTML = [
        { k: "复盘胜率", v: winrate, cls: "" },
        { k: "股票池均幅", v: poolAvg, cls: review && Number(review.pool_avg_pct) >= 0 ? "pos" : "neg" },
        { k: "达标候选总数", v: candTotal !== null ? `${candTotal} 只` : "--", cls: "" },
        { k: "入选精选池", v: `${items.length} 只`, cls: "pos" }
      ].map((x) => `<div class="stat-mini"><div class="stat-mini-k">${x.k}</div><div class="stat-mini-v ${x.cls}">${x.v}</div></div>`).join("");
    }

    const judgeStrip = document.getElementById("judgeStrip");
    if (judgeStrip) {
      const summaryMap = (snap && snap.all_candidates_summary) || {};
      const names = Array.from(new Set([...Object.keys(summaryMap), ...items.map((x) => x.strategy).filter(Boolean)]));
      judgeStrip.innerHTML = names.length
        ? names.map((name) => {
            const cnt = hasVal(summaryMap[name]) ? `${summaryMap[name]}只` : "--";
            return `<button type="button" class="judge-pill ${activeStrategy === name ? "active" : ""}" onclick="window.__filterGuanlanPool('${name.replace(/'/g, "\\'")}')"><span>${name}</span><span class="weight-val">${cnt}</span></button>`;
          }).join("")
        : `<span style="color:var(--text-3)">--</span>`;
    }

    renderStrategyBenchmark();

    const weightsWrap = document.getElementById("weightsWrap");
    if (weightsWrap) {
      const weights = (snap && snap.weights) || {};
      const entries = Object.entries(weights);
      if (!entries.length) {
        weightsWrap.innerHTML = `<div style="color:var(--text-3)">暂无权重数据</div>`;
      } else {
        const maxW = Math.max(1.5, ...entries.map(([, w]) => Number(w) || 0));
        weightsWrap.innerHTML = entries.map(([k, w]) => {
          const val = Number(w) || 0;
          const pct = Math.min(100, Math.max(8, Math.round((val / maxW) * 100)));
          return `<div class="factor-row"><span class="factor-name">${FACTOR_CN[k] || k}</span><div class="factor-track"><div class="factor-fill" style="width:${pct}%"></div></div><span class="factor-num">${val.toFixed(2)}</span></div>`;
        }).join("");
      }
    }
  }

  function renderPoolTable() {
    const names = ["ALL", ...new Set(poolRows.map((x) => x.strategy).filter(Boolean))];
    const filterBox = document.getElementById("poolFilters");
    if (filterBox) {
      filterBox.innerHTML = names.map((s) => `<button type="button" class="tab-btn ${activeStrategy === s ? "active" : ""}" onclick="window.__filterGuanlanPool('${String(s).replace(/'/g, "\\'")}')">${s === "ALL" ? "全部" : s}</button>`).join("");
    }
    const filtered = activeStrategy === "ALL"
      ? poolRows
      : poolRows.filter((r) => r.strategy === activeStrategy || (Array.isArray(r.strategies) && r.strategies.includes(activeStrategy)));
    const tbody = document.getElementById("poolTbody");
    if (!tbody) return;
    if (!filtered.length) {
      tbody.innerHTML = `<tr><td colspan="7" style="color:var(--text-3)">当前策略（${escapeHtml(activeStrategy)}）下暂无入选精选池标的</td></tr>`;
      return;
    }

    tbody.innerHTML = filtered.map((item) => {
      const code = String(item.code || "");
      const name = String(item.name || code).replace(/\s+/g, "");
      const priceVal = toNum(item.close_price) ?? toNum(item.last_price) ?? toNum(item.price);
      const stopVal = toNum(item.stop_price);
      const stopPct = priceVal && stopVal ? (((stopVal - priceVal) / priceVal) * 100).toFixed(1) + "%" : "--";
      const resCount = Array.isArray(item.strategies) ? item.strategies.length : 1;

      let rawBrief = "";
      if (item.analysis && item.analysis.includes("【实测盘口】")) {
        rawBrief = item.analysis.split("【实测盘口】")[1].trim();
      } else if (item.factor_scores) {
        rawBrief = `承接 ${item.factor_scores.intraday_hold ?? "--"} · 均线 ${item.factor_scores.ma_trend ?? "--"}`;
      }
      const brief = rawBrief.replace(/^现价[\d.]+\([+-]?[\d.]+%\)\s*\/\s*/, "") || "--";

      let chgRaw = toNum(item.change_pct) ?? toNum(item.cum_ret_pct);
      if (chgRaw === null || Math.abs(chgRaw) < 0.0001) {
        const m = rawBrief.match(/\(([+-]?[\d.]+)%\)/);
        if (m) chgRaw = Number(m[1]);
      }

      let statusHtml = `<span class="badge">入选</span>`;
      if (item.action) {
        statusHtml = `<span class="badge ${String(item.action).includes("止损") ? "badge-stop" : "badge-hold"}">${item.action}</span>`;
      } else if (resCount > 1) {
        statusHtml = `<span class="badge badge-hold">${resCount}策略共振</span>`;
      }

      const cls = chgRaw === null ? "" : chgRaw >= 0 ? "pos" : "neg";
      return `
        <tr onclick="window.__openGuanlanChart('${code}', '${name.replace(/'/g, "\\'")}')">
          <td><span class="stock-link">${name}</span><span class="stock-code">${code}</span></td>
          <td style="color:var(--text-2)">${item.strategy || "--"} <span class="badge" style="margin-left:4px">${resCount}维</span></td>
          <td class="mono">${hasVal(item.q_score) ? Number(item.q_score).toFixed(1) : "--"}</td>
          <td class="mono ${cls}">${fmtNum(priceVal, 2)} (${chgRaw === null ? "--" : fmtPct(chgRaw, 2)})</td>
          <td class="mono" style="color:var(--text-2)">${fmtNum(stopVal, 2)} <span style="color:var(--text-3);font-size:11px">(${stopPct})</span></td>
          <td style="color:var(--text-2);font-size:12px">${brief}</td>
          <td>${statusHtml}</td>
        </tr>
      `;
    }).join("");
  }

  function renderReviewCenter(snap, review) {
    const box = document.getElementById("reviewOverviewPane");
    const ledgerBox = document.getElementById("ledgerPanelWrap");
    const curvePane = document.getElementById("reviewCurvePane");
    if (!box) return;

    const rDate = (review && review.date) || (snap && snap.date) || "--";
    const rTime = (review && review.updated_at) || (snap && snap.snapshot_at) || "--";
    const dayRec = findDayRecord(rDate, snap, review) || {};
    const ms = (review && review.micro_sentiment) || (snap && snap.micro_sentiment) || {};
    const winrate = review && hasVal(review.winrate_pct) ? `${Number(review.winrate_pct).toFixed(1)}%` : "--";
    const poolAvg = review && hasVal(review.pool_avg_pct) ? fmtPct(review.pool_avg_pct, 2) : "--";

    const tagVal = ms.regime_tag || dayRec.tag || "--";
    const luVal = ms.non_st_lu ?? dayRec.lu ?? "--";
    const ldVal = ms.non_st_ld ?? dayRec.ld ?? "--";
    const maxB = ms.max_board ?? dayRec.max_limit_up_boards ?? "--";

    box.innerHTML = `
      <div class="review-pane">
        <div class="review-pane-title">01 · 盘面与情绪归档 (${rDate})</div>
        <div style="color:var(--text);margin-bottom:4px">情绪：<b>${tagVal}</b> · 涨跌停 ${luVal} / ${ldVal}</div>
        <div>最高连板 ${maxB} 板 · 上涨占比 ${dayRec.up_ratio_pct ?? "--"}%</div>
      </div>
      <div class="review-pane">
        <div class="review-pane-title">02 · 策略池收盘表现</div>
        <div style="color:var(--text);margin-bottom:4px">复盘胜率：<b>${winrate}</b> · 池均涨跌：<b>${poolAvg}</b></div>
        <div>跟踪标的：${poolRows.length} 只（归档时间 ${rTime}）</div>
      </div>
      <div class="review-pane">
        <div class="review-pane-title">03 · 策略进化与纪律日志</div>
        <div style="color:var(--text)">${(review && review.evolve_summary) || "实测口径归档完成"}</div>
      </div>
    `;

    const led = (currentLedger && currentLedger.ledger) || null;
    const brief = (currentLedger && currentLedger.tomorrow_brief) || null;
    const cal = (currentLedger && currentLedger.calendar_audit) || null;

    if (ledgerBox) {
      if (!led) {
        ledgerBox.innerHTML = `<div class="ledger-card-empty">等待生成 stock/ledger.json（2027-01-01 10万账本清零起跑 · 交易日历双联验证 · 隔日明日锦囊）</div>`;
      } else {
        const eqCls = Number(led.return_pct || 0) >= 0 ? "pos" : "neg";
        const openPos = Array.isArray(led.open_positions) ? led.open_positions : [];
        const openHtml = openPos.length
          ? openPos.map((p) => `<span class="badge badge-hold">${escapeHtml(p.name)} ${p.shares}股 @ ${fmtNum(p.entry_price, 2)} (${fmtPct(p.float_pnl_pct, 2)})</span>`).join(" ")
          : `<span style="color:var(--text-3);font-size:11.5px">当前空仓观望（单笔上限 ${fmtMoney(led.max_single_position).replace(".00", "")} 元 · 买卖摩擦各10元）</span>`;

        ledgerBox.innerHTML = `
          <div class="ledger-grid">
            <div class="ledger-box">
              <div class="ledger-box-head">
                <span class="review-pane-title" style="margin:0">10万模拟账本 · ${escapeHtml(led.phase || "沙盒试跑期")}</span>
                <span class="chip">起跑线 ${escapeHtml(led.reset_date || "2027-01-01")}</span>
              </div>
              <div class="ledger-metrics">
                <div><span>账户净值</span><b class="mono ${eqCls}">¥${fmtMoney(led.total_equity)}</b></div>
                <div><span>累计盈亏</span><b class="mono ${eqCls}">${fmtPct(led.return_pct, 2)}</b></div>
                <div><span>可用现金</span><b class="mono">¥${fmtMoney(led.cash)}</b></div>
                <div><span>已扣摩擦</span><b class="mono">¥${fmtMoney(led.total_friction)}</b></div>
              </div>
              <div style="margin-top:8px;display:flex;flex-wrap:wrap;gap:6px;align-items:center">
                <span style="font-size:11px;color:var(--text-3)">当前持仓：</span>${openHtml}
              </div>
            </div>

            <div class="ledger-box">
              <div class="ledger-box-head">
                <span class="review-pane-title" style="margin:0">隔日明日锦囊（基于 ${escapeHtml((brief && brief.for_after_date) || rDate)} 收盘）</span>
                <span class="chip">${escapeHtml((brief && brief.regime_tag) || tagVal)}</span>
              </div>
              <div class="brief-line"><b>仓位建议：</b>${escapeHtml((brief && brief.position_advice) || "不足高分阈值空仓")}</div>
              <div class="brief-line"><b>重点盯盘：</b>${escapeHtml((brief && brief.top_watch) || "--")} · ${escapeHtml((brief && brief.board_text) || "")}</div>
              <div class="brief-line" style="color:var(--text-3);font-size:11.5px">${escapeHtml((brief && brief.focus_advice) || "")}</div>
            </div>
          </div>
        `;
      }
    }

    if (curvePane) {
      const calHtml = cal
        ? `
          <div style="margin-bottom:8px;padding:10px 12px;border-radius:10px;background:rgba(15,23,42,0.55);border:1px solid rgba(148,163,184,0.12)">
            <div class="review-pane-title">交易日历双联验证（${cal.status === "aligned" ? "已对齐" : "待关注"}）</div>
            <div style="color:var(--text)">${escapeHtml(cal.summary || "--")}</div>
            <div style="font-size:11.5px;color:var(--text-3);margin-top:4px">
              最新行情归档：${escapeHtml(cal.latest_history_date || "--")} · 最新复盘归档：${escapeHtml(cal.latest_verif_date || "--")}
              ${Array.isArray(cal.unarchived_weekdays) && cal.unarchived_weekdays.length ? ` · 工作日待补：${cal.unarchived_weekdays.join(", ")}` : ""}
            </div>
          </div>
        `
        : "";
      curvePane.innerHTML = `
        ${calHtml}
        <div>系统按北京交易时段由外置调度准点触发：盘前/午间执行 7 维量化因子与 6 策略共振扫描；晚间收盘后先同步更新近 30 个交易日全市场涨跌分布、连板高度与连板梯队历史，再执行收盘复盘归档、近 60 日策略强弱评估、图像形态雷达扫描与 10 万模拟账本结算。</div>
      `;
    }
  }

  window.__filterGuanlanPool = function (strategyName) {
    activeStrategy = activeStrategy === strategyName && strategyName !== "ALL" ? "ALL" : strategyName;
    renderAll();
  };

  window.__openGuanlanChart = function (code, name) {
    modalCode = String(code || "").trim();
    const mask = document.getElementById("stockModalMask");
    const titleEl = document.getElementById("modalStockTitle");
    const factorsEl = document.getElementById("modalFactorsWrap");
    if (!mask || !modalCode) return;

    const item = poolRows.find((r) => String(r.code) === modalCode) || {};
    if (titleEl) {
      titleEl.textContent = `${name || item.name || modalCode} (${modalCode}) · 综合分 ${item.q_score ?? "--"}`;
    }
    updateModalChartImage();

    if (factorsEl) {
      const fs = item.factor_scores || {};
      const entries = Object.entries(fs);
      factorsEl.innerHTML = entries.length
        ? `<div style="font-size:11.5px;color:var(--text-3);margin-bottom:6px">7维实测因子得分明细</div><div class="strip-row">${entries.map(([k, v]) => `<span class="badge" style="padding:4px 9px">${FACTOR_CN[k] || k}：<b style="color:var(--text)">${v}</b></span>`).join("")}</div>`
        : `<div style="font-size:12px;color:var(--text-3)">${item.analysis || "暂无细分因子明细"}</div>`;
    }
    mask.classList.add("open");
  };

  function updateModalChartImage() {
    const wrap = document.getElementById("modalChartWrap");
    if (!wrap || !modalCode) return;
    const prefix = modalCode.startsWith(("6", "5")) ? "sh" : "sz";
    const url = `https://image.sinajs.cn/newchart/${modalPeriod}/n/${prefix}${modalCode}.gif?_=${Date.now()}`;
    wrap.innerHTML = `<img src="${url}" alt="${modalCode}" />`;
  }

  function renderAll() {
    window.APP_STATE.snapshot = currentSnap;
    window.APP_STATE.review = currentReview;

    const snapMap = new Map();
    if (currentSnap && Array.isArray(currentSnap.items)) {
      currentSnap.items.forEach((it) => snapMap.set(String(it.code), it));
    }
    const rawItems = (currentReview && Array.isArray(currentReview.items) && currentReview.items.length ? currentReview.items : null)
      || (currentSnap && Array.isArray(currentSnap.items) ? currentSnap.items : []);

    poolRows = rawItems.map((it) => {
      const base = snapMap.get(String(it.code)) || {};
      return {
        ...base,
        ...it,
        q_score: hasVal(it.q_score) ? it.q_score : base.q_score,
        factor_scores: it.factor_scores || base.factor_scores,
        analysis: it.analysis || base.analysis
      };
    });

    renderTopPanels(currentSnap, currentReview, Boolean(window.APP_STATE.viewingDate));
    renderRecentPills(currentSnap, currentReview);
    renderSecondLayer(currentSnap, currentReview, poolRows);
    renderPatternRadar();
    renderPoolTable();
    renderReviewCenter(currentSnap, currentReview);
  }

  async function switchToHistoryDate(dateStr) {
    window.APP_STATE.viewingDate = dateStr;
    const resetBtn = document.getElementById("resetLiveBtn");
    const statusText = document.getElementById("engineStatusText");
    if (resetBtn) resetBtn.classList.remove("active");
    if (statusText) statusText.textContent = `历史回放 · ${dateStr}`;

    let snapData = null;
    let revData = null;
    try { snapData = await fetchJsonSafe(`./stock/history/${dateStr}.json`); } catch (_) {}
    try { revData = await fetchJsonSafe(`./stock/verifications/${dateStr}.json`); } catch (_) {}

    if (!snapData && currentSnap && currentSnap.date === dateStr) snapData = currentSnap;
    if (!revData && currentReview && currentReview.date === dateStr) revData = currentReview;

    currentSnap = snapData || currentSnap;
    currentReview = revData || currentReview;
    renderAll();
  }

  async function switchToLiveMode() {
    window.APP_STATE.viewingDate = null;
    const resetBtn = document.getElementById("resetLiveBtn");
    const statusText = document.getElementById("engineStatusText");

    if (resetBtn) resetBtn.classList.add("active");
    if (statusText) statusText.textContent = "实时引擎";

    try { currentSnap = await fetchJsonSafe("./stock/today.json"); } catch (_) {}
    try { currentReview = await fetchJsonSafe("./stock/review.json"); } catch (_) {}
    try { currentPerf = await fetchJsonSafe("./stock/strategy_perf.json"); } catch (_) {}
    try { currentRadar = await fetchJsonSafe("./stock/pattern_radar.json"); } catch (_) {}
    try { currentLedger = await fetchJsonSafe("./stock/ledger.json"); } catch (_) {}
    try {
      const hist = await fetchJsonSafe("./stock/sentiment_history.json");
      if (Array.isArray(hist)) sentimentHistory = hist;
    } catch (_) {}

    renderAll();
    if (typeof window.__forceRealtimeRefresh === "function") {
      window.__forceRealtimeRefresh();
    }
  }

  async function init() {
    const resetBtn = document.getElementById("resetLiveBtn");
    if (resetBtn) resetBtn.addEventListener("click", switchToLiveMode);

    const closeBtn = document.getElementById("closeModalBtn");
    const mask = document.getElementById("stockModalMask");
    if (closeBtn && mask) closeBtn.addEventListener("click", () => mask.classList.remove("open"));
    if (mask) mask.addEventListener("click", (e) => { if (e.target === mask) mask.classList.remove("open"); });

    document.querySelectorAll("#modalPeriodTabs .tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#modalPeriodTabs .tab-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        modalPeriod = btn.dataset.period || "min";
        updateModalChartImage();
      });
    });

    document.querySelectorAll("#perfHorizonTabs .tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        perfHorizon = btn.dataset.horizon || "T+5";
        renderStrategyBenchmark();
      });
    });

    document.querySelectorAll("#trackModeTabs .tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        trackSpreadMode = btn.dataset.tmode || "excess";
        renderStrategyBenchmark();
      });
    });

    const scopeBtn = document.getElementById("perfScopeBtn");
    if (scopeBtn) {
      scopeBtn.addEventListener("click", () => {
        perfTopOnly = !perfTopOnly;
        renderStrategyBenchmark();
      });
    }

    document.querySelectorAll("#reviewSubTabs .tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#reviewSubTabs .tab-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        const tab = btn.dataset.rtab;
        document.getElementById("reviewOverviewPane").style.display = tab === "overview" ? "grid" : "none";
        document.getElementById("ledgerPanelWrap").style.display = tab === "overview" ? "block" : "none";
        document.getElementById("reviewCurvePane").style.display = tab === "curve" ? "block" : "none";
      });
    });

    await switchToLiveMode();

    const sel = document.getElementById("archiveSelect");
    if (!sel) return;
    const dates = [];
    const hist = getHistorySeries(currentSnap, currentReview);
    hist.forEach((d) => { if (d && d.date && !dates.includes(d.date)) dates.push(d.date); });
    const latest = (currentReview && currentReview.date) || (currentSnap && currentSnap.date);
    if (latest && !dates.includes(latest)) dates.unshift(latest);
    sel.innerHTML = dates.length
      ? dates.map((d) => `<option value="${d}">${d}</option>`).join("")
      : `<option value="">暂无归档</option>`;
    if (latest) sel.value = latest;
    sel.addEventListener("change", () => { if (sel.value) switchToHistoryDate(sel.value); });
  }

  init();
})();

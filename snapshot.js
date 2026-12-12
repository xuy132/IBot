(function () {
  window.APP_STATE = window.APP_STATE || { viewingDate: null };

  let activeStrategy = "ALL";
  let poolRows = [];
  let currentSnap = null;
  let currentReview = null;
  let sentimentHistory = [];
  let modalCode = "";
  let modalPeriod = "min";

  const FACTOR_CN = {
    chg_zone: "涨跌区间",
    amount: "成交额",
    valuation: "估值",
    ma_trend: "均线趋势",
    overnight_gap: "隔夜跳空",
    intraday_hold: "日内承接",
    vol_price: "量价配合"
  };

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

  function getHistorySeries(snap, review) {
    if (Array.isArray(sentimentHistory) && sentimentHistory.length) return sentimentHistory;
    const ms = (review && review.micro_sentiment) || (snap && snap.micro_sentiment) || {};
    return Array.isArray(ms.recent_days) ? ms.recent_days : [];
  }

  function findDayRecord(dateStr, snap, review) {
    if (!dateStr) return null;
    const list = getHistorySeries(snap, review);
    return list.find((d) => d && d.date === dateStr) || null;
  }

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

    if (typeof window.__renderLimitUpLadder === "function") {
      window.__renderLimitUpLadder({
        ...m,
        max_board: maxBoardVal,
        ladder: ladderVal
      });
    }
  }

  // 当用户点击时间胶囊或下拉归档时，双向联动左侧温度与右侧微观盘面/连板梯队
  function renderHistoricalTop(snap, review) {
    const viewDate = window.APP_STATE.viewingDate;
    const dayRec = findDayRecord(viewDate, snap, review);
    const activeData = review || snap || {};
    const dateStr = viewDate || activeData.date || "--";
    const indices = (snap && snap.indices) || {};

    ["sh000001", "sz399001", "sh000852"].forEach((sym) => {
      const el = document.getElementById(`idx-${sym}`);
      const item = indices[sym];
      if (!el || !item || !hasVal(item.price)) return;
      const chg = Number(item.chg_pct || 0);
      el.className = `idx-val ${chg >= 0 ? "pos" : "neg"}`;
      el.textContent = `${Number(item.price).toFixed(2)} ${fmtPct(chg, 2)}`;
    });

    const tagStr = (dayRec && dayRec.tag)
      || (activeData.micro_sentiment && activeData.micro_sentiment.regime_tag)
      || "";

    const rDate = document.getElementById("regimeDateChip");
    const mDate = document.getElementById("microDateChip");
    const fDate = document.getElementById("breadthFooterDate");
    if (rDate) rDate.textContent = `历史 ${dateStr}`;
    if (mDate) mDate.textContent = `历史 ${dateStr}`;
    if (fDate) fDate.textContent = `历史快照 · ${dateStr}`;

    const rMain = document.getElementById("regimeMain");
    if (rMain) rMain.textContent = `${dateStr}${tagStr ? " · " + tagStr : ""}`;

    let breadth = activeData.breadth || (snap && snap.breadth) || null;
    if (dayRec && hasVal(dayRec.up_count) && hasVal(dayRec.down_count)) {
      const upC = Number(dayRec.up_count || 0);
      const dnC = Number(dayRec.down_count || 0);
      const flC = Number(dayRec.flat_count || 0);
      const tot = upC + dnC + flC;
      breadth = {
        total: tot,
        up_count: upC,
        down_count: dnC,
        flat_count: flC,
        up_ratio_pct: dayRec.up_ratio_pct,
        buckets: Array.isArray(dayRec.buckets) ? dayRec.buckets : (breadth && breadth.buckets)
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
    const filtered = activeStrategy === "ALL" ? poolRows : poolRows.filter((r) => r.strategy === activeStrategy);
    const tbody = document.getElementById("poolTbody");
    if (!tbody) return;
    if (!filtered.length) {
      tbody.innerHTML = `<tr><td colspan="7" style="color:var(--text-3)">当前筛选下暂无标的</td></tr>`;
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
    if (!box) return;
    const rDate = (review && review.date) || (snap && snap.date) || "--";
    const rTime = (review && review.updated_at) || (snap && snap.snapshot_at) || "--";
    const ms = (review && review.micro_sentiment) || (snap && snap.micro_sentiment) || {};
    const winrate = review && hasVal(review.winrate_pct) ? `${Number(review.winrate_pct).toFixed(1)}%` : "--";
    const poolAvg = review && hasVal(review.pool_avg_pct) ? fmtPct(review.pool_avg_pct, 2) : "--";

    box.innerHTML = `
      <div class="review-pane">
        <div class="review-pane-title">01 · 盘面与情绪归档 (${rDate})</div>
        <div style="color:var(--text);margin-bottom:4px">情绪：<b>${ms.regime_tag || "--"}</b> · 涨跌停 ${ms.non_st_lu ?? "--"} / ${ms.non_st_ld ?? "--"}</div>
        <div>封板率 ${ms.seal_rate_pct ?? "--"}% · 两市成交 ${ms.total_amount_yi ?? "--"} 亿</div>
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

    if (window.APP_STATE.viewingDate) {
      renderHistoricalTop(currentSnap, currentReview);
    } else {
      const activeMs = (currentReview && currentReview.micro_sentiment) || (currentSnap && currentSnap.micro_sentiment) || {};
      const activeDate = (currentReview && currentReview.date) || (currentSnap && currentSnap.date) || "";
      const dayRec = findDayRecord(activeDate, currentSnap, currentReview);
      renderMicroAndLadder(activeMs, dayRec);
    }

    renderRecentPills(currentSnap, currentReview);
    renderSecondLayer(currentSnap, currentReview, poolRows);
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
    const rDate = document.getElementById("regimeDateChip");
    const mDate = document.getElementById("microDateChip");
    const fDate = document.getElementById("breadthFooterDate");

    if (resetBtn) resetBtn.classList.add("active");
    if (statusText) statusText.textContent = "实时引擎";
    if (rDate) rDate.textContent = "实时";
    if (mDate) mDate.textContent = "实时";
    if (fDate) fDate.textContent = "实时模式";

    try { currentSnap = await fetchJsonSafe("./stock/today.json"); } catch (_) {}
    try { currentReview = await fetchJsonSafe("./stock/review.json"); } catch (_) {}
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

    document.querySelectorAll("#reviewSubTabs .tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#reviewSubTabs .tab-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        const tab = btn.dataset.rtab;
        document.getElementById("reviewOverviewPane").style.display = tab === "overview" ? "grid" : "none";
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

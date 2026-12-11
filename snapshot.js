(function () {
  window.APP_STATE = window.APP_STATE || {};
  let activeStrategy = "ALL";
  let poolRows = [];
  let currentSnap = null;
  let currentReview = null;

  let curveHorizon = "T+5";
  let lockedSeriesKey = null;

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

  function fmtPct(v, digits = 2) {
    if (!hasVal(v)) return "--";
    const num = Number(v);
    if (Number.isNaN(num)) return String(v);
    const sign = num > 0 ? "+" : "";
    return `${sign}${num.toFixed(digits)}%`;
  }

  function fmtNum(v, digits = 2) {
    if (!hasVal(v)) return "--";
    const num = Number(v);
    if (Number.isNaN(num)) return String(v);
    return num.toFixed(digits);
  }

  function extractCurveData(snap, review) {
    const rawCurve =
      (snap && (snap.excess_curves || snap.track_curves || snap.curves)) ||
      (review && (review.excess_curves || review.track_curves || review.curves)) ||
      null;

    if (!rawCurve || typeof rawCurve !== "object") {
      return { dates: [], series: [] };
    }

    const dates = Array.isArray(rawCurve.dates) ? rawCurve.dates : [];
    const rawSeries = Array.isArray(rawCurve.series) ? rawCurve.series : [];
    const palette = ["#38bdf8", "#a78bfa", "#fbbf24", "#34d399", "#fb7185", "#22d3ee"];

    const series = rawSeries
      .filter((s) => s && typeof s === "object")
      .map((s, idx) => {
        const valsByH = s.vals && typeof s.vals === "object" ? s.vals : {};
        const arr = Array.isArray(valsByH[curveHorizon])
          ? valsByH[curveHorizon].map((x) => (hasVal(x) ? Number(x) : null))
          : [];
        return {
          key: String(s.key || s.name || `series_${idx}`),
          label: String(s.label || s.name || s.key || `赛道 ${idx + 1}`),
          track: s.track === "ai" ? "ai" : "rule",
          color: s.color || palette[idx % palette.length],
          vals: arr
        };
      })
      .filter((s) => s.vals.length > 0);

    return { dates, series };
  }

  function renderCurve() {
    const stage = document.getElementById("curveStage");
    const legend = document.getElementById("curveLegend");
    const hud = document.getElementById("curveHud");
    if (!stage || !legend) return;

    const { dates, series } = extractCurveData(currentSnap, currentReview);
    if (!series.length || !dates.length) {
      stage.innerHTML = `<div style="height:100%;display:flex;align-items:center;justify-content:center;color:var(--text-3);font-family:var(--mono);font-size:12px">当前快照未包含分赛道超额走势曲线数据</div>`;
      legend.innerHTML = "";
      if (hud) hud.textContent = "等待快照提供分赛道超额曲线真值（不编造模拟曲线）";
      return;
    }

    if (lockedSeriesKey && !series.some((s) => s.key === lockedSeriesKey)) {
      lockedSeriesKey = null;
    }

    const activeSet = lockedSeriesKey ? series.filter((s) => s.key === lockedSeriesKey) : series;
    const validNums = series.flatMap((s) => s.vals.filter((n) => typeof n === "number" && !Number.isNaN(n)));
    if (!validNums.length) {
      stage.innerHTML = `<div style="height:100%;display:flex;align-items:center;justify-content:center;color:var(--text-3);font-family:var(--mono);font-size:12px">${curveHorizon} 暂无有效超额数值</div>`;
      legend.innerHTML = "";
      return;
    }

    const rawMin = Math.min(0, ...validNums);
    const rawMax = Math.max(0, ...validNums);
    const pad = Math.max(0.4, (rawMax - rawMin) * 0.15);
    const minY = rawMin - pad;
    const maxY = rawMax + pad;
    const spanY = Math.max(0.5, maxY - minY);

    const w = 880;
    const h = 230;
    const left = 52;
    const right = 20;
    const top = 16;
    const bot = 28;
    const plotW = w - left - right;
    const plotH = h - top - bot;

    const toX = (idx) => left + (idx / Math.max(1, dates.length - 1)) * plotW;
    const toY = (val) => top + plotH - ((val - minY) / spanY) * plotH;

    const yTicks = [0, 0.5, 1]
      .map((t) => {
        const val = minY + t * spanY;
        const y = toY(val);
        return `
          <line x1="${left}" y1="${y.toFixed(1)}" x2="${w - right}" y2="${y.toFixed(1)}" stroke="rgba(148,163,184,0.1)" stroke-dasharray="3,3" />
          <text x="${left - 8}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" fill="#64748b" font-size="10.5" font-family="monospace">${val >= 0 ? "+" : ""}${val.toFixed(1)}%</text>
        `;
      })
      .join("");

    const zeroLine =
      minY <= 0 && maxY >= 0
        ? `<line x1="${left}" y1="${toY(0).toFixed(1)}" x2="${w - right}" y2="${toY(0).toFixed(1)}" stroke="rgba(148,163,184,0.28)" stroke-width="1" />`
        : "";

    const xTicks = dates
      .map((d, i) => `<text x="${toX(i).toFixed(1)}" y="${h - 8}" text-anchor="middle" fill="#64748b" font-size="10.5" font-family="monospace">${d}</text>`)
      .join("");

    const paths = series
      .map((s) => {
        const isFocus = !lockedSeriesKey || lockedSeriesKey === s.key;
        const segments = [];
        let seg = [];
        s.vals.forEach((v, i) => {
          if (typeof v === "number" && !Number.isNaN(v)) {
            seg.push(`${seg.length === 0 ? "M" : "L"}${toX(i).toFixed(1)},${toY(v).toFixed(1)}`);
          } else if (seg.length) {
            segments.push(seg.join(" "));
            seg = [];
          }
        });
        if (seg.length) segments.push(seg.join(" "));
        const dashAttr = s.track === "ai" ? `stroke-dasharray="5,4"` : "";
        const strokeW = lockedSeriesKey === s.key ? "2.6" : "2";
        const opacity = isFocus ? "0.96" : "0.16";
        return segments
          .map((d) => `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="${strokeW}" ${dashAttr} opacity="${opacity}" stroke-linecap="round" stroke-linejoin="round" />`)
          .join("");
      })
      .join("");

    const hoverCols = dates
      .map((_, i) => {
        const x = toX(i);
        const colW = plotW / Math.max(1, dates.length - 1);
        return `<rect x="${(x - colW / 2).toFixed(1)}" y="${top}" width="${colW.toFixed(1)}" height="${plotH}" fill="transparent" data-pt-idx="${i}" style="cursor:crosshair" />`;
      })
      .join("");

    stage.innerHTML = `
      <svg viewBox="0 0 ${w} ${h}" width="100%" height="100%">
        ${yTicks}
        ${zeroLine}
        ${xTicks}
        ${paths}
        ${hoverCols}
      </svg>
    `;

    stage.querySelectorAll("[data-pt-idx]").forEach((el) => {
      el.addEventListener("mouseenter", () => {
        const idx = Number(el.getAttribute("data-pt-idx"));
        const dateLbl = dates[idx];
        const summary = activeSet
          .map((s) => {
            const val = s.vals[idx];
            if (typeof val !== "number" || Number.isNaN(val)) return `${s.label} --`;
            return `${s.label} ${fmtPct(val, 2)}`;
          })
          .join(" · ");
        if (hud) hud.textContent = `${dateLbl} (${curveHorizon} 超额) · ${summary}`;
      });
    });

    legend.innerHTML = series
      .map((s) => {
        const valid = s.vals.filter((v) => typeof v === "number" && !Number.isNaN(v));
        const lastV = valid.length ? valid[valid.length - 1] : null;
        const isLocked = lockedSeriesKey === s.key;
        const isDimmed = Boolean(lockedSeriesKey && !isLocked);
        const styleDash = s.track === "ai" ? `border-top:2px dashed ${s.color};background:transparent` : `background:${s.color}`;
        const valText = lastV === null ? "--" : fmtPct(lastV, 2);
        const valCls = lastV === null ? "" : lastV >= 0 ? "pos" : "neg";
        return `
          <button type="button" class="legend-chip ${isLocked ? "locked" : ""} ${isDimmed ? "dimmed" : ""}" data-legend-key="${s.key}">
            <span class="legend-swatch" style="${styleDash}"></span>
            <span>${s.label}</span>
            <span class="${valCls}">${valText}</span>
          </button>
        `;
      })
      .join("");
  }

  function bindCurveControls() {
    document.querySelectorAll("#curveHorizonGroup .tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#curveHorizonGroup .tab-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        curveHorizon = btn.dataset.horizon || "T+5";
        renderCurve();
      });
    });

    document.addEventListener("click", (e) => {
      const chip = e.target.closest("[data-legend-key]");
      if (!chip) return;
      const key = chip.getAttribute("data-legend-key");
      lockedSeriesKey = lockedSeriesKey === key ? null : key;
      renderCurve();
    });
  }

  function renderKpiAndWeights(snap, review) {
    const dateVal = (snap && snap.date) || (review && review.date) || "--";
    const sessionTag = snap && snap.report_session ? ` · ${snap.report_session}` : "";
    const chipEl = document.getElementById("snapDateChip");
    if (chipEl) chipEl.textContent = `快照 ${dateVal}${sessionTag}`;

    const winrate = review && hasVal(review.winrate_pct) ? `${Number(review.winrate_pct).toFixed(1)}%` : "--";
    const poolAvg = review && hasVal(review.pool_avg_pct) ? fmtPct(review.pool_avg_pct, 2) : "--";
    const candTotal =
      snap && snap.all_candidates_summary && typeof snap.all_candidates_summary === "object"
        ? Object.values(snap.all_candidates_summary).reduce((acc, v) => acc + (Number(v) || 0), 0)
        : null;
    const modelDesc = snap && hasVal(snap.model) ? String(snap.model) : "--";

    const kpis = [
      { label: "复盘胜率", val: winrate, cls: "" },
      { label: "股票池均幅", val: poolAvg, cls: review && Number(review.pool_avg_pct) >= 0 ? "pos" : "neg" },
      { label: "候选命中总数", val: candTotal !== null ? String(candTotal) : "--", cls: "" },
      { label: "运行引擎状态", val: modelDesc.includes("降级") ? "纯6策略降级" : modelDesc, cls: "" }
    ];

    const kpiRow = document.getElementById("kpiRow");
    if (kpiRow) {
      kpiRow.innerHTML = kpis
        .map(
          (k) => `
        <div class="stat-mini">
          <div class="stat-mini-k">${k.label}</div>
          <div class="stat-mini-v ${k.cls}" style="font-size:12.5px">${k.val}</div>
        </div>
      `
        )
        .join("");
    }

    const weightsWrap = document.getElementById("weightsWrap");
    if (weightsWrap) {
      const weights = snap && snap.weights && typeof snap.weights === "object" ? snap.weights : {};
      const entries = Object.entries(weights);
      if (!entries.length) {
        weightsWrap.innerHTML = `<div style="color:var(--text-3);font-size:12px">快照未提供因子权重</div>`;
      } else {
        weightsWrap.innerHTML = entries
          .map(([k, w]) => {
            const label = FACTOR_CN[k] || k;
            return `
              <div class="weight-tag">
                <span>${label}</span>
                <span class="weight-val">${hasVal(w) ? w : "--"}</span>
              </div>
            `;
          })
          .join("");
      }
    }
  }

  function renderJudges(snap, items) {
    const judgeGrid = document.getElementById("judgeGrid");
    const countChip = document.getElementById("judgeCountChip");
    if (!judgeGrid) return;

    const summaryMap = snap && snap.all_candidates_summary && typeof snap.all_candidates_summary === "object"
      ? snap.all_candidates_summary
      : {};

    const strategyNames = Array.from(
      new Set([
        ...Object.keys(summaryMap),
        ...items.flatMap((it) => (Array.isArray(it.strategies) ? it.strategies : it.strategy ? [it.strategy] : []))
      ])
    ).filter(Boolean);

    if (countChip) countChip.textContent = `${strategyNames.length} 策略`;

    if (!strategyNames.length) {
      judgeGrid.innerHTML = `<div style="color:var(--text-3);font-size:12px">当前快照无策略统计明细</div>`;
      return;
    }

    judgeGrid.innerHTML = strategyNames
      .map((name) => {
        const cnt = hasVal(summaryMap[name]) ? `${summaryMap[name]} 只候选` : "未统计";
        const matched = items.filter(
          (it) => it.strategy === name || (Array.isArray(it.strategies) && it.strategies.includes(name))
        );
        const pickHtml = matched.length
          ? matched
              .slice(0, 4)
              .map((p) => {
                const code = String(p.code || "");
                const sname = String(p.name || code).replace(/\s+/g, "");
                return `<span class="pick-pill" onclick="window.__openGuanlanChart('${code}', '${sname.replace(/'/g, "\\'")}')">${sname} ${code}</span>`;
              })
              .join("")
          : `<span style="color:var(--text-3);font-size:11px">池内暂无入选</span>`;

        return `
          <div class="judge-card">
            <div class="judge-top">
              <span class="judge-name">${name}</span>
              <span class="chip">${cnt}</span>
            </div>
            <div class="judge-picks">${pickHtml}</div>
          </div>
        `;
      })
      .join("");
  }

  function renderPoolFilters(list) {
    const names = ["ALL", ...new Set(list.map((x) => x.strategy).filter(Boolean))];
    const container = document.getElementById("poolFilters");
    if (!container) return;
    container.innerHTML = names
      .map(
        (s) => `
      <button type="button" class="tab-btn ${activeStrategy === s ? "active" : ""}" onclick="window.__filterGuanlanPool('${String(s).replace(/'/g, "\\'")}')">
        ${s === "ALL" ? "全部策略" : s}
      </button>
    `
      )
      .join("");
  }

  function renderPoolTable() {
    const filtered = activeStrategy === "ALL" ? poolRows : poolRows.filter((r) => r.strategy === activeStrategy);
    const tbody = document.getElementById("poolTbody");
    if (!tbody) return;

    if (!filtered.length) {
      tbody.innerHTML = `<tr><td colspan="5" style="color:var(--text-3)">当前快照暂无推荐/复盘标的</td></tr>`;
      return;
    }

    tbody.innerHTML = filtered
      .map((item) => {
        const code = String(item.code || "");
        const name = String(item.name || code).replace(/\s+/g, "");
        const chgRaw = hasVal(item.change_pct) ? Number(item.change_pct) : hasVal(item.cum_ret_pct) ? Number(item.cum_ret_pct) : null;
        const priceVal = hasVal(item.close_price) ? item.close_price : hasVal(item.last_price) ? item.last_price : item.price;
        const scoreVal = hasVal(item.q_score) ? fmtNum(item.q_score, 1) : "--";
        const reasonText = item.analysis || item.trend_info || (item.action ? `复盘动作：${item.action}` : "--");

        const cls = chgRaw === null ? "" : chgRaw >= 0 ? "pos" : "neg";
        const chgStr = chgRaw === null ? "--" : fmtPct(chgRaw, 2);

        return `
          <tr>
            <td>
              <span class="stock-link" onclick="window.__openGuanlanChart('${code}', '${name.replace(/'/g, "\\'")}')">${name}</span>
              <span class="stock-code">${code}</span>
            </td>
            <td>${item.strategy || "--"}</td>
            <td class="mono">${scoreVal}</td>
            <td class="mono ${cls}">${fmtNum(priceVal, 2)} (${chgStr})</td>
            <td style="color:var(--text-2)">${reasonText}</td>
          </tr>
        `;
      })
      .join("");
  }

  window.__filterGuanlanPool = function (strategyName) {
    activeStrategy = strategyName;
    renderPoolFilters(poolRows);
    renderPoolTable();
  };

  function renderReviewAndLedger(snap, review) {
    const reviewBox = document.getElementById("reviewSummary");
    if (reviewBox) {
      const rDate = (review && review.date) || (snap && snap.date) || "--";
      const rTime = (review && review.updated_at) || (snap && snap.snapshot_at) || "--";
      const evSummary = review && hasVal(review.evolve_summary) ? review.evolve_summary : "";
      const ms = (review && review.micro_sentiment) || (snap && snap.micro_sentiment) || {};
      const parts = [];
      if (hasVal(ms.regime_tag)) parts.push(`情绪：${ms.regime_tag}`);
      if (hasVal(ms.non_st_lu) || hasVal(ms.non_st_ld)) parts.push(`非ST涨跌停：${ms.non_st_lu ?? "--"} / ${ms.non_st_ld ?? "--"}`);
      if (hasVal(ms.seal_rate_pct)) parts.push(`封板率：${ms.seal_rate_pct}%`);
      if (hasVal(ms.total_amount_yi)) parts.push(`成交额：${ms.total_amount_yi} 亿`);
      if (hasVal(ms.zr_avg_pct)) parts.push(`昨涨停均幅：${fmtPct(ms.zr_avg_pct, 2)}`);

      reviewBox.innerHTML = `
        <div style="color:var(--text);margin-bottom:6px">${rDate} · 更新于 ${rTime}</div>
        <div style="margin-bottom:6px">${parts.length ? parts.join(" · ") : "当前快照暂无微观复盘摘要"}</div>
        <div style="color:var(--text-3)">${evSummary || "快照未提供进化说明"}</div>
      `;
    }

    const ledgerBox = document.getElementById("ledgerSummary");
    const ledgerChip = document.getElementById("ledgerEquityChip");
    const sig = snap && snap.single_shot_signal && typeof snap.single_shot_signal === "object" ? snap.single_shot_signal : null;

    if (!sig) {
      if (ledgerChip) ledgerChip.textContent = "账户 --";
      if (ledgerBox) ledgerBox.textContent = "当前快照未包含模拟账本/单笔信号字段";
      return;
    }

    const cash = hasVal(sig.available_cash) ? Number(sig.available_cash).toLocaleString("zh-CN") : "--";
    if (ledgerChip) {
      ledgerChip.textContent = `${sig.mode_label || "模拟账户"} · 可用 ${cash}`;
    }

    const target = sig.target && typeof sig.target === "object" ? sig.target : null;
    const targetLine = target
      ? `目标标的：${String(target.name || "").replace(/\s+/g, "")} (${target.code || "--"}) · 得分 ${target.q_score ?? "--"} · 参考价 ${fmtNum(target.price, 2)} · 止损 ${fmtNum(target.stop_price, 2)} · 仓位 ${target.position_pct ?? "--"}%`
      : "当前无达标出击标的";

    if (ledgerBox) {
      ledgerBox.innerHTML = `
        <div style="color:var(--text);margin-bottom:6px">${sig.decision_label || sig.decision || "--"}（门槛 ${sig.score_threshold ?? "--"}）</div>
        <div style="margin-bottom:6px">${targetLine}</div>
        <div style="color:var(--text-3)">${sig.reason || "--"}</div>
      `;
    }
  }

  function renderAll() {
    window.APP_STATE.snapshot = currentSnap;
    window.APP_STATE.review = currentReview;

    const items =
      (currentReview && Array.isArray(currentReview.items) && currentReview.items.length ? currentReview.items : null) ||
      (currentSnap && Array.isArray(currentSnap.items) ? currentSnap.items : []);

    poolRows = items;
    renderKpiAndWeights(currentSnap, currentReview);
    renderCurve();
    renderJudges(currentSnap, items);
    renderPoolFilters(poolRows);
    renderPoolTable();
    renderReviewAndLedger(currentSnap, currentReview);
  }

  async function loadDateBundle(dateStr) {
    let snapData = null;
    let revData = null;

    if (!dateStr) {
      try {
        snapData = await fetchJsonSafe("./stock/today.json");
      } catch (_) {}
      try {
        revData = await fetchJsonSafe("./stock/review.json");
      } catch (_) {}
    } else {
      try {
        snapData = await fetchJsonSafe(`./stock/history/${dateStr}.json`);
      } catch (_) {}
      try {
        revData = await fetchJsonSafe(`./stock/verifications/${dateStr}.json`);
      } catch (_) {}
      if (!snapData && currentSnap && currentSnap.date === dateStr) snapData = currentSnap;
      if (!revData && currentReview && currentReview.date === dateStr) revData = currentReview;
    }

    currentSnap = snapData;
    currentReview = revData;
    renderAll();
  }

  async function initSnapshots() {
    bindCurveControls();
    await loadDateBundle("");

    const sel = document.getElementById("archiveSelect");
    if (!sel) return;

    const dates = [];
    const hist = (currentReview && currentReview.micro_sentiment && Array.isArray(currentReview.micro_sentiment.recent_days))
      ? currentReview.micro_sentiment.recent_days
      : (currentSnap && currentSnap.micro_sentiment && Array.isArray(currentSnap.micro_sentiment.recent_days))
        ? currentSnap.micro_sentiment.recent_days
        : [];

    hist.forEach((d) => {
      if (d && d.date && !dates.includes(d.date)) dates.push(d.date);
    });
    const latestDate = (currentReview && currentReview.date) || (currentSnap && currentSnap.date);
    if (latestDate && !dates.includes(latestDate)) dates.unshift(latestDate);

    if (dates.length) {
      sel.innerHTML = dates.map((d) => `<option value="${d}">${d}</option>`).join("");
      if (latestDate) sel.value = latestDate;
    } else {
      sel.innerHTML = `<option value="">暂无归档日期</option>`;
    }

    sel.addEventListener("change", async () => {
      const d = sel.value;
      if (!d) return;
      await loadDateBundle(d);
    });
  }

  initSnapshots();
})();

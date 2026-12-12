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
    return `${num > 0 ? "+" : ""}${num.toFixed(digits)}%`;
  }

  function fmtNum(v, digits = 2) {
    if (!hasVal(v)) return "--";
    const num = Number(v);
    return Number.isNaN(num) ? String(v) : num.toFixed(digits);
  }

  function renderIndices(snap) {
    const indices = (snap && snap.indices) || {};
    ["sh000001", "sz399001", "sh000852"].forEach((sym) => {
      const el = document.getElementById(`idx-${sym}`);
      const item = indices[sym];
      if (!el || !item || !hasVal(item.price)) return;
      const chg = Number(item.chg_pct || 0);
      el.className = `idx-val ${chg >= 0 ? "pos" : "neg"}`;
      el.textContent = `${Number(item.price).toFixed(2)} ${fmtPct(chg, 2)}`;
    });
  }

  function renderTopBento(snap, review) {
    const activeData = review || snap || {};
    const dateStr = activeData.date || "--";
    const breadth = activeData.breadth || (snap && snap.breadth) || null;
    const ms = activeData.micro_sentiment || (snap && snap.micro_sentiment) || null;
    const regime = (snap && snap.market_regime) || {};

    const rDate = document.getElementById("regimeDateChip");
    const mDate = document.getElementById("microDateChip");
    const fDate = document.getElementById("breadthFooterDate");
    if (rDate) rDate.textContent = dateStr;
    if (mDate) mDate.textContent = dateStr;
    if (fDate) fDate.textContent = dateStr;

    const rMain = document.getElementById("regimeMain");
    const rSub = document.getElementById("regimeSub");
    if (rMain) {
      const tag = ms && ms.regime_tag ? ` · ${ms.regime_tag}` : "";
      rMain.textContent = `${dateStr}${tag}`;
    }
    if (rSub) {
      rSub.textContent = regime.summary || "高阈值严选 · 不足阈值空仓";
    }

    // 近期情绪胶囊
    const pillsWrap = document.getElementById("recentDaysPills");
    const recent = (ms && Array.isArray(ms.recent_days) && ms.recent_days) || [];
    if (pillsWrap) {
      pillsWrap.innerHTML = recent.slice(-6).map((d) => {
        const isCur = d.date === dateStr;
        const luLd = hasVal(d.lu) || hasVal(d.ld) ? ` ${d.lu ?? "--"}/${d.ld ?? "--"}` : "";
        return `<button type="button" class="day-pill ${isCur ? "active" : ""}" data-hist-date="${d.date}">${d.mmdd || d.date.slice(5)} · ${d.tag || "--"}${luLd}</button>`;
      }).join("");
      pillsWrap.querySelectorAll("[data-hist-date]").forEach((btn) => {
        btn.addEventListener("click", () => loadDateBundle(btn.getAttribute("data-hist-date")));
      });
    }

    // 微观盘面宽度与7档分布
    const barEl = document.getElementById("breadthBar");
    const metaEl = document.getElementById("breadthMeta");
    const bucketEl = document.getElementById("bucketBox");
    if (breadth && hasVal(breadth.total) && breadth.total > 0) {
      const upPct = (breadth.up_count / breadth.total) * 100;
      const flatPct = (breadth.flat_count / breadth.total) * 100;
      const dnPct = (breadth.down_count / breadth.total) * 100;
      if (barEl) {
        barEl.innerHTML = `
          <div style="width:${upPct.toFixed(1)}%;background:var(--up)"></div>
          <div style="width:${flatPct.toFixed(1)}%;background:#64748b"></div>
          <div style="width:${dnPct.toFixed(1)}%;background:var(--dn)"></div>
        `;
      }
      if (metaEl) {
        metaEl.innerHTML = `
          <span class="pos">涨 ${breadth.up_count} (${breadth.up_ratio_pct ?? upPct.toFixed(1)}%)</span>
          <span style="color:var(--text-3)">平 ${breadth.flat_count}</span>
          <span class="neg">跌 ${breadth.down_count}</span>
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
    } else {
      if (barEl) barEl.innerHTML = "";
      if (metaEl) metaEl.innerHTML = `<span style="color:var(--text-3)">全市场采样不足，不合成假分布</span>`;
      if (bucketEl) bucketEl.innerHTML = `<div style="grid-column:1/-1;text-align:center;color:var(--text-3);align-self:center">暂无有效7档分布</div>`;
    }

    // 4格微观指标
    const microEl = document.getElementById("microGrid");
    if (microEl) {
      const m = ms || {};
      microEl.innerHTML = `
        <div class="micro-cell">
          <div class="micro-k">非 ST 涨停 / 跌停</div>
          <div class="micro-v"><span class="pos">${m.non_st_lu ?? "--"}</span> / <span class="neg">${m.non_st_ld ?? "--"}</span></div>
          <div class="micro-sub">一字 ${m.one_word_up ?? "--"}涨 / ${m.one_word_dn ?? "--"}跌</div>
        </div>
        <div class="micro-cell">
          <div class="micro-k">封板率 / 两市成交额</div>
          <div class="micro-v">${hasVal(m.seal_rate_pct) ? m.seal_rate_pct + "%" : "--"} · ${hasVal(m.total_amount_yi) ? m.total_amount_yi + " 亿" : "--"}</div>
          <div class="micro-sub">炸板 ${m.zb_count ?? "--"} 只 · 最高 ${m.max_board ?? "--"} 板</div>
        </div>
        <div class="micro-cell">
          <div class="micro-k">昨涨停今日均表现</div>
          <div class="micro-v ${Number(m.zr_avg_pct) >= 0 ? "pos" : "neg"}">${fmtPct(m.zr_avg_pct, 2)}</div>
          <div class="micro-sub">样本 ${m.zr_sample ?? "--"} 只 · 红盘 ${hasVal(m.zr_red_rate) ? m.zr_red_rate + "%" : "--"}</div>
        </div>
        <div class="micro-cell">
          <div class="micro-k">昨涨停早盘 / 晋级率</div>
          <div class="micro-v ${Number(m.zr_open_avg_pct) >= 0 ? "pos" : "neg"}">${fmtPct(m.zr_open_avg_pct, 2)}</div>
          <div class="micro-sub">连板晋级 ${m.promoted_cnt ?? "--"} 只 (${hasVal(m.promote_rate) ? m.promote_rate + "%" : "--"})</div>
        </div>
      `;
    }
  }

  function renderCurve() {
    const section = document.getElementById("curveSection");
    const stage = document.getElementById("curveStage");
    const legend = document.getElementById("curveLegend");
    const hud = document.getElementById("curveHud");
    if (!section || !stage || !legend) return;

    const rawCurve =
      (currentSnap && (currentSnap.excess_curves || currentSnap.track_curves)) ||
      (currentReview && (currentReview.excess_curves || currentReview.track_curves)) ||
      null;

    if (!rawCurve || !Array.isArray(rawCurve.dates) || !Array.isArray(rawCurve.series) || !rawCurve.series.length) {
      section.classList.add("is-empty");
      return;
    }

    section.classList.remove("is-empty");
    const dates = rawCurve.dates;
    const palette = ["#38bdf8", "#a78bfa", "#fbbf24", "#34d399", "#fb7185", "#22d3ee"];
    const series = rawCurve.series
      .map((s, idx) => ({
        key: String(s.key || s.name || `s_${idx}`),
        label: String(s.label || s.name || `赛道${idx + 1}`),
        color: s.color || palette[idx % palette.length],
        vals: Array.isArray(s.vals && s.vals[curveHorizon]) ? s.vals[curveHorizon].map((x) => (hasVal(x) ? Number(x) : null)) : []
      }))
      .filter((s) => s.vals.some((v) => typeof v === "number" && !Number.isNaN(v)));

    if (!series.length) {
      section.classList.add("is-empty");
      return;
    }

    const validNums = series.flatMap((s) => s.vals.filter((n) => typeof n === "number" && !Number.isNaN(n)));
    const minY = Math.min(0, ...validNums) - 0.5;
    const maxY = Math.max(0, ...validNums) + 0.5;
    const spanY = Math.max(0.5, maxY - minY);
    const w = 880, h = 210, left = 48, right = 18, top = 14, bot = 24;
    const plotW = w - left - right, plotH = h - top - bot;
    const toX = (i) => left + (i / Math.max(1, dates.length - 1)) * plotW;
    const toY = (v) => top + plotH - ((v - minY) / spanY) * plotH;

    const paths = series.map((s) => {
      let d = "";
      s.vals.forEach((v, i) => {
        if (typeof v === "number" && !Number.isNaN(v)) {
          d += `${d ? " L" : "M"}${toX(i).toFixed(1)},${toY(v).toFixed(1)}`;
        }
      });
      const op = !lockedSeriesKey || lockedSeriesKey === s.key ? "0.95" : "0.18";
      return `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="2" opacity="${op}" />`;
    }).join("");

    stage.innerHTML = `<svg viewBox="0 0 ${w} ${h}" width="100%" height="100%"><line x1="${left}" y1="${toY(0).toFixed(1)}" x2="${w - right}" y2="${toY(0).toFixed(1)}" stroke="rgba(148,163,184,0.25)"/>${paths}</svg>`;
    legend.innerHTML = series.map((s) => `<button type="button" class="legend-chip ${lockedSeriesKey === s.key ? "locked" : ""}" data-legend-key="${s.key}"><span class="legend-swatch" style="background:${s.color}"></span><span>${s.label}</span></button>`).join("");
    if (hud) hud.textContent = `${curveHorizon} 实测超额曲线`;
  }

  function renderMatrixAndStrips(snap, review, items) {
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
        { k: "全市场命中总数", v: candTotal !== null ? String(candTotal) : "--", cls: "" },
        { k: "入选精选池", v: `${items.length} 只`, cls: "pos" }
      ].map((x) => `
        <div class="stat-mini">
          <div class="stat-mini-k">${x.k}</div>
          <div class="stat-mini-v ${x.cls}">${x.v}</div>
        </div>
      `).join("");
    }

    const weightsWrap = document.getElementById("weightsWrap");
    if (weightsWrap) {
      const weights = (snap && snap.weights) || {};
      const entries = Object.entries(weights);
      weightsWrap.innerHTML = `<span class="strip-label">7维权重</span>` + (entries.length
        ? entries.map(([k, w]) => `<span class="weight-tag"><span>${FACTOR_CN[k] || k}</span><span class="weight-val">${w}</span></span>`).join("")
        : `<span style="color:var(--text-3)">--</span>`);
    }

    const judgeStrip = document.getElementById("judgeStrip");
    if (judgeStrip) {
      const summaryMap = (snap && snap.all_candidates_summary) || {};
      const names = Array.from(new Set([...Object.keys(summaryMap), ...items.map((x) => x.strategy).filter(Boolean)]));
      judgeStrip.innerHTML = `<span class="strip-label">策略共振</span>` + (names.length
        ? names.map((name) => {
            const cnt = hasVal(summaryMap[name]) ? `${summaryMap[name]}只` : "--";
            return `<button type="button" class="judge-pill ${activeStrategy === name ? "active" : ""}" onclick="window.__filterGuanlanPool('${name.replace(/'/g, "\\'")}')"><span>${name}</span><span class="weight-val">${cnt}</span></button>`;
          }).join("")
        : `<span style="color:var(--text-3)">--</span>`);
    }
  }

  function renderPoolFilters(list) {
    const names = ["ALL", ...new Set(list.map((x) => x.strategy).filter(Boolean))];
    const container = document.getElementById("poolFilters");
    if (!container) return;
    container.innerHTML = names.map((s) => `
      <button type="button" class="tab-btn ${activeStrategy === s ? "active" : ""}" onclick="window.__filterGuanlanPool('${String(s).replace(/'/g, "\\'")}')">
        ${s === "ALL" ? "全部" : s}
      </button>
    `).join("");
  }

  function renderPoolTable() {
    const filtered = activeStrategy === "ALL" ? poolRows : poolRows.filter((r) => r.strategy === activeStrategy);
    const tbody = document.getElementById("poolTbody");
    if (!tbody) return;

    if (!filtered.length) {
      tbody.innerHTML = `<tr><td colspan="5" style="color:var(--text-3)">当前筛选下暂无标的</td></tr>`;
      return;
    }

    tbody.innerHTML = filtered.map((item) => {
      const code = String(item.code || "");
      const name = String(item.name || code).replace(/\s+/g, "");
      const chgRaw = hasVal(item.change_pct) ? Number(item.change_pct) : hasVal(item.cum_ret_pct) ? Number(item.cum_ret_pct) : null;
      const priceVal = hasVal(item.close_price) ? item.close_price : hasVal(item.last_price) ? item.last_price : item.price;
      const scoreVal = hasVal(item.q_score) ? fmtNum(item.q_score, 1) : "--";
      const cls = chgRaw === null ? "" : chgRaw >= 0 ? "pos" : "neg";

      let statusHtml = `<span class="badge">入选</span>`;
      if (item.action) {
        const isStop = String(item.action).includes("止损");
        statusHtml = `<span class="badge ${isStop ? "badge-stop" : "badge-hold"}">${item.action}</span>`;
      } else if (Array.isArray(item.strategies) && item.strategies.length > 1) {
        statusHtml = `<span class="badge badge-hold">${item.strategies.length}策略共振</span>`;
      }

      return `
        <tr>
          <td>
            <span class="stock-link" onclick="window.__openGuanlanChart('${code}', '${name.replace(/'/g, "\\'")}')">${name}</span>
            <span class="stock-code">${code}</span>
          </td>
          <td style="color:var(--text-2)">${item.strategy || "--"}</td>
          <td class="mono">${scoreVal}</td>
          <td class="mono ${cls}">${fmtNum(priceVal, 2)} (${chgRaw === null ? "--" : fmtPct(chgRaw, 2)})</td>
          <td>${statusHtml}</td>
        </tr>
      `;
    }).join("");
  }

  window.__filterGuanlanPool = function (strategyName) {
    activeStrategy = activeStrategy === strategyName && strategyName !== "ALL" ? "ALL" : strategyName;
    renderAll();
  };

  function renderSidePanels(snap, review) {
    const ledgerBox = document.getElementById("ledgerSummary");
    const ledgerChip = document.getElementById("ledgerEquityChip");
    const sig = snap && snap.single_shot_signal;
    if (sig && typeof sig === "object") {
      const cash = hasVal(sig.available_cash) ? Number(sig.available_cash).toLocaleString("zh-CN") : "--";
      if (ledgerChip) ledgerChip.textContent = `可用 ${cash}`;
      const isBuy = sig.decision === "BUY" && sig.target;
      const badge = isBuy
        ? `<span class="badge badge-buy">${sig.decision_label || "建议出击"}</span>`
        : `<span class="badge">${sig.decision_label || "空仓观望"}</span>`;
      const targetHtml = isBuy
        ? `<div style="margin-top:8px;color:var(--text)">目标：<b>${String(sig.target.name || "").replace(/\s+/g, "")}</b> (${sig.target.code}) · 得分 ${sig.target.q_score} · 参考价 ${fmtNum(sig.target.price, 2)} · 止损 ${fmtNum(sig.target.stop_price, 2)}</div>`
        : "";
      if (ledgerBox) {
        ledgerBox.innerHTML = `
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px">
            ${badge}
            <span class="mono" style="font-size:11.5px;color:var(--text-3)">门槛 ${sig.score_threshold ?? "--"}</span>
          </div>
          ${targetHtml}
          <div style="margin-top:6px;color:var(--text-3)">${sig.reason || "--"}</div>
        `;
      }
    } else {
      if (ledgerChip) ledgerChip.textContent = "账户 --";
      if (ledgerBox) ledgerBox.textContent = "当前快照未包含模拟账本信号";
    }

    const reviewBox = document.getElementById("reviewSummary");
    if (reviewBox) {
      const rDate = (review && review.date) || (snap && snap.date) || "--";
      const rTime = (review && review.updated_at) || (snap && snap.snapshot_at) || "--";
      const ms = (review && review.micro_sentiment) || (snap && snap.micro_sentiment) || {};
      const parts = [];
      if (hasVal(ms.regime_tag)) parts.push(`情绪 ${ms.regime_tag}`);
      if (hasVal(ms.non_st_lu) || hasVal(ms.non_st_ld)) parts.push(`涨跌停 ${ms.non_st_lu ?? "--"}/${ms.non_st_ld ?? "--"}`);
      if (hasVal(ms.seal_rate_pct)) parts.push(`封板 ${ms.seal_rate_pct}%`);
      if (hasVal(ms.total_amount_yi)) parts.push(`成交 ${ms.total_amount_yi}亿`);

      reviewBox.innerHTML = `
        <div class="mono" style="font-size:11.5px;color:var(--text-3);margin-bottom:6px">${rDate} · 更新于 ${rTime}</div>
        <div style="color:var(--text);margin-bottom:6px">${parts.length ? parts.join(" · ") : "暂无盘面摘要"}</div>
        <div style="color:var(--text-3)">${(review && review.evolve_summary) || "实测口径归档"}</div>
      `;
    }
  }

  function renderAll() {
    window.APP_STATE.snapshot = currentSnap;
    window.APP_STATE.review = currentReview;

    // 合并 today 的 q_score 与 review 的收盘动作，避免复盘后得分变成 --
    const snapMap = new Map();
    if (currentSnap && Array.isArray(currentSnap.items)) {
      currentSnap.items.forEach((it) => snapMap.set(String(it.code), it));
    }

    const rawItems =
      (currentReview && Array.isArray(currentReview.items) && currentReview.items.length ? currentReview.items : null) ||
      (currentSnap && Array.isArray(currentSnap.items) ? currentSnap.items : []);

    poolRows = rawItems.map((it) => {
      const base = snapMap.get(String(it.code)) || {};
      return { ...base, ...it, q_score: hasVal(it.q_score) ? it.q_score : base.q_score };
    });

    renderIndices(currentSnap);
    renderTopBento(currentSnap, currentReview);
    renderMatrixAndStrips(currentSnap, currentReview, poolRows);
    renderCurve();
    renderPoolFilters(poolRows);
    renderPoolTable();
    renderSidePanels(currentSnap, currentReview);
  }

  async function loadDateBundle(dateStr) {
    let snapData = null;
    let revData = null;
    if (!dateStr) {
      try { snapData = await fetchJsonSafe("./stock/today.json"); } catch (_) {}
      try { revData = await fetchJsonSafe("./stock/review.json"); } catch (_) {}
    } else {
      try { snapData = await fetchJsonSafe(`./stock/history/${dateStr}.json`); } catch (_) {}
      try { revData = await fetchJsonSafe(`./stock/verifications/${dateStr}.json`); } catch (_) {}
      if (!snapData && currentSnap && currentSnap.date === dateStr) snapData = currentSnap;
      if (!revData && currentReview && currentReview.date === dateStr) revData = currentReview;
    }
    currentSnap = snapData;
    currentReview = revData;
    renderAll();
  }

  async function init() {
    document.querySelectorAll("#curveHorizonGroup .tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#curveHorizonGroup .tab-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        curveHorizon = btn.dataset.horizon || "T+5";
        renderCurve();
      });
    });

    const resetBtn = document.getElementById("resetLiveBtn");
    if (resetBtn) resetBtn.addEventListener("click", () => loadDateBundle(""));

    await loadDateBundle("");

    const sel = document.getElementById("archiveSelect");
    if (!sel) return;
    const dates = [];
    const hist = (currentReview && currentReview.micro_sentiment && currentReview.micro_sentiment.recent_days) ||
      (currentSnap && currentSnap.micro_sentiment && currentSnap.micro_sentiment.recent_days) || [];
    hist.forEach((d) => { if (d && d.date && !dates.includes(d.date)) dates.push(d.date); });
    const latest = (currentReview && currentReview.date) || (currentSnap && currentSnap.date);
    if (latest && !dates.includes(latest)) dates.unshift(latest);

    sel.innerHTML = dates.length
      ? dates.map((d) => `<option value="${d}">${d}</option>`).join("")
      : `<option value="">暂无归档</option>`;
    if (latest) sel.value = latest;

    sel.addEventListener("change", () => { if (sel.value) loadDateBundle(sel.value); });
  }

  init();
})();

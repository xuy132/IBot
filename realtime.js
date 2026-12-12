(function () {
  window.APP_STATE = window.APP_STATE || { viewingDate: null };

  function loadScriptJsonp(url) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = url;
      s.onload = () => { s.remove(); resolve(); };
      s.onerror = () => { s.remove(); reject(new Error("jsonp failed")); };
      document.head.appendChild(s);
    });
  }

  async function refreshLiveIndicesAndTop() {
    // 若用户正在查看历史某日快照，暂停覆盖顶部
    if (window.APP_STATE.viewingDate) return;

    try {
      await loadScriptJsonp(`https://qt.gtimg.cn/q=s_sh000001,s_sz399001,s_sh000852&_=${Date.now()}`);
      const map = {
        sh000001: window.v_s_sh000001,
        sz399001: window.v_s_sz399001,
        sh000852: window.v_s_sh000852
      };
      let liveDate = "";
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

      const todayStr = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" });
      liveDate = todayStr;
      const rDate = document.getElementById("regimeDateChip");
      const mDate = document.getElementById("microDateChip");
      const fDate = document.getElementById("breadthFooterDate");
      const rMain = document.getElementById("regimeMain");
      if (rDate) rDate.textContent = `${liveDate} · 实时`;
      if (mDate) mDate.textContent = `${liveDate} · 实时`;
      if (fDate) fDate.textContent = `${liveDate} · 实时轮询 10s`;
      if (rMain && (!rMain.textContent || rMain.textContent.includes("监测中") || rMain.textContent.includes("2026-12-11"))) {
        rMain.textContent = `${liveDate} · 实时盘口`;
      }
    } catch (_) {}
  }

  window.__forceRealtimeRefresh = refreshLiveIndicesAndTop;
  refreshLiveIndicesAndTop();
  setInterval(refreshLiveIndicesAndTop, 10000);
})();

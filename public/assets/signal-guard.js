(() => {
  "use strict";

  const SIGNAL_EMPTY_TEXT = "暂无实盘信号（等待校验通过）";
  const STALE_BANNER_ID = "signal-stale-guard-banner";
  const EMPTY_BOX_ID = "signal-empty-guard-box";

  function extractHeaderMeta() {
    const raw = (document.body && document.body.innerText) || "";
    const tradeMatch = raw.match(/trade_date=([0-9]{4}-[0-9]{2}-[0-9]{2})/);
    const verifiedMatch = raw.match(/verified=(true|false)/i);
    const signalMatch = raw.match(/signal_as_of=([0-9]{4}-[0-9]{2}-[0-9]{2})/);
    return {
      tradeDate: tradeMatch ? tradeMatch[1] : "",
      verified: verifiedMatch ? verifiedMatch[1].toLowerCase() === "true" : false,
      signalDate: signalMatch ? signalMatch[1] : "",
    };
  }

  function findSignalSection() {
    const tables = Array.from(document.querySelectorAll("table"));
    for (const table of tables) {
      const text = table.innerText || "";
      if (text.includes("示例标的") || text.includes("动作") || text.includes("止损")) {
        return table.closest("section, article, div") || table.parentElement;
      }
    }
    const candidates = Array.from(document.querySelectorAll("section, article, div"));
    return (
      candidates.find((el) => {
        const t = (el.innerText || "").trim();
        return t.includes("信号与候选") && t.includes("model: sample");
      }) || null
    );
  }

  function applySignalGuard() {
    const meta = extractHeaderMeta();
    const section = findSignalSection();
    if (!section) return;

    const sectionText = section.innerText || "";
    const isSample = /model:\s*sample/i.test(sectionText) || sectionText.includes("示例标的");
    const shouldHideSample = isSample || !meta.verified;

    // 1. 隐藏样例/未校验信号表与底部样例说明，改用空态提示
    const tables = Array.from(section.querySelectorAll("table"));
    tables.forEach((tbl) => {
      const t = tbl.innerText || "";
      if (shouldHideSample && (t.includes("示例标的") || t.includes("000001"))) {
        tbl.style.display = "none";
      } else {
        tbl.style.display = "";
      }
    });

    // 隐藏包含“样例信号。部署后由 Grok...”的说明段落
    Array.from(section.querySelectorAll("p, div, span")).forEach((el) => {
      if (el.id === STALE_BANNER_ID || el.id === EMPTY_BOX_ID) return;
      if (el.children.length === 0) {
        const t = (el.textContent || "").trim();
        if (shouldHideSample && t.startsWith("样例信号。")) {
          el.style.display = "none";
        }
      }
    });

    let emptyBox = document.getElementById(EMPTY_BOX_ID);
    if (shouldHideSample) {
      if (!emptyBox) {
        emptyBox = document.createElement("div");
        emptyBox.id = EMPTY_BOX_ID;
        emptyBox.style.cssText =
          "margin:10px 0;padding:14px 16px;border-radius:10px;border:1px dashed rgba(148,163,184,0.35);background:rgba(15,23,42,0.55);color:#cbd5e1;font-size:13px;";
        const anchor = tables[0] || section.firstElementChild;
        if (anchor && anchor.parentElement) {
          anchor.insertAdjacentElement("beforebegin", emptyBox);
        } else {
          section.prepend(emptyBox);
        }
      }
      emptyBox.textContent = `${SIGNAL_EMPTY_TEXT}（当前 verified=${String(meta.verified)}，已拦截样例标的）`;
    } else if (emptyBox) {
      emptyBox.remove();
    }

    // 2. 跨日过期提示：signal_as_of 日期早于 trade_date
    const isStale = Boolean(meta.tradeDate && meta.signalDate && meta.signalDate < meta.tradeDate);
    let staleBanner = document.getElementById(STALE_BANNER_ID);
    if (isStale) {
      if (!staleBanner) {
        staleBanner = document.createElement("div");
        staleBanner.id = STALE_BANNER_ID;
        staleBanner.style.cssText =
          "margin:8px 0;padding:8px 12px;border-radius:8px;border:1px solid rgba(245,158,11,0.5);background:rgba(120,53,15,0.35);color:#fcd34d;font-size:12px;";
        section.prepend(staleBanner);
      }
      staleBanner.textContent = `过期/待更新：信号日期 ${meta.signalDate} 早于当前盘面 ${meta.tradeDate}，请勿与当日快照混看。`;
    } else if (staleBanner) {
      staleBanner.remove();
    }
  }

  function dimDegradedTimestamps() {
    // 保留 MISSING 保真标记，仅把卡片里 12:44 降级时间戳收淡
    document.querySelectorAll("section, div, article").forEach((el) => {
      if (el.children.length === 0) {
        const t = (el.textContent || "").trim();
        if (/^\d{2}:\d{2}$/.test(t) && (el.closest('[class*="card"]') || (el.parentElement && (el.parentElement.innerText || "").includes("MISSING")))) {
          el.style.opacity = "0.45";
          el.style.fontSize = "10px";
        }
      }
    });
  }

  function run() {
    applySignalGuard();
    dimDegradedTimestamps();
  }

  const observer = new MutationObserver(() => {
    window.requestAnimationFrame(run);
  });

  function boot() {
    run();
    observer.observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }
})();
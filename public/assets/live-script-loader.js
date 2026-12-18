/**
 * live-script-loader.js — 动态 <script> 零跨域加载引擎 + 超时熔断
 * 腾讯 qt.gtimg.cn / ifzq.gtimg.cn 或 新浪 hq.sinajs.cn
 */
(function (global) {
  "use strict";

  const DEFAULT_TIMEOUT = 4000;

  function cleanup(id, varNames) {
    const el = document.getElementById(id);
    if (el && el.parentNode) el.parentNode.removeChild(el);
    if (varNames) {
      varNames.forEach(function (n) {
        try { delete global[n]; } catch (e) { global[n] = undefined; }
      });
    }
  }

  /**
   * @param {string} url
   * @param {object} opts
   * @param {number} [opts.timeout=4000]
   * @param {string[]} [opts.globalVars] 加载后期望存在的全局变量名
   * @returns {Promise<object>} 解析出的全局变量映射
   */
  function loadScript(url, opts) {
    opts = opts || {};
    const timeout = opts.timeout || DEFAULT_TIMEOUT;
    const vars = opts.globalVars || [];
    const id = "lsl_" + Date.now() + "_" + Math.random().toString(36).slice(2, 8);

    return new Promise(function (resolve, reject) {
      const script = document.createElement("script");
      script.id = id;
      script.async = true;
      script.charset = "gbk";

      let settled = false;
      const timer = setTimeout(function () {
        if (settled) return;
        settled = true;
        cleanup(id, vars);
        reject(new Error("timeout " + timeout + "ms"));
      }, timeout);

      script.onload = function () {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        const out = {};
        let ok = true;
        vars.forEach(function (n) {
          if (typeof global[n] !== "undefined") {
            out[n] = global[n];
          } else {
            ok = false;
          }
        });
        cleanup(id, vars);
        if (vars.length && !ok && Object.keys(out).length === 0) {
          reject(new Error("globals missing"));
        } else {
          resolve(out);
        }
      };

      script.onerror = function () {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        cleanup(id, vars);
        reject(new Error("script error"));
      };

      script.src = url;
      document.head.appendChild(script);
    });
  }

  /** 腾讯行情：qt.gtimg.cn/q=sh000001,sz399001,... */
  function loadTencentQuotes(symbols) {
    const list = (Array.isArray(symbols) ? symbols : [symbols]).map(function (s) {
      return String(s).toLowerCase();
    });
    const url = "https://qt.gtimg.cn/q=" + list.join(",");
    // 腾讯会写入 v_sh000001 等
    const vars = list.map(function (s) { return "v_" + s; });
    return loadScript(url, { globalVars: vars, timeout: DEFAULT_TIMEOUT }).then(function (g) {
      const result = {};
      list.forEach(function (sym) {
        const raw = g["v_" + sym];
        if (!raw || typeof raw !== "string") return;
        const p = raw.split("~");
        // 腾讯格式：0名称 1代码 2现价 3昨收 4今开 5成交量 ... 31涨跌 32涨跌幅 ...
        result[sym] = {
          name: p[1] || "",
          code: p[2] || sym,
          price: parseFloat(p[3]) || 0,
          prev_close: parseFloat(p[4]) || 0,
          open: parseFloat(p[5]) || 0,
          volume: parseFloat(p[6]) || 0,
          high: parseFloat(p[33]) || 0,
          low: parseFloat(p[34]) || 0,
          amount: parseFloat(p[37]) || 0,
          pct_chg: parseFloat(p[32]) || 0,
          change: parseFloat(p[31]) || 0,
          raw: p,
        };
      });
      return result;
    });
  }

  /** 新浪行情兜底 hq.sinajs.cn */
  function loadSinaQuotes(symbols) {
    const list = (Array.isArray(symbols) ? symbols : [symbols]).map(function (s) {
      return String(s).toLowerCase();
    });
    const url = "https://hq.sinajs.cn/list=" + list.join(",");
    // 新浪写入 hq_str_sh000001
    const vars = list.map(function (s) { return "hq_str_" + s; });
    return loadScript(url, { globalVars: vars, timeout: DEFAULT_TIMEOUT }).then(function (g) {
      const result = {};
      list.forEach(function (sym) {
        const raw = g["hq_str_" + sym];
        if (!raw || typeof raw !== "string") return;
        const p = raw.split(",");
        // 0名称 1今开 2昨收 3现价 4最高 5最低 ...
        const price = parseFloat(p[3]) || 0;
        const prev = parseFloat(p[2]) || 0;
        result[sym] = {
          name: p[0] || "",
          open: parseFloat(p[1]) || 0,
          prev_close: prev,
          price: price,
          high: parseFloat(p[4]) || 0,
          low: parseFloat(p[5]) || 0,
          volume: parseFloat(p[8]) || 0,
          amount: parseFloat(p[9]) || 0,
          pct_chg: prev ? ((price - prev) / prev * 100) : 0,
          change: price - prev,
        };
      });
      return result;
    });
  }

  function loadQuotes(symbols) {
    return loadTencentQuotes(symbols).catch(function () {
      return loadSinaQuotes(symbols);
    });
  }

  global.LiveScriptLoader = {
    loadScript: loadScript,
    loadTencentQuotes: loadTencentQuotes,
    loadSinaQuotes: loadSinaQuotes,
    loadQuotes: loadQuotes,
  };
})(typeof window !== "undefined" ? window : this);

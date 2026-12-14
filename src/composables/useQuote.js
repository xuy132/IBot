import { ref, onUnmounted } from 'vue';
import { normalizeSymbol } from '../utils/quoteParser';
import { isTradingTime } from '../utils/format';

/**
 * 行情数据请求与智能轮询 Composable
 * - 盘中（北京时间 09:15~11:32, 13:00~15:05）：每 3.5 秒轮询一次
 * - 盘后/休市：降频至每 45 秒轮询一次
 */
export function useQuote() {
  const quotes = ref({});
  const loading = ref(false);
  const error = ref('');
  const lastUpdated = ref(0);

  let timer = null;
  let trackedSymbols = [];

  /**
   * 批量获取实时行情
   */
  async function fetchRealtime(symbols) {
    const list = (Array.isArray(symbols) ? symbols : String(symbols).split(','))
      .map(normalizeSymbol)
      .filter(Boolean);

    if (list.length === 0) return {};

    loading.value = true;
    try {
      const resp = await fetch(`/api/quote?type=realtime&symbol=${list.join(',')}`);
      const json = await resp.json();
      if (!resp.ok || json.code !== 0 || !json.data) {
        throw new Error(json.message || '行情接口返回异常');
      }
      quotes.value = { ...quotes.value, ...json.data };
      lastUpdated.value = json.ts || Date.now();
      error.value = '';
      return json.data;
    } catch (err) {
      error.value = err.message || '实时行情暂时不可用';
      return {};
    } finally {
      loading.value = false;
    }
  }

  /**
   * 单次获取分时数据
   */
  async function fetchMinute(symbol) {
    const sym = normalizeSymbol(symbol);
    if (!sym) throw new Error('无效的股票代码');
    const resp = await fetch(`/api/quote?type=min&symbol=${sym}`);
    const json = await resp.json();
    if (!resp.ok || json.code !== 0 || !json.data) {
      throw new Error(json.message || '分时数据获取失败');
    }
    return json.data;
  }

  /**
   * 单次获取前复权日K线数据
   */
  async function fetchKline(symbol, count = 120) {
    const sym = normalizeSymbol(symbol);
    if (!sym) throw new Error('无效的股票代码');
    const resp = await fetch(`/api/quote?type=kline&symbol=${sym}&count=${count}`);
    const json = await resp.json();
    if (!resp.ok || json.code !== 0 || !json.data) {
      throw new Error(json.message || '日K数据获取失败');
    }
    return json.data;
  }

  /**
   * 启动智能自适应轮询
   */
  function startPolling(symbolsGetter) {
    stopPolling();

    const tick = async () => {
      const syms = typeof symbolsGetter === 'function' ? symbolsGetter() : symbolsGetter;
      trackedSymbols = syms || [];
      if (trackedSymbols.length > 0) {
        await fetchRealtime(trackedSymbols);
      }
      const nextInterval = isTradingTime() ? 3500 : 45000;
      timer = setTimeout(tick, nextInterval);
    };

    tick();
  }

  function stopPolling() {
    if (timer) {
      clearTimeout(timer);
      timer = null;
    }
  }

  onUnmounted(() => {
    stopPolling();
  });

  return {
    quotes,
    loading,
    error,
    lastUpdated,
    fetchRealtime,
    fetchMinute,
    fetchKline,
    startPolling,
    stopPolling,
  };
}

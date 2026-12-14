import { ref, computed } from 'vue';
import { getBeijingDateStr } from '../utils/format';

/**
 * 读取由 GitHub Actions 定时生成的 public/data/market_state.json
 */
export function useMarketState() {
  const updatedAt = ref('');
  const market = ref({
    temperature: 50,
    advice: '正在加载市场状态...',
    up_count: 0,
    down_count: 0,
    limit_up: 0,
    limit_down: 0,
    total_amount_yi: 0,
    up_ratio: 0.5,
  });
  const signals = ref([]);
  const loading = ref(false);
  const error = ref('');

  // 检测策略数据是否超过 2 天未更新（例如周末或 Actions 异常）
  const isStale = computed(() => {
    if (!updatedAt.value) return false;
    const dataDateStr = updatedAt.value.slice(0, 10);
    const todayStr = getBeijingDateStr();
    const diffMs = new Date(todayStr).getTime() - new Date(dataDateStr).getTime();
    return diffMs > 3 * 24 * 3600 * 1000;
  });

  async function loadMarketState() {
    loading.value = true;
    error.value = '';
    try {
      // 附加时间戳参数防止浏览器缓存旧 JSON
      const resp = await fetch(`/data/market_state.json?t=${Date.now()}`);
      if (!resp.ok) {
        throw new Error(`HTTP ${resp.status}`);
      }
      const json = await resp.json();
      updatedAt.value = json.updated_at || '';
      if (json.market) {
        market.value = { ...market.value, ...json.market };
      }
      signals.value = Array.isArray(json.signals) ? json.signals : [];
    } catch (err) {
      error.value = `无法加载策略数据 (${err.message})`;
    } finally {
      loading.value = false;
    }
  }

  return {
    updatedAt,
    market,
    signals,
    loading,
    error,
    isStale,
    loadMarketState,
  };
}

import { ref, computed } from 'vue';

const DEFAULT_DISTRIBUTION = [
  { bucket: '≤-7%', count: 0, type: 'down_heavy' },
  { bucket: '-7~-3%', count: 0, type: 'down_mid' },
  { bucket: '-3~0%', count: 0, type: 'down_light' },
  { bucket: '平盘', count: 0, type: 'flat' },
  { bucket: '0~3%', count: 0, type: 'up_light' },
  { bucket: '3~7%', count: 0, type: 'up_mid' },
  { bucket: '≥7%', count: 0, type: 'up_heavy' },
];

const DEFAULT_LADDER = [
  { height: '5板', count: 0, stocks: [] },
  { height: '4板', count: 0, stocks: [] },
  { height: '3板', count: 0, stocks: [] },
  { height: '2板', count: 0, stocks: [] },
];

function normalizeSnapshot(rawSnap, fallbackDate = '') {
  const snap = rawSnap || {};
  const m = snap.market || {};
  const micro = snap.micro || {};

  const upCount = Number(m.up_count ?? 0);
  const flatCount = Number(m.flat_count ?? 0);
  const downCount = Number(m.down_count ?? 0);
  const totalBreadth = Math.max(upCount + flatCount + downCount, 1);

  return {
    date: snap.date || fallbackDate,
    updated_at: snap.updated_at || '',
    session: snap.session || 'post',
    market: {
      temperature: Number(m.temperature ?? 50),
      tag: m.tag || '震荡',
      advice: m.advice || '暂无策略建议',
      up_count: upCount,
      flat_count: flatCount,
      down_count: downCount,
      up_ratio: Number(m.up_ratio ?? upCount / totalBreadth),
      total_amount_yi: Number(m.total_amount_yi ?? 0),
    },
    micro: {
      distribution: Array.isArray(micro.distribution) && micro.distribution.length
        ? micro.distribution
        : DEFAULT_DISTRIBUTION,
      limit_up_non_st: Number(micro.limit_up_non_st ?? 0),
      limit_down_non_st: Number(micro.limit_down_non_st ?? 0),
      limit_up_one_word: Number(micro.limit_up_one_word ?? 0),
      limit_down_one_word: Number(micro.limit_down_one_word ?? 0),
      seal_rate: Number(micro.seal_rate ?? 0),
      broken_count: Number(micro.broken_count ?? 0),
      max_streak: Number(micro.max_streak ?? 0),
      streak_ladder: Array.isArray(micro.streak_ladder) && micro.streak_ladder.length
        ? micro.streak_ladder
        : DEFAULT_LADDER,
      prev_limit_up_today_pct: Number(micro.prev_limit_up_today_pct ?? 0),
      promotion_rate: Number(micro.promotion_rate ?? 0),
      recent_tags: Array.isArray(micro.recent_tags) ? micro.recent_tags : [],
    },
    signals: Array.isArray(snap.signals) ? snap.signals : [],
  };
}

export function useMarketState() {
  const rawData = ref(null);
  const selectedDate = ref('');
  const loading = ref(false);
  const error = ref('');

  const snapshotsMap = computed(() => {
    const data = rawData.value;
    if (!data) return {};
    if (data.snapshots && typeof data.snapshots === 'object') {
      return data.snapshots;
    }
    // 兼容旧单日结构兜底
    const fallbackKey = (data.updated_at || 'latest').slice(0, 10);
    return { [fallbackKey]: data };
  });

  const latestDate = computed(() => {
    const keys = Object.keys(snapshotsMap.value).sort().reverse();
    if (rawData.value?.latest && snapshotsMap.value[rawData.value.latest]) {
      return rawData.value.latest;
    }
    return keys[0] || '';
  });

  const availableDates = computed(() => {
    return Object.keys(snapshotsMap.value).sort().reverse();
  });

  const currentSnapshot = computed(() => {
    const key = selectedDate.value || latestDate.value;
    if (!key || !snapshotsMap.value[key]) {
      return normalizeSnapshot({}, '');
    }
    return normalizeSnapshot(snapshotsMap.value[key], key);
  });

  const market = computed(() => currentSnapshot.value.market);
  const micro = computed(() => currentSnapshot.value.micro);
  const signals = computed(() => currentSnapshot.value.signals);
  const updatedAt = computed(() => currentSnapshot.value.updated_at);

  const isStale = computed(() => {
    if (!updatedAt.value) return false;
    const ts = new Date(updatedAt.value.replace(' ', 'T') + '+08:00').getTime();
    if (Number.isNaN(ts)) return false;
    return Date.now() - ts > 3 * 24 * 3600 * 1000;
  });

  function selectDate(dateStr) {
    if (snapshotsMap.value[dateStr]) {
      selectedDate.value = dateStr;
    }
  }

  async function loadMarketState() {
    loading.value = true;
    error.value = '';
    try {
      const resp = await fetch(`/data/market_state.json?_t=${Date.now()}`, {
        cache: 'no-store',
      });
      if (!resp.ok) {
        throw new Error(`市场数据加载失败 (HTTP ${resp.status})`);
      }
      const json = await resp.json();
      rawData.value = json;
      if (!selectedDate.value || !snapshotsMap.value[selectedDate.value]) {
        selectedDate.value = latestDate.value;
      }
    } catch (err) {
      error.value = err.message || '无法读取市场状态快照';
    } finally {
      loading.value = false;
    }
  }

  return {
    loading,
    error,
    latestDate,
    selectedDate,
    availableDates,
    currentSnapshot,
    market,
    micro,
    signals,
    updatedAt,
    isStale,
    selectDate,
    loadMarketState,
  };
}

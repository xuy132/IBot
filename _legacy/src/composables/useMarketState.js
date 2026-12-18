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
  { height: '5板+', count: 0, stocks: [] },
  { height: '4板', count: 0, stocks: [] },
  { height: '3板', count: 0, stocks: [] },
  { height: '2板', count: 0, stocks: [] },
];

const DEFAULT_METHODOLOGY = {
  source: 'AKShare（免费数据源，含腾讯/新浪行情兜底）',
  disclaimer:
    '数据基于AKShare，与同花顺等商业终端存在口径差异，仅供观察参考',
  universe:
    '沪深京全部 A 股，排除 ST、*ST、退市整理期、成交量为 0 的停牌股',
  limit_rule:
    '按板块理论涨跌停价（主板±10%、双创±20%、北交所±30%，四舍五入至分）判定，排除 N/C 新股',
  streak_rule:
    '沿实际成交日 K 线序列回溯连续收盘涨停天数，尽量接近同花顺，但因数据源不同可能存在差异',
};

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
      suggested_pos_pct: Number(m.suggested_pos_pct ?? 50),
      valid_sample_count: Number(
        m.valid_sample_count ?? upCount + flatCount + downCount
      ),
      pool_stats: m.pool_stats || null,
      up_count: upCount,
      flat_count: flatCount,
      down_count: downCount,
      up_ratio: Number(m.up_ratio ?? upCount / totalBreadth),
      total_amount_yi: Number(m.total_amount_yi ?? 0),
    },
    micro: {
      valid_sample_count: Number(
        micro.valid_sample_count ?? m.valid_sample_count ?? 0
      ),
      distribution:
        Array.isArray(micro.distribution) && micro.distribution.length
          ? micro.distribution
          : DEFAULT_DISTRIBUTION,
      limit_up_non_st: Number(micro.limit_up_non_st ?? 0),
      limit_down_non_st: Number(micro.limit_down_non_st ?? 0),
      limit_up_one_word: Number(micro.limit_up_one_word ?? 0),
      limit_down_one_word: Number(micro.limit_down_one_word ?? 0),
      seal_rate: Number(micro.seal_rate ?? 0),
      broken_count: Number(micro.broken_count ?? 0),
      max_streak: Number(micro.max_streak ?? 0),
      streak_ladder:
        Array.isArray(micro.streak_ladder) && micro.streak_ladder.length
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
  const fallbackNotice = ref('');
  const loading = ref(false);
  const error = ref('');

  const methodology = computed(() => ({
    ...DEFAULT_METHODOLOGY,
    ...(rawData.value?.methodology || {}),
  }));

  const snapshotsMap = computed(() => {
    const data = rawData.value;
    if (!data) return {};
    if (data.snapshots && typeof data.snapshots === 'object') {
      return data.snapshots;
    }
    const fallbackKey = (data.updated_at || 'latest').slice(0, 10);
    return { [fallbackKey]: data };
  });

  const tradingCalendarSet = computed(() => {
    const cal = rawData.value?.trading_calendar;
    if (Array.isArray(cal) && cal.length > 0) {
      return new Set(cal);
    }
    return new Set(Object.keys(snapshotsMap.value));
  });

  // 时间胶囊严格只展示真实交易日且已有快照的日期（降序）
  const availableDates = computed(() => {
    const keys = Object.keys(snapshotsMap.value);
    const tradeDates = keys.filter((d) => tradingCalendarSet.value.has(d));
    const list = tradeDates.length > 0 ? tradeDates : keys;
    return list.sort().reverse();
  });

  const latestDate = computed(() => {
    if (
      rawData.value?.latest &&
      availableDates.value.includes(rawData.value.latest)
    ) {
      return rawData.value.latest;
    }
    return availableDates.value[0] || '';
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
    const ts = new Date(
      updatedAt.value.replace(' ', 'T') + '+08:00'
    ).getTime();
    if (Number.isNaN(ts)) return false;
    return Date.now() - ts > 4 * 24 * 3600 * 1000;
  });

  /**
   * 切换时间胶囊日期：
   * 若传入日期为休市日或暂无快照，自动回退到最近一个有数据的交易日并明确提示
   */
  function selectDate(dateStr) {
    fallbackNotice.value = '';
    if (!dateStr) return;

    if (availableDates.value.includes(dateStr) && snapshotsMap.value[dateStr]) {
      selectedDate.value = dateStr;
      return;
    }

    const earlier = availableDates.value.filter((d) => d <= dateStr);
    const target = earlier[0] || latestDate.value;
    if (target && snapshotsMap.value[target]) {
      selectedDate.value = target;
      fallbackNotice.value = `「${dateStr}」为非交易日或暂无快照，已自动回退至最近交易日 ${target}`;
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
      if (!selectedDate.value || !availableDates.value.includes(selectedDate.value)) {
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
    methodology,
    latestDate,
    selectedDate,
    availableDates,
    fallbackNotice,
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

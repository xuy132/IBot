<template>
  <div class="min-h-screen bg-[#070b14] text-slate-100">
    <!-- 顶部品牌与三大指数实时栏 -->
    <IndexHeader
      :quotes="quotes"
      :error="quoteError"
      @select-stock="openDrawer"
    />

    <!-- 主内容区域 -->
    <main class="mx-auto max-w-[1440px] space-y-3.5 px-3.5 py-3.5 sm:px-5">
      <div
        v-if="marketError"
        class="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-300"
      >
        {{ marketError }}
      </div>

      <!-- 主体双栏：左侧 市场温度 + 微观盘面（真实交易日时间胶囊） | 右侧 策略决策流 -->
      <div class="grid grid-cols-1 gap-3.5 xl:grid-cols-12">
        <div class="xl:col-span-6">
          <MarketTemperature
            :market="market"
            :micro="micro"
            :methodology="methodology"
            :available-dates="availableDates"
            :selected-date="selectedDate"
            :latest-date="latestDate"
            :fallback-notice="fallbackNotice"
            :updated-at="updatedAt"
            :is-stale="isStale"
            @select-date="selectDate"
          />
        </div>

        <div class="xl:col-span-6">
          <DecisionStream
            :signals="signals"
            :quotes="quotes"
            :positions="account.positions"
            :market="market"
            :auto-trade-enabled="true"
            @select-stock="openDrawer"
          />
        </div>
      </div>

      <!-- 底部：观澜量化 · 投资账簿 -->
      <PaperTrading
        :account="account"
        :operation-phase="operationPhase"
        :position-list="positionList"
        :quotes="quotes"
        :last-auto-log="lastAutoLog"
        :update-rules="updateRules"
        :export-json="exportAccountJson"
        @select-stock="openDrawer"
      />

      <!-- 页面底部显著数据口径与免责声明 -->
      <footer class="rounded-xl border border-amber-500/25 bg-slate-900/70 px-4 py-3 text-center text-[11px] leading-relaxed text-slate-300">
        <div class="font-semibold text-amber-300">
          {{ methodology?.disclaimer || '数据来源：AKShare | 与同花顺等商业终端存在统计口径差异，仅供观察与学习，不构成投资建议' }}
        </div>
        <div class="mt-1 text-[10px] text-slate-400">
          统计范围：沪深京全部 A 股（排除 ST/*ST、退市整理期及成交量为 0 的停牌股） · 交易日历严格对齐 A 股真实交易日 · 买卖双向万五计费（不足 1 万元按 1 万元计）
        </div>
      </footer>
    </main>

    <!-- 个股详情看盘抽屉 -->
    <StockDrawer
      :visible="drawerVisible"
      :stock="selectedStock"
      :quotes="quotes"
      :positions="account.positions"
      :fetch-minute="fetchMinute"
      :fetch-kline="fetchKline"
      :fetch-realtime="fetchRealtime"
      @close="drawerVisible = false"
    />
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted } from 'vue';
import IndexHeader from './components/IndexHeader.vue';
import MarketTemperature from './components/MarketTemperature.vue';
import DecisionStream from './components/DecisionStream.vue';
import StockDrawer from './components/StockDrawer.vue';
import PaperTrading from './components/PaperTrading.vue';

import { useQuote } from './composables/useQuote';
import { useMarketState } from './composables/useMarketState';
import { usePaperAccount } from './composables/usePaperAccount';
import { normalizeSymbol } from './utils/quoteParser';

const {
  quotes,
  error: quoteError,
  fetchRealtime,
  fetchMinute,
  fetchKline,
  startPolling,
} = useQuote();

const {
  methodology,
  latestDate,
  selectedDate,
  availableDates,
  fallbackNotice,
  market,
  micro,
  signals,
  updatedAt,
  isStale,
  error: marketError,
  selectDate,
  loadMarketState,
} = useMarketState();

const {
  account,
  operationPhase,
  positionList,
  holdingSymbols,
  updateRules,
  recordEquitySnapshot,
  runAutonomousEngine,
  exportAccountJson,
} = usePaperAccount();

const drawerVisible = ref(false);
const selectedStock = ref(null);
const lastAutoLog = ref('');

const allWatchSymbols = computed(() => {
  const set = new Set(['sh000001', 'sz399001', 'sz399006']);
  for (const s of signals.value) {
    const sym = normalizeSymbol(s.symbol || s.code);
    if (sym) set.add(sym);
  }
  for (const sym of holdingSymbols.value) {
    if (sym) set.add(sym);
  }
  if (drawerVisible.value && selectedStock.value?.symbol) {
    set.add(normalizeSymbol(selectedStock.value.symbol));
  }
  return Array.from(set);
});

function executeAutonomousCycle() {
  const logs = runAutonomousEngine({
    signals: signals.value,
    quotesMap: quotes.value,
    market: market.value,
  });
  if (logs.length > 0) {
    lastAutoLog.value = logs[0];
  }
}

watch(
  () => [signals.value, quotes.value, market.value],
  () => {
    executeAutonomousCycle();
  },
  { deep: true }
);

function openDrawer(stock) {
  selectedStock.value = {
    ...stock,
    symbol: normalizeSymbol(stock.symbol || stock.code),
  };
  drawerVisible.value = true;
}

onMounted(async () => {
  await loadMarketState();
  executeAutonomousCycle();
  recordEquitySnapshot(quotes.value);
  startPolling(() => allWatchSymbols.value);
});
</script>

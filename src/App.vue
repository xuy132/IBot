<template>
  <div class="min-h-screen bg-[#070b14] text-slate-100">
    <!-- 顶部三大指数实时栏 -->
    <IndexHeader
      :quotes="quotes"
      :error="quoteError"
      @select-stock="openDrawer"
    />

    <!-- 主内容区域（专业交易终端紧凑布局） -->
    <main class="mx-auto max-w-[1440px] space-y-3.5 px-3.5 py-3.5 sm:px-5">
      <div
        v-if="marketError"
        class="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-300"
      >
        {{ marketError }}
      </div>

      <!-- 主体双栏：左侧 市场温度 + 微观盘面（含时间胶囊） | 右侧 策略决策流 -->
      <div class="grid grid-cols-1 gap-3.5 xl:grid-cols-12">
        <div class="xl:col-span-6">
          <MarketTemperature
            :market="market"
            :micro="micro"
            :available-dates="availableDates"
            :selected-date="selectedDate"
            :latest-date="latestDate"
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
            :auto-trade-enabled="account.rules.autoTradeEnabled"
            @select-stock="openDrawer"
          />
        </div>
      </div>

      <!-- 底部：自动模拟账户 + 总资产曲线 + 持仓 + 成交记录 -->
      <PaperTrading
        :account="account"
        :position-list="positionList"
        :quotes="quotes"
        :last-auto-log="lastAutoLog"
        :update-rules="updateRules"
        :sell-stock="sellStock"
        :export-json="exportAccountJson"
        :import-json="importAccountJson"
        :reset-account="resetAccount"
        @select-stock="openDrawer"
      />
    </main>

    <!-- 个股详情抽屉 -->
    <StockDrawer
      :visible="drawerVisible"
      :stock="selectedStock"
      :quotes="quotes"
      :cash="account.cash"
      :positions="account.positions"
      :fetch-minute="fetchMinute"
      :fetch-kline="fetchKline"
      :fetch-realtime="fetchRealtime"
      @close="drawerVisible = false"
      @buy="handleBuy"
      @sell="handleSell"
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
  latestDate,
  selectedDate,
  availableDates,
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
  positionList,
  holdingSymbols,
  updateRules,
  recordEquitySnapshot,
  buyStock,
  sellStock,
  processAutoSignals,
  resetAccount,
  exportAccountJson,
  importAccountJson,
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

function runAutoTradeCheck() {
  if (!signals.value.length) return;
  const logs = processAutoSignals(signals.value, quotes.value);
  if (logs.length > 0) {
    lastAutoLog.value = logs[0];
  }
}

watch(
  () => [signals.value, quotes.value],
  () => {
    runAutoTradeCheck();
    recordEquitySnapshot(quotes.value);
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

function handleBuy({ symbol, name, price, shares, callback }) {
  const res = buyStock({ symbol, name, price, shares, mode: 'MANUAL', signalSource: '手动委托' });
  if (callback) callback(res);
}

function handleSell({ symbol, price, shares, callback }) {
  const res = sellStock({ symbol, price, shares });
  if (callback) callback(res);
}

onMounted(async () => {
  await loadMarketState();
  runAutoTradeCheck();
  recordEquitySnapshot(quotes.value);
  startPolling(() => allWatchSymbols.value);
});
</script>

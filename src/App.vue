<template>
  <div class="min-h-screen bg-[#090d16] text-slate-100">
    <!-- 顶部三大指数实时栏 -->
    <IndexHeader
      :quotes="quotes"
      :error="quoteError"
      @select-stock="openDrawer"
    />

    <!-- 主内容区域 -->
    <main class="mx-auto max-w-7xl space-y-5 px-4 py-5">
      <!-- 策略数据加载错误提示 -->
      <div
        v-if="marketError"
        class="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-300"
      >
        {{ marketError }}
      </div>

      <!-- 中部双栏：市场温度仪表盘 + 交易决策流 -->
      <div class="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div class="lg:col-span-5">
          <MarketTemperature
            :market="market"
            :updated-at="updatedAt"
            :is-stale="isStale"
          />
        </div>

        <div class="lg:col-span-7">
          <DecisionStream
            :signals="signals"
            :quotes="quotes"
            @select-stock="openDrawer"
          />
        </div>
      </div>

      <!-- 底部模拟实盘交易 -->
      <PaperTrading
        :account="account"
        :position-list="positionList"
        :quotes="quotes"
        :export-json="exportAccountJson"
        :import-json="importAccountJson"
        :reset-account="resetAccount"
        @select-stock="openDrawer"
      />
    </main>

    <!-- 个股详情抽屉（分时/前复权日K + 模拟下单） -->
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
import { ref, computed, onMounted } from 'vue';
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
  updatedAt,
  market,
  signals,
  error: marketError,
  isStale,
  loadMarketState,
} = useMarketState();

const {
  account,
  positionList,
  holdingSymbols,
  buyStock,
  sellStock,
  resetAccount,
  exportAccountJson,
  importAccountJson,
} = usePaperAccount();

const drawerVisible = ref(false);
const selectedStock = ref(null);

// 汇总所有需要实时轮询的代码：三大指数 + 决策流股票 + 当前持仓 + 当前打开抽屉的股票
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

function openDrawer(stock) {
  selectedStock.value = {
    ...stock,
    symbol: normalizeSymbol(stock.symbol || stock.code),
  };
  drawerVisible.value = true;
}

function handleBuy({ symbol, name, price, shares, callback }) {
  const res = buyStock({ symbol, name, price, shares });
  if (callback) callback(res);
}

function handleSell({ symbol, price, shares, callback }) {
  const res = sellStock({ symbol, price, shares });
  if (callback) callback(res);
}

onMounted(async () => {
  await loadMarketState();
  startPolling(() => allWatchSymbols.value);
});
</script>

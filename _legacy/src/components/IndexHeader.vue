<template>
  <header class="sticky top-0 z-30 border-b border-slate-800/90 bg-slate-950/95 backdrop-blur-md">
    <div class="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-2.5 px-3.5 py-2 sm:px-5">
      <!-- 左侧正式品牌标题与交易时段状态 -->
      <div class="flex items-center gap-2.5">
        <div class="flex h-7 w-7 items-center justify-center rounded-lg bg-sky-500/15 font-bold text-sky-400 ring-1 ring-sky-500/30">
          澜
        </div>
        <div>
          <div class="flex items-center gap-2">
            <h1 class="text-sm font-bold tracking-wide text-slate-100">观澜量化</h1>
            <span
              class="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium"
              :class="trading ? 'bg-red-500/15 text-red-400' : 'bg-slate-800 text-slate-400'"
            >
              <span class="h-1.5 w-1.5 rounded-full" :class="trading ? 'animate-pulse bg-red-500' : 'bg-slate-500'"></span>
              {{ trading ? '交易中 · 3.5s' : '盘后/休市 · 45s' }}
            </span>
          </div>
          <p class="text-[10px] text-slate-500">沪深京微观结构监测 · 无人干预自动投资账簿</p>
        </div>
      </div>

      <!-- 右侧三大核心指数紧凑行 -->
      <div class="flex flex-1 flex-wrap items-center justify-end gap-2 sm:gap-3">
        <button
          v-for="idx in indexList"
          :key="idx.symbol"
          type="button"
          @click="$emit('select-stock', idx)"
          class="flex items-center gap-2.5 rounded-lg border border-slate-800/90 bg-slate-900/80 px-2.5 py-1 text-left transition hover:border-slate-700 hover:bg-slate-800"
        >
          <div>
            <div class="text-[10px] text-slate-400">{{ idx.name }}</div>
            <div class="font-mono text-xs font-bold" :class="getPriceColorClass(idx.changePct)">
              {{ formatPrice(idx.price) }}
            </div>
          </div>
          <div class="text-right font-mono text-[10px]">
            <div class="font-semibold" :class="getPriceColorClass(idx.changePct)">
              {{ formatPct(idx.changePct) }}
            </div>
            <div class="text-slate-500">{{ formatAmount(idx.amountWan) }}</div>
          </div>
        </button>
      </div>
    </div>

    <div v-if="error" class="border-t border-amber-500/30 bg-amber-500/10 px-4 py-1 text-center text-[11px] text-amber-300">
      实时行情提示：{{ error }}
    </div>
  </header>
</template>

<script setup>
import { computed, ref, onMounted, onUnmounted } from 'vue';
import {
  formatPrice,
  formatPct,
  formatAmount,
  getPriceColorClass,
  isTradingTime,
} from '../utils/format';

const props = defineProps({
  quotes: {
    type: Object,
    default: () => ({}),
  },
  error: {
    type: String,
    default: '',
  },
});

defineEmits(['select-stock']);

const trading = ref(isTradingTime());
let clockTimer = null;

onMounted(() => {
  clockTimer = setInterval(() => {
    trading.value = isTradingTime();
  }, 15000);
});

onUnmounted(() => {
  if (clockTimer) clearInterval(clockTimer);
});

const INDEX_META = [
  { symbol: 'sh000001', fallbackName: '上证指数' },
  { symbol: 'sz399001', fallbackName: '深证成指' },
  { symbol: 'sz399006', fallbackName: '创业板指' },
];

const indexList = computed(() =>
  INDEX_META.map((item) => {
    const q = props.quotes[item.symbol] || {};
    return {
      symbol: item.symbol,
      name: q.name || item.fallbackName,
      price: q.price,
      change: q.change,
      changePct: q.changePct,
      amountWan: q.amountWan,
    };
  })
);
</script>

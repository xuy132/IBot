<template>
  <header class="sticky top-0 z-30 border-b border-slate-800/90 bg-slate-950/90 backdrop-blur-md">
    <div class="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-3 md:flex-row md:items-center md:justify-between">
      <!-- 左侧标题与状态标识 -->
      <div class="flex items-center justify-between md:justify-start md:gap-4">
        <div class="flex items-center gap-2.5">
          <div class="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-red-500 to-amber-500 font-bold text-white shadow-sm">
            Q
          </div>
          <div>
            <h1 class="text-base font-bold tracking-tight text-slate-100">Quant Dashboard</h1>
            <p class="text-[11px] text-slate-400">A股轻量自托管量化看板</p>
          </div>
        </div>

        <div class="flex items-center gap-2 text-xs">
          <span
            class="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 font-medium"
            :class="trading ? 'bg-red-500/15 text-red-400 border border-red-500/30' : 'bg-slate-800 text-slate-400 border border-slate-700'"
          >
            <span class="h-1.5 w-1.5 rounded-full" :class="trading ? 'bg-red-500 animate-pulse' : 'bg-slate-500'"></span>
            {{ trading ? '盘中实时' : '休市/盘后' }}
          </span>
          <span v-if="error" class="rounded bg-amber-500/15 px-2 py-0.5 text-[11px] text-amber-400">
            行情延迟
          </span>
        </div>
      </div>

      <!-- 右侧三大指数卡片 -->
      <div class="grid grid-cols-3 gap-2 sm:gap-3 md:min-w-[540px]">
        <button
          v-for="item in indexList"
          :key="item.symbol"
          type="button"
          @click="$emit('select-stock', { symbol: item.symbol, name: item.name })"
          class="group flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-900/80 px-3 py-2 text-left transition hover:border-slate-700 hover:bg-slate-800/80"
        >
          <div class="flex items-center justify-between text-xs text-slate-400">
            <span class="font-medium text-slate-300 group-hover:text-white">{{ item.name }}</span>
            <span class="hidden text-[10px] uppercase text-slate-500 sm:inline">{{ item.symbol }}</span>
          </div>

          <div class="mt-1 flex items-baseline justify-between gap-1">
            <span class="text-sm font-bold sm:text-base" :class="getPriceColorClass(item.change)">
              {{ formatPrice(item.price) }}
            </span>
            <span class="text-xs font-semibold" :class="getPriceColorClass(item.changePct)">
              {{ formatPct(item.changePct) }}
            </span>
          </div>

          <div class="mt-0.5 flex items-center justify-between text-[11px] text-slate-500">
            <span>{{ formatChange(item.change) }}</span>
            <span>{{ formatAmount(item.amount) }}</span>
          </div>
        </button>
      </div>
    </div>
  </header>
</template>

<script setup>
import { computed } from 'vue';
import {
  formatPrice,
  formatPct,
  formatChange,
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

const CORE_INDICES = [
  { symbol: 'sh000001', defaultName: '上证指数' },
  { symbol: 'sz399001', defaultName: '深证成指' },
  { symbol: 'sz399006', defaultName: '创业板指' },
];

const trading = computed(() => isTradingTime());

const indexList = computed(() =>
  CORE_INDICES.map((item) => {
    const q = props.quotes[item.symbol] || {};
    return {
      symbol: item.symbol,
      name: q.name || item.defaultName,
      price: q.price,
      change: q.change,
      changePct: q.changePct,
      amount: q.amount,
    };
  })
);
</script>

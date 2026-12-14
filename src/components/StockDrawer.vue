<template>
  <Teleport to="body">
    <div
      v-if="visible"
      class="fixed inset-0 z-50 flex items-end justify-end bg-black/70 backdrop-blur-xs sm:items-stretch"
      @click.self="$emit('close')"
    >
      <div class="flex h-[92vh] w-full flex-col overflow-y-auto border-t border-slate-800 bg-slate-950 p-4 shadow-2xl sm:h-full sm:max-w-2xl sm:border-l sm:border-t-0 sm:p-6">
        <!-- 顶部个股标题栏 -->
        <div class="flex items-start justify-between border-b border-slate-800 pb-3.5">
          <div>
            <div class="flex items-center gap-2.5">
              <h3 class="text-lg font-bold text-white">{{ displayName }}</h3>
              <span class="rounded bg-slate-800 px-2 py-0.5 font-mono text-xs text-slate-400">
                {{ symbol }}
              </span>
            </div>
            <div class="mt-1 flex items-baseline gap-3">
              <span class="text-2xl font-bold" :class="getPriceColorClass(liveQuote?.changePct)">
                ¥{{ formatPrice(currentPrice) }}
              </span>
              <span class="text-sm font-semibold" :class="getPriceColorClass(liveQuote?.changePct)">
                {{ formatChange(liveQuote?.change) }} ({{ formatPct(liveQuote?.changePct) }})
              </span>
            </div>
          </div>

          <button
            type="button"
            @click="$emit('close')"
            class="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800 hover:text-white"
          >
            关闭 ✕
          </button>
        </div>

        <!-- 开高低收与成交统计 -->
        <div class="mt-3 grid grid-cols-4 gap-2 rounded-xl border border-slate-800/80 bg-slate-900/60 p-2.5 text-xs">
          <div>
            <span class="text-slate-500">今开</span>
            <div class="mt-0.5 font-semibold text-slate-200">{{ formatPrice(liveQuote?.open) }}</div>
          </div>
          <div>
            <span class="text-slate-500">昨收</span>
            <div class="mt-0.5 font-semibold text-slate-200">{{ formatPrice(liveQuote?.preClose) }}</div>
          </div>
          <div>
            <span class="text-slate-500">最高</span>
            <div class="mt-0.5 font-semibold text-red-400">{{ formatPrice(liveQuote?.high) }}</div>
          </div>
          <div>
            <span class="text-slate-500">最低</span>
            <div class="mt-0.5 font-semibold text-emerald-400">{{ formatPrice(liveQuote?.low) }}</div>
          </div>
        </div>

        <!-- 图表周期切换栏 -->
        <div class="mt-4 flex items-center justify-between">
          <div class="inline-flex rounded-lg border border-slate-800 bg-slate-900 p-0.5 text-xs">
            <button
              type="button"
              @click="chartMode = 'min'"
              class="rounded-md px-3 py-1 font-medium transition"
              :class="chartMode === 'min' ? 'bg-sky-600 text-white' : 'text-slate-400 hover:text-slate-200'"
            >
              分时走势
            </button>
            <button
              type="button"
              @click="chartMode = 'kline'"
              class="rounded-md px-3 py-1 font-medium transition"
              :class="chartMode === 'kline' ? 'bg-sky-600 text-white' : 'text-slate-400 hover:text-slate-200'"
            >
              前复权日K (120日)
            </button>
          </div>

          <span class="text-[11px] text-slate-500">
            {{ chartLoading ? '图表加载中...' : 'TradingView Lightweight Charts' }}
          </span>
        </div>

        <!-- Lightweight Charts 图表容器 -->
        <div class="relative mt-2.5 h-72 w-full overflow-hidden rounded-xl border border-slate-800 bg-slate-900/50">
          <div ref="chartContainerRef" class="h-full w-full"></div>
          <div
            v-if="chartError"
            class="absolute inset-0 flex items-center justify-center bg-slate-950/80 text-xs text-amber-400"
          >
            {{ chartError }}
          </div>
        </div>

        <!-- 模拟交易下单面板 -->
        <div class="mt-4 rounded-2xl border border-slate-800 bg-slate-900/80 p-4">
          <div class="flex items-center justify-between">
            <h4 class="text-sm font-bold text-slate-100">模拟实盘委托</h4>
            <div class="text-xs text-slate-400">
              可用资金：<span class="font-semibold text-amber-400">¥{{ formatPrice(cash) }}</span>
            </div>
          </div>

          <!-- 当前持仓提示 -->
          <div
            v-if="currentPosition"
            class="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-950/80 px-3 py-2 text-xs"
          >
            <span class="text-slate-300">
              当前持仓：<strong>{{ currentPosition.shares }}</strong> 股（成本 ¥{{ formatPrice(currentPosition.avgCost, 3) }}）
            </span>
            <span class="text-sky-400">
              T+1 可卖：<strong>{{ currentPosition.availableShares }}</strong> 股
            </span>
          </div>

          <!-- 买卖方向切换 -->
          <div class="mt-3 grid grid-cols-2 gap-2">
            <button
              type="button"
              @click="orderSide = 'BUY'"
              class="rounded-lg py-2 text-xs font-bold transition"
              :class="orderSide === 'BUY' ? 'bg-red-600 text-white' : 'bg-slate-800 text-slate-400 hover:text-slate-200'"
            >
              买入 (做多)
            </button>
            <button
              type="button"
              @click="orderSide = 'SELL'"
              class="rounded-lg py-2 text-xs font-bold transition"
              :class="orderSide === 'SELL' ? 'bg-emerald-600 text-white' : 'bg-slate-800 text-slate-400 hover:text-slate-200'"
            >
              卖出 (平仓)
            </button>
          </div>

          <!-- 价格与股数输入 -->
          <div class="mt-3 grid grid-cols-2 gap-3 text-xs">
            <div>
              <label class="text-slate-400">委托价格 (元)</label>
              <input
                v-model.number="orderPrice"
                type="number"
                step="0.01"
                min="0.01"
                class="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm font-semibold text-white focus:border-sky-500 focus:outline-none"
              />
            </div>

            <div>
              <label class="text-slate-400">委托数量 (100股整数倍)</label>
              <input
                v-model.number="orderShares"
                type="number"
                step="100"
                min="100"
                class="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm font-semibold text-white focus:border-sky-500 focus:outline-none"
              />
            </div>
          </div>

          <!-- 快捷仓位按钮 -->
          <div class="mt-2.5 flex items-center gap-2 text-[11px]">
            <span class="text-slate-500">快捷数量：</span>
            <button
              v-for="ratio in [0.25, 0.5, 1]"
              :key="ratio"
              type="button"
              @click="applyQuickRatio(ratio)"
              class="rounded border border-slate-700 bg-slate-950 px-2 py-0.5 text-slate-300 hover:border-slate-500"
            >
              {{ ratio === 1 ? '全仓/全卖' : `${ratio * 100}%` }}
            </button>
          </div>

          <!-- 预估金额与手续费 -->
          <div class="mt-3 flex items-center justify-between border-t border-slate-800 pt-2.5 text-xs text-slate-400">
            <span>预估成交额：¥{{ formatPrice(estAmount) }}</span>
            <span>预估税费：¥{{ formatPrice(estFee) }}</span>
          </div>

          <button
            type="button"
            @click="submitOrder"
            class="mt-3 w-full rounded-xl py-2.5 text-sm font-bold text-white shadow transition"
            :class="orderSide === 'BUY' ? 'bg-red-600 hover:bg-red-500' : 'bg-emerald-600 hover:bg-emerald-500'"
          >
            {{ orderSide === 'BUY' ? '确认模拟买入' : '确认模拟卖出' }}
          </button>

          <p
            v-if="feedbackMsg"
            class="mt-2 rounded-lg px-3 py-1.5 text-xs"
            :class="feedbackOk ? 'bg-emerald-500/15 text-emerald-300' : 'bg-red-500/15 text-red-300'"
          >
            {{ feedbackMsg }}
          </p>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup>
import { ref, computed, watch, nextTick, onUnmounted } from 'vue';
import { createChart, ColorType } from 'lightweight-charts';
import { formatPrice, formatPct, formatChange, getPriceColorClass, getBeijingDateStr } from '../utils/format';
import { minuteStrToChartTimestamp } from '../utils/quoteParser';
import { calcBuyFee, calcSellFee } from '../utils/tradingRules';

const props = defineProps({
  visible: { type: Boolean, default: false },
  stock: { type: Object, default: null },
  quotes: { type: Object, default: () => ({}) },
  cash: { type: Number, default: 100000 },
  positions: { type: Object, default: () => ({}) },
  fetchMinute: { type: Function, required: true },
  fetchKline: { type: Function, required: true },
  fetchRealtime: { type: Function, required: true },
});

const emit = defineEmits(['close', 'buy', 'sell']);

const chartContainerRef = ref(null);
let chart = null;

const chartMode = ref('min');
const chartLoading = ref(false);
const chartError = ref('');

const orderSide = ref('BUY');
const orderPrice = ref(0);
const orderShares = ref(100);
const feedbackMsg = ref('');
const feedbackOk = ref(true);

const symbol = computed(() => props.stock?.symbol || '');
const liveQuote = computed(() => props.quotes[symbol.value] || null);
const displayName = computed(() => liveQuote.value?.name || props.stock?.liveName || props.stock?.name || symbol.value);
const currentPrice = computed(() => liveQuote.value?.price || props.stock?.livePrice || props.stock?.price || 0);
const currentPosition = computed(() => props.positions[symbol.value] || null);

const estAmount = computed(() => Number(((orderPrice.value || 0) * (orderShares.value || 0)).toFixed(2)));
const estFee = computed(() =>
  orderSide.value === 'BUY' ? calcBuyFee(estAmount.value) : calcSellFee(estAmount.value)
);

function destroyChart() {
  if (chart) {
    chart.remove();
    chart = null;
  }
}

async function renderChart() {
  if (!props.visible || !symbol.value) return;
  await nextTick();
  if (!chartContainerRef.value) return;

  destroyChart();
  chartLoading.value = true;
  chartError.value = '';

  try {
    chart = createChart(chartContainerRef.value, {
      layout: {
        background: { type: ColorType.Solid, color: '#0f172a' },
        textColor: '#94a3b8',
      },
      grid: {
        vertLines: { color: '#1e293b' },
        horzLines: { color: '#1e293b' },
      },
      width: chartContainerRef.value.clientWidth,
      height: chartContainerRef.value.clientHeight,
      timeScale: {
        borderColor: '#334155',
        timeVisible: chartMode.value === 'min',
      },
      rightPriceScale: {
        borderColor: '#334155',
      },
    });

    if (chartMode.value === 'min') {
      const minData = await props.fetchMinute(symbol.value);
      const todayStr = getBeijingDateStr();
      const seriesData = (minData.points || []).map((pt) => ({
        time: minuteStrToChartTimestamp(pt.time, todayStr),
        value: pt.price,
      }));

      if (seriesData.length === 0) {
        throw new Error('暂无当日分时成交点位');
      }

      const areaSeries = chart.addAreaSeries({
        lineColor: '#38bdf8',
        topColor: 'rgba(56, 189, 248, 0.32)',
        bottomColor: 'rgba(56, 189, 248, 0.02)',
        lineWidth: 2,
      });
      areaSeries.setData(seriesData);

      // 绘制昨收基准线
      if (minData.preClose > 0) {
        areaSeries.createPriceLine({
          price: minData.preClose,
          color: '#64748b',
          lineWidth: 1,
          lineStyle: 2,
          axisLabelVisible: true,
          title: '昨收',
        });
      }
      chart.timeScale().fitContent();
    } else {
      const klineData = await props.fetchKline(symbol.value, 120);
      const candles = (klineData.klines || []).map((k) => ({
        time: k.time,
        open: k.open,
        high: k.high,
        low: k.low,
        close: k.close,
      }));

      if (candles.length === 0) {
        throw new Error('暂无前复权日K线数据');
      }

      // A股红涨绿跌配色
      const candleSeries = chart.addCandlestickSeries({
        upColor: '#ef4444',
        downColor: '#22c55e',
        borderUpColor: '#ef4444',
        borderDownColor: '#22c55e',
        wickUpColor: '#ef4444',
        wickDownColor: '#22c55e',
      });
      candleSeries.setData(candles);
      chart.timeScale().fitContent();
    }
  } catch (err) {
    chartError.value = err.message || '图表渲染失败';
  } finally {
    chartLoading.value = false;
  }
}

function applyQuickRatio(ratio) {
  if (orderSide.value === 'BUY') {
    const p = Number(orderPrice.value);
    if (p <= 0) return;
    const maxLots = Math.floor((props.cash * ratio) / (p * 100.06));
    orderShares.value = Math.max(100, maxLots * 100);
  } else {
    const avail = currentPosition.value?.availableShares || 0;
    const targetLots = Math.floor((avail * ratio) / 100);
    orderShares.value = Math.max(100, targetLots * 100);
  }
}

function submitOrder() {
  feedbackMsg.value = '';
  if (orderSide.value === 'BUY') {
    emit('buy', {
      symbol: symbol.value,
      name: displayName.value,
      price: orderPrice.value,
      shares: orderShares.value,
      callback: (res) => {
        feedbackOk.value = res.ok;
        feedbackMsg.value = res.message;
      },
    });
  } else {
    emit('sell', {
      symbol: symbol.value,
      price: orderPrice.value,
      shares: orderShares.value,
      callback: (res) => {
        feedbackOk.value = res.ok;
        feedbackMsg.value = res.message;
      },
    });
  }
}

watch(
  () => [props.visible, symbol.value],
  async ([isOpen, sym]) => {
    feedbackMsg.value = '';
    if (isOpen && sym) {
      await props.fetchRealtime([sym]);
      orderPrice.value = Number(currentPrice.value) || 0;
      orderShares.value = 100;
      renderChart();
    } else {
      destroyChart();
    }
  }
);

watch(chartMode, () => {
  if (props.visible) {
    renderChart();
  }
});

onUnmounted(() => {
  destroyChart();
});
</script>

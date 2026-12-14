<template>
  <div v-if="visible" class="fixed inset-0 z-50 flex justify-end bg-black/70 backdrop-blur-xs" @click.self="$emit('close')">
    <div class="flex h-full w-full max-w-2xl flex-col border-l border-slate-800 bg-slate-950 p-4 text-xs shadow-2xl">
      <!-- 顶部股票信息 -->
      <div class="flex items-start justify-between border-b border-slate-800 pb-3">
        <div>
          <div class="flex items-center gap-2">
            <h3 class="text-base font-bold text-white">{{ displayName }}</h3>
            <span class="rounded bg-slate-800 px-2 py-0.5 font-mono text-xs text-slate-400">{{ symbol }}</span>
            <span v-if="stock?.strategy" class="rounded bg-amber-500/15 px-2 py-0.5 text-[10px] text-amber-300">
              {{ stock.strategy }}
            </span>
          </div>
          <div class="mt-1.5 flex items-baseline gap-3 font-mono">
            <span class="text-xl font-bold" :class="getPriceColorClass(liveQuote?.changePct)">
              ¥{{ formatPrice(currentPrice) }}
            </span>
            <span class="text-xs font-semibold" :class="getPriceColorClass(liveQuote?.changePct)">
              {{ formatChange(liveQuote?.change) }} ({{ formatPct(liveQuote?.changePct) }})
            </span>
            <span class="text-[11px] text-slate-400">
              高 {{ formatPrice(liveQuote?.high) }} / 低 {{ formatPrice(liveQuote?.low) }}
            </span>
          </div>
        </div>

        <button
          type="button"
          @click="$emit('close')"
          class="rounded-lg border border-slate-700 px-2.5 py-1 text-slate-300 hover:bg-slate-800 hover:text-white"
        >
          关闭
        </button>
      </div>

      <!-- 图表切换 Tabs -->
      <div class="mt-3 flex items-center justify-between">
        <div class="flex gap-1.5 rounded-lg bg-slate-900 p-1">
          <button
            type="button"
            @click="switchTab('min')"
            class="rounded-md px-3 py-1 font-medium transition"
            :class="activeTab === 'min' ? 'bg-sky-600 text-white' : 'text-slate-400 hover:text-slate-200'"
          >
            当日分时
          </button>
          <button
            type="button"
            @click="switchTab('kline')"
            class="rounded-md px-3 py-1 font-medium transition"
            :class="activeTab === 'kline' ? 'bg-sky-600 text-white' : 'text-slate-400 hover:text-slate-200'"
          >
            前复权日K (120日)
          </button>
        </div>
        <span v-if="chartLoading" class="text-[11px] text-slate-400">加载图表中...</span>
      </div>

      <!-- Lightweight Charts 容器 -->
      <div class="relative mt-2.5 h-72 w-full overflow-hidden rounded-lg border border-slate-800 bg-slate-900/50">
        <div ref="chartContainer" class="h-full w-full"></div>
        <div v-if="chartError" class="absolute inset-0 flex items-center justify-center bg-slate-950/80 text-amber-400">
          {{ chartError }}
        </div>
      </div>

      <!-- 策略止盈止损参数 & 自动账簿持仓观察面板（无人干预） -->
      <div class="mt-4 rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
        <div class="flex items-center justify-between">
          <span class="font-bold text-slate-200">策略风控锚点与自动账簿状态</span>
          <span class="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-amber-300">
            无人干预模式 · 仅观察策略执行
          </span>
        </div>

        <div class="mt-3 grid grid-cols-3 gap-2 font-mono text-[11px]">
          <div class="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
            <div class="text-[10px] text-slate-400">策略止损触发位</div>
            <div class="mt-0.5 text-sm font-bold text-emerald-400">
              ¥{{ formatPrice(activeStopLoss) }}
            </div>
          </div>

          <div class="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
            <div class="text-[10px] text-slate-400">策略目标止盈位</div>
            <div class="mt-0.5 text-sm font-bold text-red-400">
              ¥{{ formatPrice(activeTakeProfit) }}
            </div>
          </div>

          <div class="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
            <div class="text-[10px] text-slate-400">账簿持仓状态</div>
            <div class="mt-0.5 text-sm font-bold text-sky-400">
              {{ currentPosition ? `${currentPosition.shares} 股` : '未持仓' }}
            </div>
          </div>
        </div>

        <div v-if="currentPosition" class="mt-2.5 rounded-lg bg-slate-950/80 px-3 py-2 font-mono text-[11px] text-slate-300">
          含费成本: ¥{{ formatPrice(currentPosition.avgCost, 3) }} · T+1可卖: {{ currentPosition.availableShares }} 股 · 来源: {{ currentPosition.signalSource }}
        </div>
        <p v-else-if="stock?.reason" class="mt-2.5 text-[11px] leading-relaxed text-slate-400">
          策略逻辑：{{ stock.reason }}
        </p>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch, nextTick, onUnmounted } from 'vue';
import { createChart, ColorType } from 'lightweight-charts';
import { formatPrice, formatPct, formatChange, getPriceColorClass } from '../utils/format';
import { normalizeSymbol, minuteStrToTimestamp, dateStrToTimestamp } from '../utils/quoteParser';

const props = defineProps({
  visible: Boolean,
  stock: Object,
  quotes: Object,
  positions: Object,
  fetchMinute: Function,
  fetchKline: Function,
  fetchRealtime: Function,
});

defineEmits(['close']);

const activeTab = ref('min');
const chartContainer = ref(null);
const chartLoading = ref(false);
const chartError = ref('');

let chartInstance = null;

const symbol = computed(() => normalizeSymbol(props.stock?.symbol || props.stock?.code || ''));
const liveQuote = computed(() => props.quotes?.[symbol.value] || null);
const displayName = computed(() => liveQuote.value?.name || props.stock?.liveName || props.stock?.name || symbol.value);
const currentPrice = computed(() => Number(liveQuote.value?.price) || Number(props.stock?.livePrice) || Number(props.stock?.price) || 0);
const currentPosition = computed(() => props.positions?.[symbol.value] || null);

const activeStopLoss = computed(() => {
  if (currentPosition.value?.stopLoss) return currentPosition.value.stopLoss;
  if (props.stock?.stop_loss) return props.stock.stop_loss;
  return currentPrice.value > 0 ? currentPrice.value * 0.94 : 0;
});

const activeTakeProfit = computed(() => {
  if (currentPosition.value?.takeProfit) return currentPosition.value.takeProfit;
  if (props.stock?.take_profit) return props.stock.take_profit;
  return currentPrice.value > 0 ? currentPrice.value * 1.12 : 0;
});

function destroyChart() {
  if (chartInstance) {
    chartInstance.remove();
    chartInstance = null;
  }
}

async function renderChart() {
  if (!props.visible || !symbol.value) return;
  await nextTick();
  if (!chartContainer.value) return;

  destroyChart();
  chartError.value = '';
  chartLoading.value = true;

  try {
    chartInstance = createChart(chartContainer.value, {
      width: chartContainer.value.clientWidth,
      height: chartContainer.value.clientHeight,
      layout: {
        background: { type: ColorType.Solid, color: '#0f172a' },
        textColor: '#94a3b8',
      },
      grid: {
        vertLines: { color: '#1e293b' },
        horzLines: { color: '#1e293b' },
      },
      timeScale: {
        timeVisible: activeTab.value === 'min',
        secondsVisible: false,
        borderColor: '#334155',
      },
      rightPriceScale: {
        borderColor: '#334155',
      },
    });

    if (activeTab.value === 'min') {
      const res = await props.fetchMinute(symbol.value);
      const points = res?.points || [];
      if (points.length === 0) {
        chartError.value = '暂无当日分时数据';
        return;
      }

      const lineSeries = chartInstance.addLineSeries({
        color: '#38bdf8',
        lineWidth: 2,
      });

      const lineData = points.map((p) => ({
        time: minuteStrToTimestamp(res.date, p.time),
        value: p.price,
      }));
      lineSeries.setData(lineData);

      if (res.prevClose > 0) {
        lineSeries.createPriceLine({
          price: res.prevClose,
          color: '#64748b',
          lineWidth: 1,
          lineStyle: 2,
          axisLabelVisible: true,
          title: '昨收',
        });
      }
      chartInstance.timeScale().fitContent();
    } else {
      const res = await props.fetchKline(symbol.value, 120);
      const bars = res?.bars || [];
      if (bars.length === 0) {
        chartError.value = '暂无历史日K数据';
        return;
      }

      const candleSeries = chartInstance.addCandlestickSeries({
        upColor: '#ef4444',
        downColor: '#10b981',
        borderUpColor: '#ef4444',
        borderDownColor: '#10b981',
        wickUpColor: '#ef4444',
        wickDownColor: '#10b981',
      });

      const candleData = bars.map((b) => ({
        time: dateStrToTimestamp(b.date),
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
      }));
      candleSeries.setData(candleData);
      chartInstance.timeScale().fitContent();
    }
  } catch (err) {
    chartError.value = err.message || '图表渲染失败';
  } finally {
    chartLoading.value = false;
  }
}

function switchTab(tab) {
  if (activeTab.value === tab) return;
  activeTab.value = tab;
  renderChart();
}

watch(
  () => [props.visible, symbol.value],
  async ([isVis, sym]) => {
    if (isVis && sym) {
      activeTab.value = 'min';
      if (!liveQuote.value && props.fetchRealtime) {
        await props.fetchRealtime([sym]);
      }
      await renderChart();
    } else {
      destroyChart();
    }
  }
);

onUnmounted(() => {
  destroyChart();
});
</script>

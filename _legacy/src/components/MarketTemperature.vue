<template>
  <section class="flex flex-col gap-3 rounded-xl border border-slate-800 bg-slate-900/80 p-3.5 text-xs">
    <!-- 顶部：真实交易日时间胶囊 + 有效样本数 -->
    <div class="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/90 pb-2.5">
      <div class="flex flex-wrap items-center gap-1.5">
        <span class="mr-0.5 text-[11px] font-semibold tracking-wide text-slate-400">⏳ 交易日时间胶囊</span>
        <button
          v-for="d in availableDates"
          :key="d"
          type="button"
          @click="$emit('select-date', d)"
          class="rounded-md px-2 py-0.5 font-mono text-[11px] transition"
          :class="
            d === selectedDate
              ? 'bg-sky-600 font-bold text-white shadow-sm'
              : 'border border-slate-800 bg-slate-950/80 text-slate-400 hover:border-slate-700 hover:text-slate-200'
          "
        >
          {{ d }}{{ d === latestDate ? ' · 最新' : '' }}
        </button>

        <input
          type="date"
          :value="selectedDate"
          @change="$emit('select-date', $event.target.value)"
          title="选择日期（非交易日自动回退至最近交易日）"
          class="ml-1 rounded border border-slate-800 bg-slate-950 px-1.5 py-0.5 font-mono text-[10px] text-slate-400 focus:border-sky-500 focus:outline-none"
        />
      </div>

      <div class="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
        <span
          class="rounded border border-slate-800 bg-slate-950 px-1.5 py-0.5 font-mono text-[10px] text-sky-300"
          title="沪深京全部A股剔除 ST/*ST、退市整理及成交量为0停牌股后的有效样本"
        >
          有效样本: {{ market.valid_sample_count || 0 }} 只
        </span>
        <span class="text-[10px] text-slate-500">更新: {{ updatedAt || '--' }}</span>
      </div>
    </div>

    <!-- 休市日期自动回退提示条 -->
    <div
      v-if="fallbackNotice"
      class="rounded-lg border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-[11px] text-amber-300"
    >
      {{ fallbackNotice }}
    </div>

    <!-- 显著口径声明 -->
    <div class="rounded-lg border border-amber-500/20 bg-amber-950/20 px-2.5 py-1.5 text-[10px] leading-relaxed text-amber-200/90">
      <strong>口径声明：</strong>{{ methodology?.disclaimer || '数据基于AKShare，与同花顺等商业终端存在口径差异，仅供观察参考' }}
      <span class="ml-1 text-slate-400">
        · 样本池：沪深京剔除 ST/*ST、退市整理及 0 成交停牌股
      </span>
    </div>

    <!-- 近几日情绪标签轨迹 -->
    <div v-if="micro.recent_tags?.length" class="flex items-center justify-between gap-2 rounded-lg bg-slate-950/75 px-2.5 py-1.5">
      <span class="shrink-0 text-[11px] text-slate-400">情绪周期轨迹</span>
      <div class="flex flex-wrap items-center gap-1.5">
        <template v-for="(item, idx) in micro.recent_tags" :key="item.date + idx">
          <span
            class="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium"
            :class="getTagStyleClass(item.tag)"
          >
            <span class="font-mono text-[10px] opacity-80">{{ item.date }}</span>
            <span>{{ item.tag }}</span>
            <span class="font-mono text-[10px]">{{ item.temp }}°</span>
          </span>
          <span v-if="idx < micro.recent_tags.length - 1" class="text-[10px] text-slate-600">→</span>
        </template>
      </div>
    </div>

    <!-- 主体上半区：温度仪表盘 + 广度/量能/仓位建议 -->
    <div class="grid grid-cols-1 gap-3 sm:grid-cols-12">
      <div class="flex flex-col items-center justify-center rounded-lg border border-slate-800/80 bg-slate-950/60 p-2 sm:col-span-5">
        <div class="flex w-full items-center justify-between px-1">
          <span class="text-[11px] font-semibold text-slate-300">市场温度</span>
          <span class="rounded px-1.5 py-0.5 text-[11px] font-bold" :class="getTagStyleClass(market.tag)">
            {{ market.tag }}
          </span>
        </div>
        <div ref="gaugeRef" class="h-36 w-full"></div>
      </div>

      <div class="flex flex-col justify-between gap-2 rounded-lg border border-slate-800/80 bg-slate-950/60 p-2.5 sm:col-span-7">
        <div>
          <div class="flex items-center justify-between text-[11px]">
            <span class="font-semibold text-red-400">涨 {{ market.up_count }}</span>
            <span class="text-slate-400">平 {{ market.flat_count }}</span>
            <span class="font-semibold text-emerald-400">跌 {{ market.down_count }}</span>
          </div>
          <div class="mt-1 flex h-2 w-full overflow-hidden rounded-full bg-slate-800">
            <div class="bg-red-500 transition-all" :style="{ width: `${breadthPct.up}%` }"></div>
            <div class="bg-slate-500 transition-all" :style="{ width: `${breadthPct.flat}%` }"></div>
            <div class="bg-emerald-500 transition-all" :style="{ width: `${breadthPct.down}%` }"></div>
          </div>
          <div class="mt-1 flex justify-between font-mono text-[10px] text-slate-500">
            <span>占比 {{ breadthPct.up.toFixed(1) }}%</span>
            <span>有效成交: <strong class="text-slate-200">{{ market.total_amount_yi }}亿</strong></span>
            <span>占比 {{ breadthPct.down.toFixed(1) }}%</span>
          </div>
        </div>

        <div class="rounded-md border border-sky-500/20 bg-sky-950/20 px-2.5 py-2">
          <div class="flex items-center justify-between text-[10px] font-semibold tracking-wider text-sky-400">
            <span>温度预判与仓位参考</span>
            <span class="font-mono text-amber-300">建议上限 {{ market.suggested_pos_pct || 50 }}%</span>
          </div>
          <div class="mt-0.5 text-xs font-semibold leading-snug text-slate-100">
            {{ market.advice }}
          </div>
        </div>
      </div>
    </div>

    <!-- 微观盘面指标矩阵 -->
    <div class="grid grid-cols-3 gap-1.5 sm:grid-cols-6">
      <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 px-2 py-1.5">
        <div class="text-[10px] text-slate-400">涨/跌停(非ST)</div>
        <div class="mt-0.5 font-mono text-xs font-bold">
          <span class="text-red-400">{{ micro.limit_up_non_st }}</span>
          <span class="mx-0.5 text-slate-600">/</span>
          <span class="text-emerald-400">{{ micro.limit_down_non_st }}</span>
        </div>
      </div>

      <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 px-2 py-1.5">
        <div class="text-[10px] text-slate-400">一字涨/跌停</div>
        <div class="mt-0.5 font-mono text-xs font-bold">
          <span class="text-red-400">{{ micro.limit_up_one_word }}</span>
          <span class="mx-0.5 text-slate-600">/</span>
          <span class="text-emerald-400">{{ micro.limit_down_one_word }}</span>
        </div>
      </div>

      <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 px-2 py-1.5">
        <div class="text-[10px] text-slate-400">封板率 / 炸板</div>
        <div class="mt-0.5 font-mono text-xs font-bold text-slate-100">
          <span>{{ micro.seal_rate }}%</span>
          <span class="ml-1 text-[11px] text-amber-400">炸{{ micro.broken_count }}</span>
        </div>
      </div>

      <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 px-2 py-1.5">
        <div class="text-[10px] text-slate-400">最高连板高度</div>
        <div class="mt-0.5 font-mono text-xs font-bold text-red-400">
          {{ micro.max_streak }} 连板
        </div>
      </div>

      <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 px-2 py-1.5">
        <div class="text-[10px] text-slate-400">昨停今表现</div>
        <div class="mt-0.5 font-mono text-xs font-bold" :class="getPriceColorClass(micro.prev_limit_up_today_pct)">
          {{ formatPct(micro.prev_limit_up_today_pct) }}
        </div>
      </div>

      <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 px-2 py-1.5">
        <div class="text-[10px] text-slate-400">连板晋级率</div>
        <div class="mt-0.5 font-mono text-xs font-bold text-sky-400">
          {{ micro.promotion_rate }}%
        </div>
      </div>
    </div>

    <!-- 涨跌幅分布直方图（7档） -->
    <div class="rounded-lg border border-slate-800/80 bg-slate-950/60 p-2.5">
      <div class="flex items-center justify-between">
        <span class="text-[11px] font-semibold text-slate-300">涨跌幅分布直方图 (7档)</span>
        <span class="text-[10px] text-slate-500">有效样本 {{ micro.valid_sample_count || market.valid_sample_count || 0 }} 只</span>
      </div>
      <div ref="distChartRef" class="mt-1 h-32 w-full"></div>
    </div>

    <!-- 连板梯队分布 -->
    <div class="rounded-lg border border-slate-800/80 bg-slate-950/60 p-2.5">
      <div class="mb-2 flex items-center justify-between">
        <span class="text-[11px] font-semibold text-slate-300">连板梯队分布</span>
        <span class="text-[10px] text-slate-500">尽量接近同花顺口径，免费源可能存在差异</span>
      </div>
      <div class="space-y-1.5">
        <div
          v-for="tier in micro.streak_ladder"
          :key="tier.height"
          class="grid grid-cols-12 items-center gap-2 text-[11px]"
        >
          <span class="col-span-2 font-mono font-bold text-slate-300">{{ tier.height }}</span>
          <div class="col-span-5 h-3 overflow-hidden rounded bg-slate-800/90">
            <div
              class="h-full rounded bg-gradient-to-r from-red-600 to-amber-500 transition-all"
              :style="{ width: `${getLadderWidthPct(tier.count)}%` }"
            ></div>
          </div>
          <div class="col-span-5 flex items-center justify-end gap-1 truncate text-right">
            <span class="font-mono font-bold text-red-400">{{ tier.count }}家</span>
            <span v-if="tier.stocks?.length" class="truncate text-[10px] text-slate-400">
              ({{ tier.stocks.slice(0, 2).join('、') }})
            </span>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup>
import { ref, computed, watch, onMounted, onUnmounted } from 'vue';
import * as echarts from 'echarts';
import { formatPct, getPriceColorClass } from '../utils/format';

const props = defineProps({
  market: { type: Object, required: true },
  micro: { type: Object, required: true },
  methodology: { type: Object, default: () => ({}) },
  availableDates: { type: Array, default: () => [] },
  selectedDate: { type: String, default: '' },
  latestDate: { type: String, default: '' },
  fallbackNotice: { type: String, default: '' },
  updatedAt: { type: String, default: '' },
  isStale: { type: Boolean, default: false },
});

defineEmits(['select-date']);

const gaugeRef = ref(null);
const distChartRef = ref(null);
let gaugeChart = null;
let distChart = null;

const breadthPct = computed(() => {
  const up = Number(props.market?.up_count ?? 0);
  const flat = Number(props.market?.flat_count ?? 0);
  const down = Number(props.market?.down_count ?? 0);
  const total = Math.max(up + flat + down, 1);
  return {
    up: (up / total) * 100,
    flat: (flat / total) * 100,
    down: (down / total) * 100,
  };
});

const maxLadderCount = computed(() => {
  const counts = (props.micro?.streak_ladder || []).map((t) => Number(t.count || 0));
  return Math.max(...counts, 1);
});

function getLadderWidthPct(count) {
  const n = Number(count || 0);
  if (n <= 0) return 0;
  return Math.min(100, Math.max(8, Math.round((n / maxLadderCount.value) * 100)));
}

function getTagStyleClass(tag) {
  switch (tag) {
    case '过热':
      return 'bg-red-500/20 text-red-300 border border-red-500/40';
    case '主升':
      return 'bg-rose-500/15 text-rose-400 border border-rose-500/30';
    case '启动':
      return 'bg-amber-500/15 text-amber-300 border border-amber-500/30';
    case '分歧':
      return 'bg-sky-500/15 text-sky-300 border border-sky-500/30';
    case '冰点':
      return 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30';
    default:
      return 'bg-slate-800 text-slate-300 border border-slate-700';
  }
}

function getBucketColor(type, bucketLabel) {
  if (type === 'flat' || bucketLabel === '平盘') return '#64748b';
  if (String(type).startsWith('up')) {
    return type === 'up_heavy' ? '#ef4444' : type === 'up_mid' ? '#f87171' : '#fca5a5';
  }
  return type === 'down_heavy' ? '#10b981' : type === 'down_mid' ? '#34d399' : '#6ee7b7';
}

function renderGauge() {
  if (!gaugeRef.value) return;
  if (!gaugeChart) {
    gaugeChart = echarts.init(gaugeRef.value);
  }
  const val = Number(props.market?.temperature ?? 50);

  gaugeChart.setOption({
    series: [
      {
        type: 'gauge',
        startAngle: 205,
        endAngle: -25,
        min: 0,
        max: 100,
        radius: '100%',
        center: ['50%', '62%'],
        axisLine: {
          lineStyle: {
            width: 10,
            color: [
              [0.3, '#10b981'],
              [0.55, '#f59e0b'],
              [1, '#ef4444'],
            ],
          },
        },
        pointer: {
          length: '55%',
          width: 4,
          itemStyle: { color: '#f8fafc' },
        },
        axisTick: { show: false },
        splitLine: { length: 7, lineStyle: { color: '#475569', width: 1.5 } },
        axisLabel: { color: '#64748b', fontSize: 9, distance: 12 },
        detail: {
          fontSize: 20,
          fontWeight: 'bold',
          offsetCenter: [0, '8%'],
          formatter: '{value}°',
          color: '#f8fafc',
        },
        data: [{ value: val }],
      },
    ],
  });
}

function renderDistributionChart() {
  if (!distChartRef.value) return;
  if (!distChart) {
    distChart = echarts.init(distChartRef.value);
  }

  const list = props.micro?.distribution || [];
  const xData = list.map((d) => d.bucket);
  const yData = list.map((d) => ({
    value: Number(d.count || 0),
    itemStyle: {
      color: getBucketColor(d.type, d.bucket),
      borderRadius: [3, 3, 0, 0],
    },
  }));

  distChart.setOption({
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      backgroundColor: '#0f172a',
      borderColor: '#334155',
      textStyle: { color: '#f8fafc', fontSize: 11 },
      formatter: (params) => {
        const p = params?.[0];
        if (!p) return '';
        return `${p.name}：<b>${p.value}</b> 家`;
      },
    },
    grid: { left: 36, right: 8, top: 12, bottom: 22 },
    xAxis: {
      type: 'category',
      data: xData,
      axisLine: { lineStyle: { color: '#334155' } },
      axisLabel: { color: '#94a3b8', fontSize: 10, interval: 0 },
    },
    yAxis: {
      type: 'value',
      splitNumber: 2,
      splitLine: { lineStyle: { color: '#1e293b', type: 'dashed' } },
      axisLabel: { color: '#64748b', fontSize: 10 },
    },
    series: [
      {
        type: 'bar',
        barWidth: '56%',
        data: yData,
      },
    ],
  });
}

function handleResize() {
  gaugeChart?.resize();
  distChart?.resize();
}

watch(
  () => [props.market, props.micro],
  () => {
    renderGauge();
    renderDistributionChart();
  },
  { deep: true }
);

onMounted(() => {
  renderGauge();
  renderDistributionChart();
  window.addEventListener('resize', handleResize);
});

onUnmounted(() => {
  window.removeEventListener('resize', handleResize);
  gaugeChart?.dispose();
  distChart?.dispose();
  gaugeChart = null;
  distChart = null;
});
</script>

<template>
  <section class="flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-900/70 p-4 sm:p-5">
    <div class="flex items-center justify-between">
      <div>
        <h2 class="text-base font-bold text-slate-100">市场情绪温度计</h2>
        <p class="mt-0.5 text-xs text-slate-400">
          更新于：{{ updatedAt || '--' }}
          <span v-if="isStale" class="ml-1.5 rounded bg-amber-500/20 px-1.5 py-0.5 text-[11px] text-amber-300">
            数据已超3日未更新
          </span>
        </p>
      </div>
      <span
        class="rounded-lg px-2.5 py-1 text-xs font-semibold"
        :class="tempBadgeClass"
      >
        {{ tempLevelText }}
      </span>
    </div>

    <!-- ECharts 仪表盘容器 -->
    <div ref="chartRef" class="my-1 h-52 w-full"></div>

    <!-- 操盘建议横幅 -->
    <div class="rounded-xl border border-slate-800 bg-slate-950/70 px-3.5 py-2.5 text-center">
      <div class="text-[11px] text-slate-400">当前策略总纲</div>
      <div class="mt-0.5 text-sm font-semibold text-slate-100">
        {{ market.advice || '暂无策略建议' }}
      </div>
    </div>

    <!-- 关键广度指标 -->
    <div class="mt-3.5 grid grid-cols-2 gap-2.5 text-xs sm:grid-cols-4">
      <div class="rounded-xl bg-slate-950/60 p-2.5">
        <div class="text-slate-400">上涨 / 下跌</div>
        <div class="mt-1 font-semibold">
          <span class="text-red-500">{{ market.up_count ?? 0 }}</span>
          <span class="mx-1 text-slate-600">/</span>
          <span class="text-emerald-500">{{ market.down_count ?? 0 }}</span>
        </div>
      </div>

      <div class="rounded-xl bg-slate-950/60 p-2.5">
        <div class="text-slate-400">涨停 / 跌停</div>
        <div class="mt-1 font-semibold">
          <span class="text-red-500">{{ market.limit_up ?? 0 }}</span>
          <span class="mx-1 text-slate-600">/</span>
          <span class="text-emerald-500">{{ market.limit_down ?? 0 }}</span>
        </div>
      </div>

      <div class="rounded-xl bg-slate-950/60 p-2.5">
        <div class="text-slate-400">两市成交额</div>
        <div class="mt-1 font-semibold text-slate-100">
          {{ market.total_amount_yi ? `${market.total_amount_yi}亿` : '--' }}
        </div>
      </div>

      <div class="rounded-xl bg-slate-950/60 p-2.5">
        <div class="text-slate-400">赚钱效应比</div>
        <div class="mt-1 font-semibold text-sky-400">
          {{ market.up_ratio ? `${(market.up_ratio * 100).toFixed(1)}%` : '--' }}
        </div>
      </div>
    </div>
  </section>
</template>

<script setup>
import { ref, computed, watch, onMounted, onUnmounted } from 'vue';
import * as echarts from 'echarts';

const props = defineProps({
  market: {
    type: Object,
    required: true,
  },
  updatedAt: {
    type: String,
    default: '',
  },
  isStale: {
    type: Boolean,
    default: false,
  },
});

const chartRef = ref(null);
let chartInstance = null;

const tempVal = computed(() => Number(props.market?.temperature ?? 50));

const tempLevelText = computed(() => {
  const t = tempVal.value;
  if (t >= 75) return '过热亢奋';
  if (t >= 55) return '多头活跃';
  if (t >= 40) return '震荡分化';
  if (t >= 25) return '偏弱防守';
  return '极度冰点';
});

const tempBadgeClass = computed(() => {
  const t = tempVal.value;
  if (t >= 55) return 'bg-red-500/15 text-red-400 border border-red-500/30';
  if (t >= 40) return 'bg-amber-500/15 text-amber-400 border border-amber-500/30';
  return 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30';
});

function renderGauge() {
  if (!chartRef.value) return;
  if (!chartInstance) {
    chartInstance = echarts.init(chartRef.value);
  }

  const val = tempVal.value;
  const option = {
    series: [
      {
        type: 'gauge',
        startAngle: 200,
        endAngle: -20,
        min: 0,
        max: 100,
        splitNumber: 5,
        radius: '95%',
        center: ['50%', '58%'],
        axisLine: {
          lineStyle: {
            width: 14,
            color: [
              [0.3, '#22c55e'],
              [0.55, '#f59e0b'],
              [1, '#ef4444'],
            ],
          },
        },
        pointer: {
          icon: 'path://M12.8,0.7l12,40.1H0.7L12.8,0.7z',
          length: '55%',
          width: 6,
          offsetCenter: [0, '-10%'],
          itemStyle: {
            color: '#f8fafc',
          },
        },
        axisTick: {
          length: 6,
          lineStyle: { color: 'auto', width: 1.5 },
        },
        splitLine: {
          length: 12,
          lineStyle: { color: 'auto', width: 2 },
        },
        axisLabel: {
          color: '#94a3b8',
          fontSize: 11,
          distance: 18,
        },
        title: {
          offsetCenter: [0, '24%'],
          fontSize: 12,
          color: '#94a3b8',
        },
        detail: {
          fontSize: 28,
          fontWeight: 'bold',
          offsetCenter: [0, '-2%'],
          valueAnimation: true,
          formatter: '{value}°',
          color: '#f8fafc',
        },
        data: [
          {
            value: val,
            name: '综合温度',
          },
        ],
      },
    ],
  };

  chartInstance.setOption(option);
}

function handleResize() {
  chartInstance?.resize();
}

watch(tempVal, () => {
  renderGauge();
});

onMounted(() => {
  renderGauge();
  window.addEventListener('resize', handleResize);
});

onUnmounted(() => {
  window.removeEventListener('resize', handleResize);
  chartInstance?.dispose();
  chartInstance = null;
});
</script>

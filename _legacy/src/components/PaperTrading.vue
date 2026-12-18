<template>
  <section class="flex flex-col gap-3.5 rounded-xl border border-slate-800 bg-slate-900/80 p-3.5 text-xs">
    <!-- 顶部：投资账簿标题 + 运行阶段徽章 + 规则配置/导出 -->
    <div class="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/90 pb-2.5">
      <div>
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="text-sm font-bold text-slate-100">观澜量化 · 投资账簿</h2>
          <span class="rounded px-2 py-0.5 text-[10px] font-bold" :class="operationPhase.badgeClass">
            {{ operationPhase.label }}（{{ operationPhase.dateRange }}）
          </span>
          <span class="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-amber-300">
            完全无人干预模式
          </span>
          <span
            v-if="lastAutoLog"
            class="rounded bg-red-500/15 px-2 py-0.5 text-[10px] font-medium text-red-300"
          >
            {{ lastAutoLog }}
          </span>
        </div>
        <p class="mt-0.5 text-[11px] text-slate-400">
          初始 ¥100,000 · 买卖双向万五佣金（不足1万元按1万元计，单边最低5元）· 严格 T+1 · 策略开仓/加仓/止盈/止损/清仓闭环
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-1.5 text-[11px]">
        <button
          type="button"
          @click="showRules = !showRules"
          class="rounded-md border border-sky-500/40 bg-sky-950/30 px-2.5 py-1 font-medium text-sky-300 hover:bg-sky-900/40"
        >
          {{ showRules ? '收起策略参数' : '策略参数' }}
        </button>
        <button
          type="button"
          @click="handleExport"
          class="rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1 text-slate-300 hover:border-slate-500 hover:text-white"
        >
          导出账簿 JSON
        </button>
      </div>
    </div>

    <!-- 可折叠：量化策略与风控参数配置 -->
    <div
      v-if="showRules"
      class="grid grid-cols-2 gap-2.5 rounded-lg border border-sky-500/20 bg-slate-950/80 p-3 sm:grid-cols-6"
    >
      <label class="flex items-center justify-between gap-2 rounded bg-slate-900 px-2.5 py-1.5 text-[11px]">
        <span class="text-slate-300">单笔金额(元)</span>
        <input
          type="number"
          step="1000"
          min="1000"
          :value="account.rules.buyAmountPerOrder"
          @change="onRuleChange('buyAmountPerOrder', Number($event.target.value))"
          class="w-20 rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 text-right font-mono text-amber-300"
        />
      </label>

      <label class="flex items-center justify-between gap-2 rounded bg-slate-900 px-2.5 py-1.5 text-[11px]">
        <span class="text-slate-300">最大持仓数</span>
        <input
          type="number"
          step="1"
          min="1"
          max="20"
          :value="account.rules.maxPositions"
          @change="onRuleChange('maxPositions', Number($event.target.value))"
          class="w-14 rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 text-right font-mono text-sky-300"
        />
      </label>

      <label class="flex items-center justify-between gap-2 rounded bg-slate-900 px-2.5 py-1.5 text-[11px]">
        <span class="text-slate-300">止损线(%)</span>
        <input
          type="number"
          step="0.5"
          min="2"
          max="20"
          :value="account.rules.stopLossPct"
          @change="onRuleChange('stopLossPct', Number($event.target.value))"
          class="w-14 rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 text-right font-mono text-emerald-400"
        />
      </label>

      <label class="flex items-center justify-between gap-2 rounded bg-slate-900 px-2.5 py-1.5 text-[11px]">
        <span class="text-slate-300">止盈线(%)</span>
        <input
          type="number"
          step="1"
          min="4"
          max="50"
          :value="account.rules.takeProfitPct"
          @change="onRuleChange('takeProfitPct', Number($event.target.value))"
          class="w-14 rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 text-right font-mono text-red-400"
        />
      </label>

      <label class="flex items-center justify-between rounded bg-slate-900 px-2.5 py-1.5 text-[11px]">
        <span class="text-slate-300">浮盈顺势加仓</span>
        <input
          type="checkbox"
          :checked="account.rules.enablePyramidAdd"
          @change="onRuleChange('enablePyramidAdd', $event.target.checked)"
          class="h-3.5 w-3.5 accent-sky-500"
        />
      </label>

      <label class="flex items-center justify-between rounded bg-slate-900 px-2.5 py-1.5 text-[11px]">
        <span class="text-slate-300">温度动态仓位</span>
        <input
          type="checkbox"
          :checked="account.rules.useTempCap"
          @change="onRuleChange('useTempCap', $event.target.checked)"
          class="h-3.5 w-3.5 accent-sky-500"
        />
      </label>
    </div>

    <!-- 资产净值 + 累计交易费用 + 盈亏比统计 + 净值曲线 -->
    <div class="grid grid-cols-1 gap-3 lg:grid-cols-12">
      <div class="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:col-span-7">
        <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 p-2.5">
          <div class="text-[10px] text-slate-400">总资产净值</div>
          <div class="mt-0.5 font-mono text-base font-bold text-white">¥{{ formatPrice(totalAssets) }}</div>
        </div>

        <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 p-2.5">
          <div class="text-[10px] text-slate-400">净盈亏（已扣双边费）</div>
          <div class="mt-0.5 font-mono text-sm font-bold" :class="getPriceColorClass(totalPnl)">
            {{ formatChange(totalPnl) }} ({{ formatPct(totalPnlPct) }})
          </div>
        </div>

        <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 p-2.5">
          <div class="text-[10px] text-slate-400">累计总交易费用</div>
          <div class="mt-0.5 font-mono text-sm font-bold text-amber-300">
            ¥{{ formatPrice(account.totalFees || 0) }}
          </div>
          <div class="font-mono text-[10px] text-slate-500">
            买¥{{ formatPrice(account.totalBuyFees || 0) }} / 卖¥{{ formatPrice(account.totalSellFees || 0) }}
          </div>
        </div>

        <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 p-2.5">
          <div class="text-[10px] text-slate-400">持仓市值 / 仓位</div>
          <div class="mt-0.5 font-mono text-sm font-bold text-sky-400">
            ¥{{ formatPrice(totalMarketValue) }}
            <span class="text-[11px] text-slate-400">({{ positionRatioPct }}%)</span>
          </div>
        </div>

        <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 p-2.5">
          <div class="text-[10px] text-slate-400">可用现金</div>
          <div class="mt-0.5 font-mono text-sm font-bold text-slate-200">¥{{ formatPrice(account.cash) }}</div>
        </div>

        <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 p-2.5">
          <div class="text-[10px] text-slate-400">平仓胜负统计</div>
          <div class="mt-0.5 font-mono text-sm font-bold">
            <span class="text-red-400">{{ account.winTrades || 0 }}盈</span>
            <span class="mx-1 text-slate-600">/</span>
            <span class="text-emerald-400">{{ account.lossTrades || 0 }}亏</span>
          </div>
        </div>
      </div>

      <!-- 总资产净值曲线 -->
      <div class="rounded-lg border border-slate-800/80 bg-slate-950/60 px-2.5 py-2 lg:col-span-5">
        <div class="flex items-center justify-between text-[10px] text-slate-400">
          <span>投资账簿净值曲线 (初始 ¥100,000)</span>
          <span class="font-mono text-slate-500">{{ account.equityHistory?.length || 0 }} 个快照点</span>
        </div>
        <div ref="equityChartRef" class="mt-1 h-28 w-full"></div>
      </div>
    </div>

    <div
      v-if="paramNotice"
      class="rounded-lg bg-sky-500/15 px-3 py-1.5 text-[11px] text-sky-300"
    >
      {{ paramNotice }}
    </div>

    <!-- 标签切换 -->
    <div class="flex items-center gap-4 border-b border-slate-800 text-[11px]">
      <button
        type="button"
        @click="activeTab = 'positions'"
        class="border-b-2 pb-2 font-semibold transition"
        :class="activeTab === 'positions' ? 'border-sky-500 text-sky-400' : 'border-transparent text-slate-400 hover:text-slate-200'"
      >
        当前持仓 ({{ enrichedPositions.length }} / {{ account.rules.maxPositions }})
      </button>
      <button
        type="button"
        @click="activeTab = 'orders'"
        class="border-b-2 pb-2 font-semibold transition"
        :class="activeTab === 'orders' ? 'border-sky-500 text-sky-400' : 'border-transparent text-slate-400 hover:text-slate-200'"
      >
        全自动交易流水 ({{ account.orders.length }})
      </button>
    </div>

    <!-- 当前持仓列表 -->
    <div v-if="activeTab === 'positions'" class="overflow-x-auto">
      <div v-if="enrichedPositions.length === 0" class="py-6 text-center text-[11px] text-slate-500">
        当前空仓 · 系统处于完全无人干预模式，等待量化策略信号触发自动开仓
      </div>
      <table v-else class="w-full min-w-[780px] text-left text-[11px]">
        <thead>
          <tr class="border-b border-slate-800 text-slate-400">
            <th class="py-1.5 font-medium">标的</th>
            <th class="py-1.5 text-right font-medium">持仓 / T+1可卖</th>
            <th class="py-1.5 text-right font-medium">含费成本 / 现价</th>
            <th class="py-1.5 text-right font-medium">止损 / 止盈位</th>
            <th class="py-1.5 text-right font-medium">浮动盈亏</th>
            <th class="py-1.5 font-medium">策略来源</th>
            <th class="py-1.5 text-right font-medium">看盘</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-800/60">
          <tr v-for="pos in enrichedPositions" :key="pos.symbol" class="hover:bg-slate-800/40">
            <td class="py-2">
              <button
                type="button"
                @click="$emit('select-stock', { symbol: pos.symbol, name: pos.name, livePrice: pos.curPrice, stop_loss: pos.stopLoss, take_profit: pos.takeProfit, strategy: pos.strategy })"
                class="text-left font-bold text-slate-100 hover:text-sky-400"
              >
                {{ pos.name }}
              </button>
              <div class="font-mono text-[10px] text-slate-500">
                {{ pos.symbol }}
                <span v-if="pos.addCount > 0" class="ml-1 rounded bg-amber-500/20 px-1 text-amber-300">已加仓</span>
              </div>
            </td>
            <td class="py-2 text-right font-mono">
              <div class="text-slate-200">{{ pos.shares }} 股</div>
              <div class="text-[10px]" :class="pos.availableShares > 0 ? 'text-sky-400' : 'text-amber-400'">
                可卖 {{ pos.availableShares }}
              </div>
            </td>
            <td class="py-2 text-right font-mono">
              <div class="text-slate-400">¥{{ formatPrice(pos.avgCost, 3) }}</div>
              <div class="font-semibold text-slate-100">¥{{ formatPrice(pos.curPrice) }}</div>
            </td>
            <td class="py-2 text-right font-mono text-[10px]">
              <div class="text-emerald-400">损 ¥{{ formatPrice(pos.stopLoss) }}</div>
              <div class="text-red-400">盈 ¥{{ formatPrice(pos.takeProfit) }}</div>
            </td>
            <td class="py-2 text-right font-mono font-semibold" :class="getPriceColorClass(pos.pnl)">
              <div>{{ formatChange(pos.pnl) }}</div>
              <div class="text-[10px]">{{ formatPct(pos.pnlPct) }}</div>
            </td>
            <td class="py-2 text-[10px] text-slate-400">
              <span class="rounded bg-slate-800/90 px-1.5 py-0.5 text-amber-300/90">
                {{ pos.signalSource || pos.strategy || '量化策略' }}
              </span>
            </td>
            <td class="py-2 text-right">
              <button
                type="button"
                @click="$emit('select-stock', { symbol: pos.symbol, name: pos.name, livePrice: pos.curPrice, stop_loss: pos.stopLoss, take_profit: pos.takeProfit, strategy: pos.strategy })"
                class="rounded bg-slate-800 px-2 py-1 text-[10px] text-slate-200 hover:bg-slate-700"
              >
                分时/K线
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 全自动交易流水 -->
    <div v-else class="overflow-x-auto">
      <div v-if="account.orders.length === 0" class="py-6 text-center text-[11px] text-slate-500">
        暂无自动成交记录
      </div>
      <table v-else class="w-full min-w-[780px] text-left text-[11px]">
        <thead>
          <tr class="border-b border-slate-800 text-slate-400">
            <th class="py-1.5 font-medium">时间</th>
            <th class="py-1.5 font-medium">指令类型</th>
            <th class="py-1.5 font-medium">标的</th>
            <th class="py-1.5 text-right font-medium">成交价</th>
            <th class="py-1.5 text-right font-medium">数量</th>
            <th class="py-1.5 text-right font-medium">手续费(万五)</th>
            <th class="py-1.5 text-right font-medium">已实现净盈亏</th>
            <th class="py-1.5 font-medium">策略来源 / 触发条件</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-800/60">
          <tr v-for="ord in account.orders" :key="ord.id">
            <td class="py-1.5 font-mono text-[10px] text-slate-400">{{ ord.time }}</td>
            <td class="py-1.5">
              <span
                class="rounded px-1.5 py-0.5 text-[10px] font-semibold"
                :class="getActionBadgeClass(ord.action, ord.side)"
              >
                {{ getActionLabel(ord.action, ord.side) }}
              </span>
            </td>
            <td class="py-1.5 font-medium text-slate-200">{{ ord.name }} ({{ ord.code }})</td>
            <td class="py-1.5 text-right font-mono text-slate-200">¥{{ formatPrice(ord.price) }}</td>
            <td class="py-1.5 text-right font-mono text-slate-200">{{ ord.shares }}</td>
            <td class="py-1.5 text-right font-mono text-amber-300/90">¥{{ formatPrice(ord.fee) }}</td>
            <td class="py-1.5 text-right font-mono font-semibold" :class="ord.realizedPnl !== null ? getPriceColorClass(ord.realizedPnl) : 'text-slate-500'">
              {{ ord.realizedPnl !== null ? formatChange(ord.realizedPnl) : '--' }}
            </td>
            <td class="py-1.5 text-[10px] text-slate-400">{{ ord.signalSource || ord.strategy || '--' }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup>
import { ref, computed, watch, onMounted, onUnmounted } from 'vue';
import * as echarts from 'echarts';
import { formatPrice, formatPct, formatChange, getPriceColorClass } from '../utils/format';

const props = defineProps({
  account: { type: Object, required: true },
  operationPhase: { type: Object, required: true },
  positionList: { type: Array, default: () => [] },
  quotes: { type: Object, default: () => ({}) },
  lastAutoLog: { type: String, default: '' },
  updateRules: { type: Function, required: true },
  exportJson: { type: Function, required: true },
});

defineEmits(['select-stock']);

const activeTab = ref('positions');
const showRules = ref(false);
const paramNotice = ref('');

const equityChartRef = ref(null);
let equityChart = null;

const enrichedPositions = computed(() =>
  props.positionList.map((pos) => {
    const live = props.quotes[pos.symbol];
    const curPrice = Number(live?.price) || Number(pos.avgCost) || 0;
    const marketValue = curPrice * Number(pos.shares || 0);
    const costValue = Number(pos.avgCost || 0) * Number(pos.shares || 0);
    const pnl = marketValue - costValue;
    const pnlPct = costValue > 0 ? (pnl / costValue) * 100 : 0;
    return {
      ...pos,
      curPrice,
      marketValue,
      pnl,
      pnlPct,
    };
  })
);

const totalMarketValue = computed(() =>
  enrichedPositions.value.reduce((sum, item) => sum + item.marketValue, 0)
);

const totalAssets = computed(() =>
  Number((Number(props.account.cash || 0) + totalMarketValue.value).toFixed(2))
);

const positionRatioPct = computed(() =>
  totalAssets.value > 0 ? ((totalMarketValue.value / totalAssets.value) * 100).toFixed(1) : '0.0'
);

const totalPnl = computed(() =>
  Number((totalAssets.value - Number(props.account.initialCash || 100000)).toFixed(2))
);

const totalPnlPct = computed(() =>
  props.account.initialCash > 0 ? (totalPnl.value / props.account.initialCash) * 100 : 0
);

function getActionLabel(action, side) {
  const map = {
    OPEN: '自动开仓',
    ADD: '顺势加仓',
    TAKE_PROFIT: '止盈清仓',
    STOP_LOSS: '止损清仓',
    CLEAR: '风控清仓',
  };
  return map[action] || (side === 'BUY' ? '买入' : '卖出');
}

function getActionBadgeClass(action, side) {
  if (action === 'OPEN' || action === 'ADD' || side === 'BUY') {
    return 'bg-red-500/15 text-red-400';
  }
  if (action === 'TAKE_PROFIT') {
    return 'bg-amber-500/15 text-amber-300';
  }
  return 'bg-emerald-500/15 text-emerald-400';
}

function onRuleChange(key, value) {
  props.updateRules({ [key]: value });
  paramNotice.value = '策略自动化参数已更新并持久化保存';
  setTimeout(() => {
    paramNotice.value = '';
  }, 2500);
}

function renderEquityChart() {
  if (!equityChartRef.value) return;
  if (!equityChart) {
    equityChart = echarts.init(equityChartRef.value);
  }
  const hist = props.account?.equityHistory || [];
  const xData = hist.map((h) => h.date.slice(5));
  const yData = hist.map((h, idx) =>
    idx === hist.length - 1 ? totalAssets.value : Number(h.totalAssets || props.account.initialCash)
  );

  equityChart.setOption({
    tooltip: {
      trigger: 'axis',
      backgroundColor: '#0f172a',
      borderColor: '#334155',
      textStyle: { color: '#f8fafc', fontSize: 10 },
    },
    grid: { left: 48, right: 8, top: 8, bottom: 18 },
    xAxis: {
      type: 'category',
      data: xData,
      axisLine: { lineStyle: { color: '#334155' } },
      axisLabel: { color: '#64748b', fontSize: 9 },
    },
    yAxis: {
      type: 'value',
      scale: true,
      splitNumber: 2,
      splitLine: { lineStyle: { color: '#1e293b', type: 'dashed' } },
      axisLabel: {
        color: '#64748b',
        fontSize: 9,
        formatter: (v) => `${(v / 10000).toFixed(2)}w`,
      },
    },
    series: [
      {
        type: 'line',
        data: yData,
        smooth: true,
        symbol: 'none',
        lineStyle: { color: '#38bdf8', width: 2 },
        areaStyle: {
          color: 'rgba(56, 189, 248, 0.14)',
        },
      },
    ],
  });
}

function handleExport() {
  const blob = new Blob([props.exportJson()], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `guanlan_quant_ledger_${Date.now()}.json`;
  a.click();
  URL.revokeObjectURL(url);
}

function handleResize() {
  equityChart?.resize();
}

watch(
  () => [props.account.equityHistory, totalAssets.value],
  () => {
    renderEquityChart();
  },
  { deep: true }
);

onMounted(() => {
  renderEquityChart();
  window.addEventListener('resize', handleResize);
});

onUnmounted(() => {
  window.removeEventListener('resize', handleResize);
  equityChart?.dispose();
  equityChart = null;
});
</script>

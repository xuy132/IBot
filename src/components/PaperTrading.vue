<template>
  <section class="flex flex-col gap-3.5 rounded-xl border border-slate-800 bg-slate-900/80 p-3.5 text-xs">
    <!-- 顶部：账户资产总览 + 备份/导入/重置 -->
    <div class="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/90 pb-2.5">
      <div>
        <div class="flex items-center gap-2">
          <h2 class="text-sm font-bold text-slate-100">策略驱动模拟账户 (T+1)</h2>
          <span class="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
            localStorage 持久化
          </span>
          <span
            v-if="lastAutoLog"
            class="rounded bg-red-500/15 px-2 py-0.5 text-[10px] font-medium text-red-300"
          >
            {{ lastAutoLog }}
          </span>
        </div>
        <p class="mt-0.5 text-[11px] text-slate-400">
          初始 ¥100,000 · 100股整手 · 次自然日 T+1 解锁 · 佣金万五（最低5元）+ 卖出印花税万五
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-1.5 text-[11px]">
        <button
          type="button"
          @click="showRules = !showRules"
          class="rounded-md border border-sky-500/40 bg-sky-950/30 px-2.5 py-1 font-medium text-sky-300 hover:bg-sky-900/40"
        >
          {{ showRules ? '收起规则' : '自动规则' }}
        </button>
        <button
          type="button"
          @click="handleExport"
          class="rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1 text-slate-300 hover:border-slate-500 hover:text-white"
        >
          导出 JSON
        </button>
        <label class="cursor-pointer rounded-md border border-slate-700 bg-slate-950 px-2.5 py-1 text-slate-300 hover:border-slate-500 hover:text-white">
          导入 JSON
          <input type="file" accept=".json" class="hidden" @change="handleImportFile" />
        </label>
        <button
          type="button"
          @click="handleReset"
          class="rounded-md border border-red-900/60 bg-red-950/40 px-2.5 py-1 text-red-400 hover:bg-red-900/40"
        >
          重置
        </button>
      </div>
    </div>

    <!-- 可折叠：自动交易风控规则配置 -->
    <div
      v-if="showRules"
      class="grid grid-cols-1 gap-2.5 rounded-lg border border-sky-500/20 bg-slate-950/80 p-3 sm:grid-cols-4"
    >
      <label class="flex items-center justify-between rounded bg-slate-900 px-2.5 py-1.5 text-[11px]">
        <span class="text-slate-300">信号自动买入</span>
        <input
          type="checkbox"
          :checked="account.rules.autoTradeEnabled"
          @change="onRuleChange('autoTradeEnabled', $event.target.checked)"
          class="h-3.5 w-3.5 accent-sky-500"
        />
      </label>

      <label class="flex items-center justify-between gap-2 rounded bg-slate-900 px-2.5 py-1.5 text-[11px]">
        <span class="text-slate-300">单笔金额(元)</span>
        <input
          type="number"
          step="1000"
          min="1000"
          :value="account.rules.buyAmountPerOrder"
          @change="onRuleChange('buyAmountPerOrder', Number($event.target.value))"
          class="w-24 rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 text-right font-mono text-amber-300"
        />
      </label>

      <label class="flex items-center justify-between gap-2 rounded bg-slate-900 px-2.5 py-1.5 text-[11px]">
        <span class="text-slate-300">最大同时持仓</span>
        <input
          type="number"
          step="1"
          min="1"
          max="30"
          :value="account.rules.maxPositions"
          @change="onRuleChange('maxPositions', Number($event.target.value))"
          class="w-16 rounded border border-slate-700 bg-slate-950 px-1.5 py-0.5 text-right font-mono text-sky-300"
        />
      </label>

      <label class="flex items-center justify-between rounded bg-slate-900 px-2.5 py-1.5 text-[11px]">
        <span class="text-slate-300">同股不重复买</span>
        <input
          type="checkbox"
          :checked="account.rules.skipDuplicateSymbol"
          @change="onRuleChange('skipDuplicateSymbol', $event.target.checked)"
          class="h-3.5 w-3.5 accent-sky-500"
        />
      </label>
    </div>

    <!-- 四项资产看板 + 总资产曲线 -->
    <div class="grid grid-cols-1 gap-3 lg:grid-cols-12">
      <div class="grid grid-cols-2 gap-2 lg:col-span-7 sm:grid-cols-4">
        <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 p-2.5">
          <div class="text-[10px] text-slate-400">总资产</div>
          <div class="mt-0.5 font-mono text-base font-bold text-white">¥{{ formatPrice(totalAssets) }}</div>
        </div>

        <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 p-2.5">
          <div class="text-[10px] text-slate-400">累计盈亏</div>
          <div class="mt-0.5 font-mono text-sm font-bold" :class="getPriceColorClass(totalPnl)">
            {{ formatChange(totalPnl) }}
            <span class="block text-[11px]">{{ formatPct(totalPnlPct) }}</span>
          </div>
        </div>

        <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 p-2.5">
          <div class="text-[10px] text-slate-400">持仓市值</div>
          <div class="mt-0.5 font-mono text-base font-bold text-sky-400">¥{{ formatPrice(totalMarketValue) }}</div>
        </div>

        <div class="rounded-lg border border-slate-800/80 bg-slate-950/70 p-2.5">
          <div class="text-[10px] text-slate-400">可用现金</div>
          <div class="mt-0.5 font-mono text-base font-bold text-amber-400">¥{{ formatPrice(account.cash) }}</div>
        </div>
      </div>

      <!-- 总资产净值曲线 -->
      <div class="rounded-lg border border-slate-800/80 bg-slate-950/60 px-2.5 py-1.5 lg:col-span-5">
        <div class="flex items-center justify-between text-[10px] text-slate-400">
          <span>总资产曲线 (初始 ¥100,000)</span>
          <span class="font-mono text-slate-500">{{ account.equityHistory?.length || 0 }} 个记录点</span>
        </div>
        <div ref="equityChartRef" class="h-20 w-full"></div>
      </div>
    </div>

    <!-- 手动平仓操作提示栏 -->
    <div
      v-if="actionMsg"
      class="rounded-lg px-3 py-1.5 text-[11px]"
      :class="actionOk ? 'bg-emerald-500/15 text-emerald-300' : 'bg-amber-500/15 text-amber-300'"
    >
      {{ actionMsg }}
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
        成交流水 ({{ account.orders.length }})
      </button>
    </div>

    <!-- 当前持仓列表 -->
    <div v-if="activeTab === 'positions'" class="overflow-x-auto">
      <div v-if="enrichedPositions.length === 0" class="py-6 text-center text-[11px] text-slate-500">
        当前空仓；开启自动建仓后，新策略信号到达将按规则自动买入（也可点击上方策略卡片手动下单）
      </div>
      <table v-else class="w-full min-w-[740px] text-left text-[11px]">
        <thead>
          <tr class="border-b border-slate-800 text-slate-400">
            <th class="py-1.5 font-medium">标的</th>
            <th class="py-1.5 text-right font-medium">持仓 / T+1可卖</th>
            <th class="py-1.5 text-right font-medium">成本 / 现价</th>
            <th class="py-1.5 text-right font-medium">浮动盈亏</th>
            <th class="py-1.5 font-medium">信号来源</th>
            <th class="py-1.5 text-right font-medium">操作</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-800/60">
          <tr v-for="pos in enrichedPositions" :key="pos.symbol" class="hover:bg-slate-800/40">
            <td class="py-2">
              <button
                type="button"
                @click="$emit('select-stock', { symbol: pos.symbol, name: pos.name, livePrice: pos.curPrice })"
                class="text-left font-bold text-slate-100 hover:text-sky-400"
              >
                {{ pos.name }}
              </button>
              <div class="font-mono text-[10px] text-slate-500">{{ pos.symbol }}</div>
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
            <td class="py-2 text-right font-mono font-semibold" :class="getPriceColorClass(pos.pnl)">
              <div>{{ formatChange(pos.pnl) }}</div>
              <div class="text-[10px]">{{ formatPct(pos.pnlPct) }}</div>
            </td>
            <td class="py-2 text-[10px] text-slate-400">
              <span class="rounded bg-slate-800/90 px-1.5 py-0.5 text-amber-300/90">
                {{ pos.signalSource || '策略信号' }}
              </span>
            </td>
            <td class="py-2 text-right">
              <div class="inline-flex items-center gap-1.5">
                <button
                  type="button"
                  @click="$emit('select-stock', { symbol: pos.symbol, name: pos.name, livePrice: pos.curPrice })"
                  class="rounded bg-slate-800 px-2 py-1 text-[10px] text-slate-200 hover:bg-slate-700"
                >
                  看图
                </button>
                <button
                  type="button"
                  :disabled="pos.availableShares < 100"
                  @click="handleQuickSell(pos)"
                  class="rounded px-2 py-1 text-[10px] font-semibold transition"
                  :class="
                    pos.availableShares >= 100
                      ? 'bg-emerald-600/90 text-white hover:bg-emerald-500'
                      : 'cursor-not-allowed bg-slate-800/60 text-slate-600'
                  "
                >
                  {{ pos.availableShares >= 100 ? '平仓可卖' : 'T+1锁定' }}
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 历史成交流水 -->
    <div v-else class="overflow-x-auto">
      <div v-if="account.orders.length === 0" class="py-6 text-center text-[11px] text-slate-500">
        暂无模拟成交记录
      </div>
      <table v-else class="w-full min-w-[700px] text-left text-[11px]">
        <thead>
          <tr class="border-b border-slate-800 text-slate-400">
            <th class="py-1.5 font-medium">时间</th>
            <th class="py-1.5 font-medium">方向 / 模式</th>
            <th class="py-1.5 font-medium">标的</th>
            <th class="py-1.5 text-right font-medium">成交价</th>
            <th class="py-1.5 text-right font-medium">数量</th>
            <th class="py-1.5 text-right font-medium">税费</th>
            <th class="py-1.5 font-medium">来源</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-800/60">
          <tr v-for="ord in account.orders" :key="ord.id">
            <td class="py-1.5 font-mono text-[10px] text-slate-400">{{ ord.time }}</td>
            <td class="py-1.5">
              <span
                class="rounded px-1.5 py-0.5 text-[10px] font-semibold"
                :class="ord.side === 'BUY' ? 'bg-red-500/15 text-red-400' : 'bg-emerald-500/15 text-emerald-400'"
              >
                {{ ord.side === 'BUY' ? '买入' : '卖出' }}
              </span>
              <span class="ml-1 text-[10px] text-slate-500">{{ ord.mode === 'AUTO' ? '自动' : '手动' }}</span>
            </td>
            <td class="py-1.5 font-medium text-slate-200">{{ ord.name }} ({{ ord.code }})</td>
            <td class="py-1.5 text-right font-mono text-slate-200">¥{{ formatPrice(ord.price) }}</td>
            <td class="py-1.5 text-right font-mono text-slate-200">{{ ord.shares }}</td>
            <td class="py-1.5 text-right font-mono text-slate-400">¥{{ formatPrice(ord.fee) }}</td>
            <td class="py-1.5 text-[10px] text-slate-400">{{ ord.signalSource || '--' }}</td>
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
  positionList: { type: Array, default: () => [] },
  quotes: { type: Object, default: () => ({}) },
  lastAutoLog: { type: String, default: '' },
  updateRules: { type: Function, required: true },
  sellStock: { type: Function, required: true },
  exportJson: { type: Function, required: true },
  importJson: { type: Function, required: true },
  resetAccount: { type: Function, required: true },
});

defineEmits(['select-stock']);

const activeTab = ref('positions');
const showRules = ref(false);
const actionMsg = ref('');
const actionOk = ref(true);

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

const totalPnl = computed(() =>
  Number((totalAssets.value - Number(props.account.initialCash || 100000)).toFixed(2))
);

const totalPnlPct = computed(() =>
  props.account.initialCash > 0 ? (totalPnl.value / props.account.initialCash) * 100 : 0
);

function onRuleChange(key, value) {
  props.updateRules({ [key]: value });
  actionOk.value = true;
  actionMsg.value = '自动交易规则已更新并保存';
}

function handleQuickSell(pos) {
  const sellQty = Math.floor(Number(pos.availableShares || 0) / 100) * 100;
  if (sellQty < 100) return;
  const res = props.sellStock({
    symbol: pos.symbol,
    price: pos.curPrice,
    shares: sellQty,
  });
  actionOk.value = res.ok;
  actionMsg.value = res.message;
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
    grid: { left: 46, right: 8, top: 8, bottom: 18 },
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
        formatter: (v) => `${(v / 10000).toFixed(1)}w`,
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
  a.download = `guanlan_paper_account_${Date.now()}.json`;
  a.click();
  URL.revokeObjectURL(url);
}

function handleImportFile(e) {
  const file = e.target.files?.[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    const res = props.importJson(String(reader.result || ''));
    actionOk.value = res.ok;
    actionMsg.value = res.message;
  };
  reader.readAsText(file);
  e.target.value = '';
}

function handleReset() {
  if (confirm('确定要清空所有持仓和成交记录，重置为初始 ¥100,000 模拟资金吗？')) {
    props.resetAccount();
    actionOk.value = true;
    actionMsg.value = '账户已重置为初始 ¥100,000';
  }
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

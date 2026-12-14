<template>
  <section class="rounded-2xl border border-slate-800 bg-slate-900/70 p-4 sm:p-5">
    <!-- 账户资产总览 -->
    <div class="flex flex-col justify-between gap-3 border-b border-slate-800 pb-4 md:flex-row md:items-center">
      <div>
        <div class="flex items-center gap-2">
          <h2 class="text-base font-bold text-slate-100">模拟实盘账户 (T+1 规则)</h2>
          <span class="rounded bg-slate-800 px-2 py-0.5 text-[11px] text-slate-400">
            本机 localStorage 持久化
          </span>
        </div>
        <p class="mt-0.5 text-xs text-slate-400">
          默认初始 10 万本金 · 买入当日冻结，次自然日自动解锁可卖 · 万五佣金（最低5元）+ 卖出万五印花税
        </p>
      </div>

      <!-- 导出 / 导入 / 重置操作按钮 -->
      <div class="flex flex-wrap items-center gap-2 text-xs">
        <button
          type="button"
          @click="handleExport"
          class="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-300 hover:border-slate-500 hover:text-white"
        >
          导出备份
        </button>
        <label class="cursor-pointer rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-300 hover:border-slate-500 hover:text-white">
          导入恢复
          <input type="file" accept=".json" class="hidden" @change="handleImportFile" />
        </label>
        <button
          type="button"
          @click="handleReset"
          class="rounded-lg border border-red-900/60 bg-red-950/40 px-2.5 py-1.5 text-red-400 hover:bg-red-900/40"
        >
          重置账户
        </button>
      </div>
    </div>

    <!-- 四项资产看板 -->
    <div class="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
      <div class="rounded-xl bg-slate-950/70 p-3">
        <div class="text-xs text-slate-400">账户总资产</div>
        <div class="mt-1 text-lg font-bold text-white">¥{{ formatPrice(totalAssets) }}</div>
      </div>

      <div class="rounded-xl bg-slate-950/70 p-3">
        <div class="text-xs text-slate-400">总盈亏 / 收益率</div>
        <div class="mt-1 text-lg font-bold" :class="getPriceColorClass(totalPnl)">
          {{ formatChange(totalPnl) }} ({{ formatPct(totalPnlPct) }})
        </div>
      </div>

      <div class="rounded-xl bg-slate-950/70 p-3">
        <div class="text-xs text-slate-400">持仓总市值</div>
        <div class="mt-1 text-lg font-bold text-sky-400">¥{{ formatPrice(totalMarketValue) }}</div>
      </div>

      <div class="rounded-xl bg-slate-950/70 p-3">
        <div class="text-xs text-slate-400">可用现金</div>
        <div class="mt-1 text-lg font-bold text-amber-400">¥{{ formatPrice(account.cash) }}</div>
      </div>
    </div>

    <!-- 标签切换：当前持仓 vs 历史成交 -->
    <div class="mt-5 flex items-center gap-4 border-b border-slate-800 text-xs">
      <button
        type="button"
        @click="activeTab = 'positions'"
        class="border-b-2 pb-2.5 font-semibold transition"
        :class="activeTab === 'positions' ? 'border-sky-500 text-sky-400' : 'border-transparent text-slate-400 hover:text-slate-200'"
      >
        当前持仓 ({{ enrichedPositions.length }})
      </button>
      <button
        type="button"
        @click="activeTab = 'orders'"
        class="border-b-2 pb-2.5 font-semibold transition"
        :class="activeTab === 'orders' ? 'border-sky-500 text-sky-400' : 'border-transparent text-slate-400 hover:text-slate-200'"
      >
        成交流水 ({{ account.orders.length }})
      </button>
    </div>

    <!-- 当前持仓列表 -->
    <div v-if="activeTab === 'positions'" class="mt-3 overflow-x-auto">
      <div v-if="enrichedPositions.length === 0" class="py-8 text-center text-xs text-slate-500">
        当前空仓，可点击上方策略卡片或输入代码进行模拟买入
      </div>
      <table v-else class="w-full min-w-[620px] text-left text-xs">
        <thead>
          <tr class="border-b border-slate-800 text-slate-400">
            <th class="py-2 font-medium">股票名称</th>
            <th class="py-2 text-right font-medium">持仓 / 可卖</th>
            <th class="py-2 text-right font-medium">成本价</th>
            <th class="py-2 text-right font-medium">最新价</th>
            <th class="py-2 text-right font-medium">浮动盈亏</th>
            <th class="py-2 text-right font-medium">操作</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-800/60">
          <tr
            v-for="pos in enrichedPositions"
            :key="pos.symbol"
            class="hover:bg-slate-800/40"
          >
            <td class="py-2.5">
              <div class="font-bold text-slate-100">{{ pos.name }}</div>
              <div class="font-mono text-[11px] text-slate-500">{{ pos.symbol }}</div>
            </td>
            <td class="py-2.5 text-right">
              <div class="font-semibold text-slate-200">{{ pos.shares }} 股</div>
              <div class="text-[11px]" :class="pos.availableShares > 0 ? 'text-sky-400' : 'text-amber-400'">
                可卖 {{ pos.availableShares }}
              </div>
            </td>
            <td class="py-2.5 text-right text-slate-300">¥{{ formatPrice(pos.avgCost, 3) }}</td>
            <td class="py-2.5 text-right font-semibold text-slate-100">¥{{ formatPrice(pos.curPrice) }}</td>
            <td class="py-2.5 text-right font-semibold" :class="getPriceColorClass(pos.pnl)">
              <div>{{ formatChange(pos.pnl) }}</div>
              <div class="text-[11px]">{{ formatPct(pos.pnlPct) }}</div>
            </td>
            <td class="py-2.5 text-right">
              <button
                type="button"
                @click="$emit('select-stock', { symbol: pos.symbol, name: pos.name, livePrice: pos.curPrice })"
                class="rounded bg-slate-800 px-2.5 py-1 text-slate-200 hover:bg-sky-600 hover:text-white"
              >
                交易/看图
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 历史成交流水 -->
    <div v-else class="mt-3 overflow-x-auto">
      <div v-if="account.orders.length === 0" class="py-8 text-center text-xs text-slate-500">
        暂无模拟成交记录
      </div>
      <table v-else class="w-full min-w-[620px] text-left text-xs">
        <thead>
          <tr class="border-b border-slate-800 text-slate-400">
            <th class="py-2 font-medium">成交时间</th>
            <th class="py-2 font-medium">方向</th>
            <th class="py-2 font-medium">标的</th>
            <th class="py-2 text-right font-medium">成交价</th>
            <th class="py-2 text-right font-medium">数量</th>
            <th class="py-2 text-right font-medium">税费</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-800/60">
          <tr v-for="ord in account.orders" :key="ord.id">
            <td class="py-2 text-slate-400">{{ ord.time }}</td>
            <td class="py-2">
              <span
                class="rounded px-1.5 py-0.5 font-semibold"
                :class="ord.side === 'BUY' ? 'bg-red-500/15 text-red-400' : 'bg-emerald-500/15 text-emerald-400'"
              >
                {{ ord.side === 'BUY' ? '买入' : '卖出' }}
              </span>
            </td>
            <td class="py-2 font-medium text-slate-200">{{ ord.name }} ({{ ord.symbol }})</td>
            <td class="py-2 text-right text-slate-200">¥{{ formatPrice(ord.price) }}</td>
            <td class="py-2 text-right text-slate-200">{{ ord.shares }}</td>
            <td class="py-2 text-right text-slate-400">¥{{ formatPrice(ord.fee) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup>
import { ref, computed } from 'vue';
import { formatPrice, formatPct, formatChange, getPriceColorClass } from '../utils/format';

const props = defineProps({
  account: { type: Object, required: true },
  positionList: { type: Array, default: () => [] },
  quotes: { type: Object, default: () => ({}) },
  exportJson: { type: Function, required: true },
  importJson: { type: Function, required: true },
  resetAccount: { type: Function, required: true },
});

defineEmits(['select-stock']);

const activeTab = ref('positions');

const enrichedPositions = computed(() =>
  props.positionList.map((pos) => {
    const live = props.quotes[pos.symbol];
    const curPrice = live?.price || pos.avgCost;
    const marketValue = curPrice * pos.shares;
    const costValue = pos.avgCost * pos.shares;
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

const totalAssets = computed(() => Number((props.account.cash + totalMarketValue.value).toFixed(2)));

const totalPnl = computed(() => Number((totalAssets.value - props.account.initialCash).toFixed(2)));

const totalPnlPct = computed(() =>
  props.account.initialCash > 0 ? (totalPnl.value / props.account.initialCash) * 100 : 0
);

function handleExport() {
  const blob = new Blob([props.exportJson()], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `quant_paper_account_${Date.now()}.json`;
  a.click();
  URL.revokeObjectURL(url);
}

function handleImportFile(e) {
  const file = e.target.files?.[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    const res = props.importJson(String(reader.result || ''));
    alert(res.message);
  };
  reader.readAsText(file);
  e.target.value = '';
}

function handleReset() {
  if (confirm('确定要清空所有持仓和成交记录，重置为初始 100,000 元模拟资金吗？')) {
    props.resetAccount();
  }
}
</script>

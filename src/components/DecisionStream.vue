<template>
  <section class="flex flex-col gap-3 rounded-xl border border-slate-800 bg-slate-900/80 p-3.5 text-xs">
    <!-- 顶部标题栏 -->
    <div class="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/90 pb-2.5">
      <div>
        <div class="flex items-center gap-2">
          <h2 class="text-sm font-bold text-slate-100">策略决策信号流</h2>
          <span class="rounded bg-sky-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-sky-300">
            {{ filteredSignals.length }} 条候选
          </span>
        </div>
        <p class="mt-0.5 text-[11px] text-slate-400">
          基于趋势结构与量能配合筛选，结合当前市场温度动态控制风险敞口
        </p>
      </div>

      <!-- 策略筛选按钮 -->
      <div class="flex flex-wrap items-center gap-1">
        <button
          v-for="tab in strategyTabs"
          :key="tab"
          type="button"
          @click="selectedStrategy = tab"
          class="rounded-md px-2 py-1 text-[11px] font-medium transition"
          :class="
            selectedStrategy === tab
              ? 'bg-sky-600 text-white'
              : 'border border-slate-800 bg-slate-950/80 text-slate-400 hover:border-slate-700 hover:text-slate-200'
          "
        >
          {{ tab }}
        </button>
      </div>
    </div>

    <!-- 策略说明区：回答「选股逻辑」与「为什么要分散买入多只」 -->
    <div class="grid grid-cols-1 gap-2 rounded-lg border border-sky-500/20 bg-slate-950/75 p-2.5 sm:grid-cols-2">
      <div class="rounded-md bg-slate-900/80 p-2">
        <div class="text-[11px] font-bold text-sky-300">📌 为什么选这些股票？</div>
        <p class="mt-1 text-[11px] leading-relaxed text-slate-300">
          优先筛选沪深京非 ST 有效池中均线多头排列、量能温和放大且换手活跃的标的，寻找顺势延续窗口，并以预设止损/止盈锚点约束单笔风险。
        </p>
      </div>
      <div class="rounded-md bg-slate-900/80 p-2">
        <div class="text-[11px] font-bold text-amber-300">🛡️ 为什么要分散买入，而不是重仓一只？</div>
        <p class="mt-1 text-[11px] leading-relaxed text-slate-300">
          短线与趋势信号均存在假突破或盘面突发分歧风险。分散多只小仓位可平滑单票黑天鹅冲击、控制组合最大回撤并提高整体容错率。
        </p>
      </div>
    </div>

    <!-- 信号列表 -->
    <div v-if="filteredSignals.length === 0" class="py-8 text-center text-[11px] text-slate-500">
      当前筛选条件下暂无符合条件的策略信号
    </div>

    <div v-else class="grid grid-cols-1 gap-2.5 md:grid-cols-2">
      <article
        v-for="sig in filteredSignals"
        :key="sig.id || sig.symbol"
        @click="$emit('select-stock', buildDrawerPayload(sig))"
        class="group cursor-pointer rounded-xl border border-slate-800/90 bg-slate-950/70 p-3 transition hover:border-sky-500/50 hover:bg-slate-900/90"
      >
        <!-- 卡片头部：名称、代码、策略标签与评分 -->
        <div class="flex items-start justify-between gap-2">
          <div>
            <div class="flex items-center gap-1.5">
              <span class="text-sm font-bold text-slate-100 group-hover:text-sky-400">
                {{ sig.name }}
              </span>
              <span class="font-mono text-[10px] text-slate-500">{{ sig.symbol || sig.code }}</span>
              <span
                v-if="positions?.[normalizeSymbol(sig.symbol || sig.code)]"
                class="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300"
              >
                账簿持仓中
              </span>
            </div>
            <div class="mt-1 flex flex-wrap items-center gap-1.5">
              <span class="rounded bg-sky-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-sky-300">
                策略：{{ sig.strategy || '趋势量能策略' }}
              </span>
              <span class="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                信号分 {{ sig.score ?? '--' }}
              </span>
            </div>
          </div>

          <div class="text-right font-mono">
            <div class="text-sm font-bold" :class="getPriceColorClass(getLiveChangePct(sig))">
              ¥{{ formatPrice(getLivePrice(sig)) }}
            </div>
            <div class="text-[11px] font-semibold" :class="getPriceColorClass(getLiveChangePct(sig))">
              {{ formatPct(getLiveChangePct(sig)) }}
            </div>
          </div>
        </div>

        <!-- 入选逻辑说明（1-2句话） -->
        <p class="mt-2 rounded-lg bg-slate-900/75 px-2.5 py-1.5 text-[11px] leading-relaxed text-slate-300">
          <span class="font-semibold text-slate-200">入选逻辑：</span>{{ sig.reason || '均线结构向上且量能配合，具备短线趋势跟踪价值。' }}
        </p>

        <!-- 风控锚点 + 结合市场温度的仓位/风险提示 -->
        <div class="mt-2 flex flex-wrap items-center justify-between gap-1.5 border-t border-slate-800/70 pt-2 font-mono text-[10px]">
          <div class="flex items-center gap-2">
            <span class="text-emerald-400">止损 ¥{{ formatPrice(sig.stop_loss) }}</span>
            <span class="text-slate-600">|</span>
            <span class="text-red-400">止盈 ¥{{ formatPrice(sig.take_profit) }}</span>
          </div>
          <span class="font-sans text-[10px] text-amber-300/90">
            {{ getRiskHint(sig) }}
          </span>
        </div>
      </article>
    </div>
  </section>
</template>

<script setup>
import { ref, computed } from 'vue';
import { formatPrice, formatPct, getPriceColorClass } from '../utils/format';
import { normalizeSymbol } from '../utils/quoteParser';

const props = defineProps({
  signals: {
    type: Array,
    default: () => [],
  },
  quotes: {
    type: Object,
    default: () => ({}),
  },
  positions: {
    type: Object,
    default: () => ({}),
  },
  market: {
    type: Object,
    default: () => ({}),
  },
  autoTradeEnabled: {
    type: Boolean,
    default: true,
  },
});

defineEmits(['select-stock']);

const selectedStrategy = ref('全部');

const strategyTabs = computed(() => {
  const set = new Set(['全部']);
  for (const s of props.signals || []) {
    if (s.strategy) set.add(s.strategy);
  }
  return Array.from(set);
});

const filteredSignals = computed(() => {
  const list = props.signals || [];
  if (selectedStrategy.value === '全部') return list;
  return list.filter((s) => s.strategy === selectedStrategy.value);
});

function getLiveQuote(sig) {
  const sym = normalizeSymbol(sig.symbol || sig.code);
  return props.quotes?.[sym] || null;
}

function getLivePrice(sig) {
  return Number(getLiveQuote(sig)?.price) || Number(sig.price) || 0;
}

function getLiveChangePct(sig) {
  const q = getLiveQuote(sig);
  if (q && q.changePct !== undefined && q.changePct !== null) {
    return Number(q.changePct);
  }
  return Number(sig.change_pct) || 0;
}

function getRiskHint(sig) {
  const tag = props.market?.tag || '震荡';
  const cap = Number(props.market?.suggested_pos_pct ?? 50);
  const score = Number(sig.score ?? 70);
  if (tag === '冰点' || cap <= 30) {
    return `冰点防守(上限${cap}%) · 轻仓分散试错`;
  }
  if (tag === '过热' || cap <= 40) {
    return `高温防冲高回落(上限${cap}%) · 严格止损`;
  }
  if (score >= 80) {
    return `${tag}环境(上限${cap}%) · 趋势较强可分散配置`;
  }
  return `${tag}环境(上限${cap}%) · 分散建仓控回撤`;
}

function buildDrawerPayload(sig) {
  const sym = normalizeSymbol(sig.symbol || sig.code);
  return {
    ...sig,
    symbol: sym,
    livePrice: getLivePrice(sig),
  };
}
</script>

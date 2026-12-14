<template>
  <section class="flex h-full flex-col rounded-xl border border-slate-800 bg-slate-900/80 p-3.5 text-xs">
    <div class="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/90 pb-2.5">
      <div>
        <div class="flex items-center gap-2">
          <h2 class="text-sm font-bold text-slate-100">策略决策流 · 信号池</h2>
          <span class="rounded bg-sky-500/15 px-2 py-0.5 font-mono text-[11px] font-semibold text-sky-400">
            {{ signals.length }} 条
          </span>
          <span
            class="rounded px-1.5 py-0.5 text-[10px] font-medium"
            :class="autoTradeEnabled ? 'bg-red-500/15 text-red-400' : 'bg-slate-800 text-slate-400'"
          >
            {{ autoTradeEnabled ? '自动建仓已启用' : '自动建仓已暂停' }}
          </span>
        </div>
        <p class="mt-0.5 text-[11px] text-slate-400">
          新信号自动按规则模拟买入 · 点击卡片看分时/前复权日K或手动介入
        </p>
      </div>

      <form @submit.prevent="handleQuickLookup" class="flex items-center gap-1.5">
        <input
          v-model.trim="customCode"
          type="text"
          maxlength="8"
          placeholder="代码如 600519"
          class="w-28 rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-[11px] text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
        />
        <button
          type="submit"
          class="rounded-md bg-slate-800 px-2.5 py-1 text-[11px] font-medium text-slate-200 transition hover:bg-slate-700"
        >
          看盘
        </button>
      </form>
    </div>

    <div
      v-if="signals.length === 0"
      class="my-auto flex flex-col items-center justify-center py-10 text-center text-slate-400"
    >
      <p>当前快照暂无满足条件的策略候选标的</p>
      <p class="mt-1 text-[11px] text-slate-500">可切换上方「时间胶囊」查看其他日期或输入代码看盘</p>
    </div>

    <div
      v-else
      class="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2"
    >
      <article
        v-for="item in enrichedSignals"
        :key="item.id || item.symbol"
        @click="$emit('select-stock', item)"
        class="group flex cursor-pointer flex-col justify-between rounded-lg border border-slate-800 bg-slate-950/75 p-3 transition hover:border-sky-500/60 hover:bg-slate-900"
      >
        <div>
          <div class="flex items-start justify-between gap-2">
            <div>
              <div class="flex items-center gap-1.5">
                <span class="text-sm font-bold text-slate-100 group-hover:text-sky-400">
                  {{ item.liveName }}
                </span>
                <span class="rounded bg-slate-800/90 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                  {{ item.code }}
                </span>
              </div>

              <div class="mt-1 flex flex-wrap items-center gap-1">
                <span class="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-medium text-amber-300">
                  {{ item.strategy }}
                </span>
                <span class="font-mono text-[10px] text-slate-500">分 {{ item.score }}</span>
                <span
                  v-if="item.isHolding"
                  class="rounded bg-red-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-red-300"
                >
                  已持仓 {{ item.holdingShares }}股
                </span>
              </div>
            </div>

            <div class="text-right">
              <div class="font-mono text-sm font-bold" :class="getPriceColorClass(item.liveChangePct)">
                ¥{{ formatPrice(item.livePrice) }}
              </div>
              <div class="font-mono text-[11px] font-semibold" :class="getPriceColorClass(item.liveChangePct)">
                {{ formatPct(item.liveChangePct) }}
              </div>
            </div>
          </div>

          <div class="mt-2.5 grid grid-cols-3 gap-1 rounded bg-slate-900/90 px-2 py-1 font-mono text-[10px]">
            <div>
              <span class="text-slate-500">止损</span>
              <span class="ml-1 font-semibold text-emerald-400">{{ formatPrice(item.stop_loss) }}</span>
            </div>
            <div>
              <span class="text-slate-500">止盈</span>
              <span class="ml-1 font-semibold text-red-400">{{ formatPrice(item.take_profit) }}</span>
            </div>
            <div class="text-right">
              <span class="text-slate-500">换手</span>
              <span class="ml-1 font-semibold text-slate-300">{{ item.turnover }}%</span>
            </div>
          </div>

          <p class="mt-2 line-clamp-2 text-[11px] leading-relaxed text-slate-400">
            {{ item.reason }}
          </p>
        </div>

        <div class="mt-2 flex items-center justify-between border-t border-slate-800/70 pt-1.5 font-mono text-[10px] text-slate-500">
          <span>{{ item.generated_at || '策略快照' }}</span>
          <span class="text-sky-400/90 group-hover:text-sky-300">详情 / 下单 →</span>
        </div>
      </article>
    </div>
  </section>
</template>

<script setup>
import { ref, computed } from 'vue';
import { formatPrice, formatPct, getPriceColorClass } from '../utils/format';
import { normalizeSymbol, stripExchangePrefix } from '../utils/quoteParser';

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
  autoTradeEnabled: {
    type: Boolean,
    default: true,
  },
});

const emit = defineEmits(['select-stock']);

const customCode = ref('');

const enrichedSignals = computed(() =>
  props.signals.map((sig) => {
    const sym = normalizeSymbol(sig.symbol || sig.code);
    const live = props.quotes[sym];
    const pos = props.positions?.[sym];
    return {
      ...sig,
      symbol: sym,
      code: sig.code || stripExchangePrefix(sym),
      liveName: live?.name || sig.name,
      livePrice: live?.price || sig.price,
      liveChangePct: live?.changePct ?? sig.change_pct,
      isHolding: Boolean(pos && pos.shares > 0),
      holdingShares: pos?.shares || 0,
    };
  })
);

function handleQuickLookup() {
  const sym = normalizeSymbol(customCode.value);
  if (!/^(sh|sz|bj)\d{6}$/.test(sym)) return;
  const live = props.quotes[sym];
  emit('select-stock', {
    symbol: sym,
    code: stripExchangePrefix(sym),
    name: live?.name || sym.toUpperCase(),
    liveName: live?.name || sym.toUpperCase(),
    livePrice: live?.price || 0,
  });
  customCode.value = '';
}
</script>

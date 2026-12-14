<template>
  <section class="flex flex-col rounded-2xl border border-slate-800 bg-slate-900/70 p-4 sm:p-5">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div>
        <div class="flex items-center gap-2">
          <h2 class="text-base font-bold text-slate-100">交易决策流 · 策略候选池</h2>
          <span class="rounded-full bg-sky-500/15 px-2.5 py-0.5 text-xs font-medium text-sky-400">
            {{ signals.length }} 只信号
          </span>
        </div>
        <p class="mt-0.5 text-xs text-slate-400">
          点击任意卡片查看分时/前复权日K线并执行模拟下单（自动融合盘中实时价）
        </p>
      </div>

      <!-- 快捷代码查询输入框 -->
      <form @submit.prevent="handleQuickLookup" class="flex items-center gap-1.5">
        <input
          v-model.trim="customCode"
          type="text"
          maxlength="8"
          placeholder="输入代码如 600519"
          class="w-36 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
        />
        <button
          type="submit"
          class="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-slate-700"
        >
          看盘
        </button>
      </form>
    </div>

    <!-- 空状态 -->
    <div
      v-if="signals.length === 0"
      class="my-auto flex flex-col items-center justify-center py-12 text-center text-sm text-slate-400"
    >
      <p>当前周期暂无满足严格均线多头条件的候选标的</p>
      <p class="mt-1 text-xs text-slate-500">可在右上角输入任意 A 股代码直接看盘或模拟交易</p>
    </div>

    <!-- 卡片网格：移动端支持横向滚动，桌面端 2 列展示 -->
    <div
      v-else
      class="mt-4 flex gap-3 overflow-x-auto pb-2 md:grid md:grid-cols-2 md:overflow-visible md:pb-0"
    >
      <article
        v-for="item in mergedSignals"
        :key="item.symbol"
        @click="$emit('select-stock', item)"
        class="group min-w-[270px] flex-1 cursor-pointer rounded-xl border border-slate-800 bg-slate-950/75 p-3.5 transition hover:border-sky-500/50 hover:bg-slate-900"
      >
        <div class="flex items-start justify-between gap-2">
          <div>
            <div class="flex items-center gap-2">
              <span class="text-sm font-bold text-slate-100 group-hover:text-sky-400">
                {{ item.liveName }}
              </span>
              <span class="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] font-mono text-slate-400">
                {{ item.code }}
              </span>
            </div>
            <div class="mt-1 flex items-center gap-1.5">
              <span class="rounded bg-red-500/15 px-2 py-0.5 text-[11px] font-medium text-red-400">
                {{ item.strategy }}
              </span>
              <span class="text-[11px] text-slate-500">评分 {{ item.score }}</span>
            </div>
          </div>

          <div class="text-right">
            <div class="text-base font-bold" :class="getPriceColorClass(item.liveChangePct)">
              ¥{{ formatPrice(item.livePrice) }}
            </div>
            <div class="text-xs font-semibold" :class="getPriceColorClass(item.liveChangePct)">
              {{ formatPct(item.liveChangePct) }}
            </div>
          </div>
        </div>

        <!-- 止损 / 止盈 / 换手参数 -->
        <div class="mt-3 grid grid-cols-3 gap-1.5 rounded-lg bg-slate-900/90 px-2.5 py-1.5 text-[11px]">
          <div>
            <span class="text-slate-500">参考止损</span>
            <div class="font-semibold text-emerald-400">¥{{ formatPrice(item.stop_loss) }}</div>
          </div>
          <div>
            <span class="text-slate-500">参考止盈</span>
            <div class="font-semibold text-red-400">¥{{ formatPrice(item.take_profit) }}</div>
          </div>
          <div class="text-right">
            <span class="text-slate-500">信号换手</span>
            <div class="font-semibold text-slate-300">{{ item.turnover }}%</div>
          </div>
        </div>

        <p class="mt-2.5 line-clamp-2 text-xs leading-relaxed text-slate-400">
          {{ item.reason }}
        </p>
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
});

const emit = defineEmits(['select-stock']);

const customCode = ref('');

// 优先用盘中实时行情覆盖静态快照价格
const mergedSignals = computed(() =>
  props.signals.map((sig) => {
    const sym = normalizeSymbol(sig.symbol || sig.code);
    const live = props.quotes[sym];
    return {
      ...sig,
      symbol: sym,
      code: sig.code || stripExchangePrefix(sym),
      liveName: live?.name || sig.name,
      livePrice: live?.price || sig.price,
      liveChangePct: live?.changePct ?? sig.change_pct,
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

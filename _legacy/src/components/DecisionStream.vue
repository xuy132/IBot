<template>
  <section class="rounded-2xl border border-slate-800 bg-slate-900/75 p-5 shadow-lg backdrop-blur-sm">
    <!-- 标题与策略标签筛选 -->
    <div class="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <div class="flex items-center gap-2.5">
          <h2 class="text-lg font-bold tracking-tight text-slate-100">策略决策信号流</h2>
          <span class="rounded-full border border-sky-500/30 bg-sky-500/10 px-2.5 py-0.5 text-xs font-semibold text-sky-300">
            {{ filteredSignals.length }} 条候选
          </span>
          <span
            v-if="resonanceCount > 0"
            class="rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-0.5 text-xs font-semibold text-amber-300"
          >
            {{ resonanceCount }} 只多策略共振
          </span>
        </div>
        <p class="mt-1 text-xs text-slate-400">
          多策略共振与量价结构筛选 · 含上方套牢筹码测算与 20 日迷你 K 线（点击标的按需加载完整分时/多周期 K 线）
        </p>
      </div>

      <!-- 策略分类过滤胶囊 -->
      <div class="flex flex-wrap items-center gap-1.5">
        <button
          v-for="tab in filterTabs"
          :key="tab.key"
          type="button"
          @click="activeTab = tab.key"
          :class="[
            'rounded-lg px-2.5 py-1 text-xs font-medium transition',
            activeTab === tab.key
              ? 'bg-sky-500 text-slate-950 shadow-sm'
              : 'border border-slate-700/80 bg-slate-800/70 text-slate-300 hover:border-slate-600 hover:text-white'
          ]"
        >
          {{ tab.label }}
        </button>
      </div>
    </div>

    <!-- 策略透明解释双卡片 -->
    <div class="mb-4 grid grid-cols-1 gap-3 md:grid-cols-2">
      <div class="rounded-xl border border-slate-800/90 bg-slate-950/60 p-3.5">
        <div class="text-xs font-semibold text-sky-300">📌 为什么选这些股票？</div>
        <p class="mt-1 text-xs leading-relaxed text-slate-400">
          基于「均线多头、放量突破、趋势回踩、资金活跃」四维因子交叉筛选，优先提取多策略共振且上方套牢筹码轻的标的，并预设止损（-6%）与止盈（+12%）风控锚点。
        </p>
      </div>
      <div class="rounded-xl border border-slate-800/90 bg-slate-950/60 p-3.5">
        <div class="text-xs font-semibold text-emerald-300">🛡️ 为什么要分散买入，而不是重仓一只？</div>
        <p class="mt-1 text-xs leading-relaxed text-slate-400">
          短线与趋势信号均存在假突破或盘面突发分歧风险。分散多只小仓位并结合市场温度上限（当前建议 {{ suggestedPosPct }}%），可平滑单票黑天鹅冲击、提高整体容错率。
        </p>
      </div>
    </div>

    <!-- 空状态 -->
    <div
      v-if="filteredSignals.length === 0"
      class="rounded-xl border border-dashed border-slate-800 bg-slate-950/40 py-10 text-center text-sm text-slate-400"
    >
      当前筛选条件下暂无符合条件的策略信号
    </div>

    <!-- 紧凑结构化候选列表（含股票 / 策略 / 涨跌换手 / 上方筹码 / 20日迷你K线 / 点击抽屉） -->
    <div v-else class="overflow-x-auto rounded-xl border border-slate-800/90 bg-slate-950/50">
      <table class="w-full min-w-[780px] border-collapse text-left text-xs">
        <thead>
          <tr class="border-b border-slate-800/90 bg-slate-900/80 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            <th class="px-3.5 py-2.5">标的 / 代码</th>
            <th class="px-3 py-2.5">命中策略与评分</th>
            <th class="px-3 py-2.5 text-right">现价 / 涨跌</th>
            <th class="px-3 py-2.5 text-right">换手率</th>
            <th class="px-3 py-2.5">上方套牢筹码</th>
            <th class="px-3 py-2.5 text-center">20日K线</th>
            <th class="px-3 py-2.5 text-right">风控锚点 & 看盘</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-800/70">
          <tr
            v-for="sig in filteredSignals"
            :key="sig.id || sig.code"
            @click="handleOpenDetail(sig)"
            class="group cursor-pointer transition hover:bg-slate-800/55"
          >
            <!-- 标的 -->
            <td class="px-3.5 py-3">
              <div class="flex items-center gap-2">
                <span class="font-bold text-slate-100 group-hover:text-sky-300 transition">
                  {{ sig.name }}
                </span>
                <span
                  v-if="isHeld(sig.code)"
                  class="rounded border border-emerald-500/40 bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-300"
                >
                  已持仓
                </span>
              </div>
              <div class="mt-0.5 font-mono text-[11px] text-slate-400">
                {{ sig.symbol || sig.code }}
              </div>
            </td>

            <!-- 策略标签 + 评分 + 归因摘要 -->
            <td class="px-3 py-3 max-w-[240px]">
              <div class="flex flex-wrap items-center gap-1.5">
                <span
                  :class="[
                    'rounded-md border px-2 py-0.5 text-[11px] font-semibold',
                    String(sig.strategy || '').includes('共振')
                      ? 'border-amber-500/40 bg-amber-500/15 text-amber-300'
                      : 'border-sky-500/35 bg-sky-500/10 text-sky-300'
                  ]"
                >
                  {{ sig.strategy }}
                </span>
                <span class="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[11px] font-bold text-slate-200">
                  {{ sig.score }}分
                </span>
              </div>
              <p class="mt-1 line-clamp-1 text-[11px] text-slate-400" :title="sig.reason">
                {{ sig.reason }}
              </p>
            </td>

            <!-- 现价与涨跌幅（A股红涨绿跌） -->
            <td class="px-3 py-3 text-right font-mono">
              <div class="font-semibold text-slate-100">¥{{ Number(sig.price || 0).toFixed(2) }}</div>
              <div
                :class="[
                  'mt-0.5 font-semibold',
                  Number(sig.change_pct) > 0
                    ? 'text-rose-400'
                    : Number(sig.change_pct) < 0
                    ? 'text-emerald-400'
                    : 'text-slate-400'
                ]"
              >
                {{ Number(sig.change_pct) > 0 ? '+' : '' }}{{ Number(sig.change_pct || 0).toFixed(2) }}%
              </div>
            </td>

            <!-- 换手率 -->
            <td class="px-3 py-3 text-right font-mono text-slate-300">
              {{ Number(sig.turnover || 0).toFixed(2) }}%
            </td>

            <!-- 上方套牢筹码 -->
            <td class="px-3 py-3">
              <div class="flex items-center gap-2">
                <div class="h-1.5 w-14 overflow-hidden rounded-full bg-slate-800">
                  <div
                    class="h-full rounded-full transition-all"
                    :class="chipBarClass(sig.overhead_chip_pct)"
                    :style="{ width: `${Math.min(Math.max(Number(sig.overhead_chip_pct ?? 0), 4), 100)}%` }"
                  ></div>
                </div>
                <span class="font-mono text-[11px]" :class="chipTextClass(sig.overhead_chip_pct)">
                  {{ sig.overhead_chip_pct ?? 0 }}%
                </span>
              </div>
              <div class="mt-0.5 text-[10px] text-slate-500">
                {{ Number(sig.overhead_chip_pct ?? 0) <= 15 ? '轻套牢阻力' : Number(sig.overhead_chip_pct ?? 0) <= 35 ? '适中筹码' : '上方抛压偏重' }}
              </div>
            </td>

            <!-- 20日迷你 K 线（内联轻量 SVG，无外部图片文件） -->
            <td class="px-3 py-3 text-center">
              <div class="inline-flex items-center justify-center rounded border border-slate-800/80 bg-slate-900/90 px-1.5 py-1">
                <svg
                  v-if="Array.isArray(sig.sparkline) && sig.sparkline.length >= 2"
                  width="88"
                  height="26"
                  viewBox="0 0 88 26"
                  class="overflow-visible"
                >
                  <g v-for="(bar, idx) in normalizeCandles(sig.sparkline)" :key="idx">
                    <!-- 上下影线 -->
                    <line
                      :x1="bar.x"
                      :y1="bar.yHigh"
                      :x2="bar.x"
                      :y2="bar.yLow"
                      :stroke="bar.up ? '#fb7185' : '#34d399'"
                      stroke-width="1"
                    />
                    <!-- K线实体 -->
                    <rect
                      :x="bar.x - 1.4"
                      :y="bar.yTop"
                      width="2.8"
                      :height="bar.bodyH"
                      :fill="bar.up ? '#fb7185' : '#34d399'"
                      rx="0.4"
                    />
                  </g>
                </svg>
                <span v-else class="px-2 text-[10px] text-slate-500">待更新</span>
              </div>
            </td>

            <!-- 止盈止损 & 详情按钮 -->
            <td class="px-3.5 py-3 text-right">
              <div class="font-mono text-[10px] text-slate-400">
                <span class="text-emerald-400">损¥{{ Number(sig.stop_loss || 0).toFixed(2) }}</span>
                <span class="mx-1 text-slate-600">/</span>
                <span class="text-rose-400">盈¥{{ Number(sig.take_profit || 0).toFixed(2) }}</span>
              </div>
              <button
                type="button"
                @click.stop="handleOpenDetail(sig)"
                class="mt-1 inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-800/90 px-2 py-0.5 text-[11px] font-medium text-sky-300 transition hover:border-sky-500/50 hover:bg-sky-500/15"
              >
                分时/K线 →
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  signals: {
    type: Array,
    default: () => [],
  },
  suggestedPosPct: {
    type: Number,
    default: 50,
  },
  heldCodes: {
    type: Array,
    default: () => [],
  },
})

const emit = defineEmits(['select-stock', 'open-drawer'])

const activeTab = ref('all')

const filterTabs = [
  { key: 'all', label: '全部' },
  { key: 'resonance', label: '多策略共振' },
  { key: 'bull', label: '均线多头' },
  { key: 'breakout', label: '放量突破' },
  { key: 'pullback', label: '趋势回踩' },
]

const resonanceCount = computed(() => {
  return (props.signals || []).filter((s) => String(s.strategy || '').includes('共振')).length
})

const filteredSignals = computed(() => {
  const list = props.signals || []
  if (activeTab.value === 'all') return list
  if (activeTab.value === 'resonance') {
    return list.filter((s) => String(s.strategy || '').includes('共振'))
  }
  if (activeTab.value === 'bull') {
    return list.filter((s) => String(s.strategy || '').includes('均线') || String(s.reason || '').includes('均线多头'))
  }
  if (activeTab.value === 'breakout') {
    return list.filter((s) => String(s.strategy || '').includes('突破') || String(s.reason || '').includes('放量突破'))
  }
  if (activeTab.value === 'pullback') {
    return list.filter((s) => String(s.strategy || '').includes('回踩') || String(s.reason || '').includes('趋势回踩'))
  }
  return list
})

function isHeld(code) {
  const c6 = String(code || '').replace(/^(sh|sz|bj)/i, '').padStart(6, '0')
  return (props.heldCodes || []).some((hc) => String(hc).replace(/^(sh|sz|bj)/i, '').padStart(6, '0') === c6)
}

function chipBarClass(pct) {
  const v = Number(pct ?? 0)
  if (v <= 15) return 'bg-emerald-400'
  if (v <= 35) return 'bg-amber-400'
  return 'bg-rose-400'
}

function chipTextClass(pct) {
  const v = Number(pct ?? 0)
  if (v <= 15) return 'text-emerald-300'
  if (v <= 35) return 'text-amber-300'
  return 'text-rose-300'
}

function normalizeCandles(sparkline) {
  const items = sparkline.slice(-20)
  const highs = items.map((d) => Number(d.h ?? d.c ?? 0))
  const lows = items.map((d) => Number(d.l ?? d.c ?? 0))
  const maxP = Math.max(...highs)
  const minP = Math.min(...lows)
  const span = Math.max(maxP - minP, 0.01)
  const width = 88
  const height = 26
  const padY = 2
  const usableH = height - padY * 2
  const stepX = width / Math.max(items.length, 1)

  const toY = (px) => padY + ((maxP - px) / span) * usableH

  return items.map((d, idx) => {
    const o = Number(d.o ?? d.c ?? 0)
    const c = Number(d.c ?? o)
    const h = Number(d.h ?? Math.max(o, c))
    const l = Number(d.l ?? Math.min(o, c))
    const up = c >= o
    const yO = toY(o)
    const yC = toY(c)
    const yTop = Math.min(yO, yC)
    const bodyH = Math.max(Math.abs(yC - yO), 1.4)
    return {
      x: Number(((idx + 0.5) * stepX).toFixed(1)),
      yHigh: Number(toY(h).toFixed(1)),
      yLow: Number(toY(l).toFixed(1)),
      yTop: Number(yTop.toFixed(1)),
      bodyH: Number(bodyH.toFixed(1)),
      up,
    }
  })
}

function handleOpenDetail(sig) {
  const payload = {
    symbol: sig.symbol || (String(sig.code).startsWith('6') ? `sh${sig.code}` : `sz${sig.code}`),
    code: sig.code,
    name: sig.name,
    price: sig.price,
    change_pct: sig.change_pct,
    stop_loss: sig.stop_loss,
    take_profit: sig.take_profit,
    strategy: sig.strategy,
    reason: sig.reason,
  }
  emit('select-stock', payload)
  emit('open-drawer', payload)
}
</script>
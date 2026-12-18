<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps({
  // 初始账簿数据（若未传则使用当前基准数据）
  initialLedger: {
    type: Object,
    default: () => ({
      updatedAt: '2026-12-15 13:26:46',
      initialCapital: 100000,
      cash: 54436,
      totalFees: 30,
      buyFees: 30,
      sellFees: 0,
      wins: 0,
      losses: 0,
      positions: [
        {
          symbol: 'sz002685',
          name: '华东重机',
          shares: 900,
          sellableShares: 900,
          costPrice: 10.296,
          lastPrice: 10.30,
          stopLoss: 9.68,
          takeProfit: 11.53,
          strategy: '放量趋势突破',
          entryTime: '2026-12-14 15:52:57',
        },
        {
          symbol: 'sh600150',
          name: '中国船舶',
          shares: 200,
          sellableShares: 200,
          costPrice: 36.895,
          lastPrice: 36.90,
          stopLoss: 34.68,
          takeProfit: 41.32,
          strategy: '均线多头蓄势',
          entryTime: '2026-12-14 15:52:57',
        },
        {
          symbol: 'sz000158',
          name: '常山北明',
          shares: 300,
          sellableShares: 300,
          costPrice: 25.197,
          lastPrice: 22.66,
          stopLoss: 23.69,
          takeProfit: 28.22,
          strategy: '均线多头蓄势',
          entryTime: '2026-12-14 15:52:57',
        },
        {
          symbol: 'sz301316',
          name: '慧博云通',
          shares: 100,
          sellableShares: 100,
          costPrice: 60.05,
          lastPrice: 60.05,
          stopLoss: 56.45,
          takeProfit: 67.26,
          strategy: '均线多头蓄势',
          entryTime: '2026-12-14 15:52:57',
        },
        {
          symbol: 'sz002268',
          name: '电科网安',
          shares: 300,
          sellableShares: 300,
          costPrice: 25.747,
          lastPrice: 25.75,
          stopLoss: 24.20,
          takeProfit: 28.84,
          strategy: '均线多头蓄势',
          entryTime: '2026-12-14 15:52:57',
        },
        {
          symbol: 'sz300766',
          name: '每日互动',
          shares: 300,
          sellableShares: 300,
          costPrice: 25.437,
          lastPrice: 25.44,
          stopLoss: 23.91,
          takeProfit: 28.49,
          strategy: '放量趋势突破',
          entryTime: '2026-12-14 15:52:57',
        },
      ],
    }),
  },
  // 外部传入的实时报价映射：{ sz000158: { price: 22.66, changePct: -10.01 } }
  externalQuotes: {
    type: Object,
    default: () => ({}),
  },
  // 外部情绪信息（用于让“明日计划”与当前情绪保持一致）
  sentimentInfo: {
    type: Object,
    default: () => ({
      temp: '48.4°',
      regime: '震荡',
      maxPosition: '25%',
    }),
  },
  // 法定节假日 / 休市日 YYYY-MM-DD 列表
  holidayDates: {
    type: Array,
    default: () => [
      '2027-01-01',
    ],
  },
})

const emit = defineEmits(['select-symbol'])

const internalQuotes = ref({})
const isMobile = ref(false)
const currentYear = ref(2026)
const currentMonth = ref(12) // 1-12
const selectedDateStr = ref('2026-12-15')
let pollTimer = null

const checkViewport = () => {
  if (typeof window !== 'undefined') {
    isMobile.value = window.innerWidth < 640
  }
}

// 规范化股票代码，如 000158 -> sz000158, 600150 -> sh600150
function normalizeSymbol(raw = '') {
  const clean = String(raw).trim().toLowerCase()
  if (/^(sh|sz|bj)\d{6}$/.test(clean)) return clean
  const digits = clean.replace(/\D/g, '')
  if (digits.length !== 6) return clean
  if (digits.startsWith('6')) return `sh${digits}`
  if (digits.startsWith('4') || digits.startsWith('8') || digits.startsWith('9')) {
    return `bj${digits}`
  }
  return `sz${digits}`
}

async function fetchLiveQuotesForPositions() {
  const symbols = (props.initialLedger.positions || [])
    .map((p) => normalizeSymbol(p.symbol))
    .filter(Boolean)
  if (!symbols.length) return

  try {
    const res = await fetch(`/api/quote?symbols=${encodeURIComponent(symbols.join(','))}`, {
      cache: 'no-store',
    })
    if (!res.ok) return
    const data = await res.json()
    const nextMap = { ...internalQuotes.value }

    // 兼容常见返回结构：{ quotes: { sz000158: { price } } } 或数组/字典
    const source = data?.quotes || data?.data || data || {}
    if (Array.isArray(source)) {
      for (const item of source) {
        const key = normalizeSymbol(item?.symbol || item?.code)
        const price = Number(item?.price ?? item?.now ?? item?.lastPrice)
        if (key && Number.isFinite(price) && price > 0) {
          nextMap[key] = {
            price,
            changePct: Number(item?.changePct ?? item?.pct ?? 0),
          }
        }
      }
    } else if (typeof source === 'object') {
      for (const [rawKey, val] of Object.entries(source)) {
        const key = normalizeSymbol(rawKey)
        const price = Number(typeof val === 'object' ? (val?.price ?? val?.now ?? val?.lastPrice) : val)
        if (key && Number.isFinite(price) && price > 0) {
          nextMap[key] = {
            price,
            changePct: Number(typeof val === 'object' ? (val?.changePct ?? val?.pct ?? 0) : 0),
          }
        }
      }
    }
    internalQuotes.value = nextMap
  } catch {
    // 行情接口异常时静默保留已有报价与账簿价格
  }
}

onMounted(() => {
  checkViewport()
  window.addEventListener('resize', checkViewport)
  fetchLiveQuotesForPositions()
  pollTimer = setInterval(fetchLiveQuotesForPositions, 5000)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', checkViewport)
  if (pollTimer) clearInterval(pollTimer)
})

// 合并外部实时报价与组件内轮询报价
const mergedQuotes = computed(() => {
  const map = { ...internalQuotes.value }
  for (const [k, v] of Object.entries(props.externalQuotes || {})) {
    const key = normalizeSymbol(k)
    const price = Number(typeof v === 'object' ? (v?.price ?? v?.now ?? v?.lastPrice) : v)
    if (key && Number.isFinite(price) && price > 0) {
      map[key] = {
        price,
        changePct: Number(typeof v === 'object' ? (v?.changePct ?? v?.pct ?? 0) : 0),
      }
    }
  }
  return map
})

// 实时联动的持仓明细
const livePositions = computed(() => {
  const list = props.initialLedger.positions || []
  return list.map((item) => {
    const key = normalizeSymbol(item.symbol)
    const live = mergedQuotes.value[key]
    const currentPrice =
      live && Number.isFinite(live.price) && live.price > 0
        ? live.price
        : Number(item.lastPrice ?? item.costPrice ?? 0)

    const shares = Number(item.shares || 0)
    const costPrice = Number(item.costPrice || 0)
    const stopLoss = Number(item.stopLoss || 0)
    const takeProfit = Number(item.takeProfit || 0)

    const marketValue = currentPrice * shares
    const costTotal = costPrice * shares
    const pnlAmount = marketValue - costTotal
    const pnlPct = costTotal > 0 ? (pnlAmount / costTotal) * 100 : 0

    const isStopBreached = stopLoss > 0 && currentPrice <= stopLoss
    const isTakeProfitHit = takeProfit > 0 && currentPrice >= takeProfit

    return {
      ...item,
      normalizedSymbol: key,
      currentPrice,
      marketValue,
      pnlAmount,
      pnlPct,
      isStopBreached,
      isTakeProfitHit,
      isLive: Boolean(live && Number.isFinite(live.price) && live.price > 0),
    }
  })
})

// 账簿汇总指标（随现价实时联动）
const ledgerSummary = computed(() => {
  const initialCapital = Number(props.initialLedger.initialCapital ?? 100000)
  const cash = Number(props.initialLedger.cash ?? 0)
  const positionMarketValue = livePositions.value.reduce((sum, p) => sum + p.marketValue, 0)
  const totalAssets = cash + positionMarketValue
  const netPnl = totalAssets - initialCapital
  const netPnlPct = initialCapital > 0 ? (netPnl / initialCapital) * 100 : 0
  const positionRatio = totalAssets > 0 ? (positionMarketValue / totalAssets) * 100 : 0
  const breachedCount = livePositions.value.filter((p) => p.isStopBreached).length

  return {
    totalAssets,
    netPnl,
    netPnlPct,
    positionMarketValue,
    positionRatio,
    cash,
    totalFees: Number(props.initialLedger.totalFees ?? 30),
    buyFees: Number(props.initialLedger.buyFees ?? 30),
    sellFees: Number(props.initialLedger.sellFees ?? 0),
    wins: Number(props.initialLedger.wins ?? 0),
    losses: Number(props.initialLedger.losses ?? 0),
    breachedCount,
  }
})

// 明日计划文案（直接联动当前情绪，避免出现“25.4° 冰点”与上方“震荡”脱节）
const tomorrowPlanSummary = computed(() => {
  const regime = props.sentimentInfo?.regime || '震荡'
  const temp = props.sentimentInfo?.temp || '48.4°'
  const maxPos = props.sentimentInfo?.maxPosition || '25%'
  const breached = livePositions.value.filter((p) => p.isStopBreached)

  if (breached.length > 0) {
    const names = breached.map((p) => `${p.name}(${p.currentPrice.toFixed(2)})`).join('、')
    return `当前情绪 ${temp}（${regime}，上限 ${maxPos}）。以下持仓已跌破止损位：${names}，按 T+1 与风控纪律优先评估处理，不盲目加仓。`
  }
  return `当前情绪 ${temp}（${regime}，上限 ${maxPos}）。暂无触发止损/止盈的 T+1 卖出标的，按纪律控制仓位节奏，等待明确方向。`
})

// 交易日历构建（兼顾周末与法定节假日休市；移动端仅渲染周一至周五）
const holidaySet = computed(() => new Set(props.holidayDates || []))

const calendarCells = computed(() => {
  const y = currentYear.value
  const m = currentMonth.value
  const firstDay = new Date(y, m - 1, 1)
  const lastDay = new Date(y, m, 0)
  const totalDays = lastDay.getDate()

  // 补齐月初前的空白（周日=0 .. 周六=6）
  const leadingBlanks = firstDay.getDay()
  const rawCells = []

  for (let i = 0; i < leadingBlanks; i++) {
    rawCells.push({ empty: true, key: `blank-${i}` })
  }

  const tradeNotes = {
    '2026-12-14': { tag: '建仓买入', delta: '+0.00%' },
    '2026-12-15': { tag: '持仓 T+1', delta: '+0.01%' },
  }

  for (let d = 1; d <= totalDays; d++) {
    const mm = String(m).padStart(2, '0')
    const dd = String(d).padStart(2, '0')
    const dateStr = `${y}-${mm}-${dd}`
    const dt = new Date(y, m - 1, d)
    const dow = dt.getDay() // 0=日, 1=一 ... 6=六
    const isWeekend = dow === 0 || dow === 6
    const isHoliday = holidaySet.value.has(dateStr)
    const isClosed = isWeekend || isHoliday

    rawCells.push({
      empty: false,
      key: dateStr,
      dateStr,
      day: d,
      dow,
      isWeekend,
      isHoliday,
      isClosed,
      note: tradeNotes[dateStr] || null,
    })
  }

  // 手机端：只保留周一至周五（dow 1..5）
  if (isMobile.value) {
    return rawCells.filter((c) => c.empty || (c.dow >= 1 && c.dow <= 5))
  }
  return rawCells
})

const weekdayHeaders = computed(() => {
  if (isMobile.value) {
    return ['周一', '周二', '周三', '周四', '周五']
  }
  return ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
})

function prevMonth() {
  if (currentMonth.value === 1) {
    currentMonth.value = 12
    currentYear.value -= 1
  } else {
    currentMonth.value -= 1
  }
}

function nextMonth() {
  if (currentMonth.value === 12) {
    currentMonth.value = 1
    currentYear.value += 1
  } else {
    currentMonth.value += 1
  }
}

function formatMoney(val, withSign = false) {
  const num = Number(val || 0)
  const absStr = Math.abs(num).toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })
  if (withSign) {
    if (num > 0) return `+¥${absStr}`
    if (num < 0) return `-¥${absStr}`
  }
  return `¥${absStr}`
}

function formatPnlNum(val) {
  const num = Number(val || 0)
  const absStr = Math.abs(num).toFixed(2)
  if (num > 0) return `+${absStr}`
  if (num < 0) return `-${absStr}`
  return '0.00'
}

function formatPct(val) {
  const num = Number(val || 0)
  const sign = num > 0 ? '+' : ''
  return `${sign}${num.toFixed(2)}%`
}

watch(
  () => props.initialLedger.positions,
  () => {
    fetchLiveQuotesForPositions()
  },
  { deep: true }
)
</script>

<template>
  <section class="ledger-shell" aria-label="观澜量化投资账簿">
    <!-- 账簿头部（已移除“单一主攻模式（1 槽位集中）”徽章） -->
    <header class="ledger-header">
      <div>
        <div class="title-row">
          <h2 class="ledger-title">观澜量化 · 投资账簿</h2>
          <span class="phase-pill">试运行期 · 至 2026-12-31</span>
          <span class="updated-meta">更新 {{ initialLedger.updatedAt }}</span>
        </div>
        <p class="rules-line">
          初始 ¥100,000.00 · 双向万五（单边最低 ¥5）· 建仓区间 [-2%, +2%] · 低开 ≤ -3% 清仓 · 止损 -6% / 止盈 +12%
        </p>
      </div>
      <div v-if="ledgerSummary.breachedCount > 0" class="risk-alert-chip">
        {{ ledgerSummary.breachedCount }} 只持仓已破止损
      </div>
    </header>

    <!-- 4 列核心资产指标（Apple HIG 等宽对齐、克制对比） -->
    <div class="kpi-grid">
      <div class="kpi-card">
        <div class="kpi-label">总资产净值</div>
        <div class="kpi-value tabular">{{ formatMoney(ledgerSummary.totalAssets) }}</div>
        <div
          class="kpi-sub tabular"
          :class="{
            pos: ledgerSummary.netPnl > 0,
            neg: ledgerSummary.netPnl < 0,
          }"
        >
          净盈亏 {{ formatPnlNum(ledgerSummary.netPnl) }} ({{ formatPct(ledgerSummary.netPnlPct) }})
        </div>
      </div>

      <div class="kpi-card">
        <div class="kpi-label">持仓市值 / 仓位</div>
        <div class="kpi-value tabular">{{ formatMoney(ledgerSummary.positionMarketValue) }}</div>
        <div class="kpi-sub tabular">
          仓位 {{ ledgerSummary.positionRatio.toFixed(1) }}% · 持有 {{ livePositions.length }} 只
        </div>
      </div>

      <div class="kpi-card">
        <div class="kpi-label">可用现金 / 累计费用</div>
        <div class="kpi-value tabular">{{ formatMoney(ledgerSummary.cash) }}</div>
        <div class="kpi-sub tabular">
          费用合计 ¥{{ ledgerSummary.totalFees.toFixed(2) }}（买 ¥{{ ledgerSummary.buyFees.toFixed(2) }} / 卖 ¥{{ ledgerSummary.sellFees.toFixed(2) }}）
        </div>
      </div>

      <div class="kpi-card">
        <div class="kpi-label">平仓胜负与节奏</div>
        <div class="kpi-value tabular">{{ ledgerSummary.wins }} 盈 / {{ ledgerSummary.losses }} 亏</div>
        <div class="kpi-sub">早盘夜间公告风控 · 2027-01-01 正式期</div>
      </div>
    </div>

    <!-- 今日 / 明日计划双栏 -->
    <div class="plan-grid">
      <article class="plan-card">
        <div class="plan-head">
          <div>
            <div class="plan-title">今天买卖什么 · 2026-12-15</div>
            <div class="plan-sub">今日无成交 · 持仓 T+1 观察</div>
          </div>
          <span class="status-tag">持仓观察</span>
        </div>
        <p class="plan-body">
          今日无新增买卖成交，现有持仓按 T+1、开盘低开 ≤ -3% 清仓与止损/止盈纪律观察。
        </p>
      </article>

      <article class="plan-card">
        <div class="plan-head">
          <div>
            <div class="plan-title">计划明天买卖什么 · 2026-12-16</div>
            <div class="plan-sub">
              情绪定调：{{ sentimentInfo.regime }}（仓位上限 {{ sentimentInfo.maxPosition }}）
            </div>
          </div>
          <span class="status-tag" :class="{ warn: ledgerSummary.breachedCount > 0 }">
            {{ ledgerSummary.breachedCount > 0 ? '风控关注' : '顺势观察' }}
          </span>
        </div>
        <p class="plan-body">{{ tomorrowPlanSummary }}</p>
      </article>
    </div>

    <!-- 交易日历（兼顾节假日休市；手机端仅周一至周五，无冗余“休/休市”字样） -->
    <div class="calendar-card">
      <div class="calendar-head">
        <div>
          <div class="plan-title">哪天买卖 · 交易日历与净值轨迹</div>
          <div class="plan-sub">
            周末及法定节假日休市；点击日期查看当日状态（手机端仅显示周一至周五）
          </div>
        </div>
        <div class="month-nav">
          <button type="button" class="nav-btn" @click="prevMonth">‹ 上月</button>
          <span class="month-label tabular">{{ currentYear }} 年 {{ currentMonth }} 月</span>
          <button type="button" class="nav-btn" @click="nextMonth">下月 ›</button>
        </div>
      </div>

      <div
        class="calendar-grid"
        :class="{ 'is-mobile-workweek': isMobile }"
      >
        <div v-for="h in weekdayHeaders" :key="h" class="weekday-cell">{{ h }}</div>

        <div
          v-for="cell in calendarCells"
          :key="cell.key"
          class="day-cell"
          :class="{
            'is-empty': cell.empty,
            'is-closed': !cell.empty && cell.isClosed,
            'is-selected': !cell.empty && cell.dateStr === selectedDateStr,
          }"
          @click="!cell.empty && (selectedDateStr = cell.dateStr)"
        >
          <template v-if="!cell.empty">
            <div class="day-top">
              <span class="day-num tabular">{{ cell.day }}</span>
              <span v-if="cell.isHoliday && !isMobile" class="holiday-dot">节假日</span>
            </div>
            <template v-if="!isMobile">
              <span v-if="cell.isClosed" class="closed-text">休市</span>
              <template v-else-if="cell.note">
                <span class="trade-tag">{{ cell.note.tag }}</span>
                <span class="trade-delta tabular">{{ cell.note.delta }}</span>
              </template>
            </template>
            <template v-else>
              <span v-if="cell.note" class="mobile-dot">{{ cell.note.delta }}</span>
            </template>
          </template>
        </div>
      </div>
    </div>

    <!-- 当前持仓（现价实时联动 + 破止损预警） -->
    <div class="positions-card">
      <div class="positions-head">
        <div>
          <div class="plan-title">当前持仓 ({{ livePositions.length }})</div>
          <div class="plan-sub">
            现价实时联动重算浮动盈亏、组合市值与 -6% 止损 / +12% 止盈状态
          </div>
        </div>
      </div>

      <div class="table-wrap">
        <table class="pos-table">
          <thead>
            <tr>
              <th>标的</th>
              <th>持仓 / T+1 可卖</th>
              <th>含费成本 / 现价</th>
              <th>止损 / 止盈位</th>
              <th>浮动盈亏</th>
              <th>策略来源</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="pos in livePositions"
              :key="pos.normalizedSymbol"
              :class="{ 'row-breached': pos.isStopBreached }"
              @click="emit('select-symbol', pos.normalizedSymbol)"
            >
              <td>
                <div class="stock-name">{{ pos.name }}</div>
                <div class="stock-code tabular">{{ pos.normalizedSymbol }}</div>
              </td>
              <td class="tabular">
                <div>{{ pos.shares }} 股</div>
                <div class="sub-muted">可卖 {{ pos.sellableShares }}</div>
              </td>
              <td class="tabular">
                <div class="sub-muted">成本 ¥{{ pos.costPrice.toFixed(3) }}</div>
                <div class="price-main" :class="{ neg: pos.isStopBreached }">
                  ¥{{ pos.currentPrice.toFixed(2) }}
                </div>
              </td>
              <td class="tabular">
                <div>损 ¥{{ pos.stopLoss.toFixed(2) }} / 盈 ¥{{ pos.takeProfit.toFixed(2) }}</div>
                <span v-if="pos.isStopBreached" class="breach-badge">已破止损</span>
                <span v-else-if="pos.isTakeProfitHit" class="tp-badge">达止盈</span>
              </td>
              <td class="tabular">
                <div
                  class="pnl-main"
                  :class="{
                    pos: pos.pnlAmount > 0,
                    neg: pos.pnlAmount < 0,
                  }"
                >
                  {{ formatPnlNum(pos.pnlAmount) }}
                </div>
                <div
                  class="pnl-sub"
                  :class="{
                    pos: pos.pnlPct > 0,
                    neg: pos.pnlPct < 0,
                  }"
                >
                  {{ formatPct(pos.pnlPct) }}
                </div>
              </td>
              <td>
                <div class="strategy-name">{{ pos.strategy }}</div>
                <div class="sub-muted tabular">{{ pos.entryTime }}</div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- 精简免责声明 -->
    <footer class="disclaimer-bar">
      数据来源：校验行情缓存 &amp; 公开行情接口 · 仅供观察与学习，不构成投资建议
    </footer>
  </section>
</template>

<style scoped>
.ledger-shell {
  display: flex;
  flex-direction: column;
  gap: 14px;
  color: #f5f5f7;
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", sans-serif;
}

.tabular {
  font-variant-numeric: tabular-nums;
}

.ledger-header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 10px;
  padding: 16px 18px;
  border-radius: 16px;
  background: rgba(28, 28, 32, 0.86);
  border: 1px solid rgba(255, 255, 255, 0.08);
}

.title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.ledger-title {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
  letter-spacing: -0.01em;
}

.phase-pill {
  font-size: 12px;
  padding: 2px 8px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.08);
  color: #d1d1d6;
}

.updated-meta,
.rules-line,
.plan-sub,
.sub-muted {
  font-size: 12px;
  color: #98989f;
}

.rules-line {
  margin: 6px 0 0;
  line-height: 1.5;
}

.risk-alert-chip {
  font-size: 12px;
  font-weight: 600;
  padding: 5px 10px;
  border-radius: 999px;
  background: rgba(255, 69, 58, 0.16);
  color: #ff6961;
  border: 1px solid rgba(255, 69, 58, 0.35);
}

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.kpi-card,
.plan-card,
.calendar-card,
.positions-card {
  padding: 15px 16px;
  border-radius: 16px;
  background: rgba(24, 24, 28, 0.88);
  border: 1px solid rgba(255, 255, 255, 0.07);
}

.kpi-label {
  font-size: 12px;
  color: #98989f;
}

.kpi-value {
  margin-top: 6px;
  font-size: 19px;
  font-weight: 650;
  letter-spacing: -0.015em;
}

.kpi-sub {
  margin-top: 4px;
  font-size: 12px;
  color: #a1a1a6;
}

.plan-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.plan-head,
.calendar-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 10px;
}

.plan-title {
  font-size: 14px;
  font-weight: 600;
}

.plan-body {
  margin: 10px 0 0;
  font-size: 13px;
  line-height: 1.55;
  color: #d1d1d6;
}

.status-tag {
  font-size: 11px;
  padding: 3px 8px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.08);
  color: #ebebf5;
  white-space: nowrap;
}

.status-tag.warn {
  background: rgba(255, 69, 58, 0.16);
  color: #ff6961;
}

.month-nav {
  display: flex;
  align-items: center;
  gap: 8px;
}

.nav-btn {
  border: 1px solid rgba(255, 255, 255, 0.12);
  background: rgba(255, 255, 255, 0.05);
  color: #f5f5f7;
  border-radius: 8px;
  padding: 4px 10px;
  font-size: 12px;
  cursor: pointer;
}

.month-label {
  font-size: 13px;
  font-weight: 600;
}

.calendar-grid {
  margin-top: 12px;
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 6px;
}

.calendar-grid.is-mobile-workweek {
  grid-template-columns: repeat(5, minmax(0, 1fr));
}

.weekday-cell {
  text-align: center;
  font-size: 11px;
  color: #8e8e93;
  padding-bottom: 4px;
}

.day-cell {
  min-height: 54px;
  padding: 6px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.05);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  cursor: pointer;
}

.day-cell.is-empty {
  background: transparent;
  border-color: transparent;
  cursor: default;
}

.day-cell.is-closed {
  opacity: 0.45;
}

.day-cell.is-selected {
  border-color: rgba(10, 132, 255, 0.7);
  background: rgba(10, 132, 255, 0.12);
}

.day-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.day-num {
  font-size: 12px;
  font-weight: 600;
}

.holiday-dot {
  font-size: 10px;
  color: #ff9f0a;
}

.closed-text {
  font-size: 11px;
  color: #8e8e93;
}

.trade-tag {
  font-size: 10px;
  color: #64d2ff;
}

.trade-delta,
.mobile-dot {
  font-size: 11px;
  color: #30d158;
}

.table-wrap {
  margin-top: 10px;
  overflow-x: auto;
}

.pos-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.pos-table th {
  text-align: left;
  font-size: 12px;
  font-weight: 500;
  color: #8e8e93;
  padding: 8px 10px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.pos-table td {
  padding: 10px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.05);
  vertical-align: top;
}

.pos-table tbody tr {
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.pos-table tbody tr:hover {
  background: rgba(255, 255, 255, 0.04);
}

.pos-table tbody tr.row-breached {
  background: rgba(255, 69, 58, 0.08);
}

.stock-name {
  font-weight: 600;
}

.stock-code {
  font-size: 11px;
  color: #8e8e93;
}

.price-main,
.pnl-main {
  font-weight: 600;
}

.pnl-sub {
  font-size: 11px;
}

.breach-badge {
  display: inline-block;
  margin-top: 3px;
  font-size: 10px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 6px;
  background: rgba(255, 69, 58, 0.2);
  color: #ff6961;
}

.tp-badge {
  display: inline-block;
  margin-top: 3px;
  font-size: 10px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 6px;
  background: rgba(48, 209, 88, 0.18);
  color: #30d158;
}

.pos {
  color: #ff453a; /* A股红涨 */
}

.neg {
  color: #30d158; /* A股绿跌 */
}

.disclaimer-bar {
  padding: 10px 4px 2px;
  font-size: 12px;
  color: #8e8e93;
  text-align: center;
}

@media (max-width: 900px) {
  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .plan-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 639px) {
  .ledger-header,
  .kpi-card,
  .plan-card,
  .calendar-card,
  .positions-card {
    padding: 12px;
    border-radius: 14px;
  }
  .day-cell {
    min-height: 44px;
    padding: 5px;
  }
}
</style>
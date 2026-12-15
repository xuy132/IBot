<script setup>
import { computed, onMounted, ref } from 'vue'

const props = defineProps({
  fallbackLedger: {
    type: Object,
    default: () => ({}),
  },
})

const journal = ref(null)
const overnightRisks = ref(null)
const selectedDay = ref(null)
const currentYear = ref(2026)
const currentMonth = ref(12)

const HOLIDAY_SET = new Set([
  '2026-01-01', '2026-01-02',
  '2026-02-16', '2026-02-17', '2026-02-18', '2026-02-19', '2026-02-20',
  '2026-04-06', '2026-05-01', '2026-06-19', '2026-09-25',
  '2026-10-01', '2026-10-02', '2026-10-05', '2026-10-06', '2026-10-07',
  '2027-01-01',
])

onMounted(async () => {
  try {
    const [jRes, rRes] = await Promise.all([
      fetch(`/data/ledger_journal.json?t=${Date.now()}`, { cache: 'no-store' }),
      fetch(`/data/overnight_risks.json?t=${Date.now()}`, { cache: 'no-store' }),
    ])
    if (jRes.ok) {
      const data = await jRes.json()
      journal.value = data
      const latestDay = data?.today_actions?.trading_day || data?.meta?.last_settled_trading_day
      if (latestDay && /^\d{4}-\d{2}-\d{2}$/.test(latestDay)) {
        const [y, m] = latestDay.split('-').map(Number)
        currentYear.value = y
        currentMonth.value = m
      }
    }
    if (rRes.ok) {
      overnightRisks.value = await rRes.json()
    }
  } catch (err) {
    console.warn('读取账簿或夜间风控数据失败，使用内置快照:', err)
  }
})

const meta = computed(() => journal.value?.meta || {})
const singleStockMode = computed(() => Boolean(meta.value.single_stock_mode ?? props.fallbackLedger?.single_stock_mode ?? true))
const initialCapital = computed(() => Number(meta.value.initial_capital || props.fallbackLedger?.initial_capital || 100000))
const cash = computed(() => Number(journal.value?.cash ?? props.fallbackLedger?.cash ?? 54436))
const positions = computed(() => {
  if (Array.isArray(journal.value?.positions) && journal.value.positions.length) {
    return journal.value.positions
  }
  return props.fallbackLedger?.positions || []
})
const maxPositions = computed(() => Number(meta.value.max_positions || props.fallbackLedger?.max_positions || (singleStockMode.value ? 1 : 6)))

const marketValue = computed(() => {
  if (positions.value.length) {
    return positions.value.reduce((acc, p) => {
      const qty = Number(p.shares ?? p.qty ?? 0)
      const px = Number(p.last_price ?? p.price ?? 0)
      return acc + qty * px
    }, 0)
  }
  return Number(props.fallbackLedger?.market_value ?? 45572.0)
})

const netAsset = computed(() => cash.value + marketValue.value)
const netPnl = computed(() => netAsset.value - initialCapital.value)
const netPnlPct = computed(() => (initialCapital.value > 0 ? (netPnl.value / initialCapital.value) * 100 : 0))
const positionRatioPct = computed(() => (netAsset.value > 0 ? (marketValue.value / netAsset.value) * 100 : 0))

const buyFee = computed(() => Number(journal.value?.total_buy_fee ?? props.fallbackLedger?.buy_fee ?? 30))
const sellFee = computed(() => Number(journal.value?.total_sell_fee ?? props.fallbackLedger?.sell_fee ?? 0))
const totalFee = computed(() => buyFee.value + sellFee.value)
const winCount = computed(() => Number(journal.value?.win_count ?? props.fallbackLedger?.win_count ?? 0))
const lossCount = computed(() => Number(journal.value?.loss_count ?? props.fallbackLedger?.loss_count ?? 0))
const updatedAt = computed(() => meta.value.updated_at || props.fallbackLedger?.updated_at || '2026-12-15 13:26:46')

const isOfficialPhase = computed(() => {
  const day = journal.value?.today_actions?.trading_day || meta.value.last_settled_trading_day || '2026-12-15'
  return day >= '2027-01-01'
})

const phaseBadgeText = computed(() =>
  isOfficialPhase.value
    ? '2027-01-01 正式运行期'
    : '试运行期 · 至 2026-12-31'
)

const modeBadgeText = computed(() =>
  singleStockMode.value ? '单一主攻模式（1 槽位集中）' : `多票分散模式（最多 ${maxPositions.value} 槽位）`
)

const todayActions = computed(() => {
  if (journal.value?.today_actions) return journal.value.today_actions
  return {
    trading_day: '2026-12-15',
    is_trading_day: true,
    status_label: '今日无成交 · 持仓 T+1 观察',
    actions: [],
    skipped_notes: [],
  }
})

const todayActionList = computed(() => todayActions.value.actions || [])
const todaySkippedNotes = computed(() => {
  const base = [...(todayActions.value.skipped_notes || [])]
  const blocked = overnightRisks.value?.blocked_buys || []
  for (const b of blocked) {
    base.push(`夜间公告风控拦截：${b.name}(${b.code}) - ${b.reason}`)
  }
  return base
})

const tomorrowPlan = computed(() => {
  if (journal.value?.tomorrow_plan) return journal.value.tomorrow_plan
  return {
    target_trading_day: '2026-12-16',
    regime: '冰点',
    max_position_pct: 25,
    sell_plan: [],
    buy_plan: [],
    swap_plan: [],
    summary: '市场温度 25.4°（冰点，仓位上限 25%），低开 ≤ -3.0% 或跌破止损直接清仓，不达区间不强行开仓。',
  }
})

const tomorrowSellList = computed(() => tomorrowPlan.value.sell_plan || [])
const tomorrowBuyList = computed(() => tomorrowPlan.value.buy_plan || [])
const tomorrowSwapList = computed(() => tomorrowPlan.value.swap_plan || [])

const calendarDaysMap = computed(() => {
  if (journal.value?.calendar_days && Object.keys(journal.value.calendar_days).length) {
    return journal.value.calendar_days
  }
  return {
    '2026-12-14': {
      date: '2026-12-14',
      is_trading_day: true,
      summary_tag: '建仓买入',
      pct_display: '+0.00%',
      net_asset: 100000.07,
      total_fee: 30.0,
      plan_note: '主升情绪建仓底仓标的，严格执行 T+1 与 -6% 止损 / +12% 止盈。',
      actions: positions.value.map((p) => ({
        action_type: '新开仓',
        name: p.name,
        code: p.code,
        shares: p.shares,
        price: Number(p.last_price).toFixed(2),
        fee: '5.00',
        reason: `建仓买入 · ${p.strategy}`,
      })),
    },
    '2026-12-15': {
      date: '2026-12-15',
      is_trading_day: true,
      summary_tag: '持仓 T+1',
      pct_display: '+0.01%',
      net_asset: netAsset.value,
      total_fee: 0.0,
      plan_note: '市场温度回落至 25.4° 冰点（仓位上限 25%），现有持仓 T+1 观察，低开超 -3% 直接清仓。',
      actions: [],
    },
  }
})

const calendarCells = computed(() => {
  const y = currentYear.value
  const m = currentMonth.value
  const firstWeekday = new Date(y, m - 1, 1).getDay()
  const totalDays = new Date(y, m, 0).getDate()
  const cells = []

  for (let i = 0; i < firstWeekday; i++) {
    cells.push({ key: `empty-prev-${i}`, dateStr: '' })
  }

  for (let d = 1; d <= totalDays; d++) {
    const dateStr = `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`
    const weekday = new Date(y, m - 1, d).getDay()
    const isWeekend = weekday === 0 || weekday === 6
    const rec = calendarDaysMap.value[dateStr] || null
    const isNonTrading = isWeekend || HOLIDAY_SET.has(dateStr) || rec?.is_trading_day === false
    cells.push({
      key: dateStr,
      dateStr,
      dayNum: d,
      isNonTrading,
      record: rec,
    })
  }

  while (cells.length % 7 !== 0) {
    cells.push({ key: `empty-next-${cells.length}`, dateStr: '' })
  }
  return cells
})

function shiftMonth(delta) {
  let m = currentMonth.value + delta
  let y = currentYear.value
  if (m < 1) {
    m = 12
    y -= 1
  } else if (m > 12) {
    m = 1
    y += 1
  }
  currentYear.value = y
  currentMonth.value = m
}

function handleSelectDay(cell) {
  if (!cell.dateStr) return
  if (cell.record) {
    selectedDay.value = cell.record
    return
  }
  selectedDay.value = {
    date: cell.dateStr,
    is_trading_day: !cell.isNonTrading,
    summary_tag: cell.isNonTrading ? '休市' : '未记录',
    pct_display: '—',
    net_asset: netAsset.value,
    total_fee: 0,
    actions: [],
    plan_note: cell.isNonTrading ? '非交易日休市，A 股未开盘。' : '该交易日暂无成交记录。',
  }
}

function calcPosPnl(pos) {
  const qty = Number(pos.shares ?? 0)
  const px = Number(pos.last_price ?? 0)
  const cost = Number(pos.avg_cost_with_fee ?? px)
  return (px - cost) * qty
}

function calcPosPnlPct(pos) {
  const cost = Number(pos.avg_cost_with_fee ?? 0)
  if (!cost) return 0
  return ((Number(pos.last_price ?? cost) - cost) / cost) * 100
}

function formatMoney(val) {
  return Number(val || 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })
}

function pnlClass(val) {
  if (val > 0.004) return 'hig-up'
  if (val < -0.004) return 'hig-down'
  return 'hig-muted'
}

function actionBadgeClass(type) {
  if (!type) return 'badge-neutral'
  if (type.includes('换股')) return 'badge-swap'
  if (type.includes('卖') || type.includes('清仓')) return 'badge-sell'
  if (type.includes('买') || type.includes('开仓') || type.includes('加仓')) return 'badge-buy'
  return 'badge-neutral'
}

function calTagClass(tag) {
  if (!tag) return ''
  if (tag.includes('休市')) return 'cal-tag-rest'
  if (tag.includes('换股')) return 'cal-tag-swap'
  if (tag.includes('清仓') || tag.includes('卖')) return 'cal-tag-sell'
  if (tag.includes('买') || tag.includes('开仓') || tag.includes('加仓')) return 'cal-tag-buy'
  return 'cal-tag-hold'
}

function exportLedgerJson() {
  const payload = journal.value || {
    exportedAt: new Date().toISOString(),
    account: '观澜量化 · 投资账簿',
    singleStockMode: singleStockMode.value,
    netAsset: netAsset.value,
    cash: cash.value,
    marketValue: marketValue.value,
    totalFee: totalFee.value,
    positions: positions.value,
  }
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `guanlan-ledger-${todayActions.value.trading_day || '2026-12-15'}.json`
  a.click()
  URL.revokeObjectURL(url)
}
</script>

<template>
  <section class="hig-ledger-card" aria-label="观澜量化投资账簿">
    <div class="hig-ledger-head">
      <div>
        <div class="hig-ledger-title-row">
          <h2 class="hig-ledger-title">观澜量化 · 投资账簿</h2>
          <span class="hig-phase-tag" :class="isOfficialPhase ? 'is-official' : 'is-trial'">
            {{ phaseBadgeText }}
          </span>
          <span class="hig-mode-tag" :class="singleStockMode ? 'is-single' : 'is-multi'">
            {{ modeBadgeText }}
          </span>
          <span class="hig-meta-pill tabular">更新 {{ updatedAt }}</span>
        </div>
        <p class="hig-ledger-sub tabular">
          初始 ¥{{ formatMoney(initialCapital) }} · 双向万五（不足 1 万按 1 万计，单边最低 ¥5）· 建仓区间 [-2%, +2%] · 开盘低开 ≤ -3% 直接清仓 · 止损 -6% / 止盈 +12% · 一字板顺延
        </p>
      </div>

      <button type="button" class="hig-action-btn" @click="exportLedgerJson">
        导出账簿 JSON
      </button>
    </div>

    <div class="hig-four-grid">
      <div class="hig-stat-cell">
        <div class="hig-stat-label">总资产净值</div>
        <div class="hig-stat-val tabular">¥{{ formatMoney(netAsset) }}</div>
        <div class="hig-stat-foot tabular">
          建仓至今净盈亏
          <span :class="pnlClass(netPnl)">
            {{ netPnl >= 0 ? '+' : '' }}{{ formatMoney(netPnl) }} ({{ netPnlPct >= 0 ? '+' : '' }}{{ netPnlPct.toFixed(2) }}%)
          </span>
        </div>
      </div>

      <div class="hig-stat-cell">
        <div class="hig-stat-label">持仓市值 / 仓位</div>
        <div class="hig-stat-val tabular">¥{{ formatMoney(marketValue) }}</div>
        <div class="hig-stat-foot tabular">
          仓位 {{ positionRatioPct.toFixed(1) }}% · 持有 {{ positions.length }} / {{ maxPositions }} 只
        </div>
      </div>

      <div class="hig-stat-cell">
        <div class="hig-stat-label">可用现金 / 累计费用</div>
        <div class="hig-stat-val tabular">¥{{ formatMoney(cash) }}</div>
        <div class="hig-stat-foot tabular">
          费用合计 <strong>¥{{ formatMoney(totalFee) }}</strong>（买 ¥{{ formatMoney(buyFee) }} / 卖 ¥{{ formatMoney(sellFee) }}）
        </div>
      </div>

      <div class="hig-stat-cell">
        <div class="hig-stat-label">平仓胜负与运行节奏</div>
        <div class="hig-stat-val tabular">{{ winCount }} 盈 / {{ lossCount }} 亏</div>
        <div class="hig-stat-foot">早盘夜间公告风控 + 2027-01-01 正式期</div>
      </div>
    </div>

    <div class="hig-two-grid">
      <div class="hig-sub-card">
        <div class="hig-sub-top">
          <div>
            <h3 class="hig-sub-title">今天买卖什么 · {{ todayActions.trading_day }}</h3>
            <p class="hig-sub-desc">{{ todayActions.status_label }}</p>
          </div>
          <span
            class="hig-pill-badge"
            :class="todayActions.is_trading_day === false ? 'is-rest' : todayActionList.length ? 'is-hit' : 'is-hold'"
          >
            {{ todayActions.is_trading_day === false ? '休市' : todayActionList.length ? `成交 ${todayActionList.length} 笔` : '持仓观察' }}
          </span>
        </div>

        <div v-if="todayActionList.length" class="hig-item-list">
          <div v-for="(act, idx) in todayActionList" :key="idx" class="hig-trade-row">
            <div class="hig-trade-main">
              <span class="hig-type-badge" :class="actionBadgeClass(act.action_type)">{{ act.action_type }}</span>
              <strong>{{ act.name }}</strong>
              <span class="hig-code tabular">{{ act.code }}</span>
              <span class="hig-trade-right tabular">
                {{ act.shares }} 股 @ ¥{{ Number(act.price).toFixed(2) }} · 费 ¥{{ Number(act.fee).toFixed(2) }}
              </span>
            </div>
            <div v-if="act.swap_pair" class="hig-swap-tag">换股配对：{{ act.swap_pair }}</div>
            <div class="hig-trade-note">{{ act.reason }}</div>
          </div>
        </div>

        <div v-else class="hig-empty-state">
          {{
            todayActions.is_trading_day === false
              ? '今日为非交易日（周末/节假日休市），不执行买卖操作。'
              : '今日无新增买卖成交，现有持仓按 T+1、低开 ≤ -3% 清仓与止损/止盈纪律观察。'
          }}
        </div>

        <ul v-if="todaySkippedNotes.length" class="hig-guard-notes">
          <li v-for="(note, idx) in todaySkippedNotes" :key="idx">{{ note }}</li>
        </ul>
      </div>

      <div class="hig-sub-card">
        <div class="hig-sub-top">
          <div>
            <h3 class="hig-sub-title">计划明天买卖什么 · {{ tomorrowPlan.target_trading_day }}</h3>
            <p class="hig-sub-desc">
              情绪定调：{{ tomorrowPlan.regime }}（仓位上限 {{ tomorrowPlan.max_position_pct }}%）
            </p>
          </div>
          <span
            class="hig-pill-badge"
            :class="tomorrowSellList.length || tomorrowBuyList.length ? 'is-plan' : 'is-hold'"
          >
            {{
              tomorrowSellList.length && tomorrowBuyList.length
                ? '计划换股'
                : tomorrowSellList.length
                  ? `拟卖 ${tomorrowSellList.length} 只`
                  : tomorrowBuyList.length
                    ? `拟买 ${tomorrowBuyList.length} 只`
                    : '暂定观望'
            }}
          </span>
        </div>

        <div class="hig-plan-box">{{ tomorrowPlan.summary }}</div>

        <div v-if="tomorrowSwapList.length" class="hig-item-list" style="margin-bottom: 8px">
          <div v-for="(sw, idx) in tomorrowSwapList" :key="idx" class="hig-swap-tag">
            计划卖出换股：{{ sw.note }}
          </div>
        </div>

        <div v-if="tomorrowSellList.length || tomorrowBuyList.length" class="hig-item-list">
          <div v-for="(s, idx) in tomorrowSellList" :key="'ts-' + idx" class="hig-trade-row">
            <div class="hig-trade-main">
              <span class="hig-type-badge badge-sell">{{ s.action_type || '拟卖出' }}</span>
              <strong>{{ s.name }}</strong>
              <span class="hig-code tabular">{{ s.code }}</span>
              <span class="hig-trade-right tabular">
                拟卖 {{ s.shares }} 股 · 参考 ¥{{ Number(s.ref_price).toFixed(2) }}
              </span>
            </div>
            <div class="hig-trade-note">{{ s.reason }}</div>
          </div>

          <div v-for="(b, idx) in tomorrowBuyList" :key="'tb-' + idx" class="hig-trade-row">
            <div class="hig-trade-main">
              <span class="hig-type-badge badge-buy">{{ b.action_type || '拟买入' }}</span>
              <strong>{{ b.name }}</strong>
              <span class="hig-code tabular">{{ b.code }}</span>
              <span class="hig-trade-right tabular">
                拟买 {{ b.shares }} 股 · 参考 ¥{{ Number(b.ref_price).toFixed(2) }}
                <template v-if="b.buy_band">· 区间 {{ b.buy_band }}</template>
              </span>
            </div>
            <div class="hig-trade-note">{{ b.open_condition || b.reason }}</div>
          </div>
        </div>
      </div>
    </div>

    <div class="hig-sub-card hig-mt">
      <div class="hig-sub-top">
        <div>
          <h3 class="hig-sub-title">哪天买卖 · 交易日历与净值轨迹</h3>
          <p class="hig-sub-desc">周末及休市日弱化显示；点击任意交易日查看当日买卖明细、手续费与总资产</p>
        </div>

        <div class="hig-month-ctl tabular">
          <button type="button" class="hig-action-btn is-sm" @click="shiftMonth(-1)">‹ 上月</button>
          <span class="hig-month-text">{{ currentYear }} 年 {{ String(currentMonth).padStart(2, '0') }} 月</span>
          <button type="button" class="hig-action-btn is-sm" @click="shiftMonth(1)">下月 ›</button>
        </div>
      </div>

      <div class="hig-cal-week">
        <span v-for="w in ['周日', '周一', '周二', '周三', '周四', '周五', '周六']" :key="w">{{ w }}</span>
      </div>

      <div class="hig-cal-grid">
        <div
          v-for="cell in calendarCells"
          :key="cell.key"
          class="hig-cal-day"
          :class="{
            'is-blank': !cell.dateStr,
            'is-rest-day': cell.dateStr && cell.isNonTrading,
            'is-open-day': cell.dateStr && !cell.isNonTrading,
            'has-entry': Boolean(cell.record),
            'is-active-day': cell.dateStr && selectedDay?.date === cell.dateStr,
          }"
          @click="handleSelectDay(cell)"
        >
          <template v-if="cell.dateStr">
            <div class="hig-cal-head">
              <span class="hig-cal-num tabular">{{ cell.dayNum }}</span>
              <span v-if="cell.record" class="hig-cal-badge" :class="calTagClass(cell.record.summary_tag)">
                {{ cell.record.summary_tag }}
              </span>
              <span v-else-if="cell.isNonTrading" class="hig-cal-rest-dot">休</span>
            </div>

            <div class="hig-cal-foot tabular">
              <span
                v-if="cell.record && cell.record.pct_display && cell.record.pct_display !== '—'"
                class="hig-cal-pct"
                :class="cell.record.pct_display.startsWith('-') ? 'hig-down' : 'hig-up'"
              >
                {{ cell.record.pct_display }}
              </span>
              <span v-else-if="cell.isNonTrading" class="hig-cal-muted">休市</span>
            </div>
          </template>
        </div>
      </div>
    </div>

    <div class="hig-sub-card hig-mt">
      <div class="hig-sub-top">
        <div>
          <h3 class="hig-sub-title">当前持仓 ({{ positions.length }} / {{ maxPositions }})</h3>
          <p class="hig-sub-desc">含费成本、现价、-6% 止损 / +12% 止盈锚点与 T+1 可卖股数</p>
        </div>
      </div>

      <div class="hig-table-wrap">
        <table class="hig-pos-table">
          <thead>
            <tr>
              <th>标的</th>
              <th>持仓 / T+1 可卖</th>
              <th class="align-right">含费成本 / 现价</th>
              <th>止损 / 止盈位</th>
              <th class="align-right">浮动盈亏</th>
              <th>策略来源</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="pos in positions" :key="pos.code">
              <td>
                <div class="hig-pos-stock">
                  <strong>{{ pos.name }}</strong>
                  <span class="tabular">{{ pos.code }}</span>
                </div>
              </td>
              <td class="tabular">
                <div>{{ pos.shares }} 股</div>
                <div class="hig-pos-sub">可卖 {{ pos.sellable_shares }}</div>
              </td>
              <td class="align-right tabular">
                <div class="hig-pos-sub">成本 ¥{{ Number(pos.avg_cost_with_fee).toFixed(3) }}</div>
                <div class="hig-pos-bold">¥{{ Number(pos.last_price).toFixed(2) }}</div>
              </td>
              <td class="tabular">
                <span class="hig-down">损 ¥{{ Number(pos.stop_loss).toFixed(2) }}</span>
                <span class="hig-slash"> / </span>
                <span class="hig-up">盈 ¥{{ Number(pos.take_profit).toFixed(2) }}</span>
              </td>
              <td class="align-right tabular">
                <div :class="pnlClass(calcPosPnl(pos))">
                  {{ calcPosPnl(pos) >= 0 ? '+' : '' }}{{ calcPosPnl(pos).toFixed(2) }}
                </div>
                <div class="hig-pos-sub" :class="pnlClass(calcPosPnl(pos))">
                  {{ calcPosPnlPct(pos) >= 0 ? '+' : '' }}{{ calcPosPnlPct(pos).toFixed(2) }}%
                </div>
              </td>
              <td>
                <div>{{ pos.strategy }}</div>
                <div class="hig-pos-sub tabular">{{ pos.opened_at || pos.buy_date }}</div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div v-if="selectedDay" class="hig-sheet-backdrop" @click.self="selectedDay = null">
      <div class="hig-sheet" role="dialog" aria-modal="true">
        <div class="hig-sheet-top">
          <div>
            <h4 class="hig-sheet-title">{{ selectedDay.date }} · {{ selectedDay.summary_tag || '交易日详情' }}</h4>
            <p class="hig-sheet-meta tabular">
              总资产 ¥{{ formatMoney(selectedDay.net_asset ?? netAsset) }} ·
              累计 {{ selectedDay.pct_display || '0.00%' }} ·
              费用 ¥{{ formatMoney(selectedDay.total_fee ?? 0) }}
            </p>
          </div>
          <button type="button" class="hig-action-btn is-sm" @click="selectedDay = null">关闭</button>
        </div>

        <div class="hig-plan-box" style="margin-top: 12px">{{ selectedDay.plan_note }}</div>

        <div v-if="selectedDay.actions && selectedDay.actions.length" class="hig-item-list" style="margin-top: 10px">
          <div v-for="(act, idx) in selectedDay.actions" :key="idx" class="hig-trade-row">
            <div class="hig-trade-main">
              <span class="hig-type-badge" :class="actionBadgeClass(act.action_type)">{{ act.action_type }}</span>
              <strong>{{ act.name }}</strong>
              <span class="hig-code tabular">{{ act.code }}</span>
              <span class="hig-trade-right tabular">
                {{ act.shares }} 股 @ ¥{{ Number(act.price).toFixed(2) }} · 费 ¥{{ Number(act.fee).toFixed(2) }}
              </span>
            </div>
            <div v-if="act.swap_pair" class="hig-swap-tag">换股配对：{{ act.swap_pair }}</div>
            <div class="hig-trade-note">{{ act.reason }}</div>
          </div>
        </div>

        <div v-else class="hig-empty-state" style="margin-top: 10px">该日期无买卖成交记录。</div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.hig-ledger-card {
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.025) 0%, rgba(255, 255, 255, 0.008) 100%), #101520;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 20px;
  padding: 20px 22px;
  margin-bottom: 16px;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.34);
  color: #f3f5f8;
}

.tabular {
  font-variant-numeric: tabular-nums;
}

.hig-ledger-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.hig-ledger-title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.hig-ledger-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  letter-spacing: -0.015em;
}

.hig-phase-tag,
.hig-mode-tag {
  font-size: 11.5px;
  font-weight: 500;
  padding: 2px 9px;
  border-radius: 999px;
}

.hig-phase-tag.is-trial {
  background: rgba(79, 140, 255, 0.14);
  color: #9ec0ff;
  border: 1px solid rgba(79, 140, 255, 0.28);
}

.hig-phase-tag.is-official {
  background: rgba(76, 212, 152, 0.15);
  color: #5be0a8;
  border: 1px solid rgba(76, 212, 152, 0.3);
}

.hig-mode-tag.is-single {
  background: rgba(255, 193, 72, 0.14);
  color: #ffd066;
  border: 1px solid rgba(255, 193, 72, 0.28);
}

.hig-mode-tag.is-multi {
  background: rgba(255, 255, 255, 0.05);
  color: #b8c0d2;
  border: 1px solid rgba(255, 255, 255, 0.09);
}

.hig-meta-pill {
  font-size: 11.5px;
  color: #8c95a8;
  padding: 2px 8px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.07);
}

.hig-ledger-sub {
  margin: 5px 0 0;
  font-size: 12px;
  color: #8c95a8;
}

.hig-action-btn {
  padding: 6px 12px;
  border-radius: 10px;
  border: 1px solid rgba(255, 255, 255, 0.11);
  background: rgba(255, 255, 255, 0.035);
  color: #d2d9e8;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.hig-action-btn:hover {
  background: rgba(255, 255, 255, 0.08);
  color: #ffffff;
}

.hig-action-btn.is-sm {
  padding: 4px 10px;
  font-size: 11.5px;
}

.hig-four-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 12px;
}

.hig-stat-cell {
  background: rgba(255, 255, 255, 0.02);
  border: 1px solid rgba(255, 255, 255, 0.065);
  border-radius: 14px;
  padding: 13px 15px;
  min-width: 0;
}

.hig-stat-label {
  font-size: 11.5px;
  color: #8c95a8;
  margin-bottom: 6px;
}

.hig-stat-val {
  font-size: 19px;
  font-weight: 650;
  letter-spacing: -0.02em;
  color: #f3f5f8;
  white-space: nowrap;
}

.hig-stat-foot {
  margin-top: 6px;
  font-size: 11.5px;
  color: #7d8699;
  line-height: 1.4;
}

.hig-two-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.hig-mt {
  margin-top: 10px;
}

.hig-sub-card {
  background: rgba(255, 255, 255, 0.018);
  border: 1px solid rgba(255, 255, 255, 0.065);
  border-radius: 15px;
  padding: 14px 16px;
  min-width: 0;
}

.hig-sub-top {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}

.hig-sub-title {
  margin: 0;
  font-size: 13.5px;
  font-weight: 600;
  color: #eef2f8;
}

.hig-sub-desc {
  margin: 3px 0 0;
  font-size: 11.5px;
  color: #7f889c;
}

.hig-pill-badge {
  font-size: 11px;
  font-weight: 500;
  padding: 2px 8px;
  border-radius: 999px;
}

.hig-pill-badge.is-hit {
  background: rgba(255, 107, 120, 0.15);
  color: #ff8590;
}

.hig-pill-badge.is-plan {
  background: rgba(79, 140, 255, 0.15);
  color: #9ec0ff;
}

.hig-pill-badge.is-hold {
  background: rgba(255, 255, 255, 0.05);
  color: #9aa4b8;
}

.hig-pill-badge.is-rest {
  background: rgba(255, 255, 255, 0.03);
  color: #6b7385;
}

.hig-plan-box {
  padding: 9px 12px;
  border-radius: 11px;
  background: rgba(255, 255, 255, 0.025);
  border: 1px solid rgba(255, 255, 255, 0.055);
  font-size: 12px;
  line-height: 1.5;
  color: #c8d0e0;
}

.hig-item-list {
  display: flex;
  flex-direction: column;
  gap: 7px;
  margin-top: 8px;
}

.hig-trade-row {
  padding: 9px 11px;
  border-radius: 11px;
  background: rgba(255, 255, 255, 0.022);
  border: 1px solid rgba(255, 255, 255, 0.055);
}

.hig-trade-main {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
}

.hig-type-badge {
  font-size: 10.5px;
  font-weight: 600;
  padding: 1px 7px;
  border-radius: 6px;
}

.hig-type-badge.badge-buy {
  background: rgba(255, 107, 120, 0.16);
  color: #ff7b87;
}

.hig-type-badge.badge-sell {
  background: rgba(76, 212, 152, 0.16);
  color: #5be0a8;
}

.hig-type-badge.badge-swap {
  background: rgba(186, 134, 255, 0.18);
  color: #cfa8ff;
}

.hig-type-badge.badge-neutral {
  background: rgba(255, 255, 255, 0.08);
  color: #cbd2e0;
}

.hig-code {
  font-size: 11px;
  color: #7d8699;
}

.hig-trade-right {
  margin-left: auto;
  font-size: 11.5px;
  color: #9aa4b8;
}

.hig-swap-tag {
  margin-top: 5px;
  padding: 4px 8px;
  border-radius: 7px;
  background: rgba(186, 134, 255, 0.12);
  color: #cfa8ff;
  font-size: 11.5px;
}

.hig-trade-note {
  margin-top: 4px;
  font-size: 11.5px;
  color: #8c95a8;
}

.hig-empty-state {
  padding: 16px 12px;
  text-align: center;
  font-size: 12px;
  color: #8c95a8;
  border-radius: 11px;
  background: rgba(255, 255, 255, 0.018);
  border: 1px dashed rgba(255, 255, 255, 0.08);
}

.hig-guard-notes {
  margin: 8px 0 0;
  padding-left: 16px;
  font-size: 11.5px;
  color: #e5b54b;
}

.hig-month-ctl {
  display: flex;
  align-items: center;
  gap: 8px;
}

.hig-month-text {
  font-size: 12.5px;
  font-weight: 600;
  color: #e6ebf5;
  min-width: 96px;
  text-align: center;
}

.hig-cal-week,
.hig-cal-grid {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 6px;
}

.hig-cal-week {
  text-align: center;
  font-size: 11px;
  color: #7d8699;
  margin-bottom: 6px;
}

.hig-cal-day {
  height: 54px;
  padding: 6px 8px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.02);
  border: 1px solid rgba(255, 255, 255, 0.05);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  transition: border-color 0.14s ease, background 0.14s ease;
}

.hig-cal-day.is-blank {
  background: transparent;
  border-color: transparent;
}

.hig-cal-day.is-rest-day {
  opacity: 0.36;
  background: rgba(255, 255, 255, 0.01);
  cursor: pointer;
}

.hig-cal-day.is-open-day {
  cursor: pointer;
}

.hig-cal-day.is-open-day:hover,
.hig-cal-day.is-rest-day:hover {
  border-color: rgba(79, 140, 255, 0.42);
  background: rgba(255, 255, 255, 0.045);
}

.hig-cal-day.has-entry {
  opacity: 1;
  background: rgba(79, 140, 255, 0.07);
  border-color: rgba(79, 140, 255, 0.28);
}

.hig-cal-day.is-active-day {
  border-color: #4f8cff;
  box-shadow: 0 0 0 1px rgba(79, 140, 255, 0.45);
}

.hig-cal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
}

.hig-cal-num {
  font-size: 12px;
  font-weight: 600;
  color: #e6ebf5;
}

.hig-cal-badge {
  font-size: 10px;
  padding: 1px 5px;
  border-radius: 5px;
  font-weight: 500;
  white-space: nowrap;
}

.cal-tag-buy {
  background: rgba(255, 107, 120, 0.16);
  color: #ff7b87;
}

.cal-tag-sell {
  background: rgba(76, 212, 152, 0.16);
  color: #5be0a8;
}

.cal-tag-swap {
  background: rgba(186, 134, 255, 0.18);
  color: #cfa8ff;
}

.cal-tag-hold {
  background: rgba(79, 140, 255, 0.16);
  color: #9ec0ff;
}

.cal-tag-rest {
  background: rgba(255, 255, 255, 0.05);
  color: #7d8699;
}

.hig-cal-rest-dot,
.hig-cal-muted {
  font-size: 10.5px;
  color: #677084;
}

.hig-cal-pct {
  font-size: 11.5px;
  font-weight: 600;
}

.hig-table-wrap {
  width: 100%;
  overflow-x: auto;
}

.hig-pos-table {
  width: 100%;
  border-collapse: collapse;
  min-width: 720px;
}

.hig-pos-table th {
  font-size: 11px;
  font-weight: 500;
  color: #7d8699;
  text-align: left;
  padding: 8px 10px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.hig-pos-table td {
  padding: 10px;
  font-size: 12.5px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.045);
}

.align-right {
  text-align: right !important;
}

.hig-pos-stock {
  display: flex;
  align-items: baseline;
  gap: 6px;
}

.hig-pos-stock span,
.hig-pos-sub {
  font-size: 11px;
  color: #7d8699;
}

.hig-pos-bold {
  font-weight: 600;
}

.hig-slash {
  color: #677084;
}

.hig-up {
  color: #ff6b78 !important;
}

.hig-down {
  color: #4cd498 !important;
}

.hig-muted {
  color: #7d8699;
}

.hig-sheet-backdrop {
  position: fixed;
  inset: 0;
  z-index: 60;
  background: rgba(4, 6, 11, 0.72);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}

.hig-sheet {
  width: 100%;
  max-width: 540px;
  padding: 20px;
  border-radius: 20px;
  background: #101520;
  border: 1px solid rgba(255, 255, 255, 0.12);
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.6);
}

.hig-sheet-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.hig-sheet-title {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}

.hig-sheet-meta {
  margin: 4px 0 0;
  font-size: 11.5px;
  color: #8c95a8;
}

@media (max-width: 960px) {
  .hig-four-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .hig-two-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 600px) {
  .hig-ledger-card {
    padding: 15px 14px;
    border-radius: 16px;
  }
  .hig-four-grid {
    grid-template-columns: 1fr;
  }
  .hig-cal-day {
    height: 48px;
    padding: 5px 6px;
  }
}
</style>
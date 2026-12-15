<script setup>
import { computed, onMounted, ref } from 'vue'

const props = defineProps({
  fallbackLedger: {
    type: Object,
    default: () => ({}),
  },
})

const journal = ref(null)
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
    const res = await fetch(`/data/ledger_journal.json?t=${Date.now()}`, { cache: 'no-store' })
    if (!res.ok) return
    const data = await res.json()
    journal.value = data
    const latestDay = data?.today_actions?.trading_day || data?.meta?.last_settled_trading_day
    if (latestDay && /^\d{4}-\d{2}-\d{2}$/.test(latestDay)) {
      const [y, m] = latestDay.split('-').map(Number)
      currentYear.value = y
      currentMonth.value = m
    }
  } catch (err) {
    console.warn('读取 ledger_journal.json 失败，使用内置试运行数据:', err)
  }
})

const meta = computed(() => journal.value?.meta || {})
const initialCapital = computed(() => Number(meta.value.initial_capital || props.fallbackLedger?.initial_capital || 100000))
const cash = computed(() => Number(journal.value?.cash ?? props.fallbackLedger?.cash ?? 54436))
const positions = computed(() => {
  if (Array.isArray(journal.value?.positions) && journal.value.positions.length) {
    return journal.value.positions
  }
  return props.fallbackLedger?.positions || []
})
const maxPositions = computed(() => Number(props.fallbackLedger?.max_positions || 6))

const marketValue = computed(() => {
  if (positions.value.length) {
    return positions.value.reduce((acc, p) => {
      const qty = Number(p.shares ?? p.qty ?? 0)
      const px = Number(p.last_price ?? p.price ?? 0)
      return acc + qty * px
    }, 0)
  }
  return Number(props.fallbackLedger?.market_value ?? 45564.07)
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
const updatedAt = computed(() => meta.value.updated_at || props.fallbackLedger?.updated_at || '2026-12-15 12:07:05')

const isOfficialPhase = computed(() => {
  const day = journal.value?.today_actions?.trading_day || meta.value.last_settled_trading_day || '2026-12-15'
  return day >= '2027-01-01'
})

const phaseBadgeText = computed(() =>
  isOfficialPhase.value
    ? '2027-01-01 正式运行期 · 无人干预'
    : '试运行期（至 2026-12-31 · 2027-01-01 正式起算）'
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
const todaySkippedNotes = computed(() => todayActions.value.skipped_notes || [])

const tomorrowPlan = computed(() => {
  if (journal.value?.tomorrow_plan) return journal.value.tomorrow_plan
  return {
    target_trading_day: '2026-12-16',
    regime: '冰点',
    max_position_pct: 25,
    sell_plan: [],
    buy_plan: [],
    swap_plan: [],
    summary: '冰点防守期 · 仓位上限 25%，暂无触发风控卖出或新开仓计划，维持持仓 T+1 观察。',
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
      summary_tag: '新开仓',
      pct_display: '+0.00%',
      net_asset: 100000.07,
      total_fee: 30.0,
      plan_note: '主升情绪建仓 6 只底仓标的，严格执行 T+1 与 -6% 止损 / +12% 止盈。',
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
      plan_note: '市场温度回落至 25.4° 冰点（仓位上限 25%），现有持仓 T+1 观察。',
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
  if (val > 0.004) return 'text-up'
  if (val < -0.004) return 'text-down'
  return 'muted'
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
  <section class="hig-card ledger-module" aria-label="观澜量化投资账簿">
    <div class="section-head">
      <div>
        <div class="title-with-pill">
          <h2 class="section-title">观澜量化 · 投资账簿</h2>
          <span class="phase-badge" :class="isOfficialPhase ? 'is-official' : 'is-trial'">
            {{ phaseBadgeText }}
          </span>
          <span class="subtle-pill tabular">更新: {{ updatedAt }}</span>
        </div>
        <p class="section-desc tabular">
          初始 ¥{{ formatMoney(initialCapital) }} · 买卖双向万五佣金（不足 1 万元按 1 万元计，单边最低 5 元）·
          开盘安全走廊 [-3%, +4%] · 一字涨停不卖/买不进 · 一字跌停顺延止损
        </p>
      </div>

      <div class="action-group">
        <button type="button" class="ghost-btn" @click="exportLedgerJson">导出账簿 JSON</button>
      </div>
    </div>

    <!-- 核心汇总指标 -->
    <div class="kpi-grid-4 ledger-kpis">
      <div class="kpi-tile">
        <div class="kpi-label">总资产净值</div>
        <div class="kpi-main tabular">¥{{ formatMoney(netAsset) }}</div>
        <div class="kpi-foot tabular">
          建仓至今净盈亏：
          <span :class="pnlClass(netPnl)">
            {{ netPnl >= 0 ? '+' : '' }}{{ formatMoney(netPnl) }} ({{ netPnlPct >= 0 ? '+' : '' }}{{ netPnlPct.toFixed(2) }}%)
          </span>
        </div>
      </div>

      <div class="kpi-tile">
        <div class="kpi-label">持仓市值 / 仓位占比</div>
        <div class="kpi-main tabular">¥{{ formatMoney(marketValue) }}</div>
        <div class="kpi-foot tabular">
          当前仓位 {{ positionRatioPct.toFixed(1) }}% · 持有 {{ positions.length }} / {{ maxPositions }} 只
        </div>
      </div>

      <div class="kpi-tile">
        <div class="kpi-label">可用现金 / 累计费用总和</div>
        <div class="kpi-main tabular">¥{{ formatMoney(cash) }}</div>
        <div class="kpi-foot tabular">
          累计交易费用：<strong>¥{{ formatMoney(totalFee) }}</strong>（买 ¥{{ formatMoney(buyFee) }} / 卖 ¥{{ formatMoney(sellFee) }}）
        </div>
      </div>

      <div class="kpi-tile">
        <div class="kpi-label">平仓胜负与运行阶段</div>
        <div class="kpi-main tabular">{{ winCount }} 盈 / {{ lossCount }} 亏</div>
        <div class="kpi-foot">2026-12-31 试运行 · 2027-01-01 正式起算</div>
      </div>
    </div>

    <!-- 今天买卖什么 & 计划明天买卖什么 -->
    <div class="dual-plan-grid">
      <article class="sub-panel">
        <div class="sub-head-row">
          <div>
            <h3 class="sub-panel-title">今天买卖什么 · {{ todayActions.trading_day }}</h3>
            <p class="sub-panel-hint">{{ todayActions.status_label }}</p>
          </div>
          <span
            class="mini-status"
            :class="todayActions.is_trading_day === false ? 'is-rest' : todayActionList.length ? 'is-hit' : 'is-hold'"
          >
            {{ todayActions.is_trading_day === false ? '休市' : todayActionList.length ? `成交 ${todayActionList.length} 笔` : '持仓观察' }}
          </span>
        </div>

        <div v-if="todayActionList.length" class="item-stack">
          <div v-for="(act, idx) in todayActionList" :key="idx" class="trade-item">
            <div class="trade-item-top">
              <span class="act-badge" :class="actionBadgeClass(act.action_type)">{{ act.action_type }}</span>
              <strong class="trade-name">{{ act.name }}</strong>
              <span class="trade-code tabular">{{ act.code }}</span>
              <span class="trade-meta tabular">
                {{ act.shares }} 股 @ ¥{{ Number(act.price).toFixed(2) }} · 费 ¥{{ Number(act.fee).toFixed(2) }}
              </span>
            </div>
            <div v-if="act.swap_pair" class="swap-line">换股配对：{{ act.swap_pair }}</div>
            <div class="trade-reason">{{ act.reason }}</div>
          </div>
        </div>

        <div v-else class="empty-panel">
          {{
            todayActions.is_trading_day === false
              ? '今日为非交易日（周末/节假日休市），不执行买卖操作。'
              : '今日无新增买卖成交，现有持仓按 T+1 与止损/止盈纪律观察。'
          }}
        </div>

        <ul v-if="todaySkippedNotes.length" class="guard-list">
          <li v-for="(note, idx) in todaySkippedNotes" :key="idx">{{ note }}</li>
        </ul>
      </article>

      <article class="sub-panel">
        <div class="sub-head-row">
          <div>
            <h3 class="sub-panel-title">计划明天买卖什么 · {{ tomorrowPlan.target_trading_day }}</h3>
            <p class="sub-panel-hint">
              情绪定调：{{ tomorrowPlan.regime }}（建议仓位上限 {{ tomorrowPlan.max_position_pct }}%）
            </p>
          </div>
          <span
            class="mini-status"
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

        <div class="plan-summary">{{ tomorrowPlan.summary }}</div>

        <div v-if="tomorrowSwapList.length" class="item-stack" style="margin-bottom: 10px">
          <div v-for="(sw, idx) in tomorrowSwapList" :key="idx" class="swap-line">
            计划卖出换股：{{ sw.note }}
          </div>
        </div>

        <div v-if="tomorrowSellList.length || tomorrowBuyList.length" class="item-stack">
          <div v-for="(s, idx) in tomorrowSellList" :key="'ts-' + idx" class="trade-item">
            <div class="trade-item-top">
              <span class="act-badge badge-sell">{{ s.action_type || '拟卖出' }}</span>
              <strong class="trade-name">{{ s.name }}</strong>
              <span class="trade-code tabular">{{ s.code }}</span>
              <span class="trade-meta tabular">
                拟卖 {{ s.shares }} 股 · 参考 ¥{{ Number(s.ref_price).toFixed(2) }}
              </span>
            </div>
            <div class="trade-reason">{{ s.reason }}</div>
          </div>

          <div v-for="(b, idx) in tomorrowBuyList" :key="'tb-' + idx" class="trade-item">
            <div class="trade-item-top">
              <span class="act-badge badge-buy">{{ b.action_type || '拟买入' }}</span>
              <strong class="trade-name">{{ b.name }}</strong>
              <span class="trade-code tabular">{{ b.code }}</span>
              <span class="trade-meta tabular">
                拟买 {{ b.shares }} 股 · 参考 ¥{{ Number(b.ref_price).toFixed(2) }}
              </span>
            </div>
            <div class="trade-reason">{{ b.open_condition || b.reason }}</div>
          </div>
        </div>
      </article>
    </div>

    <!-- 哪天买卖：月历视图 + 点击日期详情弹窗 -->
    <div class="sub-panel calendar-box">
      <div class="sub-head-row">
        <div>
          <h3 class="sub-panel-title">哪天买卖 · 交易日历与净值轨迹</h3>
          <p class="sub-panel-hint">周六、周日及法定休市日弱化标为休市；点击任意交易日查看当日买卖明细与手续费</p>
        </div>

        <div class="month-nav tabular">
          <button type="button" class="ghost-btn" @click="shiftMonth(-1)">‹ 上月</button>
          <span class="month-title">{{ currentYear }} 年 {{ String(currentMonth).padStart(2, '0') }} 月</span>
          <button type="button" class="ghost-btn" @click="shiftMonth(1)">下月 ›</button>
        </div>
      </div>

      <div class="cal-weekdays">
        <span v-for="w in ['周日', '周一', '周二', '周三', '周四', '周五', '周六']" :key="w">{{ w }}</span>
      </div>

      <div class="cal-grid">
        <div
          v-for="cell in calendarCells"
          :key="cell.key"
          class="cal-cell"
          :class="{
            'is-empty': !cell.dateStr,
            'is-non-trading': cell.dateStr && cell.isNonTrading,
            'is-trading': cell.dateStr && !cell.isNonTrading,
            'has-record': Boolean(cell.record),
            'is-selected': cell.dateStr && selectedDay?.date === cell.dateStr,
          }"
          @click="handleSelectDay(cell)"
        >
          <template v-if="cell.dateStr">
            <div class="cal-top">
              <span class="cal-num tabular">{{ cell.dayNum }}</span>
              <span v-if="cell.record" class="cal-tag" :class="calTagClass(cell.record.summary_tag)">
                {{ cell.record.summary_tag }}
              </span>
              <span v-else-if="cell.isNonTrading" class="cal-rest">休市</span>
            </div>

            <div class="cal-bottom tabular">
              <span
                v-if="cell.record && cell.record.pct_display && cell.record.pct_display !== '—'"
                class="cal-pct"
                :class="cell.record.pct_display.startsWith('-') ? 'text-down' : 'text-up'"
              >
                {{ cell.record.pct_display }}
              </span>
              <span v-else-if="cell.isNonTrading" class="cal-rest-sub">非交易日</span>
            </div>
          </template>
        </div>
      </div>
    </div>

    <!-- 当前持仓明细 -->
    <div class="sub-panel positions-box">
      <div class="sub-head-row">
        <div>
          <h3 class="sub-panel-title">当前持仓 ({{ positions.length }} / {{ maxPositions }})</h3>
          <p class="sub-panel-hint">含费成本、现价、-6% 止损 / +12% 止盈锚点与 T+1 可卖数量</p>
        </div>
      </div>

      <div class="table-scroll">
        <table class="hig-table">
          <thead>
            <tr>
              <th>标的</th>
              <th>持仓 / T+1 可卖</th>
              <th class="num-col">含费成本 / 现价</th>
              <th>止损 / 止盈位</th>
              <th class="num-col">浮动盈亏</th>
              <th>策略来源</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="pos in positions" :key="pos.code">
              <td>
                <div class="stock-cell">
                  <span class="stock-name">{{ pos.name }}</span>
                  <span class="stock-code tabular">{{ pos.code }}</span>
                </div>
              </td>
              <td class="tabular">
                <div>{{ pos.shares }} 股</div>
                <div class="cell-sub">可卖 {{ pos.sellable_shares }}</div>
              </td>
              <td class="num-col tabular">
                <div class="cell-sub">成本 ¥{{ Number(pos.avg_cost_with_fee).toFixed(3) }}</div>
                <div class="price-strong">¥{{ Number(pos.last_price).toFixed(2) }}</div>
              </td>
              <td class="tabular">
                <span class="anchor-stop">损 ¥{{ Number(pos.stop_loss).toFixed(2) }}</span>
                <span class="anchor-sep"> / </span>
                <span class="anchor-target">盈 ¥{{ Number(pos.take_profit).toFixed(2) }}</span>
              </td>
              <td class="num-col tabular">
                <div :class="pnlClass(calcPosPnl(pos))">
                  {{ calcPosPnl(pos) >= 0 ? '+' : '' }}{{ calcPosPnl(pos).toFixed(2) }}
                </div>
                <div class="cell-sub" :class="pnlClass(calcPosPnl(pos))">
                  {{ calcPosPnlPct(pos) >= 0 ? '+' : '' }}{{ calcPosPnlPct(pos).toFixed(2) }}%
                </div>
              </td>
              <td>
                <div>{{ pos.strategy }}</div>
                <div class="cell-sub tabular">{{ pos.opened_at || pos.buy_date }}</div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- 点击日历日期详情弹窗 -->
    <div v-if="selectedDay" class="ledger-modal-mask" @click.self="selectedDay = null">
      <div class="ledger-modal" role="dialog" aria-modal="true">
        <div class="modal-top">
          <div>
            <h4 class="modal-heading">{{ selectedDay.date }} · {{ selectedDay.summary_tag || '交易日详情' }}</h4>
            <p class="modal-meta tabular">
              当日总资产：¥{{ formatMoney(selectedDay.net_asset ?? netAsset) }} ·
              累计收益率：{{ selectedDay.pct_display || '0.00%' }} ·
              当笔费用：¥{{ formatMoney(selectedDay.total_fee ?? 0) }}
            </p>
          </div>
          <button type="button" class="ghost-btn" @click="selectedDay = null">关闭</button>
        </div>

        <div class="modal-tip">{{ selectedDay.plan_note }}</div>

        <div v-if="selectedDay.actions && selectedDay.actions.length" class="item-stack">
          <div v-for="(act, idx) in selectedDay.actions" :key="idx" class="trade-item">
            <div class="trade-item-top">
              <span class="act-badge" :class="actionBadgeClass(act.action_type)">{{ act.action_type }}</span>
              <strong class="trade-name">{{ act.name }}</strong>
              <span class="trade-code tabular">{{ act.code }}</span>
              <span class="trade-meta tabular">
                {{ act.shares }} 股 @ ¥{{ Number(act.price).toFixed(2) }} · 费 ¥{{ Number(act.fee).toFixed(2) }}
              </span>
            </div>
            <div v-if="act.swap_pair" class="swap-line">换股配对：{{ act.swap_pair }}</div>
            <div class="trade-reason">{{ act.reason }}</div>
          </div>
        </div>

        <div v-else class="empty-panel">该日期无买卖成交记录。</div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.phase-badge {
  font-size: 11.5px;
  font-weight: 500;
  padding: 2px 10px;
  border-radius: 999px;
}

.phase-badge.is-trial {
  background: rgba(79, 140, 255, 0.14);
  color: #9ec0ff;
  border: 1px solid rgba(79, 140, 255, 0.3);
}

.phase-badge.is-official {
  background: rgba(46, 204, 138, 0.15);
  color: #5be0a8;
  border: 1px solid rgba(46, 204, 138, 0.32);
}

.dual-plan-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}

.calendar-box,
.positions-box {
  margin-top: 12px;
}

.sub-head-row {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
}

.sub-panel-hint {
  margin: 3px 0 0;
  font-size: 11.5px;
  color: #7f889c;
}

.mini-status {
  font-size: 11.5px;
  font-weight: 500;
  padding: 3px 9px;
  border-radius: 999px;
}

.mini-status.is-hit {
  background: rgba(255, 107, 120, 0.16);
  color: #ff8590;
}

.mini-status.is-plan {
  background: rgba(79, 140, 255, 0.16);
  color: #9ec0ff;
}

.mini-status.is-hold {
  background: rgba(255, 255, 255, 0.05);
  color: #9aa4b8;
}

.mini-status.is-rest {
  background: rgba(255, 255, 255, 0.04);
  color: #6b7385;
}

.plan-summary {
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.025);
  border: 1px solid rgba(255, 255, 255, 0.06);
  font-size: 12.5px;
  line-height: 1.55;
  color: #cbd2e0;
  margin-bottom: 10px;
}

.item-stack {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.trade-item {
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.022);
  border: 1px solid rgba(255, 255, 255, 0.06);
}

.trade-item-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
}

.act-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 6px;
}

.act-badge.badge-buy {
  background: rgba(255, 107, 120, 0.16);
  color: #ff7b87;
}

.act-badge.badge-sell {
  background: rgba(76, 212, 152, 0.16);
  color: #5be0a8;
}

.act-badge.badge-swap {
  background: rgba(186, 134, 255, 0.18);
  color: #cfa8ff;
}

.act-badge.badge-neutral {
  background: rgba(255, 255, 255, 0.08);
  color: #cbd2e0;
}

.trade-name {
  font-size: 13px;
  color: #f3f5f8;
}

.trade-code {
  font-size: 11.5px;
  color: #7d8699;
}

.trade-meta {
  margin-left: auto;
  font-size: 11.5px;
  color: #9aa4b8;
}

.swap-line {
  margin-top: 6px;
  padding: 5px 9px;
  border-radius: 8px;
  background: rgba(186, 134, 255, 0.11);
  color: #cfa8ff;
  font-size: 11.5px;
}

.trade-reason {
  margin-top: 5px;
  font-size: 11.5px;
  color: #8c95a8;
}

.guard-list {
  margin: 10px 0 0;
  padding-left: 18px;
  font-size: 11.5px;
  color: #e5b54b;
}

.month-nav {
  display: flex;
  align-items: center;
  gap: 10px;
}

.month-title {
  font-size: 13px;
  font-weight: 600;
  color: #e6ebf5;
}

.cal-weekdays,
.cal-grid {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 8px;
}

.cal-weekdays {
  text-align: center;
  font-size: 11.5px;
  color: #7d8699;
  margin-bottom: 8px;
}

.cal-cell {
  min-height: 68px;
  padding: 8px 10px;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.02);
  border: 1px solid rgba(255, 255, 255, 0.055);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  transition: border-color 0.15s ease, background 0.15s ease;
}

.cal-cell.is-empty {
  background: transparent;
  border-color: transparent;
}

.cal-cell.is-non-trading {
  opacity: 0.45;
  background: rgba(255, 255, 255, 0.012);
  cursor: pointer;
}

.cal-cell.is-trading {
  cursor: pointer;
}

.cal-cell.is-trading:hover,
.cal-cell.is-non-trading:hover {
  border-color: rgba(79, 140, 255, 0.42);
  background: rgba(255, 255, 255, 0.045);
}

.cal-cell.has-record {
  background: rgba(79, 140, 255, 0.06);
  border-color: rgba(79, 140, 255, 0.24);
}

.cal-cell.is-selected {
  border-color: #4f8cff;
  box-shadow: 0 0 0 1px rgba(79, 140, 255, 0.45);
}

.cal-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
}

.cal-num {
  font-size: 12.5px;
  font-weight: 600;
  color: #e6ebf5;
}

.cal-tag {
  font-size: 10.5px;
  padding: 1px 6px;
  border-radius: 6px;
  font-weight: 500;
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

.cal-rest,
.cal-rest-sub {
  font-size: 11px;
  color: #677084;
}

.cal-pct {
  font-size: 12px;
  font-weight: 600;
}

.ledger-modal-mask {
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

.ledger-modal {
  width: 100%;
  max-width: 560px;
  padding: 20px;
  border-radius: 20px;
  background: #101520;
  border: 1px solid rgba(255, 255, 255, 0.12);
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.6);
}

.modal-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.modal-heading {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.modal-meta {
  margin: 5px 0 0;
  font-size: 12px;
  color: #8c95a8;
}

.modal-tip {
  margin: 12px 0;
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(79, 140, 255, 0.1);
  border: 1px solid rgba(79, 140, 255, 0.24);
  font-size: 12px;
  color: #c8dcff;
}

@media (max-width: 1024px) {
  .dual-plan-grid {
    grid-template-columns: 1fr;
  }
}
</style>
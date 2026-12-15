<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'

const INDEX_META = [
  { code: 'sh000001', name: '上证指数' },
  { code: 'sz399001', name: '深证成指' },
  { code: 'sz399006', name: '创业板指' },
]

// 交易日快照切换状态（默认对齐当前 2026-12-15 盘面，支持切换历史快照）
const activeDate = ref('2026-12-15')
const activeFilter = ref('全部')
const activeLedgerTab = ref('positions') // 'positions' | 'orders'
const showMethodologyNote = ref(false)
const quoteErrorMsg = ref('')

const filters = ['全部', '多策略共振', '均线多头', '放量突破', '趋势回踩']

const indices = ref(
  INDEX_META.map((item) => ({
    name: item.name,
    code: item.code,
    value: '--',
    change: '--',
    pct: '--',
    isUp: false,
    isDown: false,
  }))
)

const snapshots = {
  '2026-12-15': {
    label: '2026-12-15',
    badge: '最新',
    sampleCount: 5385,
    updatedAt: '2026-12-15 12:07:05',
    prevDay: { date: '12-14', regime: '主升', temp: '72.4°' },
    currDay: { date: '12-15', regime: '冰点', temp: '25.4°', tone: 'cold' },
    up: 1498,
    flat: 126,
    down: 3761,
    upRatio: '27.8%',
    turnover: '8404.2亿',
    turnoverRatio: '69.8%',
    maxPosition: '25%',
    advice: '冰点防守 · 建议上限仓位 25%，低仓位分散观察，等待放量确认',
    limitStats: {
      up: 30,
      down: 22,
      oneWordUp: 1,
      oneWordDown: 2,
      sealRate: '52.6%',
      broken: 27,
      maxStreak: '5 连板',
      prevLimitPerf: '+2.67%',
      promoRate: '23.3%',
    },
    ladder: [
      { tier: '5板+', count: '1家', stocks: '华新精科' },
      { tier: '4板', count: '0家', stocks: '—' },
      { tier: '3板', count: '1家', stocks: '大连热电' },
      { tier: '2板', count: '5家', stocks: '中恒电气、海马汽车' },
    ],
  },
  '2026-12-14': {
    label: '2026-12-14',
    badge: '上一交易日',
    sampleCount: 5378,
    updatedAt: '2026-12-14 16:55:36',
    prevDay: { date: '12-11', regime: '震荡', temp: '48.6°' },
    currDay: { date: '12-14', regime: '主升', temp: '72.4°', tone: 'hot' },
    up: 3743,
    flat: 162,
    down: 1673,
    upRatio: '67.1%',
    turnover: '11240.5亿',
    turnoverRatio: '74.2%',
    maxPosition: '50%',
    advice: '主升延续 · 顺势跟踪核心共振标的，严守单票仓位与止损纪律',
    limitStats: {
      up: 64,
      down: 9,
      oneWordUp: 6,
      oneWordDown: 1,
      sealRate: '71.4%',
      broken: 18,
      maxStreak: '4 连板',
      prevLimitPerf: '+3.18%',
      promoRate: '31.2%',
    },
    ladder: [
      { tier: '5板+', count: '0家', stocks: '—' },
      { tier: '4板', count: '1家', stocks: '华新精科' },
      { tier: '3板', count: '3家', stocks: '大连热电、中恒电气' },
      { tier: '2板', count: '9家', stocks: '海马汽车等' },
    ],
  },
}

const candidates = ref([
  { name: '二六三', code: 'sz002467', tag: '2策略共振·趋势回踩+资金活跃', score: 82, detail: '量比1.1倍，换手20.06%', price: '¥6.32', pct: '+9.15%', turnover: '20.06%', overhang: '5% 轻套牢', stop: '¥5.94', target: '¥7.08', isUp: true, category: '多策略共振' },
  { name: '福莱新材', code: 'sh605488', tag: '2策略共振·趋势回踩+资金活跃', score: 82, detail: '量比1.1倍，换手13.25%', price: '¥53.84', pct: '+7.00%', turnover: '13.25%', overhang: '10% 轻套牢', stop: '¥50.61', target: '¥60.30', isUp: true, category: '趋势回踩' },
  { name: '托伦斯', code: 'sz301583', tag: '2策略共振·趋势回踩+资金活跃', score: 82, detail: '量比1.1倍，换手20.55%', price: '¥123.79', pct: '+5.61%', turnover: '20.55%', overhang: '14% 轻套牢', stop: '¥116.36', target: '¥138.64', isUp: true, category: '多策略共振' },
  { name: '天博智能', code: 'sh603448', tag: '2策略共振·趋势回踩+资金活跃', score: 82, detail: '量比1.1倍，换手26.05%', price: '¥53.28', pct: '+7.27%', turnover: '26.05%', overhang: '10% 轻套牢', stop: '¥50.08', target: '¥59.67', isUp: true, category: '放量突破' },
  { name: '安培龙', code: 'sz301413', tag: '2策略共振·趋势回踩+资金活跃', score: 82, detail: '量比1.1倍，换手10.88%', price: '¥99.70', pct: '+8.38%', turnover: '10.88%', overhang: '7% 轻套牢', stop: '¥93.72', target: '¥111.66', isUp: true, category: '多策略共振' },
  { name: '南宁百货', code: 'sh600712', tag: '2策略共振·趋势回踩+资金活跃', score: 82, detail: '量比1.1倍，换手15.85%', price: '¥5.29', pct: '+5.38%', turnover: '15.85%', overhang: '15% 轻套牢', stop: '¥4.97', target: '¥5.92', isUp: true, category: '均线多头' },
  { name: '精锻科技', code: 'sz300258', tag: '2策略共振·趋势回踩+资金活跃', score: 82, detail: '量比1.1倍，换手12.93%', price: '¥10.78', pct: '+5.69%', turnover: '12.93%', overhang: '14% 轻套牢', stop: '¥10.13', target: '¥12.07', isUp: true, category: '趋势回踩' },
  { name: '积成电子', code: 'sz002339', tag: '2策略共振·趋势回踩+资金活跃', score: 82, detail: '量比1.1倍，换手13.82%', price: '¥7.36', pct: '+5.60%', turnover: '13.82%', overhang: '14% 轻套牢', stop: '¥6.92', target: '¥8.24', isUp: true, category: '均线多头' },
])

const positions = ref([
  { name: '华东重机', code: 'sz002685', qty: '900 股', sellable: '可卖 900', cost: '¥10.296', price: '¥10.30', stop: '¥9.67', target: '¥11.52', pnl: '0.00', pnlPct: '0.00%', strategy: '放量趋势突破', time: '2026-12-14 15:52:57' },
  { name: '中国船舶', code: 'sh600150', qty: '200 股', sellable: '可卖 200', cost: '¥36.895', price: '¥36.90', stop: '¥34.66', target: '¥41.29', pnl: '0.00', pnlPct: '0.00%', strategy: '均线多头蓄势', time: '2026-12-14 15:52:57' },
  { name: '常山北明', code: 'sz000158', qty: '300 股', sellable: '可卖 300', cost: '¥25.197', price: '¥25.20', stop: '¥23.67', target: '¥28.20', pnl: '0.00', pnlPct: '0.00%', strategy: '均线多头蓄势', time: '2026-12-14 15:52:57' },
  { name: '慧博云通', code: 'sz301316', qty: '100 股', sellable: '可卖 100', cost: '¥60.050', price: '¥60.05', stop: '¥56.40', target: '¥67.20', pnl: '0.00', pnlPct: '0.00%', strategy: '均线多头蓄势', time: '2026-12-14 15:52:57' },
  { name: '电科网安', code: 'sz002268', qty: '300 股', sellable: '可卖 300', cost: '¥25.747', price: '¥25.75', stop: '¥24.19', target: '¥28.82', pnl: '0.00', pnlPct: '0.00%', strategy: '均线多头蓄势', time: '2026-12-14 15:52:57' },
  { name: '每日互动', code: 'sz300766', qty: '300 股', sellable: '可卖 300', cost: '¥25.437', price: '¥25.44', stop: '¥23.89', target: '¥28.47', pnl: '0.00', pnlPct: '0.00%', strategy: '放量趋势突破', time: '2026-12-14 15:52:57' },
])

const currentSnap = computed(() => snapshots[activeDate.value] || snapshots['2026-12-15'])

const filteredCandidates = computed(() => {
  if (activeFilter.value === '全部') return candidates.value
  return candidates.value.filter((item) => item.category === activeFilter.value)
})

let quoteTimer = null

function parseIndexMap(dataObj) {
  return INDEX_META.map((meta) => {
    const row = dataObj?.[meta.code]
    if (!row || typeof row !== 'object') {
      return { name: meta.name, code: meta.code, value: '--', change: '--', pct: '--', isUp: false, isDown: false }
    }
    const priceNum = Number(row.price)
    const chgNum = Number(row.change)
    const pctNum = Number(row.changePct)

    const valueStr = Number.isFinite(priceNum) && priceNum > 0 ? priceNum.toFixed(2) : '--'
    const changeStr = Number.isFinite(chgNum) ? `${chgNum > 0 ? '+' : ''}${chgNum.toFixed(2)}` : '--'
    const pctStr = Number.isFinite(pctNum) ? `${pctNum > 0 ? '+' : ''}${pctNum.toFixed(2)}%` : '--'

    return {
      name: row.name || meta.name,
      code: meta.code,
      value: valueStr,
      change: changeStr,
      pct: pctStr,
      isUp: Number.isFinite(chgNum) ? chgNum > 0 : Number.isFinite(pctNum) && pctNum > 0,
      isDown: Number.isFinite(chgNum) ? chgNum < 0 : Number.isFinite(pctNum) && pctNum < 0,
    }
  })
}

async function fetchLiveIndices() {
  try {
    const url = '/api/quote?type=realtime&symbol=sh000001,sz399001,sz399006'
    const res = await fetch(url, { cache: 'no-store' })
    const rawText = await res.text()

    if (!rawText || !rawText.trim()) {
      quoteErrorMsg.value = '指数接口返回空响应（当前可能处于休市或本地代理未挂载 Functions）'
      return
    }

    let parsed
    try {
      parsed = JSON.parse(rawText)
    } catch {
      quoteErrorMsg.value = `指数接口返回非 JSON 内容（HTTP ${res.status}）`
      return
    }

    if (!res.ok || (parsed?.code !== undefined && parsed.code !== 0)) {
      quoteErrorMsg.value = parsed?.detail || parsed?.message || `指数接口请求失败（HTTP ${res.status}）`
      return
    }

    if (!parsed?.data || typeof parsed.data !== 'object') {
      quoteErrorMsg.value = '指数接口缺少 data 字段'
      return
    }

    const nextList = parseIndexMap(parsed.data)
    indices.value = nextList
    const hasValidIndex = nextList.some((x) => x.value && x.value !== '--')
    quoteErrorMsg.value = hasValidIndex ? '' : '指数接口暂无有效报价，当前显示快照缓存'
  } catch (err) {
    quoteErrorMsg.value = err?.message || '实时指数请求异常'
  }
}

function exportLedgerJson() {
  const payload = {
    exportedAt: new Date().toISOString(),
    account: '观澜量化 · 无人干预模拟账簿',
    nav: 100000.07,
    cash: 54436.0,
    marketValue: 45564.07,
    positions: positions.value,
  }
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `guanlan-ledger-${activeDate.value}.json`
  a.click()
  URL.revokeObjectURL(url)
}

onMounted(() => {
  fetchLiveIndices()
  quoteTimer = setInterval(fetchLiveIndices, 45000)
})

onUnmounted(() => {
  if (quoteTimer) clearInterval(quoteTimer)
})
</script>

<template>
  <div class="hig-app">
    <div class="hig-container">
      <!-- 顶部悬浮磨砂栏 -->
      <header class="hig-header">
        <div class="brand-group">
          <div class="brand-mark" aria-hidden="true">澜</div>
          <div>
            <div class="brand-title-row">
              <h1 class="brand-title">观澜量化</h1>
              <span class="status-pill">盘后/休市 · 45s</span>
            </div>
            <p class="brand-sub">沪深京微观结构监测 · 无人干预自动投资账簿</p>
          </div>
        </div>

        <div class="index-strip">
          <div v-for="idx in indices" :key="idx.name" class="index-chip">
            <span class="idx-name">{{ idx.name }}</span>
            <span class="idx-val tabular" :class="{ 'text-up': idx.isUp, 'text-down': idx.isDown }">
              {{ idx.value }}
            </span>
            <span class="idx-chg tabular" :class="{ 'text-up': idx.isUp, 'text-down': idx.isDown }">
              {{ idx.change }}
            </span>
            <span class="idx-pct tabular" :class="{ 'text-up': idx.isUp, 'text-down': idx.isDown }">
              {{ idx.pct }}
            </span>
          </div>
        </div>
      </header>

      <!-- 克制降噪的状态提示 -->
      <div v-if="quoteErrorMsg" class="quiet-notice" role="status">
        <span class="notice-dot"></span>
        <span>{{ quoteErrorMsg }}，当前已使用本地校验快照渲染。</span>
      </div>

      <!-- 交易日时间胶囊与口径栏 -->
      <section class="hig-card date-bar">
        <div class="date-left">
          <span class="capsule-label">交易日时间胶囊</span>
          <div class="date-switch">
            <button
              v-for="(snap, key) in snapshots"
              :key="key"
              type="button"
              class="date-btn tabular"
              :class="{ 'is-active': activeDate === key }"
              @click="activeDate = key"
            >
              <span>{{ snap.label }}</span>
              <span v-if="activeDate === key" class="mini-badge">{{ snap.badge }}</span>
            </button>
          </div>
          <span class="active-date-readout tabular">{{ currentSnap.label.replaceAll('-', ' / ') }}</span>
        </div>

        <div class="date-right tabular">
          <span>有效样本: <strong>{{ currentSnap.sampleCount }}</strong> 只</span>
          <span class="sep">·</span>
          <span>更新: {{ currentSnap.updatedAt }}</span>
        </div>
      </section>

      <p class="disclaimer-line">
        口径声明：数据来源：校验行情缓存 &amp; 公开行情接口 · 仅供观察与学习，不构成投资建议 · 样本池：沪深京剔除 ST/*ST、退市整理及 0 成交停牌股
      </p>

      <!-- 情绪温度、市场宽度与涨跌停梯队 -->
      <section class="hig-card sentiment-section">
        <div class="section-head">
          <div>
            <h2 class="section-title">市场温度与微观结构</h2>
            <p class="section-desc">情绪周期跃迁、全市场涨跌宽度与连板梯队分布</p>
          </div>
          <div class="trajectory-pill tabular">
            <span class="muted">{{ currentSnap.prevDay.date }}</span>
            <span>{{ currentSnap.prevDay.regime }}</span>
            <strong>{{ currentSnap.prevDay.temp }}</strong>
            <span class="arrow">→</span>
            <span class="muted">{{ currentSnap.currDay.date }}</span>
            <span :class="currentSnap.currDay.tone === 'cold' ? 'text-down' : 'text-up'">
              {{ currentSnap.currDay.regime }}
            </span>
            <strong :class="currentSnap.currDay.tone === 'cold' ? 'text-down' : 'text-up'">
              {{ currentSnap.currDay.temp }}
            </strong>
          </div>
        </div>

        <div class="kpi-grid-4">
          <div class="kpi-tile">
            <div class="kpi-label">市场温度</div>
            <div class="kpi-main tabular" :class="currentSnap.currDay.tone === 'cold' ? 'text-down' : 'text-up'">
              {{ currentSnap.currDay.temp }}
              <span class="kpi-sub-tag">{{ currentSnap.currDay.regime }}</span>
            </div>
            <div class="kpi-foot tabular">较前日 {{ currentSnap.prevDay.temp }}</div>
          </div>

          <div class="kpi-tile">
            <div class="kpi-label">涨跌结构（涨 / 平 / 跌）</div>
            <div class="kpi-main tabular breadth-line">
              <span class="text-up">{{ currentSnap.up }}</span>
              <span class="muted">/</span>
              <span>{{ currentSnap.flat }}</span>
              <span class="muted">/</span>
              <span class="text-down">{{ currentSnap.down }}</span>
            </div>
            <div class="kpi-foot tabular">上涨占比 {{ currentSnap.upRatio }}</div>
          </div>

          <div class="kpi-tile">
            <div class="kpi-label">有效成交额</div>
            <div class="kpi-main tabular">{{ currentSnap.turnover }}</div>
            <div class="kpi-foot tabular">成交占比 {{ currentSnap.turnoverRatio }}</div>
          </div>

          <div class="kpi-tile">
            <div class="kpi-label">仓位建议上限</div>
            <div class="kpi-main tabular text-down">{{ currentSnap.maxPosition }}</div>
            <div class="kpi-foot">低仓位分散观察，等待放量确认</div>
          </div>
        </div>

        <div class="advice-strip">
          <span class="advice-tag">仓位风控建议</span>
          <span>{{ currentSnap.advice }}</span>
        </div>

        <div class="micro-grid">
          <div class="sub-panel">
            <div class="sub-panel-title">涨跌停与连板指标（非 ST）</div>
            <div class="metrics-mini-grid tabular">
              <div class="mini-kv"><span>涨 / 跌停</span><strong>{{ currentSnap.limitStats.up }} / {{ currentSnap.limitStats.down }}</strong></div>
              <div class="mini-kv"><span>一字涨 / 跌</span><strong>{{ currentSnap.limitStats.oneWordUp }} / {{ currentSnap.limitStats.oneWordDown }}</strong></div>
              <div class="mini-kv"><span>封板率 / 炸板</span><strong>{{ currentSnap.limitStats.sealRate }} · 炸{{ currentSnap.limitStats.broken }}</strong></div>
              <div class="mini-kv"><span>最高连板</span><strong>{{ currentSnap.limitStats.maxStreak }}</strong></div>
              <div class="mini-kv"><span>昨停今表现</span><strong class="text-up">{{ currentSnap.limitStats.prevLimitPerf }}</strong></div>
              <div class="mini-kv"><span>连板晋级率</span><strong>{{ currentSnap.limitStats.promoRate }}</strong></div>
            </div>
          </div>

          <div class="sub-panel">
            <div class="sub-panel-title">连板梯队分布（尽量接近同花顺口径）</div>
            <div class="ladder-list">
              <div v-for="row in currentSnap.ladder" :key="row.tier" class="ladder-row">
                <span class="tier-badge tabular">{{ row.tier }}</span>
                <span class="tier-count tabular">{{ row.count }}</span>
                <span class="tier-stocks">{{ row.stocks }}</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- 策略决策信号流 -->
      <section class="hig-card">
        <div class="section-head">
          <div>
            <div class="title-with-pill">
              <h2 class="section-title">策略决策信号流</h2>
              <span class="count-pill tabular">{{ filteredCandidates.length }} 条候选</span>
              <span class="subtle-pill">8 只多策略共振</span>
            </div>
            <p class="section-desc">
              多策略共振与量价结构筛选 · 含上方套牢筹码测算与止损（-6%）/ 止盈（+12%）风控锚点
            </p>
          </div>

          <button
            type="button"
            class="ghost-btn"
            @click="showMethodologyNote = !showMethodologyNote"
          >
            {{ showMethodologyNote ? '收起选股说明' : '选股与分散说明' }}
          </button>
        </div>

        <div v-if="showMethodologyNote" class="methodology-box">
          <div><strong>筛选逻辑：</strong>基于均线多头、放量突破、趋势回踩、资金活跃四维因子交叉提取共振标的，结合上方套牢筹码评估阻力。</div>
          <div><strong>分散风控：</strong>短线与趋势信号均存在分歧风险，建议分散小仓位并严格遵守市场温度仓位上限与止损纪律。</div>
        </div>

        <div class="filter-bar">
          <button
            v-for="f in filters"
            :key="f"
            type="button"
            class="filter-pill"
            :class="{ 'is-active': activeFilter === f }"
            @click="activeFilter = f"
          >
            {{ f }}
          </button>
        </div>

        <div class="table-scroll">
          <table class="hig-table">
            <thead>
              <tr>
                <th>标的 / 代码</th>
                <th>命中策略与评分</th>
                <th class="num-col">现价 / 涨跌</th>
                <th class="num-col">换手率</th>
                <th>上方套牢筹码</th>
                <th>风控锚点</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in filteredCandidates" :key="item.code">
                <td>
                  <div class="stock-cell">
                    <span class="stock-name">{{ item.name }}</span>
                    <span class="stock-code tabular">{{ item.code }}</span>
                  </div>
                </td>
                <td>
                  <div class="strategy-main">
                    <span class="strategy-tag">{{ item.tag }}</span>
                    <span class="score-badge tabular">{{ item.score }}分</span>
                  </div>
                  <div class="strategy-sub tabular">{{ item.detail }}</div>
                </td>
                <td class="num-col tabular">
                  <div class="price-strong" :class="item.isUp ? 'text-up' : 'text-down'">{{ item.price }}</div>
                  <div class="pct-sub" :class="item.isUp ? 'text-up' : 'text-down'">{{ item.pct }}</div>
                </td>
                <td class="num-col tabular">{{ item.turnover }}</td>
                <td>
                  <span class="chip-soft">{{ item.overhang }}</span>
                </td>
                <td class="tabular">
                  <div class="anchor-line">
                    <span class="anchor-stop">损 {{ item.stop }}</span>
                    <span class="anchor-sep">/</span>
                    <span class="anchor-target">盈 {{ item.target }}</span>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- 观澜量化 · 投资账簿 -->
      <section class="hig-card">
        <div class="section-head">
          <div>
            <div class="title-with-pill">
              <h2 class="section-title">观澜量化 · 投资账簿</h2>
              <span class="status-pill">试运行至 2026-12-31 · 无人干预</span>
            </div>
            <p class="section-desc tabular">
              初始 ¥100,000 · 买卖双向万五佣金（不足 1 万元按 1 万元计，单边最低 5 元）· 严格 T+1 闭环
            </p>
          </div>

          <div class="action-group">
            <button type="button" class="ghost-btn" @click="exportLedgerJson">导出账簿 JSON</button>
          </div>
        </div>

        <div class="kpi-grid-4 ledger-kpis">
          <div class="kpi-tile">
            <div class="kpi-label">总资产净值</div>
            <div class="kpi-main tabular">¥100,000.07</div>
            <div class="kpi-foot tabular">净盈亏（已扣双边费）<span class="text-up">+0.07 (+0.00%)</span></div>
          </div>

          <div class="kpi-tile">
            <div class="kpi-label">持仓市值 / 仓位</div>
            <div class="kpi-main tabular">¥45,564.07</div>
            <div class="kpi-foot tabular">当前仓位占用 45.6%</div>
          </div>

          <div class="kpi-tile">
            <div class="kpi-label">可用现金</div>
            <div class="kpi-main tabular">¥54,436.00</div>
            <div class="kpi-foot tabular">累计交易费 ¥30.00（买 ¥30 / 卖 ¥0）</div>
          </div>

          <div class="kpi-tile">
            <div class="kpi-label">平仓胜负统计</div>
            <div class="kpi-main tabular">0 盈 / 0 亏</div>
            <div class="kpi-foot tabular">当前持仓 6 / 6 标的</div>
          </div>
        </div>

        <div class="ledger-toolbar">
          <div class="segmented">
            <button
              type="button"
              class="seg-btn"
              :class="{ 'is-active': activeLedgerTab === 'positions' }"
              @click="activeLedgerTab = 'positions'"
            >
              当前持仓 ({{ positions.length }} / 6)
            </button>
            <button
              type="button"
              class="seg-btn"
              :class="{ 'is-active': activeLedgerTab === 'orders' }"
              @click="activeLedgerTab = 'orders'"
            >
              全自动交易流水 (6)
            </button>
          </div>
          <span class="muted tabular">净值快照：2 个记录点</span>
        </div>

        <div v-if="activeLedgerTab === 'positions'" class="table-scroll">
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
                  <div>{{ pos.qty }}</div>
                  <div class="cell-sub">{{ pos.sellable }}</div>
                </td>
                <td class="num-col tabular">
                  <div class="cell-sub">成本 {{ pos.cost }}</div>
                  <div class="price-strong">{{ pos.price }}</div>
                </td>
                <td class="tabular">
                  <span class="anchor-stop">损 {{ pos.stop }}</span>
                  <span class="anchor-sep"> / </span>
                  <span class="anchor-target">盈 {{ pos.target }}</span>
                </td>
                <td class="num-col tabular">
                  <div>{{ pos.pnl }}</div>
                  <div class="cell-sub">{{ pos.pnlPct }}</div>
                </td>
                <td>
                  <div>{{ pos.strategy }}</div>
                  <div class="cell-sub tabular">{{ pos.time }}</div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-else class="empty-panel">
          已执行 6 笔自动开仓指令（2026-12-14 15:52:57），当前无未平仓异常与撤单记录。
        </div>
      </section>

      <footer class="hig-footer tabular">
        <div>数据来源：校验行情缓存 &amp; 公开行情接口 · 仅供观察与学习，不构成投资建议</div>
        <div>统计范围：沪深京剔除 ST/*ST、退市整理及 0 成交停牌股 · 双向万五佣金（最低 5 元）</div>
      </footer>
    </div>
  </div>
</template>

<style scoped>
.hig-app {
  min-height: 100vh;
  background:
    radial-gradient(900px 420px at 50% -120px, rgba(79, 140, 255, 0.11), transparent 70%),
    #07090e;
  color: #f3f5f8;
  font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
  -webkit-font-smoothing: antialiased;
}

.hig-container {
  max-width: 1320px;
  margin: 0 auto;
  padding: 20px 24px 56px;
}

.tabular {
  font-variant-numeric: tabular-nums;
}

.hig-header {
  position: sticky;
  top: 12px;
  z-index: 20;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 18px;
  border-radius: 18px;
  background: rgba(14, 18, 28, 0.78);
  backdrop-filter: blur(20px) saturate(150%);
  -webkit-backdrop-filter: blur(20px) saturate(150%);
  border: 1px solid rgba(255, 255, 255, 0.09);
  box-shadow: 0 14px 36px rgba(0, 0, 0, 0.42);
  margin-bottom: 14px;
}

.brand-group {
  display: flex;
  align-items: center;
  gap: 12px;
}

.brand-mark {
  width: 38px;
  height: 38px;
  border-radius: 12px;
  display: grid;
  place-items: center;
  font-weight: 700;
  font-size: 16px;
  color: #dce8ff;
  background: linear-gradient(145deg, rgba(79, 140, 255, 0.28), rgba(79, 140, 255, 0.08));
  border: 1px solid rgba(79, 140, 255, 0.35);
}

.brand-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.brand-title {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
  letter-spacing: -0.015em;
}

.brand-sub {
  margin: 2px 0 0;
  font-size: 12px;
  color: #8c95a8;
}

.status-pill {
  font-size: 11.5px;
  color: #9aa4b8;
  padding: 2px 8px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.05);
  border: 1px solid rgba(255, 255, 255, 0.08);
}

.index-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.index-chip {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 12px;
  border-radius: 11px;
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.07);
  font-size: 12.5px;
}

.idx-name {
  color: #9aa4b8;
}

.idx-val,
.idx-chg,
.idx-pct {
  color: #e6ebf5;
  font-weight: 500;
}

.quiet-notice {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 14px;
  margin-bottom: 14px;
  border-radius: 12px;
  font-size: 12px;
  color: #c9b584;
  background: rgba(245, 185, 66, 0.07);
  border: 1px solid rgba(245, 185, 66, 0.18);
}

.notice-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #e5b54b;
  flex-shrink: 0;
}

.hig-card {
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.024) 0%, rgba(255, 255, 255, 0.008) 100%), #101520;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 20px;
  padding: 20px 22px;
  margin-bottom: 16px;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.34);
}

.date-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 13px 18px;
  margin-bottom: 10px;
}

.date-left {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.capsule-label {
  font-size: 12px;
  color: #8c95a8;
}

.date-switch {
  display: inline-flex;
  gap: 6px;
}

.date-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 11px;
  border-radius: 999px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  background: rgba(255, 255, 255, 0.03);
  color: #a3acc0;
  font-size: 12.5px;
  cursor: pointer;
  transition: all 0.16s ease;
}

.date-btn.is-active {
  background: rgba(79, 140, 255, 0.16);
  border-color: rgba(79, 140, 255, 0.45);
  color: #eff5ff;
  font-weight: 500;
}

.mini-badge {
  font-size: 10.5px;
  padding: 1px 6px;
  border-radius: 999px;
  background: rgba(79, 140, 255, 0.25);
  color: #b7d0ff;
}

.active-date-readout {
  font-size: 14px;
  font-weight: 600;
  color: #f3f5f8;
  margin-left: 4px;
}

.date-right {
  font-size: 12px;
  color: #8c95a8;
  display: flex;
  align-items: center;
  gap: 8px;
}

.date-right strong {
  color: #e6ebf5;
  font-weight: 600;
}

.disclaimer-line {
  margin: 0 4px 16px;
  font-size: 11.5px;
  color: #6b7385;
  line-height: 1.5;
}

.section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}

.title-with-pill {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.section-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  letter-spacing: -0.015em;
}

.section-desc {
  margin: 4px 0 0;
  font-size: 12.5px;
  color: #8c95a8;
}

.count-pill,
.subtle-pill {
  font-size: 11.5px;
  padding: 2px 9px;
  border-radius: 999px;
}

.count-pill {
  background: rgba(79, 140, 255, 0.14);
  color: #9ec0ff;
  border: 1px solid rgba(79, 140, 255, 0.28);
}

.subtle-pill {
  background: rgba(255, 255, 255, 0.04);
  color: #9aa4b8;
  border: 1px solid rgba(255, 255, 255, 0.08);
}

.trajectory-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: 999px;
  font-size: 12px;
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.08);
}

.kpi-grid-4 {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.kpi-tile {
  background: rgba(255, 255, 255, 0.022);
  border: 1px solid rgba(255, 255, 255, 0.065);
  border-radius: 15px;
  padding: 14px 16px;
}

.kpi-label {
  font-size: 12px;
  color: #8c95a8;
  margin-bottom: 8px;
}

.kpi-main {
  font-size: 21px;
  font-weight: 650;
  letter-spacing: -0.02em;
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.breadth-line {
  font-size: 18px;
  gap: 5px;
}

.kpi-sub-tag {
  font-size: 12.5px;
  font-weight: 500;
}

.kpi-foot {
  margin-top: 7px;
  font-size: 11.5px;
  color: #798296;
}

.advice-strip {
  margin-top: 12px;
  padding: 10px 14px;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.025);
  border: 1px solid rgba(255, 255, 255, 0.06);
  font-size: 12.5px;
  color: #cbd2e0;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.advice-tag {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 6px;
  background: rgba(46, 204, 138, 0.14);
  color: #5be0a8;
}

.micro-grid {
  margin-top: 12px;
  display: grid;
  grid-template-columns: 1.25fr 1fr;
  gap: 12px;
}

.sub-panel {
  background: rgba(255, 255, 255, 0.018);
  border: 1px solid rgba(255, 255, 255, 0.06);
  border-radius: 15px;
  padding: 14px 16px;
}

.sub-panel-title {
  font-size: 12.5px;
  font-weight: 600;
  color: #d6dce8;
  margin-bottom: 10px;
}

.metrics-mini-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.mini-kv {
  padding: 8px 10px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.02);
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.mini-kv span {
  font-size: 11px;
  color: #7f889c;
}

.mini-kv strong {
  font-size: 13px;
  font-weight: 600;
  color: #eef2f8;
}

.ladder-list {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.ladder-row {
  display: grid;
  grid-template-columns: 58px 56px 1fr;
  align-items: center;
  gap: 10px;
  padding: 7px 10px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.02);
  font-size: 12.5px;
}

.tier-badge {
  font-weight: 600;
  color: #9ec0ff;
}

.tier-count {
  color: #d6dce8;
}

.tier-stocks {
  color: #9aa4b8;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 14px;
}

.filter-pill {
  padding: 6px 13px;
  border-radius: 999px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  background: rgba(255, 255, 255, 0.025);
  color: #9aa4b8;
  font-size: 12.5px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.filter-pill:hover {
  color: #f3f5f8;
  border-color: rgba(255, 255, 255, 0.16);
}

.filter-pill.is-active {
  background: rgba(79, 140, 255, 0.16);
  border-color: rgba(79, 140, 255, 0.45);
  color: #eef5ff;
  font-weight: 500;
}

.ghost-btn {
  padding: 6px 12px;
  border-radius: 10px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  background: rgba(255, 255, 255, 0.03);
  color: #c8d0e0;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.ghost-btn:hover {
  background: rgba(255, 255, 255, 0.07);
  color: #ffffff;
}

.methodology-box {
  margin-bottom: 14px;
  padding: 12px 14px;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.025);
  border: 1px solid rgba(255, 255, 255, 0.07);
  font-size: 12px;
  color: #a4adc0;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.table-scroll {
  width: 100%;
  overflow-x: auto;
}

.hig-table {
  width: 100%;
  border-collapse: collapse;
  min-width: 760px;
}

.hig-table th {
  font-size: 11.5px;
  font-weight: 500;
  color: #7d8699;
  text-align: left;
  padding: 10px 12px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
  white-space: nowrap;
}

.hig-table td {
  padding: 12px 12px;
  font-size: 13px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.045);
  vertical-align: middle;
}

.hig-table tbody tr:hover {
  background: rgba(255, 255, 255, 0.025);
}

.num-col {
  text-align: right !important;
}

.stock-cell {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.stock-name {
  font-weight: 600;
  color: #f3f5f8;
}

.stock-code {
  font-size: 11.5px;
  color: #7d8699;
}

.strategy-main {
  display: flex;
  align-items: center;
  gap: 8px;
}

.strategy-tag {
  font-size: 12.5px;
  color: #dce2ee;
}

.score-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 1px 7px;
  border-radius: 999px;
  background: rgba(79, 140, 255, 0.14);
  color: #9ec0ff;
}

.strategy-sub,
.cell-sub {
  font-size: 11.5px;
  color: #7d8699;
  margin-top: 2px;
}

.price-strong {
  font-weight: 600;
}

.pct-sub {
  font-size: 11.5px;
  margin-top: 2px;
}

.chip-soft {
  display: inline-block;
  padding: 3px 9px;
  border-radius: 8px;
  font-size: 11.5px;
  color: #b8c0d2;
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.07);
}

.anchor-line {
  white-space: nowrap;
  font-size: 12px;
}

.anchor-stop {
  color: #4cd498;
}

.anchor-target {
  color: #ff6b78;
}

.anchor-sep {
  color: #677084;
  margin: 0 3px;
}

.ledger-kpis {
  margin-bottom: 14px;
}

.ledger-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.segmented {
  display: inline-flex;
  padding: 3px;
  border-radius: 11px;
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.07);
}

.seg-btn {
  padding: 6px 13px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: #9aa4b8;
  font-size: 12.5px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.seg-btn.is-active {
  background: rgba(255, 255, 255, 0.1);
  color: #ffffff;
  font-weight: 500;
}

.empty-panel {
  padding: 24px 16px;
  text-align: center;
  font-size: 12.5px;
  color: #8c95a8;
  border-radius: 14px;
  background: rgba(255, 255, 255, 0.02);
  border: 1px dashed rgba(255, 255, 255, 0.09);
}

.hig-footer {
  margin-top: 8px;
  padding: 0 4px;
  font-size: 11.5px;
  color: #677084;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px;
}

.text-up {
  color: #ff6b78 !important;
}

.text-down {
  color: #4cd498 !important;
}

.muted {
  color: #7d8699;
}

.sep {
  color: #545c6e;
}

@media (max-width: 1024px) {
  .kpi-grid-4 {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .micro-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 640px) {
  .hig-container {
    padding: 12px 12px 40px;
  }
  .hig-card {
    padding: 15px 14px;
    border-radius: 16px;
  }
  .kpi-grid-4 {
    grid-template-columns: 1fr;
  }
  .metrics-mini-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>iBot 每日盘前预测与复盘看板</title>
  <script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
  <style>
    :root {
      --bg: #0b1120;
      --card: #131c31;
      --card-hover: #192540;
      --border: #24324d;
      --text: #f1f5f9;
      --muted: #94a3b8;
      --up: #f87171;
      --up-bg: rgba(248, 113, 113, 0.14);
      --down: #4ade80;
      --down-bg: rgba(74, 222, 128, 0.14);
      --accent: #38bdf8;
      --accent-bg: rgba(56, 189, 248, 0.14);
      --warn: #fbbf24;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Microsoft YaHei", sans-serif;
      background: var(--bg);
      color: var(--text);
      padding: 16px;
      line-height: 1.5;
    }
    .container { max-width: 1020px; margin: 0 auto; }
    .topbar {
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 12px;
      margin-bottom: 16px;
    }
    .title-wrap h1 { margin: 0; font-size: 21px; letter-spacing: 0.3px; }
    .title-wrap .sub { font-size: 12px; color: var(--muted); margin-top: 2px; }
    .actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .pill {
      background: var(--accent-bg);
      border: 1px solid rgba(56, 189, 248, 0.35);
      color: var(--accent);
      padding: 5px 12px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 500;
    }
    .btn {
      background: var(--card);
      border: 1px solid var(--border);
      color: var(--text);
      padding: 5px 12px;
      border-radius: 8px;
      font-size: 12px;
      cursor: pointer;
      transition: all 0.15s;
    }
    .btn:hover { background: var(--card-hover); border-color: #364b73; }
    .btn.active {
      background: var(--accent-bg);
      border-color: var(--accent);
      color: var(--accent);
      font-weight: 600;
    }
    .date-picker-wrap {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 3px 10px;
      font-size: 12px;
      color: var(--muted);
      transition: all 0.15s;
    }
    .date-picker-wrap.active {
      background: var(--accent-bg);
      border-color: var(--accent);
      color: var(--accent);
      font-weight: 600;
    }
    .date-picker-wrap input[type="date"] {
      background: transparent;
      border: none;
      color: inherit;
      font-family: inherit;
      font-size: 12px;
      font-weight: 600;
      outline: none;
      cursor: pointer;
      color-scheme: dark;
    }
    .stats-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 12px;
      margin-bottom: 16px;
    }
    .stat-card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 12px 14px;
    }
    .stat-label { font-size: 12px; color: var(--muted); }
    .stat-val { font-size: 20px; font-weight: 700; margin-top: 4px; }
    .stat-sub { font-size: 11px; color: var(--muted); margin-top: 2px; }
    .card {
      background: var(--card);
      border-radius: 12px;
      padding: 16px;
      margin-bottom: 16px;
      border: 1px solid var(--border);
    }
    .card-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
      margin-bottom: 12px;
    }
    .card-head h2 { margin: 0; font-size: 17px; display: flex; align-items: center; gap: 6px; }
    .tools { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
    input.search {
      background: var(--bg);
      border: 1px solid var(--border);
      color: var(--text);
      padding: 5px 10px;
      border-radius: 8px;
      font-size: 13px;
      width: 170px;
      outline: none;
    }
    input.search:focus { border-color: var(--accent); }
    .table-wrap { overflow-x: auto; max-height: 520px; overflow-y: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    thead th {
      position: sticky;
      top: 0;
      background: #162138;
      color: var(--muted);
      font-weight: 500;
      padding: 9px 8px;
      text-align: left;
      border-bottom: 1px solid var(--border);
      z-index: 1;
    }
    tbody tr.data-row { cursor: pointer; transition: background 0.15s; }
    tbody tr.data-row:hover { background: var(--card-hover); }
    td { padding: 9px 8px; border-bottom: 1px solid rgba(36, 50, 77, 0.65); white-space: nowrap; }

    .stock-link {
      color: var(--accent);
      text-decoration: none;
      cursor: pointer;
      border-bottom: 1px dashed rgba(56, 189, 248, 0.45);
      padding-bottom: 1px;
      transition: color 0.15s, border-color 0.15s;
    }
    .stock-link:hover {
      color: #7dd3fc;
      border-bottom-color: #7dd3fc;
    }

    .tag {
      display: inline-block;
      padding: 2px 7px;
      border-radius: 6px;
      font-size: 11px;
      font-weight: 600;
    }
    .tag-up { color: var(--up); background: var(--up-bg); }
    .tag-down { color: var(--down); background: var(--down-bg); }
    .tag-neutral { color: var(--muted); background: rgba(148, 163, 184, 0.14); }
    .up { color: var(--up); font-weight: 600; }
    .down { color: var(--down); font-weight: 600; }
    tr.detail-row td {
      white-space: normal;
      background: #0e1629;
      padding: 12px 14px;
      color: #cbd5e1;
      font-size: 13px;
      line-height: 1.65;
    }
    .hidden { display: none !important; }
    .md-box { font-size: 13.5px; line-height: 1.65; color: #cbd5e1; }
    .md-box h1, .md-box h2, .md-box h3 { font-size: 15px; color: var(--text); margin: 12px 0 6px; }
    .notice {
      padding: 12px;
      border-radius: 8px;
      background: rgba(251, 191, 36, 0.08);
      border: 1px solid rgba(251, 191, 36, 0.25);
      color: var(--warn);
      font-size: 13px;
    }
    .footer {
      text-align: center;
      font-size: 12px;
      color: var(--muted);
      margin: 24px 0 12px;
      padding: 14px 16px;
      border-top: 1px solid var(--border);
      line-height: 1.7;
    }
    .footer strong { color: #cbd5e1; }

    .modal-mask {
      position: fixed;
      inset: 0;
      background: rgba(2, 6, 23, 0.78);
      backdrop-filter: blur(4px);
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 14px;
      z-index: 999;
    }
    .modal-box {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      width: 100%;
      max-width: 660px;
      padding: 16px;
      box-shadow: 0 20px 45px rgba(0, 0, 0, 0.55);
    }
    .modal-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      margin-bottom: 12px;
    }
    .modal-title { font-size: 18px; font-weight: 700; display: flex; align-items: center; gap: 8px; }
    .modal-close {
      background: transparent;
      border: 1px solid var(--border);
      color: var(--muted);
      border-radius: 8px;
      width: 30px;
      height: 30px;
      font-size: 16px;
      cursor: pointer;
    }
    .modal-close:hover { color: var(--text); background: var(--card-hover); }
    .tabs {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      margin-bottom: 12px;
    }
    .quote-bar {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(105px, 1fr));
      gap: 8px;
      background: #0e1629;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 10px 12px;
      margin-bottom: 12px;
      font-size: 12px;
    }
    .quote-item span { display: block; color: var(--muted); font-size: 11px; }
    .quote-item strong { font-size: 14px; }
    .chart-box {
      background: #ffffff;
      border-radius: 10px;
      padding: 8px;
      text-align: center;
      min-height: 260px;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
    }
    .chart-box img {
      max-width: 100%;
      height: auto;
      display: block;
    }
    .modal-foot {
      margin-top: 12px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 8px;
      font-size: 12px;
      color: var(--muted);
    }
    .ext-links a {
      color: var(--accent);
      text-decoration: none;
      margin-left: 10px;
    }
    .ext-links a:hover { text-decoration: underline; }
  </style>
</head>
<body>
<div class="container">
  <div class="topbar">
    <div class="title-wrap">
      <h1>iBot 盘前预测 & 收盘复盘</h1>
      <div class="sub" id="last-updated">正在同步仓库最新数据...</div>
    </div>
    <div class="actions">
      <span class="pill" id="status-badge">同步中...</span>
      <button class="btn" onclick="loadDashboard()">↻ 刷新</button>
    </div>
  </div>

  <div class="stats-grid">
    <div class="stat-card">
      <div class="stat-label">当期早盘推荐</div>
      <div class="stat-val" id="stat-pred-count">--</div>
      <div class="stat-sub" id="stat-pred-date">日期：--</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">LLM 精选 / 量化补齐</div>
      <div class="stat-val" id="stat-llm-ratio">--</div>
      <div class="stat-sub" id="stat-model">模型：--</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">最近收盘复盘胜率</div>
      <div class="stat-val" id="stat-winrate">--</div>
      <div class="stat-sub" id="stat-rev-date">复盘日期：--</div>
    </div>
  </div>

  <div class="card">
    <div class="card-head">
      <h2>📈 早盘购买推荐池 <span style="font-size:12px;color:var(--muted);font-weight:400;">（点击代码/名称看K线，点击空白处看分析）</span></h2>
      <div class="tools">
        <input class="search" id="pred-search" type="text" placeholder="搜索代码或名称..." oninput="renderPredTable()" />
      </div>
    </div>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>代码</th>
            <th>名称</th>
            <th>参考价</th>
            <th>建议仓位</th>
            <th>信心</th>
            <th>量化分</th>
            <th>来源</th>
          </tr>
        </thead>
        <tbody id="pred-tbody">
          <tr><td colspan="8" style="color:var(--muted);">加载中...</td></tr>
        </tbody>
      </table>
    </div>
  </div>

  <div class="card">
    <div class="card-head">
      <h2 id="review-title">✅ 盘后复盘验证 <span style="font-size:12px;color:var(--muted);font-weight:400;">（点击代码/名称看K线）</span></h2>
      <div class="tools" id="review-tools">
        <label class="date-picker-wrap" id="wrap-date" title="默认显示今日日期，选择过去日期查看当日验证结果">
          <span>📅 日期</span>
          <input type="date" id="rev-date-input" onchange="onDatePickerChange(this.value)" />
        </label>
        <button class="btn" id="btn-t5" onclick="setRevMode('t5')">T+5</button>
        <button class="btn" id="btn-t10" onclick="setRevMode('t10')">T+10</button>
      </div>
    </div>
    <div id="review-fallback" class="hidden"></div>
    <div class="table-wrap" id="review-table-wrap">
      <table>
        <thead>
          <tr>
            <th id="th-rec-date" class="hidden">推荐日期</th>
            <th>代码</th>
            <th>名称</th>
            <th>早盘参考</th>
            <th id="th-close-price">收盘价</th>
            <th id="th-change-pct">实际涨跌</th>
            <th>验证结果</th>
          </tr>
        </thead>
        <tbody id="review-tbody">
          <tr><td colspan="7" style="color:var(--muted);">加载中...</td></tr>
        </tbody>
      </table>
    </div>
  </div>

  <div class="footer">
    <strong>【重要免责声明】</strong><br/>
    本系统仅供学习与研究使用，不构成任何投资建议。「今日上涨推荐池」仅为公开数据与模型给出的候选，不保证当日上涨。股市有风险，投资需谨慎。请独立判断并自行承担一切后果。
  </div>
</div>

<div id="chart-modal" class="modal-mask hidden" onclick="if(event.target===this) closeChartModal()">
  <div class="modal-box">
    <div class="modal-head">
      <div class="modal-title">
        <span id="modal-stock-name">--</span>
        <span class="pill" id="modal-stock-code">--</span>
      </div>
      <button class="modal-close" onclick="closeChartModal()" title="关闭">✕</button>
    </div>

    <div class="tabs" id="chart-tabs">
      <button class="btn" data-type="min" onclick="switchChartTab('min')">实时行情</button>
      <button class="btn active" data-type="daily" onclick="switchChartTab('daily')">日K线行情</button>
      <button class="btn" data-type="weekly" onclick="switchChartTab('weekly')">周K线行情</button>
      <button class="btn" data-type="monthly" onclick="switchChartTab('monthly')">月K线行情</button>
    </div>

    <div id="quote-bar" class="quote-bar">
      <div class="quote-item"><span>当前/最新价</span><strong id="q-now">--</strong></div>
      <div class="quote-item"><span>涨跌幅</span><strong id="q-pct">--</strong></div>
      <div class="quote-item"><span>今开</span><strong id="q-open">--</strong></div>
      <div class="quote-item"><span>最高 / 最低</span><strong id="q-hl">--</strong></div>
      <div class="quote-item"><span>昨收</span><strong id="q-prev">--</strong></div>
    </div>

    <div class="chart-box">
      <img id="chart-img" src="" alt="股票K线行情图" />
    </div>

    <div class="modal-foot">
      <span id="chart-tip">当前显示：日K线行情（默认）</span>
      <div class="ext-links">
        <a id="link-em" href="#" target="_blank" rel="noopener">东方财富详情 ↗</a>
        <a id="link-sina" href="#" target="_blank" rel="noopener">新浪财经 ↗</a>
      </div>
    </div>
  </div>
</div>

<script>
let predItems = [];
let revItems = [];
let defaultRevData = null;
let todayPredDate = '';
let latestRevDate = '';
let revMode = 'default'; // 'default' | 'date' | 't5' | 't10'
let currentStock = { code: '', name: '', pureCode: '', marketPrefix: '' };

function getBeijingDateStr(offsetDays = 0) {
  const now = new Date();
  const utc = now.getTime() + now.getTimezoneOffset() * 60000;
  const bj = new Date(utc + 8 * 3600000 + offsetDays * 86400000);
  const y = bj.getFullYear();
  const m = String(bj.getMonth() + 1).padStart(2, '0');
  const d = String(bj.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

// 往前推 N 个交易日（跳过周六、周日），返回 [基准日, 前1日, ..., 前N日]
function getRecentTradingDates(baseDateStr, count) {
  const dates = [];
  const [y, m, d] = baseDateStr.split('-').map(Number);
  let cur = new Date(Date.UTC(y, m - 1, d));
  while (dates.length <= count) {
    const day = cur.getUTCDay();
    if (day !== 0 && day !== 6) {
      const yy = cur.getUTCFullYear();
      const mm = String(cur.getUTCMonth() + 1).padStart(2, '0');
      const dd = String(cur.getUTCDate()).padStart(2, '0');
      dates.push(`${yy}-${mm}-${dd}`);
    }
    cur = new Date(cur.getTime() - 86400000);
  }
  return dates;
}

function normalizeStockCode(rawCode) {
  const s = String(rawCode || '').trim().toLowerCase();
  if (s.startsWith('sh') || s.startsWith('sz') || s.startsWith('bj')) {
    return { sinaCode: s, pureCode: s.slice(2), prefix: s.slice(0, 2) };
  }
  const pure = s.replace(/\D/g, '').padStart(6, '0');
  let prefix = 'sz';
  if (pure.startsWith('6')) prefix = 'sh';
  else if (pure.startsWith('8') || pure.startsWith('4') || pure.startsWith('92')) prefix = 'bj';
  return { sinaCode: prefix + pure, pureCode: pure, prefix };
}

function findFallbackQuote(sinaCode, pureCode) {
  const matchFn = x => {
    const norm = normalizeStockCode(x.code);
    return norm.sinaCode === sinaCode || norm.pureCode === pureCode;
  };
  const rItem = revItems.find(matchFn);
  const pItem = predItems.find(matchFn);
  const now = rItem?.close_price ?? pItem?.price ?? null;
  const pct = rItem?.change_pct ?? pItem?.change_pct ?? null;
  const prev = rItem?.prev_close ?? pItem?.price ?? rItem?.ref_price ?? null;
  return { now, pct, prev };
}

function applyQuoteDisplay({ now, pct, open, high, low, prev }) {
  const nowNum = parseFloat(now);
  const pctNum = parseFloat(pct);
  const openNum = parseFloat(open);
  const highNum = parseFloat(high);
  const lowNum = parseFloat(low);
  const prevNum = parseFloat(prev);

  const cls = !isNaN(pctNum) ? (pctNum > 0 ? 'up' : (pctNum < 0 ? 'down' : '')) : '';
  const nowEl = document.getElementById('q-now');
  const pctEl = document.getElementById('q-pct');

  nowEl.textContent = !isNaN(nowNum) ? nowNum.toFixed(2) : '--';
  nowEl.className = cls;
  pctEl.textContent = !isNaN(pctNum) ? `${pctNum > 0 ? '+' : ''}${pctNum.toFixed(2)}%` : '--';
  pctEl.className = cls;
  document.getElementById('q-open').textContent = !isNaN(openNum) ? openNum.toFixed(2) : '--';
  document.getElementById('q-hl').textContent = (!isNaN(highNum) && !isNaN(lowNum))
    ? `${highNum.toFixed(2)} / ${lowNum.toFixed(2)}`
    : '--';
  document.getElementById('q-prev').textContent = !isNaN(prevNum) ? prevNum.toFixed(2) : '--';
}

function openChartModal(event, code, name) {
  if (event) event.stopPropagation();
  const info = normalizeStockCode(code);
  currentStock = {
    code: info.sinaCode,
    name: name || code,
    pureCode: info.pureCode,
    marketPrefix: info.prefix
  };

  document.getElementById('modal-stock-name').textContent = currentStock.name;
  document.getElementById('modal-stock-code').textContent = currentStock.code.toUpperCase();

  document.getElementById('link-em').href = `https://quote.eastmoney.com/${info.prefix}${info.pureCode}.html`;
  document.getElementById('link-sina').href = `https://finance.sina.com.cn/realstock/company/${info.sinaCode}/nc.shtml`;

  const fb = findFallbackQuote(info.sinaCode, info.pureCode);
  applyQuoteDisplay({
    now: fb.now,
    pct: fb.pct,
    open: null,
    high: null,
    low: null,
    prev: fb.prev
  });

  document.getElementById('chart-modal').classList.remove('hidden');
  switchChartTab('daily');
}

function closeChartModal() {
  document.getElementById('chart-modal').classList.add('hidden');
}

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') closeChartModal();
});

function switchChartTab(type) {
  document.querySelectorAll('#chart-tabs .btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.type === type);
  });

  const tipMap = {
    min: '当前显示：实时分时行情',
    daily: '当前显示：日K线行情（默认）',
    weekly: '当前显示：周K线行情',
    monthly: '当前显示：月K线行情'
  };
  document.getElementById('chart-tip').textContent = tipMap[type] || '';

  fetchRealtimeQuote(currentStock.code, currentStock.pureCode);

  const imgUrl = `https://image.sinajs.cn/newchart/${type}/n/${currentStock.code}.gif?t=${Date.now()}`;
  document.getElementById('chart-img').src = imgUrl;
}

function fetchRealtimeQuote(sinaCode, pureCode) {
  const oldScript = document.getElementById('qt-jsonp');
  if (oldScript) oldScript.remove();

  const script = document.createElement('script');
  script.id = 'qt-jsonp';
  script.src = `https://qt.gtimg.cn/q=${sinaCode}&_=${Date.now()}`;
  script.onload = () => {
    const raw = window[`v_${sinaCode}`];
    const fb = findFallbackQuote(sinaCode, pureCode || sinaCode.slice(2));
    if (!raw) {
      applyQuoteDisplay({ now: fb.now, pct: fb.pct, prev: fb.prev });
      return;
    }
    const parts = raw.split('~');
    if (parts.length < 35) {
      applyQuoteDisplay({ now: fb.now, pct: fb.pct, prev: fb.prev });
      return;
    }
    applyQuoteDisplay({
      now: !isNaN(parseFloat(parts[3])) ? parseFloat(parts[3]) : fb.now,
      pct: !isNaN(parseFloat(parts[32])) ? parseFloat(parts[32]) : fb.pct,
      open: parseFloat(parts[5]),
      high: parseFloat(parts[33]),
      low: parseFloat(parts[34]),
      prev: !isNaN(parseFloat(parts[4])) ? parseFloat(parts[4]) : fb.prev
    });
  };
  document.body.appendChild(script);
}

// 批量获取行情数据：返回 { [sinaCode]: { todayClose, prevClose } }
// 腾讯行情中 parts[3] 为最新/今收价，parts[4] 为昨收/上个交易日收盘价
function fetchBatchQuoteMap(sinaCodes) {
  return new Promise((resolve) => {
    const uniqueCodes = [...new Set(sinaCodes.filter(Boolean))];
    if (!uniqueCodes.length) {
      resolve({});
      return;
    }
    const oldScript = document.getElementById('qt-batch-jsonp');
    if (oldScript) oldScript.remove();

    const script = document.createElement('script');
    script.id = 'qt-batch-jsonp';
    script.src = `https://qt.gtimg.cn/q=${uniqueCodes.join(',')}&_=${Date.now()}`;
    script.onload = () => {
      const map = {};
      uniqueCodes.forEach(code => {
        const raw = window[`v_${code}`];
        if (raw) {
          const parts = raw.split('~');
          const curPrice = parseFloat(parts[3]);
          const prevClose = parseFloat(parts[4]);
          map[code] = {
            todayClose: (!isNaN(curPrice) && curPrice > 0) ? curPrice : ((!isNaN(prevClose) && prevClose > 0) ? prevClose : null),
            prevClose: (!isNaN(prevClose) && prevClose > 0) ? prevClose : null
          };
        }
      });
      resolve(map);
    };
    script.onerror = () => resolve({});
    document.body.appendChild(script);
  });
}

async function safeFetchJson(url) {
  try {
    const res = await fetch(url, { cache: 'no-store' });
    if (!res.ok) return null;
    const ct = (res.headers.get('content-type') || '').toLowerCase();
    const text = await res.text();
    if (!ct.includes('application/json') && text.trim().startsWith('<')) return null;
    return JSON.parse(text);
  } catch (_) {
    return null;
  }
}

async function safeFetchText(url) {
  try {
    const res = await fetch(url, { cache: 'no-store' });
    if (!res.ok) return null;
    const text = await res.text();
    if (text.trim().toLowerCase().startsWith('<!doctype html')) return null;
    return text;
  } catch (_) {
    return null;
  }
}

// 匹配 stock_daily.py 实际落盘的 archive/YYYY/MM/DD 结构及兼容路径
async function fetchHistoryByDate(dateStr) {
  const ts = `?t=${Date.now()}`;
  const [y, m, d] = dateStr.split('-');
  const candidateUrls = [
    `./stock/verifications/archive/${y}/${m}/${d}/review.json${ts}`,
    `./stock/predictions/archive/${y}/${m}/${d}/today.json${ts}`,
    `./stock/predictions/${dateStr}-today.json${ts}`,
    `./stock/predictions/${dateStr}-bullish.json${ts}`,
    `./stock/verifications/${dateStr}.json${ts}`,
    `./stock/predictions/${dateStr}.json${ts}`
  ];
  for (const url of candidateUrls) {
    const data = await safeFetchJson(url);
    if (data && Array.isArray(data.items) && data.items.length > 0) {
      return {
        date: data.pred_date || data.date || dateStr,
        items: data.items,
        isPredOnly: url.includes('/predictions/')
      };
    }
  }
  return null;
}

function stripDisclaimer(md) {
  if (!md) return '';
  return md.replace(/【重要免责声明】[\s\S]*?请独立判断并自行承担一切后果。\s*/g, '');
}

function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function escapeAttr(str) {
  return String(str ?? '').replace(/'/g, "\\'").replace(/"/g, '&quot;');
}

function renderPredTable() {
  const kw = document.getElementById('pred-search').value.trim().toLowerCase();
  const filtered = predItems.filter(x =>
    !kw || String(x.code).toLowerCase().includes(kw) || String(x.name).toLowerCase().includes(kw)
  );
  const tbody = document.getElementById('pred-tbody');
  if (!filtered.length) {
    tbody.innerHTML = '<tr><td colspan="8" style="color:var(--muted);">暂无匹配股票</td></tr>';
    return;
  }
  tbody.innerHTML = filtered.map((x, idx) => {
    const detailId = `pred-detail-${idx}`;
    const analysisHtml = escapeHtml(x.analysis || '暂无详细分析').replace(/\n/g, '<br/>');
    const cAttr = escapeAttr(x.code);
    const nAttr = escapeAttr(x.name);
    return `
      <tr class="data-row" onclick="document.getElementById('${detailId}').classList.toggle('hidden')">
        <td style="color:var(--muted);">${idx + 1}</td>
        <td><code class="stock-link" onclick="openChartModal(event, '${cAttr}', '${nAttr}')">${escapeHtml(x.code)}</code></td>
        <td><strong class="stock-link" onclick="openChartModal(event, '${cAttr}', '${nAttr}')">${escapeHtml(x.name)}</strong></td>
        <td>${x.price ?? '--'}</td>
        <td><span class="tag tag-neutral">${escapeHtml(x.position || '3%')}</span></td>
        <td>${escapeHtml(x.confidence || '低')}</td>
        <td><strong>${x.q_score ?? 0}</strong></td>
        <td style="color:var(--muted);font-size:12px;">${escapeHtml(x.source || '')}</td>
      </tr>
      <tr id="${detailId}" class="detail-row hidden">
        <td colspan="8">${analysisHtml}</td>
      </tr>
    `;
  }).join('');
}

function updateToolbarActiveState() {
  document.getElementById('wrap-date').classList.toggle('active', revMode === 'date');
  document.getElementById('btn-t5').classList.toggle('active', revMode === 't5');
  document.getElementById('btn-t10').classList.toggle('active', revMode === 't10');

  const isRangeMode = (revMode === 't5' || revMode === 't10');
  document.getElementById('th-rec-date').classList.toggle('hidden', !isRangeMode);
  document.getElementById('th-close-price').textContent = isRangeMode ? '昨收/收盘价' : '收盘价';
  document.getElementById('th-change-pct').textContent = isRangeMode ? '实际涨跌(今收)' : '实际涨跌';
}

// 点击【日期】选择器后：默认展示选定日期当天的验证结果
async function onDatePickerChange(selectedDate) {
  if (!selectedDate) return;
  revMode = 'date';
  updateToolbarActiveState();

  const tbody = document.getElementById('review-tbody');
  const titleEl = document.getElementById('review-title');

  // 若选的是最新已复盘对应的推荐日/复盘日，直接用缓存数据
  if (defaultRevData && (selectedDate === defaultRevData.pred_date || selectedDate === defaultRevData.date)) {
    revItems = defaultRevData.items || [];
    titleEl.innerHTML = `📅 ${selectedDate} 预测验证结果 <span style="font-size:12px;color:var(--muted);font-weight:400;">（点击代码/名称看K线）</span>`;
    renderRevTable();
    return;
  }

  // 若选的是今日日期且今日尚未有复盘记录
  if (selectedDate === todayPredDate && selectedDate !== latestRevDate) {
    revItems = [];
    titleEl.innerHTML = `📅 ${selectedDate} 预测验证结果 <span style="font-size:12px;color:var(--muted);font-weight:400;">（待收盘复盘）</span>`;
    tbody.innerHTML = `<tr><td colspan="7" style="color:var(--warn);">今日（${selectedDate}）收盘复盘数据将在 15:15 后自动生成，请选择历史日期或切换 T+5 / T+10 查看。</td></tr>`;
    return;
  }

  titleEl.innerHTML = `📅 ${selectedDate} 预测验证结果 <span style="font-size:12px;color:var(--muted);font-weight:400;">（加载中...）</span>`;
  tbody.innerHTML = '<tr><td colspan="7" style="color:var(--muted);">正在查询该日归档数据...</td></tr>';

  const hist = await fetchHistoryByDate(selectedDate);
  if (!hist || !hist.items.length) {
    revItems = [];
    titleEl.innerHTML = `📅 ${selectedDate} 预测验证结果`;
    tbody.innerHTML = `<tr><td colspan="7" style="color:var(--muted);">暂无 ${selectedDate} 的归档数据（可能为休市日或尚未归档）。</td></tr>`;
    return;
  }

  if (hist.isPredOnly) {
    const codes = hist.items.map(x => normalizeStockCode(x.code).sinaCode);
    const quoteMap = await fetchBatchQuoteMap(codes);
    revItems = hist.items.map(x => {
      const sCode = normalizeStockCode(x.code).sinaCode;
      const ref = parseFloat(x.price);
      const q = quoteMap[sCode] || {};
      const todayClose = q.todayClose;
      const prevClose = q.prevClose ?? todayClose;
      const pct = (!isNaN(ref) && ref > 0 && todayClose)
        ? Number((((todayClose - ref) / ref) * 100).toFixed(3))
        : null;
      return {
        code: x.code,
        name: x.name,
        ref_price: x.price,
        close_price: prevClose ?? '--',
        change_pct: pct,
        hit: pct !== null ? pct > 0 : false,
        actual: pct !== null ? (pct > 0 ? '上涨' : '未涨') : '待更新'
      };
    });
  } else {
    revItems = hist.items;
  }

  titleEl.innerHTML = `📅 ${selectedDate} 预测验证结果 <span style="font-size:12px;color:var(--muted);font-weight:400;">（点击代码/名称看K线）</span>`;
  renderRevTable();
}

// 切换 T+5 或 T+10：按已有历史归档聚合；“收盘价”以上个交易日收盘价为准，“实际涨跌”以今天收盘价为准
async function setRevMode(mode) {
  revMode = mode;
  updateToolbarActiveState();

  const days = mode === 't5' ? 5 : 10;
  // 以最新复盘日或今日往前推 N 个交易日
  const baseDate = latestRevDate || todayPredDate || getBeijingDateStr(0);
  const dateRange = getRecentTradingDates(baseDate, days);
  const startDate = dateRange[dateRange.length - 1];
  const endDate = dateRange[0];

  const titleEl = document.getElementById('review-title');
  const tbody = document.getElementById('review-tbody');
  titleEl.innerHTML = `📊 ${mode.toUpperCase()} 预测池（${startDate} 至 ${endDate}）<span style="font-size:12px;color:var(--muted);font-weight:400;">（按已有归档加载中...）</span>`;
  tbody.innerHTML = '<tr><td colspan="7" style="color:var(--muted);">正在聚合已有历史归档并同步最新行情...</td></tr>';

  const results = await Promise.all(
    dateRange.map(async (d) => {
      if (defaultRevData && (d === defaultRevData.pred_date || d === defaultRevData.date)) {
        return { date: defaultRevData.pred_date || d, items: defaultRevData.items || [] };
      }
      return await fetchHistoryByDate(d);
    })
  );

  // 按推荐日期去重收集已有归档
  const seenDates = new Set();
  const validDays = [];
  for (const r of results) {
    if (r && Array.isArray(r.items) && r.items.length > 0 && !seenDates.has(r.date)) {
      seenDates.add(r.date);
      validDays.push(r);
    }
  }

  if (!validDays.length) {
    revItems = [];
    titleEl.innerHTML = `📊 ${mode.toUpperCase()} 预测池（${startDate} 至 ${endDate}）`;
    tbody.innerHTML = '<tr><td colspan="7" style="color:var(--muted);">该区间内暂无已有历史预测归档数据。</td></tr>';
    return;
  }

  const merged = [];
  validDays.forEach(dayObj => {
    dayObj.items.forEach(item => {
      merged.push({
        rec_date: dayObj.date,
        code: item.code,
        name: item.name,
        ref_price: item.ref_price ?? item.price ?? null,
        archived_close: item.close_price ?? null
      });
    });
  });

  const allSinaCodes = merged.map(x => normalizeStockCode(x.code).sinaCode);
  const quoteMap = await fetchBatchQuoteMap(allSinaCodes);

  revItems = merged.map(item => {
    const sCode = normalizeStockCode(item.code).sinaCode;
    const refPrice = parseFloat(item.ref_price);
    const q = quoteMap[sCode] || {};

    // “收盘价”以上个交易日收盘价格为准（优先行情昨收 prevClose，回退归档收盘价）
    const prevTradingClose = (!isNaN(q.prevClose) && q.prevClose > 0)
      ? q.prevClose
      : (!isNaN(parseFloat(item.archived_close)) ? parseFloat(item.archived_close) : null);

    // “实际涨跌”以今天收盘价格（todayClose）为准，相对早盘参考价计算
    const todayClose = (!isNaN(q.todayClose) && q.todayClose > 0)
      ? q.todayClose
      : prevTradingClose;

    let pct = null;
    if (!isNaN(refPrice) && refPrice > 0 && todayClose !== null && todayClose > 0) {
      pct = Number((((todayClose - refPrice) / refPrice) * 100).toFixed(3));
    }

    const isHit = pct !== null && pct > 0;
    return {
      rec_date: item.rec_date,
      code: item.code,
      name: item.name,
      ref_price: !isNaN(refPrice) ? refPrice : '--',
      close_price: prevTradingClose !== null ? prevTradingClose : '--',
      change_pct: pct,
      hit: isHit,
      actual: pct === null ? '待更新' : (isHit ? '区间上涨' : '区间未涨')
    };
  });

  const hitCount = revItems.filter(x => x.hit).length;
  const rate = revItems.length ? ((hitCount / revItems.length) * 100).toFixed(1) : '0.0';
  titleEl.innerHTML = `📊 ${mode.toUpperCase()} 预测池（${startDate} 至 ${endDate} · 已有 ${validDays.length} 个交易日共 ${revItems.length} 只 · 胜率 ${rate}%）<span style="font-size:12px;color:var(--muted);font-weight:400;">（点击代码/名称看K线）</span>`;
  renderRevTable();
}

function renderRevTable() {
  const isRangeMode = (revMode === 't5' || revMode === 't10');
  const colSpan = isRangeMode ? 7 : 6;
  const tbody = document.getElementById('review-tbody');

  if (!revItems.length) {
    tbody.innerHTML = `<tr><td colspan="${colSpan}" style="color:var(--muted);">当前条件下无记录</td></tr>`;
    return;
  }

  tbody.innerHTML = revItems.map(x => {
    const chg = x.change_pct;
    const chgText = chg === null || chg === undefined ? '--' : `${chg > 0 ? '+' : ''}${chg}%`;
    const cls = chg > 0 ? 'up' : (chg < 0 ? 'down' : '');
    const badge = x.hit
      ? `<span class="tag tag-up">✓ ${isRangeMode ? '区间上涨' : '命中上涨'}</span>`
      : `<span class="tag tag-down">✗ ${escapeHtml(x.actual || '未涨')}</span>`;
    const cAttr = escapeAttr(x.code);
    const nAttr = escapeAttr(x.name);
    const dateCell = isRangeMode ? `<td style="color:var(--muted);font-size:12px;">${escapeHtml(x.rec_date || '--')}</td>` : '';
    return `
      <tr>
        ${dateCell}
        <td><code class="stock-link" onclick="openChartModal(event, '${cAttr}', '${nAttr}')">${escapeHtml(x.code)}</code></td>
        <td><strong class="stock-link" onclick="openChartModal(event, '${cAttr}', '${nAttr}')">${escapeHtml(x.name)}</strong></td>
        <td>${x.ref_price ?? '--'}</td>
        <td>${x.close_price ?? '--'}</td>
        <td class="${cls}">${chgText}</td>
        <td>${badge}</td>
      </tr>
    `;
  }).join('');
}

async function loadDashboard() {
  const ts = `?t=${Date.now()}`;
  const [pred, rev, revMd] = await Promise.all([
    safeFetchJson(`./stock/predictions/latest/today.json${ts}`),
    safeFetchJson(`./stock/verifications/latest.json${ts}`),
    safeFetchText(`./stock/verifications/latest.md${ts}`)
  ]);

  if (pred) {
    predItems = pred.items || [];
    todayPredDate = pred.date || getBeijingDateStr(0);
    document.getElementById('stat-pred-count').textContent = `${pred.count ?? predItems.length} 只`;
    document.getElementById('stat-pred-date').textContent = `日期：${todayPredDate}`;
    const llmOk = pred.llm_ok ?? 0;
    document.getElementById('stat-llm-ratio').textContent = `${llmOk} / ${predItems.length}`;
    document.getElementById('stat-model').textContent = `模型：${pred.model || '量化初筛'}`;
    document.getElementById('last-updated').textContent = `最近同步：${pred.updated_at || pred.date || '--'} (北京时间)`;
    renderPredTable();
  } else {
    todayPredDate = getBeijingDateStr(0);
    document.getElementById('pred-tbody').innerHTML =
      '<tr><td colspan="8" style="color:var(--muted);">暂未获取到早盘推荐数据</td></tr>';
  }

  // 【日期】默认显示今日日期
  const dateInput = document.getElementById('rev-date-input');
  dateInput.value = todayPredDate;
  dateInput.max = todayPredDate;

  const predDate = pred?.date || '';
  const revDate = rev?.date || '';
  latestRevDate = revDate;
  const isTodayReviewed = Boolean(predDate && revDate && predDate === revDate);

  // 默认展示保持不变
  revMode = 'default';
  updateToolbarActiveState();

  if (rev) {
    defaultRevData = rev;
    revItems = rev.items || [];
    document.getElementById('stat-winrate').textContent = `${rev.winrate ?? 0}% (${rev.correct ?? 0}/${rev.total ?? 0})`;
    document.getElementById('stat-rev-date').textContent = `复盘日期：${revDate}`;
    document.getElementById('review-title').innerHTML = isTodayReviewed
      ? `✅ 今日（${revDate}）早盘推荐收盘验证 <span style="font-size:12px;color:var(--muted);font-weight:400;">（点击代码/名称看K线）</span>`
      : `⏮️ 上一交易日（${revDate}）预测验证结果 <span style="font-size:12px;color:var(--muted);font-weight:400;">（点击代码/名称看K线）</span>`;
    document.getElementById('status-badge').textContent = isTodayReviewed
      ? `今日（${predDate}）盘前+盘后已全部更新`
      : `早盘已出（${predDate}）· 下午 15:15 后更新今日复盘`;
    renderRevTable();
  } else {
    document.getElementById('status-badge').textContent = predDate
      ? `早盘已出（${predDate}）· 待 15:15 收盘复盘`
      : '等待定时任务推送';
    document.getElementById('stat-winrate').textContent = '待收盘';
    document.getElementById('stat-rev-date').textContent = '今日 15:15 自动生成';
    document.getElementById('review-tools').classList.add('hidden');
    document.getElementById('review-table-wrap').classList.add('hidden');
    const fb = document.getElementById('review-fallback');
    fb.classList.remove('hidden');
    fb.innerHTML = revMd
      ? `<div class="notice" style="margin-bottom:10px;">今日（${predDate || '当期'}）结构化复盘将在 15:15 收盘后生成，以下为上期复盘结果：</div><div class="md-box">${marked.parse(stripDisclaimer(revMd))}</div>`
      : '<div class="notice">今日收盘复盘数据将在下午 15:15 定时任务运行后自动展示。</div>';
  }
}

loadDashboard();
</script>
</body>
</html>

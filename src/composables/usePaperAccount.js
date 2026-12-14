import { ref, computed, watch } from 'vue';
import { getBeijingDateStr, getBeijingTimeStr } from '../utils/format';
import { normalizeSymbol, stripExchangePrefix } from '../utils/quoteParser';
import { calcBuyFee, calcSellFee } from '../utils/tradingRules';

const STORAGE_KEY = 'quant_paper_account_v2';
const INITIAL_CASH = 100000;

const DEFAULT_RULES = {
  autoTradeEnabled: true,
  buyAmountPerOrder: 10000,
  maxPositions: 6,
  skipDuplicateSymbol: true,
};

function createDefaultAccount() {
  const today = getBeijingDateStr();
  return {
    initialCash: INITIAL_CASH,
    cash: INITIAL_CASH,
    lastSettlementDate: today,
    rules: { ...DEFAULT_RULES },
    positions: {}, // { [symbol]: { symbol, code, name, shares, availableShares, todayBoughtShares, avgCost, signalId, strategy, signalSource, updatedAt } }
    orders: [], // { id, time, date, side, symbol, code, name, price, shares, amount, fee, mode, signalId, strategy, signalSource }
    processedSignalIds: [], // 已处理过的信号 ID，防止重复自动买入
    equityHistory: [
      { date: today, totalAssets: INITIAL_CASH, cash: INITIAL_CASH },
    ],
  };
}

function settlePositionsByDate(account) {
  const today = getBeijingDateStr();
  if (account.lastSettlementDate !== today) {
    for (const sym of Object.keys(account.positions)) {
      const pos = account.positions[sym];
      pos.availableShares = pos.shares;
      pos.todayBoughtShares = 0;
    }
    account.lastSettlementDate = today;
  }
  return account;
}

function loadAccountFromStorage() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return createDefaultAccount();
    const parsed = JSON.parse(raw);
    const base = createDefaultAccount();
    const merged = {
      ...base,
      ...parsed,
      rules: {
        ...DEFAULT_RULES,
        ...(parsed.rules || {}),
      },
      positions: parsed.positions && typeof parsed.positions === 'object' ? parsed.positions : {},
      orders: Array.isArray(parsed.orders) ? parsed.orders : [],
      processedSignalIds: Array.isArray(parsed.processedSignalIds) ? parsed.processedSignalIds : [],
      equityHistory: Array.isArray(parsed.equityHistory) && parsed.equityHistory.length
        ? parsed.equityHistory
        : base.equityHistory,
    };
    return settlePositionsByDate(merged);
  } catch {
    return createDefaultAccount();
  }
}

export function usePaperAccount() {
  const account = ref(loadAccountFromStorage());

  watch(
    account,
    (val) => {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(val));
      } catch {
        // 忽略存储配额异常
      }
    },
    { deep: true }
  );

  const positionList = computed(() =>
    Object.values(account.value.positions || {}).filter((p) => Number(p.shares) > 0)
  );

  const holdingSymbols = computed(() => positionList.value.map((p) => p.symbol));

  function updateRules(partialRules) {
    const next = {
      ...account.value.rules,
      ...partialRules,
    };
    next.buyAmountPerOrder = Math.max(1000, Number(next.buyAmountPerOrder) || 10000);
    next.maxPositions = Math.min(30, Math.max(1, Number(next.maxPositions) || 6));
    next.autoTradeEnabled = Boolean(next.autoTradeEnabled);
    next.skipDuplicateSymbol = Boolean(next.skipDuplicateSymbol);
    account.value.rules = next;
  }

  function recordEquitySnapshot(quotesMap = {}) {
    settlePositionsByDate(account.value);
    const today = getBeijingDateStr();
    let marketVal = 0;
    for (const pos of positionList.value) {
      const livePrice = Number(quotesMap?.[pos.symbol]?.price) || Number(pos.avgCost) || 0;
      marketVal += livePrice * Number(pos.shares || 0);
    }
    const totalAssets = Number((Number(account.value.cash) + marketVal).toFixed(2));
    const list = account.value.equityHistory;
    const last = list[list.length - 1];
    if (last && last.date === today) {
      last.totalAssets = totalAssets;
      last.cash = Number(account.value.cash);
    } else {
      list.push({
        date: today,
        totalAssets,
        cash: Number(account.value.cash),
      });
      if (list.length > 90) {
        list.shift();
      }
    }
  }

  function executeBuy({
    symbol,
    name = '',
    price,
    shares,
    mode = 'MANUAL',
    signalId = '',
    strategy = '',
    signalSource = '',
  }) {
    settlePositionsByDate(account.value);
    const sym = normalizeSymbol(symbol);
    const code = stripExchangePrefix(sym);
    const px = Number(price);
    const qty = Number(shares);

    if (!/^(sh|sz|bj)\d{6}$/.test(sym)) {
      return { ok: false, message: '股票代码格式无效' };
    }
    if (!Number.isFinite(px) || px <= 0) {
      return { ok: false, message: '成交价格必须大于 0' };
    }
    if (!Number.isInteger(qty) || qty <= 0 || qty % 100 !== 0) {
      return { ok: false, message: '委托数量须为 100 股整数倍' };
    }

    const amount = Number((px * qty).toFixed(2));
    const fee = calcBuyFee(amount);
    const totalCost = Number((amount + fee).toFixed(2));

    if (account.value.cash < totalCost) {
      return {
        ok: false,
        message: `可用资金不足（需 ¥${totalCost.toFixed(2)}，可用 ¥${account.value.cash.toFixed(2)}）`,
      };
    }

    const existing = account.value.positions[sym];
    const currentCount = positionList.value.length;
    if (mode === 'AUTO') {
      if (account.value.rules.skipDuplicateSymbol && existing && existing.shares > 0) {
        return { ok: false, message: `已持有 ${name || code}，跳过重复建仓` };
      }
      if (!existing && currentCount >= account.value.rules.maxPositions) {
        return { ok: false, message: `已达最大同时持仓上限 (${account.value.rules.maxPositions} 只)` };
      }
    }

    account.value.cash = Number((account.value.cash - totalCost).toFixed(2));

    if (existing) {
      const prevShares = Number(existing.shares || 0);
      const prevCostTotal = Number(existing.avgCost || 0) * prevShares;
      const nextShares = prevShares + qty;
      existing.shares = nextShares;
      existing.avgCost = nextShares > 0 ? Number(((prevCostTotal + amount + fee) / nextShares).toFixed(4)) : px;
      existing.todayBoughtShares = Number(existing.todayBoughtShares || 0) + qty;
      existing.name = name || existing.name || code;
      if (signalId) existing.signalId = signalId;
      if (strategy) existing.strategy = strategy;
      if (signalSource) existing.signalSource = signalSource;
      existing.updatedAt = `${getBeijingDateStr()} ${getBeijingTimeStr()}`;
    } else {
      account.value.positions[sym] = {
        symbol: sym,
        code,
        name: name || code,
        shares: qty,
        availableShares: 0, // A股买入当日不可卖，次自然日解锁
        todayBoughtShares: qty,
        avgCost: Number(((amount + fee) / qty).toFixed(4)),
        signalId,
        strategy,
        signalSource: signalSource || (mode === 'AUTO' ? '策略自动信号' : '手动委托'),
        updatedAt: `${getBeijingDateStr()} ${getBeijingTimeStr()}`,
      };
    }

    const order = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      time: `${getBeijingDateStr()} ${getBeijingTimeStr()}`,
      date: getBeijingDateStr(),
      side: 'BUY',
      symbol: sym,
      code,
      name: name || existing?.name || code,
      price: px,
      shares: qty,
      amount,
      fee,
      mode,
      signalId,
      strategy,
      signalSource: signalSource || (mode === 'AUTO' ? '策略自动信号' : '手动委托'),
    };
    account.value.orders.unshift(order);
    recordEquitySnapshot();

    return {
      ok: true,
      message: `${mode === 'AUTO' ? '[自动建仓] ' : ''}买入 ${order.name} ${qty} 股 @ ¥${px.toFixed(2)}（费 ¥${fee.toFixed(2)}）`,
      order,
    };
  }

  function executeSell({ symbol, price, shares }) {
    settlePositionsByDate(account.value);
    const sym = normalizeSymbol(symbol);
    const px = Number(price);
    const qty = Number(shares);
    const pos = account.value.positions[sym];

    if (!pos || pos.shares <= 0) {
      return { ok: false, message: '当前无该标的持仓' };
    }
    if (!Number.isFinite(px) || px <= 0) {
      return { ok: false, message: '卖出价格必须大于 0' };
    }
    if (!Number.isInteger(qty) || qty <= 0 || qty % 100 !== 0) {
      return { ok: false, message: '卖出数量须为 100 股整数倍' };
    }
    if (qty > Number(pos.availableShares || 0)) {
      return {
        ok: false,
        message: `超出 T+1 可卖数量（当前可卖 ${pos.availableShares || 0} 股，总持仓 ${pos.shares} 股）`,
      };
    }

    const amount = Number((px * qty).toFixed(2));
    const fee = calcSellFee(amount);
    const netProceeds = Number((amount - fee).toFixed(2));

    account.value.cash = Number((account.value.cash + netProceeds).toFixed(2));
    pos.shares = Number(pos.shares) - qty;
    pos.availableShares = Number(pos.availableShares) - qty;
    pos.updatedAt = `${getBeijingDateStr()} ${getBeijingTimeStr()}`;

    if (pos.shares <= 0) {
      delete account.value.positions[sym];
    }

    const order = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      time: `${getBeijingDateStr()} ${getBeijingTimeStr()}`,
      date: getBeijingDateStr(),
      side: 'SELL',
      symbol: sym,
      code: pos.code,
      name: pos.name,
      price: px,
      shares: qty,
      amount,
      fee,
      mode: 'MANUAL',
      signalId: pos.signalId || '',
      strategy: pos.strategy || '',
      signalSource: '手动平仓',
    };
    account.value.orders.unshift(order);
    recordEquitySnapshot();

    return {
      ok: true,
      message: `卖出 ${pos.name} ${qty} 股 @ ¥${px.toFixed(2)}（税费 ¥${fee.toFixed(2)}）`,
      order,
    };
  }

  /**
   * 策略信号驱动自动模拟买入：
   * 仅处理尚未出现在 processedSignalIds 中的新信号，按可配置规则执行
   */
  function processAutoSignals(signals = [], quotesMap = {}) {
    settlePositionsByDate(account.value);
    if (!Array.isArray(signals) || signals.length === 0) return [];

    const executedLogs = [];
    const rules = account.value.rules;

    for (const sig of signals) {
      const sym = normalizeSymbol(sig.symbol || sig.code);
      if (!sym) continue;

      const sigId = sig.id || `${sig.generated_at || getBeijingDateStr()}-${sym}`;
      if (account.value.processedSignalIds.includes(sigId)) {
        continue;
      }

      // 标记信号已处理，避免重复扫描触发
      account.value.processedSignalIds.push(sigId);
      if (account.value.processedSignalIds.length > 500) {
        account.value.processedSignalIds.shift();
      }

      if (!rules.autoTradeEnabled) continue;

      const livePrice = Number(quotesMap?.[sym]?.price) || Number(sig.price) || 0;
      if (livePrice <= 0) continue;

      const lots = Math.floor(rules.buyAmountPerOrder / (livePrice * 100));
      const shares = lots * 100;
      if (shares < 100) continue;

      const res = executeBuy({
        symbol: sym,
        name: quotesMap?.[sym]?.name || sig.name,
        price: livePrice,
        shares,
        mode: 'AUTO',
        signalId: sigId,
        strategy: sig.strategy || '量化策略',
        signalSource: `${sig.strategy || '策略信号'} (${sig.generated_at || sigId})`,
      });

      if (res.ok) {
        executedLogs.push(res.message);
      }
    }

    return executedLogs;
  }

  function resetAccount() {
    const fresh = createDefaultAccount();
    fresh.rules = { ...account.value.rules };
    account.value = fresh;
  }

  function exportAccountJson() {
    return JSON.stringify(account.value, null, 2);
  }

  function importAccountJson(jsonText) {
    try {
      const parsed = JSON.parse(jsonText);
      if (!parsed || typeof parsed !== 'object' || typeof parsed.cash !== 'number') {
        return { ok: false, message: '备份文件格式无效' };
      }
      const base = createDefaultAccount();
      account.value = settlePositionsByDate({
        ...base,
        ...parsed,
        rules: { ...DEFAULT_RULES, ...(parsed.rules || {}) },
        positions: parsed.positions && typeof parsed.positions === 'object' ? parsed.positions : {},
        orders: Array.isArray(parsed.orders) ? parsed.orders : [],
        processedSignalIds: Array.isArray(parsed.processedSignalIds) ? parsed.processedSignalIds : [],
        equityHistory: Array.isArray(parsed.equityHistory) && parsed.equityHistory.length
          ? parsed.equityHistory
          : base.equityHistory,
      });
      return { ok: true, message: '模拟账户数据已成功恢复' };
    } catch {
      return { ok: false, message: 'JSON 解析失败，请检查文件内容' };
    }
  }

  return {
    account,
    positionList,
    holdingSymbols,
    updateRules,
    recordEquitySnapshot,
    buyStock: executeBuy,
    sellStock: executeSell,
    processAutoSignals,
    resetAccount,
    exportAccountJson,
    importAccountJson,
  };
}

import { ref, computed } from 'vue';
import { getBeijingDateStr, getBeijingDateTimeStr } from '../utils/format';
import { normalizeSymbol } from '../utils/quoteParser';
import { validateBuyOrder, validateSellOrder } from '../utils/tradingRules';

const STORAGE_KEY = 'quant_paper_account_v1';
const INITIAL_CASH = 100000;

function createDefaultAccount() {
  return {
    version: 1,
    initialCash: INITIAL_CASH,
    cash: INITIAL_CASH,
    positions: {},
    orders: [],
    updated_at: getBeijingDateTimeStr(),
  };
}

/**
 * 模拟实盘账户状态管理（localStorage 持久化）
 * - 支持自然日 T+1 自动解锁（只要当前北京时间日期 > buyDate，即全量解锁可卖）
 * - 支持买入、卖出、重置账户、JSON 导出与导入
 */
export function usePaperAccount() {
  const account = ref(loadAccount());

  function loadAccount() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return createDefaultAccount();
      const parsed = JSON.parse(raw);
      return refreshTPlusOne({
        ...createDefaultAccount(),
        ...parsed,
        positions: parsed.positions || {},
        orders: Array.isArray(parsed.orders) ? parsed.orders : [],
      });
    } catch {
      return createDefaultAccount();
    }
  }

  /**
   * 刷新 T+1 冻结状态：若当前北京时间日期与买入日期不同，解锁全部持仓
   */
  function refreshTPlusOne(stateObj) {
    const today = getBeijingDateStr();
    let changed = false;
    const nextPositions = { ...stateObj.positions };

    for (const sym of Object.keys(nextPositions)) {
      const pos = nextPositions[sym];
      if (pos.buyDate && pos.buyDate !== today && pos.availableShares < pos.shares) {
        nextPositions[sym] = {
          ...pos,
          availableShares: pos.shares,
        };
        changed = true;
      }
    }

    if (changed) {
      const updated = { ...stateObj, positions: nextPositions };
      saveToStorage(updated);
      return updated;
    }
    return stateObj;
  }

  function saveToStorage(stateObj) {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(stateObj));
  }

  function syncAndSave(nextState) {
    nextState.updated_at = getBeijingDateTimeStr();
    account.value = nextState;
    saveToStorage(nextState);
  }

  // 持仓数组列表
  const positionList = computed(() => {
    refreshTPlusOne(account.value);
    return Object.values(account.value.positions || {});
  });

  // 所有持仓代码（供行情轮询使用）
  const holdingSymbols = computed(() => positionList.value.map((p) => p.symbol));

  /**
   * 模拟买入
   */
  function buyStock({ symbol, name, price, shares }) {
    const sym = normalizeSymbol(symbol);
    const p = Number(price);
    const s = Number(shares);

    const check = validateBuyOrder({
      price: p,
      shares: s,
      cash: account.value.cash,
    });
    if (!check.valid) {
      return { ok: false, message: check.message };
    }

    const today = getBeijingDateStr();
    const nowTime = getBeijingDateTimeStr();
    const prevPos = account.value.positions[sym];

    let nextPos;
    if (prevPos) {
      // 同一只股票加仓：合并持仓成本，新增股数今日不可卖（保留原有的 availableShares）
      const prevAvailable = prevPos.buyDate !== today ? prevPos.shares : prevPos.availableShares;
      const totalShares = prevPos.shares + s;
      const totalCost = prevPos.avgCost * prevPos.shares + check.totalCost;
      nextPos = {
        symbol: sym,
        name: name || prevPos.name || sym,
        shares: totalShares,
        availableShares: prevAvailable,
        avgCost: Number((totalCost / totalShares).toFixed(3)),
        buyDate: today,
      };
    } else {
      nextPos = {
        symbol: sym,
        name: name || sym,
        shares: s,
        availableShares: 0, // 当日买入 T+1 冻结
        avgCost: Number((check.totalCost / s).toFixed(3)),
        buyDate: today,
      };
    }

    const orderRecord = {
      id: `ord_${Date.now()}_${Math.floor(Math.random() * 1000)}`,
      time: nowTime,
      side: 'BUY',
      symbol: sym,
      name: nextPos.name,
      price: p,
      shares: s,
      fee: check.fee,
      amount: check.amount,
    };

    const nextState = {
      ...account.value,
      cash: Number((account.value.cash - check.totalCost).toFixed(2)),
      positions: {
        ...account.value.positions,
        [sym]: nextPos,
      },
      orders: [orderRecord, ...account.value.orders].slice(0, 200),
    };

    syncAndSave(nextState);
    return {
      ok: true,
      message: `买入成功：${nextPos.name} ${s}股 @ ¥${p.toFixed(2)}（含佣金 ¥${check.fee.toFixed(2)}）`,
    };
  }

  /**
   * 模拟卖出
   */
  function sellStock({ symbol, price, shares }) {
    const sym = normalizeSymbol(symbol);
    const p = Number(price);
    const s = Number(shares);

    // 卖出前强制执行一次 T+1 日期检查
    account.value = refreshTPlusOne(account.value);
    const pos = account.value.positions[sym];

    const check = validateSellOrder({
      price: p,
      shares: s,
      position: pos,
    });
    if (!check.valid) {
      return { ok: false, message: check.message };
    }

    const nowTime = getBeijingDateTimeStr();
    const remainShares = pos.shares - s;
    const remainAvailable = pos.availableShares - s;
    const nextPositions = { ...account.value.positions };

    if (remainShares <= 0) {
      delete nextPositions[sym];
    } else {
      nextPositions[sym] = {
        ...pos,
        shares: remainShares,
        availableShares: Math.max(0, remainAvailable),
      };
    }

    const orderRecord = {
      id: `ord_${Date.now()}_${Math.floor(Math.random() * 1000)}`,
      time: nowTime,
      side: 'SELL',
      symbol: sym,
      name: pos.name,
      price: p,
      shares: s,
      fee: check.fee,
      amount: check.amount,
    };

    const nextState = {
      ...account.value,
      cash: Number((account.value.cash + check.netProceeds).toFixed(2)),
      positions: nextPositions,
      orders: [orderRecord, ...account.value.orders].slice(0, 200),
    };

    syncAndSave(nextState);
    return {
      ok: true,
      message: `卖出成功：${pos.name} ${s}股 @ ¥${p.toFixed(2)}（扣税费 ¥${check.fee.toFixed(2)}）`,
    };
  }

  /**
   * 重置模拟账户至初始 10 万元
   */
  function resetAccount() {
    const fresh = createDefaultAccount();
    syncAndSave(fresh);
  }

  /**
   * 导出账户 JSON 字符串（防止清理浏览器缓存丢失）
   */
  function exportAccountJson() {
    return JSON.stringify(account.value, null, 2);
  }

  /**
   * 导入账户 JSON 字符串
   */
  function importAccountJson(jsonText) {
    try {
      const parsed = JSON.parse(jsonText);
      if (typeof parsed.cash !== 'number' || typeof parsed.positions !== 'object') {
        throw new Error('JSON 格式不符合账户结构');
      }
      const restored = refreshTPlusOne({
        ...createDefaultAccount(),
        ...parsed,
      });
      syncAndSave(restored);
      return { ok: true, message: '模拟账户数据导入成功' };
    } catch (err) {
      return { ok: false, message: `导入失败：${err.message}` };
    }
  }

  return {
    account,
    positionList,
    holdingSymbols,
    buyStock,
    sellStock,
    resetAccount,
    exportAccountJson,
    importAccountJson,
  };
}

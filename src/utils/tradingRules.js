export const FEE_RATE = 0.0005; // 买卖双向万分之五
export const MIN_FEE_BASE = 10000; // 不足 1 万元按 1 万元计算
export const MIN_SINGLE_FEE = 5.0; // 单边最低 5 元

/**
 * 计算单边交易费用：
 * 万分之五，不足 1 万元按 1 万元计算（单边最低 5 元）
 */
export function calcSingleSideFee(amount) {
  const amt = Number(amount);
  if (!Number.isFinite(amt) || amt <= 0) return 0;
  const effectiveAmt = Math.max(amt, MIN_FEE_BASE);
  return Number((effectiveAmt * FEE_RATE).toFixed(2));
}

export function calcBuyFee(amount) {
  return calcSingleSideFee(amount);
}

export function calcSellFee(amount) {
  return calcSingleSideFee(amount);
}

/**
 * 获取观澜量化当前运行阶段（北京时间）：
 * - 2026-12-31 及之前：试运行阶段（完全无人干预）
 * - 2027-01-01 及之后：正式运行阶段（完全无人干预）
 */
export function getOperationPhase(beijingDateStr) {
  const d = String(beijingDateStr || '').slice(0, 10);
  if (d && d >= '2027-01-01') {
    return {
      code: 'LIVE',
      label: '正式运行阶段',
      dateRange: '2027-01-01 起',
      badgeClass: 'bg-red-500/20 text-red-300 border border-red-500/40',
      desc: '完全无人干预模式 · 策略与温度风控全自动执行',
    };
  }
  return {
    code: 'TRIAL',
    label: '试运行阶段',
    dateRange: '至 2026-12-31',
    badgeClass: 'bg-sky-500/20 text-sky-300 border border-sky-500/40',
    desc: '完全无人干预模式 · 验证策略胜率、盈亏比与费用损耗',
  };
}

/**
 * 根据市场温度计算允许的最大总仓位比例 (0 ~ 1)
 */
export function getTemperaturePositionCap(temperature) {
  const temp = Number(temperature ?? 50);
  if (temp >= 76) return { maxRatio: 0.35, label: '过热降仓 (上限35%)' };
  if (temp >= 56) return { maxRatio: 0.75, label: '主升进攻 (上限75%)' };
  if (temp >= 44) return { maxRatio: 0.50, label: '分歧控仓 (上限50%)' };
  if (temp >= 30) return { maxRatio: 0.45, label: '启动试错 (上限45%)' };
  return { maxRatio: 0.25, label: '冰点低吸 (上限25%)' };
}

/**
 * 价格、涨跌幅、成交额、日期格式化工具
 */

export function formatPrice(val, digits = 2) {
  const num = Number(val);
  if (!Number.isFinite(num)) return '--';
  return num.toFixed(digits);
}

export function formatPct(val) {
  const num = Number(val);
  if (!Number.isFinite(num)) return '--';
  const sign = num > 0 ? '+' : '';
  return `${sign}${num.toFixed(2)}%`;
}

export function formatChange(val) {
  const num = Number(val);
  if (!Number.isFinite(num)) return '--';
  const sign = num > 0 ? '+' : '';
  return `${sign}${num.toFixed(2)}`;
}

/**
 * 格式化成交额（传入单位：元）
 */
export function formatAmount(amountYuan) {
  const num = Number(amountYuan);
  if (!Number.isFinite(num) || num <= 0) return '--';
  if (num >= 1e8) {
    return `${(num / 1e8).toFixed(2)}亿`;
  }
  if (num >= 1e4) {
    return `${(num / 1e4).toFixed(0)}万`;
  }
  return `${num.toFixed(0)}元`;
}

/**
 * 格式化成交量（传入单位：股，转换为手）
 */
export function formatVolumeLots(shares) {
  const lots = Number(shares) / 100;
  if (!Number.isFinite(lots) || lots <= 0) return '--';
  if (lots >= 1e4) {
    return `${(lots / 1e4).toFixed(2)}万手`;
  }
  return `${Math.round(lots)}手`;
}

/**
 * A股涨跌颜色类（红涨绿跌）
 */
export function getPriceColorClass(changeOrPct) {
  const num = Number(changeOrPct);
  if (!Number.isFinite(num) || num === 0) return 'text-slate-300';
  return num > 0 ? 'text-red-500' : 'text-emerald-500';
}

/**
 * 获取当前北京时间日期 YYYY-MM-DD（用于模拟盘 T+1 自然日判断）
 */
export function getBeijingDateStr(dateObj = new Date()) {
  const utcMs = dateObj.getTime() + dateObj.getTimezoneOffset() * 60000;
  const bjDate = new Date(utcMs + 8 * 3600000);
  const y = bjDate.getFullYear();
  const m = String(bjDate.getMonth() + 1).padStart(2, '0');
  const d = String(bjDate.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

/**
 * 获取当前北京时间完整时间 YYYY-MM-DD HH:mm:ss
 */
export function getBeijingDateTimeStr(dateObj = new Date()) {
  const utcMs = dateObj.getTime() + dateObj.getTimezoneOffset() * 60000;
  const bjDate = new Date(utcMs + 8 * 3600000);
  const datePart = getBeijingDateStr(dateObj);
  const hh = String(bjDate.getHours()).padStart(2, '0');
  const mm = String(bjDate.getMinutes()).padStart(2, '0');
  const ss = String(bjDate.getSeconds()).padStart(2, '0');
  return `${datePart} ${hh}:${mm}:${ss}`;
}

/**
 * 判断当前是否处于 A 股盘中交易时段（北京时间周一至周五 09:15~11:30, 13:00~15:05）
 */
export function isTradingTime(dateObj = new Date()) {
  const utcMs = dateObj.getTime() + dateObj.getTimezoneOffset() * 60000;
  const bjDate = new Date(utcMs + 8 * 3600000);
  const day = bjDate.getDay();
  if (day === 0 || day === 6) return false;

  const mins = bjDate.getHours() * 60 + bjDate.getMinutes();
  const morningStart = 9 * 60 + 15;
  const morningEnd = 11 * 60 + 32;
  const afternoonStart = 13 * 60;
  const afternoonEnd = 15 * 60 + 5;

  return (mins >= morningStart && mins <= morningEnd) || (mins >= afternoonStart && mins <= afternoonEnd);
}

/**
 * 股票代码归一化与行情响应解析工具
 */

export function normalizeSymbol(raw) {
  const s = String(raw || '').trim().toLowerCase();
  if (!s) return '';
  if (/^(sh|sz|bj)\d{6}$/.test(s)) return s;
  if (/^\d{6}$/.test(s)) {
    if (s.startsWith('6')) return `sh${s}`;
    if (s.startsWith('0') || s.startsWith('3')) return `sz${s}`;
    if (s.startsWith('4') || s.startsWith('8') || s.startsWith('9')) return `bj${s}`;
  }
  return s;
}

export function stripExchangePrefix(symbol) {
  return String(symbol || '').replace(/^(sh|sz|bj)/i, '');
}

/**
 * 将 HH:mm 转换为 Lightweight Charts 支持的当天 Unix 时间戳（秒，按 UTC 对齐避免本地时区偏移）
 */
export function minuteStrToChartTimestamp(hhmm, dateStr = '2026-01-01') {
  const [y, m, d] = dateStr.split('-').map(Number);
  const [hh, mm] = String(hhmm || '09:30').split(':').map(Number);
  return Math.floor(Date.UTC(y || 2026, (m || 1) - 1, d || 1, hh || 9, mm || 30, 0) / 1000);
}

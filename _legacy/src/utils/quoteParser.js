/**
 * 标准化 A 股代码为 sh600519 / sz000001 / bj830001 格式
 */
export function normalizeSymbol(raw) {
  if (!raw) return '';
  let s = String(raw).trim().toLowerCase();
  if (/^(sh|sz|bj)\d{6}$/.test(s)) {
    return s;
  }
  s = s.replace(/[^0-9]/g, '');
  if (s.length !== 6) return '';
  if (s.startsWith('60') || s.startsWith('68')) {
    return `sh${s}`;
  }
  if (s.startsWith('00') || s.startsWith('30')) {
    return `sz${s}`;
  }
  if (s.startsWith('43') || s.startsWith('83') || s.startsWith('87') || s.startsWith('92')) {
    return `bj${s}`;
  }
  return `sz${s}`;
}

/**
 * 去除交易所前缀，返回 6 位数字代码
 */
export function stripExchangePrefix(symbol) {
  return String(symbol || '').replace(/^(sh|sz|bj)/i, '').trim();
}

/**
 * 将日期字符串 ("2026-12-14" 或 "20261214") 转换为 Lightweight Charts 可用的 YYYY-MM-DD 或 UTC 秒时间戳
 */
export function dateStrToTimestamp(dateStr) {
  const s = String(dateStr || '').trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) {
    return s;
  }
  if (/^\d{8}$/.test(s)) {
    return `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}`;
  }
  const parsed = new Date(s);
  if (!Number.isNaN(parsed.getTime())) {
    return parsed.toISOString().slice(0, 10);
  }
  return '2026-12-14';
}

/**
 * 将交易日 + 分钟时间 ("09:30" / "0930" / "09:30:00") 转换为北京时间对应的 Unix 秒时间戳
 */
export function minuteStrToTimestamp(dateStr, timeStr) {
  const normDate = dateStrToTimestamp(dateStr);
  const rawT = String(timeStr || '09:30').trim();
  let hh = 9;
  let mm = 30;
  let ss = 0;

  if (rawT.includes(':')) {
    const parts = rawT.split(':').map((n) => Number(n));
    hh = Number.isFinite(parts[0]) ? parts[0] : 9;
    mm = Number.isFinite(parts[1]) ? parts[1] : 30;
    ss = Number.isFinite(parts[2]) ? parts[2] : 0;
  } else {
    const digits = rawT.replace(/[^0-9]/g, '').padStart(4, '0');
    hh = Number(digits.slice(0, 2)) || 9;
    mm = Number(digits.slice(2, 4)) || 30;
  }

  const [y, m, d] = normDate.split('-').map(Number);
  // 北京时间为 UTC+8，构造对应时刻的 UTC 时间戳
  const utcMs = Date.UTC(y, (m || 1) - 1, d || 1, hh - 8, mm, ss);
  return Math.floor(utcMs / 1000);
}

/**
 * 兼容解析腾讯 qt.gtimg.cn 单条行情字段
 */
export function parseTencentQuoteLine(line) {
  if (!line || typeof line !== 'string' || !line.includes('="')) return null;
  const rawVal = line.split('="', 1)[1].replace(/";?\s*$/, '');
  const parts = rawVal.split('~');
  if (parts.length < 38) return null;

  const code = String(parts[2] || '').trim().zfill ? String(parts[2] || '').trim().padStart(6, '0') : String(parts[2] || '').trim();
  const symbol = normalizeSymbol(code);
  const price = Number(parts[3] || 0);
  const prevClose = Number(parts[4] || 0);
  const open = Number(parts[5] || price);
  const volume = Number(parts[6] || 0);
  const change = Number(parts[31] || (price && prevClose ? price - prevClose : 0));
  const changePct = Number(parts[32] || (prevClose > 0 ? ((price - prevClose) / prevClose) * 100 : 0));
  const high = Number(parts[33] || price);
  const low = Number(parts[34] || price);
  const amountWan = Number(parts[37] || 0);

  return {
    symbol,
    code,
    name: String(parts[1] || code).trim(),
    price,
    prevClose,
    open,
    high,
    low,
    volume,
    change,
    changePct,
    amountWan,
  };
}

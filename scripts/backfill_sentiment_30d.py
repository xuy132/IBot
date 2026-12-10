import datetime
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo
import requests

TZ_BJ = ZoneInfo("Asia/Shanghai")
OUT_FILE = Path("stock/sentiment_history.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://finance.sina.com.cn/",
}

# 用于估算近30个交易日市场温度/强弱的代表性股票池（沪深主板+创业板+科创板代表）
SAMPLE_STOCKS = [
    "sh600519", "sh601318", "sh600036", "sh601166", "sh600900", "sh601088", "sh601857", "sh600028",
    "sh601668", "sh600030", "sh601398", "sh601939", "sh600276", "sh603259", "sh600887", "sh600031",
    "sh601899", "sh601012", "sh603501", "sh601138", "sz000858", "sz000568", "sz000333", "sz000651",
    "sz002415", "sz002475", "sz000725", "sz002594", "sz000001", "sz002142", "sz002371", "sz002230",
    "sz002460", "sz300750", "sz300059", "sz300760", "sz300015", "sz300124", "sz300274", "sz300308",
    "sz300394", "sz300498", "sh688981", "sh688041", "sh688111", "sh688256", "sh688012", "sh688271"
]


def load_existing() -> dict[str, dict]:
    if not OUT_FILE.exists():
        return {}
    try:
        raw = json.loads(OUT_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            out = {}
            for item in raw:
                dt = str(item.get("date", "")).strip()[:10]
                if dt:
                    out[dt] = item
            return out
    except Exception as e:
        print(f"[WARN] 读取现有 sentiment_history.json 失败: {e}")
    return {}


def fetch_stock_daily_map(sym: str, count: int = 55) -> dict[str, float]:
    """
    从腾讯前复权日线接口拉取单只股票近 count 个交易日的涨跌幅(%) { 'YYYY-MM-DD': chg_pct }
    """
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,{count},qfq"
    r = requests.get(url, headers=HEADERS, timeout=10)
    r.raise_for_status()
    data = r.json().get("data", {})
    node = data.get(sym) or {}
    rows = node.get("qfqday") or node.get("day") or []
    result: dict[str, float] = {}
    for row in rows:
        # row 格式通常为: [date, open, close, high, low, volume, ...]
        if not isinstance(row, list) or len(row) < 3:
            continue
        dt = str(row[0])[:10]
        try:
            op = float(row[1])
            cl = float(row[2])
            if op > 0:
                chg = ((cl - op) / op) * 100.0
                result[dt] = round(chg, 2)
        except Exception:
            continue
    return result


def classify_tag_from_breadth(up_ratio: float, lu_est: int, ld_est: int) -> str:
    if up_ratio < 28.0 or ld_est >= 20:
        return "冰点"
    if up_ratio >= 65.0 and lu_est >= 55:
        return "主升"
    if up_ratio >= 55.0 and lu_est >= 35:
        return "启动"
    return "分歧"


def main():
    target_n = int(os.environ.get("BACKFILL_DAYS", "30") or "30")
    existing = load_existing()

    # 收集样本股票的日线涨跌幅
    date_chgs: dict[str, list[float]] = {}
    ok_syms = 0
    for sym in SAMPLE_STOCKS:
        try:
            mp = fetch_stock_daily_map(sym, count=60)
            if mp:
                ok_syms += 1
                for dt, chg in mp.items():
                    date_chgs.setdefault(dt, []).append(chg)
        except Exception:
            continue

    print(f"[INFO] 成功拉取 {ok_syms}/{len(SAMPLE_STOCKS)} 只样本股票日线，覆盖 {len(date_chgs)} 个交易日。")

    # 排序取最近 target_n 个交易日
    all_dates_sorted = sorted(date_chgs.keys())
    recent_dates = all_dates_sorted[-target_n:] if len(all_dates_sorted) > target_n else all_dates_sorted

    added_or_updated = 0
    for dt in recent_dates:
        # 如果已有完整自定义条目（且不是之前空/异常占位），保留已有记录
        prev = existing.get(dt)
        if prev and prev.get("tag") and prev.get("lu") is not None:
            prev.setdefault("mmdd", dt[5:])
            continue

        chgs = date_chgs.get(dt) or []
        if not chgs:
            continue

        up_n = sum(1 for x in chgs if x > 0)
        up_ratio = (up_n / len(chgs)) * 100.0
        # 按样本比例推算全市场量级情绪参考（仅在缺省时补全历史序列）
        lu_hits = sum(1 for x in chgs if x >= 9.5)
        ld_hits = sum(1 for x in chgs if x <= -9.5)
        scale = 5300.0 / len(chgs)
        lu_est = max(5, int(round(lu_hits * scale + up_ratio * 0.45)))
        ld_est = max(0, int(round(ld_hits * scale)))
        tag = classify_tag_from_breadth(up_ratio, lu_est, ld_est)

        existing[dt] = {
            "date": dt,
            "mmdd": dt[5:],
            "tag": tag,
            "lu": lu_est,
            "ld": ld_est,
            "up_count": int(round(up_n * scale)),
            "down_count": int(round((len(chgs) - up_n) * scale)),
        }
        added_or_updated += 1

    final_dates = sorted(existing.keys())[-target_n:]
    final_list = [existing[d] for d in final_dates]

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(
        json.dumps(final_list, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[DONE] sentiment_history.json 共 {len(final_list)} 个交易日，本次新增/补全 {added_or_updated} 天。")


if __name__ == "__main__":
    main()

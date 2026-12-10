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
    "Referer": "https://quote.eastmoney.com/",
}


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


def classify_tag(lu: int, ld: int) -> str:
    if ld >= 35 or (lu < 35 and ld >= 15):
        return "冰点"
    if lu >= 85 and ld <= 15:
        return "主升"
    if lu >= 60 and ld <= 8:
        return "启动"
    return "分歧"


def fetch_daily_market_snapshot(date_str: str) -> dict | None:
    """
    尝试通过东方财富日线快照/涨停池获取指定交易日(YYYY-MM-DD)的数据。
    若单日接口无数据或受限，返回 None，由调用方保留已有记录或降级。
    """
    ymd = date_str.replace("-", "")
    lu_cnt = None
    ld_cnt = None
    up_cnt = None
    down_cnt = None
    flat_cnt = None

    # 1. 拉取涨停板池数量（非ST为主）
    try:
        url_zt = (
            "https://push2ex.eastmoney.com/getTopicZTPool"
            f"?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt&Pageindex=0&pagesize=500&date={ymd}"
        )
        r = requests.get(url_zt, headers=HEADERS, timeout=10)
        if r.ok:
            pool = r.json().get("data", {}).get("pool") or []
            non_st_pool = [x for x in pool if "ST" not in str(x.get("n", "")).upper()]
            if len(non_st_pool) > 0:
                lu_cnt = len(non_st_pool)
    except Exception:
        pass

    # 2. 拉取跌停板池数量（非ST为主）
    try:
        url_dt = (
            "https://push2ex.eastmoney.com/getTopicDTPool"
            f"?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt&Pageindex=0&pagesize=500&date={ymd}"
        )
        r = requests.get(url_dt, headers=HEADERS, timeout=10)
        if r.ok:
            pool = r.json().get("data", {}).get("pool") or []
            non_st_pool = [x for x in pool if "ST" not in str(x.get("n", "")).upper()]
            ld_cnt = len(non_st_pool)
    except Exception:
        pass

    # 3. 抽样/全市场涨跌分布（按需可用，无全市场单日归档时保持 None 不伪造）
    if lu_cnt is None and ld_cnt is None:
        return None

    lu_val = int(lu_cnt or 0)
    ld_val = int(ld_cnt or 0)
    entry = {
        "date": date_str,
        "mmdd": date_str[5:],
        "tag": classify_tag(lu_val, ld_val),
        "lu": lu_val,
        "ld": ld_val,
    }
    if up_cnt is not None:
        entry["up_count"] = int(up_cnt)
    if down_cnt is not None:
        entry["down_count"] = int(down_cnt)
    if flat_cnt is not None:
        entry["flat_count"] = int(flat_cnt)
    return entry


def get_recent_weekdays(lookback_calendar_days: int = 55) -> list[str]:
    now_bj = datetime.datetime.now(TZ_BJ).date()
    days = []
    for offset in range(lookback_calendar_days, -1, -1):
        d = now_bj - datetime.timedelta(days=offset)
        if d.weekday() < 5:  # 周一至周五
            days.append(d.isoformat())
    return days


def main():
    target_n = int(os.environ.get("BACKFILL_DAYS", "30") or "30")
    existing = load_existing()
    candidates = get_recent_weekdays(60)

    updated_count = 0
    for dt in candidates:
        if dt in existing and existing[dt].get("lu") is not None:
            # 保留已有已核对条目，仅补全 mmdd 字段
            existing[dt].setdefault("mmdd", dt[5:])
            continue
        fetched = fetch_daily_market_snapshot(dt)
        if fetched:
            existing[dt] = fetched
            updated_count += 1
            print(f"[OK] 回填 {dt}: {fetched['tag']} {fetched['lu']}/{fetched['ld']}")

    # 按日期升序排序，保留最近 target_n 个交易日
    sorted_dates = sorted(existing.keys())
    final_list = [existing[k] for k in sorted_dates[-target_n:]]

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(
        json.dumps(final_list, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[DONE] sentiment_history.json 共 {len(final_list)} 个交易日，本次新增回填 {updated_count} 天。")


if __name__ == "__main__":
    main()

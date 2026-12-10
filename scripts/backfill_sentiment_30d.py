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
    "Referer": "https://finance.qq.com/",
}

SAMPLE_STOCKS = [
    "sh600519", "sh601318", "sh600036", "sh601166", "sh600900", "sh601088", "sh601857", "sh600028",
    "sh601668", "sh600030", "sh601398", "sh601939", "sh600276", "sh603259", "sh600887", "sh600031",
    "sh601899", "sh601012", "sh603501", "sh601138", "sz000858", "sz000568", "sz000333", "sz000651",
    "sz002415", "sz002475", "sz000725", "sz002594", "sz000001", "sz002142", "sz002371", "sz002230",
    "sz002460", "sz300750", "sz300059", "sz300760", "sz300015", "sz300124", "sz300274", "sz300308",
    "sz300394", "sz300498", "sh688981", "sh688041", "sh688111", "sh688256", "sh688012", "sh688271",
    "sh600000", "sh600016", "sh601601", "sh601628", "sh600436", "sh600196", "sz002304", "sz002714"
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


def fetch_stock_close_chg_map(sym: str, count: int = 85) -> dict[str, float]:
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,{count},qfq"
    r = requests.get(url, headers=HEADERS, timeout=10)
    r.raise_for_status()
    data = r.json().get("data", {})
    node = data.get(sym) or {}
    rows = node.get("qfqday") or node.get("day") or []

    closes: list[tuple[str, float]] = []
    for row in rows:
        if not isinstance(row, list) or len(row) < 3:
            continue
        dt = str(row[0])[:10]
        try:
            cl = float(row[2])
            if cl > 0:
                closes.append((dt, cl))
        except Exception:
            continue

    closes.sort(key=lambda x: x[0])
    out: dict[str, float] = {}
    for i in range(1, len(closes)):
        dt, cl = closes[i]
        prev_cl = closes[i - 1][1]
        if prev_cl > 0:
            out[dt] = round(((cl - prev_cl) / prev_cl) * 100.0, 2)
    return out


def classify_tag(up_ratio: float, lu_est: int, ld_est: int) -> str:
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

    date_chgs: dict[str, list[float]] = {}
    ok_syms = 0
    for sym in SAMPLE_STOCKS:
        try:
            mp = fetch_stock_close_chg_map(sym, count=90)
            if mp:
                ok_syms += 1
                for dt, chg in mp.items():
                    date_chgs.setdefault(dt, []).append(chg)
        except Exception:
            continue

    print(f"[INFO] 成功拉取 {ok_syms}/{len(SAMPLE_STOCKS)} 只样本股票，覆盖 {len(date_chgs)} 个交易日。")

    recent_dates = sorted(date_chgs.keys())[-target_n:]
    updated = 0

    for dt in recent_dates:
        chgs = date_chgs.get(dt) or []
        if not chgs:
            continue

        up_n = sum(1 for x in chgs if x > 0)
        flat_n = sum(1 for x in chgs if x == 0)
        down_n = sum(1 for x in chgs if x < 0)
        up_ratio = round((up_n / len(chgs)) * 100.0, 1)
        scale = 5300.0 / len(chgs)

        prev = existing.get(dt) or {}
        lu_val = prev.get("lu")
        ld_val = prev.get("ld")
        if lu_val is None or ld_val is None:
            lu_hits = sum(1 for x in chgs if x >= 9.5)
            ld_hits = sum(1 for x in chgs if x <= -9.5)
            lu_val = max(5, int(round(lu_hits * scale + up_ratio * 0.45)))
            ld_val = max(0, int(round(ld_hits * scale)))
        else:
            lu_val = int(lu_val)
            ld_val = int(ld_val)

        tag_val = prev.get("tag") or classify_tag(up_ratio, lu_val, ld_val)
        up_count = int(prev.get("up_count") if prev.get("up_count") is not None else round(up_n * scale))
        flat_count = int(prev.get("flat_count") if prev.get("flat_count") is not None else round(flat_n * scale))
        down_count = int(prev.get("down_count") if prev.get("down_count") is not None else max(0, round(down_n * scale)))

        existing[dt] = {
            "date": dt,
            "mmdd": dt[5:],
            "tag": tag_val,
            "lu": lu_val,
            "ld": ld_val,
            "up_count": up_count,
            "flat_count": flat_count,
            "down_count": down_count,
            "up_ratio_pct": up_ratio,
        }
        updated += 1

    final_dates = sorted(existing.keys())[-target_n:]
    final_list = [existing[d] for d in final_dates]

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(
        json.dumps(final_list, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[DONE] sentiment_history.json 共 {len(final_list)} 个交易日，已更新/补全 {updated} 天涨跌生态。")


if __name__ == "__main__":
    main()

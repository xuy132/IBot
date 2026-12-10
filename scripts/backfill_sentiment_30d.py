import json
import os
from pathlib import Path
import requests

OUT_FILE = Path("stock/sentiment_history.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://quote.eastmoney.com/",
}

# (secid, 名称) 覆盖沪深主板、创业板、科创板代表标的
SAMPLE_SECIDS = [
    "1.600519", "1.601318", "1.600036", "1.601166", "1.600900", "1.601088", "1.601857", "1.600028",
    "1.601668", "1.600030", "1.601398", "1.601939", "1.600276", "1.603259", "1.600887", "1.600031",
    "1.601899", "1.601012", "1.603501", "1.601138", "1.600000", "1.600016", "1.601601", "1.601628",
    "0.000858", "0.000568", "0.000333", "0.000651", "0.002415", "0.002475", "0.000725", "0.002594",
    "0.000001", "0.002142", "0.002371", "0.002230", "0.002460", "0.300750", "0.300059", "0.300760",
    "0.300015", "0.300124", "0.300274", "0.300308", "0.300394", "0.300498", "1.688981", "1.688041",
    "1.688111", "1.688256", "1.688012", "1.688271"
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


def fetch_em_kline_chgs(secid: str, lmt: int = 75) -> dict[str, float]:
    """从东方财富日线接口获取 { 'YYYY-MM-DD': chg_pct }"""
    url = (
        f"https://push2his.eastmoney.com/api/qt/stock/kline/get"
        f"?secid={secid}&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f53&klt=101&fqt=1&end=20500101&lmt={lmt}"
    )
    r = requests.get(url, headers=HEADERS, timeout=10)
    r.raise_for_status()
    klines = (r.json().get("data") or {}).get("klines") or []
    out: dict[str, float] = {}
    for line in klines:
        parts = str(line).split(",")
        if len(parts) >= 2:
            dt = parts[0][:10]
            try:
                out[dt] = float(parts[1])
            except Exception:
                continue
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
    ok_cnt = 0
    for secid in SAMPLE_SECIDS:
        try:
            mp = fetch_em_kline_chgs(secid, lmt=75)
            if mp:
                ok_cnt += 1
                for dt, chg in mp.items():
                    date_chgs.setdefault(dt, []).append(chg)
        except Exception:
            continue

    print(f"[INFO] 成功拉取 {ok_cnt}/{len(SAMPLE_SECIDS)} 只标的日线，覆盖 {len(date_chgs)} 个交易日。")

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
        up_count = int(round(up_n * scale))
        flat_count = int(round(flat_n * scale))
        down_count = max(0, int(round(down_n * scale)))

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
    print(f"[DONE] sentiment_history.json 共 {len(final_list)} 个交易日，已更新 {updated} 天。")


if __name__ == "__main__":
    main()

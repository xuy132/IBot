import json
import os
import re
import time
from pathlib import Path
import requests

OUT_FILE = Path("stock/sentiment_history.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://quote.eastmoney.com/",
}

LIANBAN_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://lianban.net/days/",
}

SAMPLE_SECIDS = [
    "1.600519", "1.601318", "1.600036", "1.601166", "1.600900", "1.601088", "1.601857", "1.600028",
    "1.601668", "1.600030", "1.601398", "1.601939", "1.600276", "1.603259", "1.600887", "1.600031",
    "1.601899", "1.601012", "1.603501", "1.601138", "1.600000", "1.600016", "1.601601", "1.601628",
    "0.000858", "0.000568", "0.000333", "0.000651", "0.002415", "0.002475", "0.000725", "0.002594",
    "0.000001", "0.002142", "0.002371", "0.002230", "0.002460", "0.300750", "0.300059", "0.300760",
    "0.300015", "0.300124", "0.300274", "0.300308", "0.300394", "0.300498", "1.688981", "1.688041",
    "1.688111", "1.688256", "1.688012", "1.688271",
]

INDEX_AMOUNT_SECIDS = ["1.000001", "0.399001"]


def load_existing() -> dict[str, dict]:
    if not OUT_FILE.exists():
        return {}
    try:
        raw = json.loads(OUT_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            out: dict[str, dict] = {}
            for item in raw:
                if isinstance(item, dict):
                    dt = str(item.get("date", "")).strip()[:10]
                    if dt:
                        out[dt] = dict(item)
            return out
    except Exception as e:
        print(f"[WARN] 读取现有 sentiment_history.json 失败: {e}")
    return {}


def fetch_em_kline_data(secid: str, lmt: int = 75) -> dict[str, dict]:
    url = (
        f"https://push2his.eastmoney.com/api/qt/stock/kline/get"
        f"?secid={secid}&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f53,f56"
        f"&klt=101&fqt=1&end=20500101&lmt={lmt}"
    )
    r = requests.get(url, headers=HEADERS, timeout=10)
    r.raise_for_status()
    klines = (r.json().get("data") or {}).get("klines") or []
    out: dict[str, dict] = {}
    prev_close: float | None = None

    for line in klines:
        parts = str(line).split(",")
        if len(parts) < 2:
            continue
        dt = parts[0][:10]
        try:
            close_val = float(parts[1])
        except Exception:
            continue

        chg_pct = 0.0
        if prev_close and prev_close > 0:
            chg_pct = round(((close_val - prev_close) / prev_close) * 100.0, 2)
        prev_close = close_val

        amount_yi: float | None = None
        if len(parts) >= 3:
            try:
                amount_yi = round(float(parts[2]) / 1e8, 1)
            except Exception:
                amount_yi = None

        out[dt] = {"chg_pct": chg_pct, "amount_yi": amount_yi}
    return out


def html_to_clean_text(html: str) -> str:
    no_script = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", no_script)
    return re.sub(r"\s+", " ", text).strip()


def parse_lianban_day(date_str: str) -> dict:
    """从 https://lianban.net/days/YYYY-MM-DD.html 解析盘后指标"""
    url = f"https://lianban.net/days/{date_str}.html"
    r = requests.get(url, headers=LIANBAN_HEADERS, timeout=12)
    r.raise_for_status()

    text = html_to_clean_text(r.text)

    def pick_int(patterns: list[str]) -> int | None:
        for pat in patterns:
            m = re.search(pat, text)
            if m:
                try:
                    return int(m.group(1).replace(",", ""))
                except Exception:
                    continue
        return None

    def pick_float(patterns: list[str]) -> float | None:
        for pat in patterns:
            m = re.search(pat, text)
            if m:
                try:
                    return float(m.group(1).replace(",", ""))
                except Exception:
                    continue
        return None

    lu = pick_int([
        r"(?:非\s*ST\s*)?涨停\s*(\d{1,4})(?:\s*较前值|\s*家|\s*连板|\s*最高板|\s*跌停|\s*封板率|\s+)",
    ])
    ld = pick_int([
        r"(?:非\s*ST\s*)?跌停\s*(\d{1,4})(?:\s*较前值|\s*封板率|\s*炸板|\s*昨涨停|\s+)",
    ])
    max_boards = pick_int([
        r"最高板\s*(\d{1,2})\s*板",
        r"最高\s*(\d{1,2})\s*板",
    ])
    seal_rate = pick_float([
        r"封板率\s*(\d+(?:\.\d+)?)\s*%",
    ])
    broken_cnt = pick_int([
        r"炸板\s*(\d{1,4})(?:\s*率|\s*家|\s*昨涨停|\s+)",
    ])
    zr_avg = pick_float([
        r"昨涨停(?:今表现|今日均表现)\s*([+-]?\d+(?:\.\d+)?)\s*%",
    ])
    zr_red = pick_float([
        r"翻红\s*(\d+(?:\.\d+)?)\s*%",
    ])

    up_count = None
    down_count = None
    m_ud = re.search(r"上涨/下跌\s*([\d,]+)\s*/\s*([\d,]+)", text)
    if m_ud:
        up_count = int(m_ud.group(1).replace(",", ""))
        down_count = int(m_ud.group(2).replace(",", ""))

    up_ratio = None
    if up_count is not None and down_count is not None and (up_count + down_count) > 0:
        up_ratio = round(up_count / (up_count + down_count) * 100.0, 1)

    turnover_yi = pick_float([
        r"成交额\s*([\d,]+(?:\.\d+)?)\s*亿元",
    ])
    if turnover_yi is None:
        wan_yi = pick_float([
            r"两市成交\s*([\d,]+(?:\.\d+)?)\s*万亿",
        ])
        if wan_yi is not None:
            turnover_yi = round(wan_yi * 10000, 1)

    promoted_cnt = None
    promote_rate = None
    zr_sample_cnt = None
    m_prom = re.search(r"昨日连板今日情况.*?晋级\s*(\d+)\s*/\s*(\d+)", text)
    if m_prom:
        promoted_cnt = int(m_prom.group(1))
        total_prev_lb = int(m_prom.group(2))
        zr_sample_cnt = total_prev_lb
        if total_prev_lb > 0:
            promote_rate = round(promoted_cnt / total_prev_lb * 100.0, 1)

    ladder: dict[str, int] = {}
    for b_str, cnt_str in re.findall(r"(\d+板)\s*(\d+)\s*家", text):
        b_num = int(b_str.replace("板", ""))
        if b_num >= 2 and b_str not in ladder:
            ladder[b_str] = int(cnt_str)
    limit_up_ladder = dict(sorted(ladder.items(), key=lambda kv: int(kv[0].replace("板", "")), reverse=True)) or None

    return {
        "lu": lu,
        "ld": ld,
        "up_count": up_count,
        "down_count": down_count,
        "up_ratio_pct": up_ratio,
        "seal_rate_pct": seal_rate,
        "broken_limit_count": broken_cnt,
        "max_limit_up_boards": max_boards,
        "zr_avg_pct": zr_avg,
        "zr_open_avg_pct": None,
        "zr_sample_count": zr_sample_cnt,
        "zr_red_rate_pct": zr_red,
        "promoted_count": promoted_cnt,
        "promote_rate_pct": promote_rate,
        "limit_up_ladder": limit_up_ladder,
        "turnover_yi": turnover_yi,
    }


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
    for secid in SAMPLE_SECIDS:
        try:
            mp = fetch_em_kline_data(secid, lmt=75)
            for dt, info in mp.items():
                date_chgs.setdefault(dt, []).append(info["chg_pct"])
        except Exception:
            continue

    index_series: list[dict[str, dict]] = []
    for idx_secid in INDEX_AMOUNT_SECIDS:
        try:
            idx_mp = fetch_em_kline_data(idx_secid, lmt=75)
            if idx_mp:
                index_series.append(idx_mp)
        except Exception:
            continue

    recent_dates = sorted(date_chgs.keys())[-target_n:]
    updated = 0
    lb_ok_days = 0

    for dt in recent_dates:
        chgs = date_chgs.get(dt) or []
        if not chgs:
            continue

        prev = dict(existing.get(dt) or {})

        # 1. 样本宽度兜底计算
        up_n = sum(1 for x in chgs if x > 0)
        flat_n = sum(1 for x in chgs if x == 0)
        down_n = sum(1 for x in chgs if x < 0)
        sample_up_ratio = round((up_n / len(chgs)) * 100.0, 1)
        scale = 5300.0 / len(chgs)

        # 2. 尝试抓取连板网单日归档（非空才覆盖，不把已有好值洗成 None）
        lb_data: dict = {}
        try:
            lb_data = parse_lianban_day(dt)
            if any(
                lb_data.get(k) is not None
                for k in ("lu", "ld", "seal_rate_pct", "broken_limit_count", "max_limit_up_boards", "turnover_yi")
            ):
                lb_ok_days += 1
        except Exception as e:
            print(f"[WARN] {dt} 连板网抓取失败，保留已有字段: {e}")

        for k, v in lb_data.items():
            if v is not None:
                prev[k] = v
            elif k not in prev:
                prev[k] = None

        # 3. 兜底核心计数与成交额
        if prev.get("lu") is None:
            lu_hits = sum(1 for x in chgs if x >= 9.5)
            prev["lu"] = max(5, int(round(lu_hits * scale + sample_up_ratio * 0.45)))
        if prev.get("ld") is None:
            ld_hits = sum(1 for x in chgs if x <= -9.5)
            prev["ld"] = max(0, int(round(ld_hits * scale)))
        if prev.get("up_count") is None:
            prev["up_count"] = int(round(up_n * scale))
        if prev.get("flat_count") is None:
            prev["flat_count"] = int(round(flat_n * scale))
        if prev.get("down_count") is None:
            prev["down_count"] = max(0, int(round(down_n * scale)))
        if prev.get("up_ratio_pct") is None:
            prev["up_ratio_pct"] = sample_up_ratio

        if prev.get("turnover_yi") is None and index_series:
            amounts = [
                float((mp.get(dt) or {}).get("amount_yi"))
                for mp in index_series
                if isinstance((mp.get(dt) or {}).get("amount_yi"), (int, float))
            ]
            if amounts:
                prev["turnover_yi"] = round(sum(amounts), 1)

        prev["date"] = dt
        prev["mmdd"] = dt[5:]
        if not prev.get("tag"):
            prev["tag"] = classify_tag(float(prev["up_ratio_pct"]), int(prev["lu"]), int(prev["ld"]))

        existing[dt] = prev
        updated += 1
        print(
            f"[OK] {dt}: lu={prev.get('lu')} ld={prev.get('ld')} "
            f"seal={prev.get('seal_rate_pct')} broken={prev.get('broken_limit_count')} "
            f"max={prev.get('max_limit_up_boards')} zr={prev.get('zr_avg_pct')} "
            f"prom={prev.get('promote_rate_pct')} amt={prev.get('turnover_yi')}"
        )
        time.sleep(0.5)

    final_dates = sorted(existing.keys())[-target_n:]
    final_list = [existing[d] for d in final_dates]

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(
        json.dumps(final_list, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[DONE] sentiment_history.json 共 {len(final_list)} 天，更新 {updated} 天，连板网命中 {lb_ok_days} 天。")


if __name__ == "__main__":
    main()

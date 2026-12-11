import json
import os
from pathlib import Path
import requests

OUT_FILE = Path("stock/sentiment_history.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://quote.eastmoney.com/",
}

# (secid) 覆盖沪深主板、创业板、科创板代表标的（用于估算宽度/涨跌停兜底）
SAMPLE_SECIDS = [
    "1.600519", "1.601318", "1.600036", "1.601166", "1.600900", "1.601088", "1.601857", "1.600028",
    "1.601668", "1.600030", "1.601398", "1.601939", "1.600276", "1.603259", "1.600887", "1.600031",
    "1.601899", "1.601012", "1.603501", "1.601138", "1.600000", "1.600016", "1.601601", "1.601628",
    "0.000858", "0.000568", "0.000333", "0.000651", "0.002415", "0.002475", "0.000725", "0.002594",
    "0.000001", "0.002142", "0.002371", "0.002230", "0.002460", "0.300750", "0.300059", "0.300760",
    "0.300015", "0.300124", "0.300274", "0.300308", "0.300394", "0.300498", "1.688981", "1.688041",
    "1.688111", "1.688256", "1.688012", "1.688271",
]

# 用于汇总两市成交额的指数 secid（上证指数 + 深证成指/两市代表）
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


def fetch_em_kline_data(secid: str, lmt: int = 75) -> dict[str, dict[str, float]]:
    """
    从东方财富日线接口获取 { 'YYYY-MM-DD': {'chg_pct': float, 'amount_yi': float} }
    f51: 日期, f53: 收盘, f56: 成交额(元)
    """
    url = (
        f"https://push2his.eastmoney.com/api/qt/stock/kline/get"
        f"?secid={secid}&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f53,f56"
        f"&klt=101&fqt=1&end=20500101&lmt={lmt}"
    )
    r = requests.get(url, headers=HEADERS, timeout=10)
    r.raise_for_status()
    klines = (r.json().get("data") or {}).get("klines") or []
    out: dict[str, dict[str, float]] = {}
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
                # 东方财富日线 f56 通常为成交额（元），换算为亿元
                amount_yi = round(float(parts[2]) / 1e8, 1)
            except Exception:
                amount_yi = None

        out[dt] = {
            "chg_pct": chg_pct,
            "amount_yi": amount_yi,
        }
    return out


def fetch_zt_pool_stats(date_yyyymmdd: str) -> dict:
    """
    尝试拉取指定日期（YYYYMMDD）涨停池/昨日涨停池统计。
    若接口无历史数据、404 或返回异常，则返回 None 占位（不伪造 0）。
    """
    seal_rate: float | None = None
    炸板数: int | None = None
    最高板: int | None = None
    连板梯队: dict[str, int] | None = None

    try:
        zt_url = f"https://push2ex.eastmoney.com/getTopicZTPool?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt&date={date_yyyymmdd}"
        rz = requests.get(zt_url, headers=HEADERS, timeout=8)
        if rz.ok:
            data = (rz.json() or {}).get("data") or {}
            pool = data.get("pool") or []
            zbc = data.get("zbc")  # 部分版本炸板数
            if isinstance(zbc, (int, float)):
                炸板数 = int(zbc)

            if isinstance(pool, list) and len(pool) > 0:
                lbc_map: dict[str, int] = {}
                max_lb = 0
                for row in pool:
                    lb = int(row.get("lbc") or 1)
                    if lb > max_lb:
                        max_lb = lb
                    if lb >= 2:
                        key = f"{lb}板"
                        lbc_map[key] = lbc_map.get(key, 0) + 1
                最高板 = max_lb if max_lb > 0 else None
                连板梯队 = dict(sorted(lbc_map.items(), key=lambda kv: int(kv[0].replace("板", "")), reverse=True)) or None
                if 炸板数 is not None and (len(pool) + 炸板数) > 0:
                    seal_rate = round((len(pool) / (len(pool) + 炸板数)) * 100.0, 1)
    except Exception:
        pass

    昨涨停今日均表现: float | None = None
    昨涨停早盘表现: float | None = None
    昨涨停样本数: int | None = None
    昨涨停红盘率: float | None = None
    连板晋级数: int | None = None
    连板晋级率: float | None = None

    try:
        zr_url = f"https://push2ex.eastmoney.com/getTopicZRPool?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt&date={date_yyyymmdd}"
        rr = requests.get(zr_url, headers=HEADERS, timeout=8)
        if rr.ok:
            zr_pool = ((rr.json() or {}).get("data") or {}).get("pool") or []
            if isinstance(zr_pool, list) and len(zr_pool) > 0:
                昨涨停样本数 = len(zr_pool)
                pcts = []
                red_cnt = 0
                open_pcts = []
                promoted_cnt = 0

                for item in zr_pool:
                    # 东方财富昨涨停池常见字段：zdp(今日涨跌幅/100 或已为百分比)、od(开盘涨幅/100)、lbc(连板数)
                    raw_zdp = item.get("zdp")
                    if raw_zdp is not None:
                        val = float(raw_zdp)
                        if abs(val) > 1.0 and "%" not in str(raw_zdp):
                            # 兼容部分接口返回小数形式或已放大形式，按常见万分比/百分比做保守判断
                            pass
                        pcts.append(val)
                        if val > 0:
                            red_cnt += 1

                    raw_od = item.get("od")
                    if raw_od is not None:
                        open_pcts.append(float(raw_od))

                    if int(item.get("lbc") or 0) >= 2:
                        promoted_cnt += 1

                if pcts:
                    昨涨停今日均表现 = round(sum(pcts) / len(pcts), 2)
                    昨涨停红盘率 = round((red_cnt / len(pcts)) * 100.0, 1)
                if open_pcts:
                    昨涨停早盘表现 = round(sum(open_pcts) / len(open_pcts), 2)
                连板晋级数 = promoted_cnt
                连板晋级率 = round((promoted_cnt / len(zr_pool)) * 100.0, 1)
    except Exception:
        pass

    return {
        "seal_rate_pct": seal_rate,
        "broken_limit_count": 炸板数,
        "max_limit_up_boards": 最高板,
        "zr_avg_pct": 昨涨停今日均表现,
        "zr_open_avg_pct": 昨涨停早盘表现,
        "zr_sample_count": 昨涨停样本数,
        "zr_red_rate_pct": 昨涨停红盘率,
        "promoted_count": 连板晋级数,
        "promote_rate_pct": 连板晋级率,
        "limit_up_ladder": 连板梯队,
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
    ok_cnt = 0
    for secid in SAMPLE_SECIDS:
        try:
            mp = fetch_em_kline_data(secid, lmt=75)
            if mp:
                ok_cnt += 1
                for dt, info in mp.items():
                    date_chgs.setdefault(dt, []).append(info["chg_pct"])
        except Exception:
            continue

    # 汇总两市成交额（亿元）
    index_series: list[dict[str, dict[str, float]]] = []
    for idx_secid in INDEX_AMOUNT_SECIDS:
        try:
            idx_mp = fetch_em_kline_data(idx_secid, lmt=75)
            if idx_mp:
                index_series.append(idx_mp)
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

        prev = dict(existing.get(dt) or {})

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
        up_count = prev.get("up_count") if prev.get("up_count") is not None else int(round(up_n * scale))
        flat_count = prev.get("flat_count") if prev.get("flat_count") is not None else int(round(flat_n * scale))
        down_count = prev.get("down_count") if prev.get("down_count") is not None else max(0, int(round(down_n * scale)))

        # 两市成交额（亿元）
        total_amount_yi: float | None = prev.get("turnover_yi")
        if index_series:
            amounts = []
            for mp in index_series:
                amt = (mp.get(dt) or {}).get("amount_yi")
                if isinstance(amt, (int, float)) and amt > 0:
                    amounts.append(float(amt))
            if amounts:
                total_amount_yi = round(sum(amounts), 0)

        # 涨停池 / 昨涨停池统计（拿不到则保留已有值或为 None）
        pool_stats = fetch_zt_pool_stats(dt.replace("-", ""))
        for k, v in pool_stats.items():
            if v is not None:
                prev[k] = v
            elif k not in prev:
                prev[k] = None

        prev.update({
            "date": dt,
            "mmdd": dt[5:],
            "tag": tag_val,
            "lu": lu_val,
            "ld": ld_val,
            "up_count": up_count,
            "flat_count": flat_count,
            "down_count": down_count,
            "up_ratio_pct": up_ratio,
            "turnover_yi": total_amount_yi,
        })
        existing[dt] = prev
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

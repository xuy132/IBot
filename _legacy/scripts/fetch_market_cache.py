import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

for _proxy_key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
    os.environ.pop(_proxy_key, None)
os.environ["NO_PROXY"] = "*"

import akshare as ak
import pandas as pd
import requests

CACHE_PATH = os.path.join("public", "data", "spot_cache.json")
BJ_TZ = timezone(timedelta(hours=8))

# 全市场快照合理样本量下限（沪深京全量通常在 5000+ 只，低于该值多为抓不全或接口截断）
MIN_VALID_TOTAL = 4000


def safe_float(val, default: float = 0.0) -> float:
    try:
        if val is None:
            return default
        s = str(val).strip()
        if not s or s in ("--", "None", "nan", "NaN"):
            return default
        return float(s)
    except Exception:
        return default


def now_bj() -> datetime:
    return datetime.now(BJ_TZ)


def now_bj_str() -> str:
    return now_bj().strftime("%Y-%m-%d %H:%M:%S")


def today_bj_str() -> str:
    return now_bj().strftime("%Y-%m-%d")


def is_a_share_code(code: str) -> bool:
    c = str(code).strip().zfill(6)
    if len(c) != 6 or not c.isdigit():
        return False
    return c.startswith(("60", "68", "00", "30", "43", "83", "87", "92"))


def to_exchange_symbol(code: str) -> str:
    c = str(code).strip().zfill(6)
    if c.startswith(("60", "68")):
        return f"sh{c}"
    if c.startswith(("00", "30")):
        return f"sz{c}"
    if c.startswith(("43", "83", "87", "92")):
        return f"bj{c}"
    return f"sz{c}"


def fetch_from_tencent() -> tuple[str, list[dict]]:
    codes = set()
    for fn_name, col_name in [("stock_info_a_code_name", "code"), ("stock_info_bj_name_code", "证券代码")]:
        try:
            df_tmp = getattr(ak, fn_name)()
            if df_tmp is not None and not df_tmp.empty:
                col = col_name if col_name in df_tmp.columns else df_tmp.columns[0]
                for c in df_tmp[col].astype(str):
                    c6 = c.strip().zfill(6)
                    if is_a_share_code(c6):
                        codes.add(c6)
        except Exception:
            pass

    if not codes:
        raise RuntimeError("未能获取沪深京股票代码列表")

    symbols = [to_exchange_symbol(c) for c in sorted(codes)]
    headers = {"Referer": "https://gu.qq.com/", "User-Agent": "Mozilla/5.0"}
    records = []

    for i in range(0, len(symbols), 100):
        chunk = symbols[i : i + 100]
        try:
            resp = requests.get(f"https://qt.gtimg.cn/q={','.join(chunk)}", headers=headers, timeout=8)
            for line in resp.content.decode("gbk", errors="ignore").split(";"):
                line = line.strip()
                if not line or '="' not in line:
                    continue
                parts = line.split('="', 1)[1].rstrip('"').split("~")
                if len(parts) < 39:
                    continue
                price = safe_float(parts[3], 0.0)
                prev_close = safe_float(parts[4], 0.0)
                if price <= 0 or prev_close <= 0:
                    continue
                records.append({
                    "代码": str(parts[2]).zfill(6),
                    "名称": str(parts[1]).strip(),
                    "最新价": price,
                    "昨收": prev_close,
                    "今开": safe_float(parts[5], price),
                    "最高": safe_float(parts[33], price),
                    "最低": safe_float(parts[34], price),
                    "涨跌幅": safe_float(parts[32], 0.0),
                    "换手率": safe_float(parts[38], 0.0),
                    "成交量": safe_float(parts[6], 0.0),
                    "成交额": safe_float(parts[37], 0.0) * 10000.0,
                })
        except Exception:
            continue
        time.sleep(0.015)

    return "tencent_qt", records


def fetch_from_sina() -> tuple[str, list[dict]]:
    df = ak.stock_zh_a_spot_sina()
    if df is None or df.empty:
        raise RuntimeError("新浪快照返回为空")

    records = []
    for _, r in df.iterrows():
        code = str(r.get("代码", "")).replace("sh", "").replace("sz", "").replace("bj", "").strip().zfill(6)
        if not is_a_share_code(code):
            continue
        price = safe_float(r.get("最新价"), 0.0)
        prev_close = safe_float(r.get("昨收"), 0.0)
        if price <= 0 or prev_close <= 0:
            continue
        records.append({
            "代码": code,
            "名称": str(r.get("名称", "")).strip(),
            "最新价": price,
            "昨收": prev_close,
            "今开": safe_float(r.get("今开"), price),
            "最高": safe_float(r.get("最高"), price),
            "最低": safe_float(r.get("最低"), price),
            "涨跌幅": safe_float(r.get("涨跌幅"), 0.0),
            "换手率": safe_float(r.get("换手率"), 0.0),
            "成交量": safe_float(r.get("成交量"), 0.0),
            "成交额": safe_float(r.get("成交额"), 0.0),
        })
    return "sina_spot", records


def verify_market_data(records: list[dict], min_total: int = MIN_VALID_TOTAL) -> tuple[bool, str, dict]:
    """
    校验全市场快照完整性与有效性（不再用单日涨跌家数硬拦截正常行情切换）：
    1. 记录不能为空且去重后总条数需达到全市场正常量级；
    2. 涨跌家数不能出现全部为 0 或异常畸变。
    """
    if not records:
        return False, "抓到的行情记录为空，数据无效", {}

    df = pd.DataFrame(records)
    df = df[df["代码"].astype(str).map(is_a_share_code)].copy()
    df = df.drop_duplicates(subset=["代码"], keep="first")

    total = int(len(df))
    pct = pd.to_numeric(df["涨跌幅"], errors="coerce").fillna(0.0)
    up_cnt = int((pct > 0.001).sum())
    down_cnt = int((pct < -0.001).sum())
    flat_cnt = int(total - up_cnt - down_cnt)

    summary = {
        "actual": {"up": up_cnt, "down": down_cnt, "flat": flat_cnt, "total": total},
    }

    if total < min_total:
        msg = (
            f"样本总数偏少！实际仅 {total} 只（要求 >= {min_total} 只），"
            f"统计: 涨 {up_cnt} / 跌 {down_cnt} / 平 {flat_cnt}，疑似抓取截断或接口异常"
        )
        return False, msg, summary

    if up_cnt == 0 and down_cnt == 0:
        msg = f"涨跌家数全为 0（共 {total} 只），行情字段异常"
        return False, msg, summary

    msg = f"校验通过！实际 涨 {up_cnt} / 跌 {down_cnt} / 平 {flat_cnt}（共 {total} 只）"
    return True, msg, summary


def load_existing_cache() -> dict | None:
    if not os.path.exists(CACHE_PATH):
        return None
    try:
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("records"), list):
            return data
    except Exception:
        pass
    return None


def main():
    parser = argparse.ArgumentParser(description="抓取并校验今日全市场行情缓存")
    parser.add_argument("--force", action="store_true", help="强制重新抓取并校验")
    parser.add_argument("--check", action="store_true", help="仅校验本地缓存是否符合有效性要求")
    parser.add_argument("--tolerance", type=int, default=15, help="保留兼容参数（已不再用于硬卡涨跌家数）")
    parser.add_argument("--min-total", type=int, default=MIN_VALID_TOTAL, help="全市场有效总条数下限")
    parser.add_argument("--skip-verify", action="store_true", help="跳过有效性校验直接写入")
    args = parser.parse_args()

    today_str = today_bj_str()
    existing = load_existing_cache()

    if args.check:
        if not existing:
            print(f"[{now_bj_str()}] ❌ 未找到本地缓存: {CACHE_PATH}")
            sys.exit(1)
        ok, msg, _ = verify_market_data(existing.get("records", []), min_total=args.min_total)
        print(f"[{now_bj_str()}] {'✅' if ok else '❌'} {msg}")
        sys.exit(0 if ok else 1)

    if existing and not args.force:
        ok, msg, _ = verify_market_data(existing.get("records", []), min_total=args.min_total)
        if ok and existing.get("date") == today_str:
            print(f"[{now_bj_str()}] ✅ 本地已有今日通过校验的真实缓存，无需重复抓取: {msg}")
            return

    source = ""
    records = []
    try:
        print(f"[{now_bj_str()}] 正在抓取全市场行情并校验完整性（最低有效样本 >= {args.min_total} 只）...")
        source, records = fetch_from_tencent()
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 腾讯接口异常，尝试备用源（新浪）: {e}")
        source, records = fetch_from_sina()

    if args.skip_verify:
        is_valid = len(records) > 0
        reason = f"已跳过校验，共 {len(records)} 条记录"
        summary = {"actual": {"total": len(records)}}
    else:
        is_valid, reason, summary = verify_market_data(records, min_total=args.min_total)

    if not is_valid:
        print(f"[{now_bj_str()}] ❌ {reason}")
        print(f"[{now_bj_str()}] 🛡️ 判定为无效/残缺数据，已拒绝写入缓存！")
        sys.exit(2)

    payload = {
        "date": today_str,
        "fetched_at": now_bj_str(),
        "source": source,
        "verified": True,
        "verify_message": reason,
        "summary": summary,
        "records": records,
    }
    os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
    tmp_path = f"{CACHE_PATH}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp_path, CACHE_PATH)

    print(f"[{now_bj_str()}] ✅ {reason}")
    print(f"[{now_bj_str()}] ✅ 已保存真实缓存 -> {CACHE_PATH}")


if __name__ == "__main__":
    main()
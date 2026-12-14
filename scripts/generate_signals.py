import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

# 强制国内直连东财/同花顺/腾讯接口，避免本地 v2rayN 系统代理导致请求走海外节点被限流
for _proxy_key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
    os.environ.pop(_proxy_key, None)
os.environ["NO_PROXY"] = "*"

import akshare as ak
import numpy as np
import pandas as pd
import requests

OUTPUT_PATH = os.path.join("public", "data", "market_state.json")
MAX_SNAPSHOT_DAYS = 30
BJ_TZ = timezone(timedelta(hours=8))

METHODOLOGY_NOTE = {
    "source": "东方财富 / 同花顺口径（AKShare 直连，含腾讯行情兜底）",
    "disclaimer": "数据来源：东方财富 & 同花顺口径（AKShare）| 仅供观察与学习，不构成投资建议",
    "universe": "沪深京全部 A 股（60/68/00/30/43/83/87/92），排除 ST/*ST、退市整理期、成交量为 0 的停牌股",
    "limit_rule": "优先采用东财/同花顺官方涨停池与炸板池统计，辅以板块理论涨跌停价校验（排除 N/C 新股）",
    "streak_rule": "直接采用东方财富/同花顺连板天数统计，与商业看盘终端高度一致",
}


def now_bj() -> datetime:
    return datetime.now(BJ_TZ)


def now_bj_str() -> str:
    return now_bj().strftime("%Y-%m-%d %H:%M:%S")


def today_bj_str() -> str:
    return now_bj().strftime("%Y-%m-%d")


def current_session_label() -> str:
    hm = now_bj().strftime("%H:%M")
    return "mid" if hm < "14:30" else "post"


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


def get_board_limit_ratio(code: str) -> float:
    c = str(code).strip().zfill(6)
    if c.startswith(("30", "68")):
        return 0.20
    if c.startswith(("43", "83", "87", "92")):
        return 0.30
    return 0.10


def calc_limit_prices(prev_close: float, code: str) -> tuple[float, float]:
    ratio = get_board_limit_ratio(code)
    up_px = round(prev_close * (1.0 + ratio) + 1e-8, 2)
    down_px = round(prev_close * (1.0 - ratio) + 1e-8, 2)
    return up_px, down_px


def get_a_share_trade_calendar(target_date: str) -> tuple[bool, list[str]]:
    """校验 target_date 是否为真实交易日，并返回最近 45 个真实交易日"""
    try:
        fn = getattr(ak, "calendar_trade_date_hist_sina", None) or getattr(ak, "tool_trade_date_hist_sina")
        cal_df = fn()
        if cal_df is not None and not cal_df.empty:
            col = "trade_date" if "trade_date" in cal_df.columns else cal_df.columns[0]
            all_trade_days = sorted(pd.to_datetime(cal_df[col]).dt.strftime("%Y-%m-%d").unique().tolist())
            recent_days = [d for d in all_trade_days if d <= target_date][-45:]
            return (target_date in set(all_trade_days)), recent_days
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 交易日历接口调用异常: {e}")

    dt = datetime.strptime(target_date, "%Y-%m-%d")
    if dt.weekday() >= 5:
        return False, []
    try:
        url = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh000001,day,,,50,qfq"
        resp = requests.get(url, headers={"Referer": "https://gu.qq.com/", "User-Agent": "Mozilla/5.0"}, timeout=6)
        raw_list = resp.json().get("data", {}).get("sh000001", {}).get("qfqday") or []
        days = sorted([str(item[0])[:10] for item in raw_list if len(item) >= 2 and str(item[0])[:10] <= target_date])
        return (target_date in set(days)), days[-45:]
    except Exception:
        return False, []


def fetch_tencent_batch_spot() -> pd.DataFrame:
    """备用兜底源：腾讯财经批量快照（自带真实换手率，用于海外 Actions 兜底）"""
    print(f"[{now_bj_str()}] 正在调用腾讯财经全市场批量快照兜底...")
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
        raise RuntimeError("无法获取沪深京 A 股代码列表")
    symbols = [to_exchange_symbol(c) for c in sorted(codes)]
    rows = []
    headers = {"Referer": "https://gu.qq.com/", "User-Agent": "Mozilla/5.0"}
    for i in range(0, len(symbols), 80):
        chunk = symbols[i : i + 80]
        try:
            resp = requests.get(f"https://qt.gtimg.cn/q={','.join(chunk)}", headers=headers, timeout=8)
            for line in resp.content.decode("gbk", errors="ignore").split(";"):
                line = line.strip()
                if not line or '="' not in line:
                    continue
                parts = line.split('="', 1)[1].rstrip('"').split("~")
                if len(parts) < 39:
                    continue
                price = float(parts[3] or 0)
                prev_close = float(parts[4] or 0)
                vol = float(parts[6] or 0)
                if price <= 0 or prev_close <= 0:
                    continue
                rows.append({
                    "代码": str(parts[2]).zfill(6),
                    "名称": str(parts[1]).strip(),
                    "最新价": price,
                    "昨收": prev_close,
                    "今开": float(parts[5] or price),
                    "最高": float(parts[33] or price),
                    "最低": float(parts[34] or price),
                    "涨跌幅": float(parts[32] or 0),
                    "换手率": float(parts[38] or 0),
                    "成交量": vol,
                    "成交额": float(parts[37] or 0) * 10000.0,
                })
        except Exception:
            continue
        time.sleep(0.02)
    if len(rows) < 2000:
        raise RuntimeError(f"腾讯备用行情有效条数不足 ({len(rows)})")
    return pd.DataFrame(rows)


def fetch_spot_data() -> pd.DataFrame:
    """本地优先直连东方财富全市场实时行情（含完整换手率/量比/成交额），海外受限时自动切腾讯"""
    cols = ["代码", "名称", "最新价", "昨收", "今开", "最高", "最低", "涨跌幅", "换手率", "成交量", "成交额"]
    try:
        print(f"[{now_bj_str()}] 正在直连东方财富全市场行情 (stock_zh_a_spot_em)...")
        df_em = ak.stock_zh_a_spot_em()
        if df_em is not None and len(df_em) > 4000:
            for c in cols:
                if c not in df_em.columns:
                    df_em[c] = 0.0
            print(f"[{now_bj_str()}] ✅ 东方财富全市场行情获取成功 ({len(df_em)} 条)")
            return df_em[cols]
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 东方财富主快照请求异常，切换腾讯备用源: {e}")

    return fetch_tencent_batch_spot()[cols]


def fetch_official_zt_and_zb_pools(today_str: str) -> tuple[dict[str, int], int | None]:
    """
    直接读取东方财富/同花顺口径的当日涨停股池 (stock_zt_pool_em) 与炸板股池 (stock_zt_pool_zbgc_em)：
    - 返回 ({股票代码: 连板天数}, 炸板家数)
    - 失败时返回 ({}, None) 自动回退到K线逐日回溯算法
    """
    ymd = today_str.replace("-", "")
    streak_map: dict[str, int] = {}
    broken_cnt: int | None = None
    try:
        zt_df = ak.stock_zt_pool_em(date=ymd)
        if zt_df is not None and not zt_df.empty and "代码" in zt_df.columns:
            streak_col = "连板数" if "连板数" in zt_df.columns else None
            for _, r in zt_df.iterrows():
                c6 = str(r["代码"]).strip().zfill(6)
                st = int(pd.to_numeric(r[streak_col], errors="coerce") or 1) if streak_col else 1
                streak_map[c6] = max(st, 1)
            print(f"[{now_bj_str()}] ✅ 东财/同花顺口径涨停池获取成功 ({len(streak_map)} 只)")
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 涨停池接口未就绪，将使用K线回溯连板: {e}")

    try:
        zb_df = ak.stock_zt_pool_zbgc_em(date=ymd)
        if zb_df is not None:
            broken_cnt = int(len(zb_df))
    except Exception:
        pass

    return streak_map, broken_cnt


def filter_valid_pool(raw_df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    df = raw_df.copy()
    raw_count = len(df)
    df["代码"] = df["代码"].astype(str).str.replace(r"^(sh|sz|bj)", "", regex=True).str.zfill(6)
    df["名称"] = df["名称"].astype(str).str.strip()
    for col in ["最新价", "昨收", "今开", "最高", "最低", "涨跌幅", "换手率", "成交量", "成交额"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    df = df[df["代码"].map(is_a_share_code)].copy()
    in_scope_count = len(df)

    st_or_delist_mask = df["名称"].str.contains(r"ST|退", case=False, regex=True, na=True)
    st_delist_count = int(st_or_delist_mask.sum())
    df = df[~st_or_delist_mask].copy()

    suspended_mask = (df["成交量"] <= 0) | (df["最新价"] <= 0) | (df["昨收"] <= 0)
    suspended_count = int(suspended_mask.sum())
    df = df[~suspended_mask].copy()

    df = df.drop_duplicates(subset=["代码"], keep="first").reset_index(drop=True)
    stats = {
        "raw_count": raw_count,
        "in_scope_count": in_scope_count,
        "excluded_st_delist": st_delist_count,
        "excluded_suspended": suspended_count,
        "valid_sample_count": int(len(df)),
    }
    return df, stats


def fetch_stock_daily_kline(code: str, count: int = 45) -> pd.DataFrame:
    """获取个股前复权日 K 线（本地优先东方财富历史日线，异常时腾讯日线兜底）"""
    try:
        end_d = now_bj().strftime("%Y%m%d")
        start_d = (now_bj() - timedelta(days=max(count * 2, 35))).strftime("%Y%m%d")
        hist = ak.stock_zh_a_hist(
            symbol=code,
            period="daily",
            start_date=start_d,
            end_date=end_d,
            adjust="qfq",
        )
        if hist is not None and not hist.empty and len(hist) >= 2:
            out = pd.DataFrame({
                "日期": pd.to_datetime(hist["日期"]).dt.strftime("%Y-%m-%d"),
                "开盘": pd.to_numeric(hist["开盘"], errors="coerce"),
                "收盘": pd.to_numeric(hist["收盘"], errors="coerce"),
                "最高": pd.to_numeric(hist["最高"], errors="coerce"),
                "最低": pd.to_numeric(hist["最低"], errors="coerce"),
                "成交量": pd.to_numeric(hist["成交量"], errors="coerce"),
            }).dropna()
            if len(out) >= 2:
                return out
    except Exception:
        pass

    sym = to_exchange_symbol(code)
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,{count},qfq"
    resp = requests.get(url, headers={"Referer": "https://gu.qq.com/", "User-Agent": "Mozilla/5.0"}, timeout=6)
    raw_list = resp.json().get("data", {}).get(sym, {}).get("qfqday") or []
    rows = [
        {
            "日期": str(item[0])[:10],
            "开盘": float(item[1]),
            "收盘": float(item[2]),
            "最高": float(item[3]),
            "最低": float(item[4]),
            "成交量": float(item[5]),
        }
        for item in raw_list
        if len(item) >= 6
    ]
    return pd.DataFrame(rows)

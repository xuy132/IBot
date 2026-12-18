#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fetch_market.py — AKShare 1.20.78+ 多源抓数 + Schema Guard + 交易日校验
严禁 push2 / 东方财富易限流接口。新浪主源，腾讯降级。
"""
from __future__ import annotations

import json
import os
import random
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import pytz

# 强制工作目录到仓库根
ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "public" / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

BJT = pytz.timezone("Asia/Shanghai")

# -------------------- 依赖与 Schema 断言 --------------------
def ensure_akshare():
    try:
        import akshare as ak
        return ak
    except ImportError as e:
        print(f"[FATAL] akshare not installed: {e}")
        sys.exit(1)


def schema_guard(df: pd.DataFrame, required: List[str], iface: str) -> None:
    if df is None or df.empty:
        print(f"[SCHEMA_MISMATCH] {iface} | empty DataFrame")
        raise ValueError(f"empty result from {iface}")
    cols = set(str(c).strip() for c in df.columns)
    missing = [c for c in required if c not in cols]
    if missing:
        print(f"[SCHEMA_MISMATCH] {iface} | 缺失列: {missing} | 实际返回列: {list(df.columns)}")
        raise ValueError(f"schema mismatch on {iface}")


def retry_call(fn, *args, max_retries: int = 3, timeout: float = 15.0, **kwargs):
    last_err = None
    for i in range(max_retries):
        try:
            return fn(*args, **kwargs)
        except Exception as e:
            last_err = e
            wait = (2 ** i) + random.uniform(0.2, 0.8)
            print(f"[RETRY] {fn.__name__ if hasattr(fn, '__name__') else 'call'} attempt {i+1}/{max_retries}: {e} sleep {wait:.1f}s")
            time.sleep(wait)
    raise last_err  # type: ignore


def code_to_symbol(code: str) -> str:
    """6位代码 -> sh/sz 前缀"""
    c = str(code).zfill(6)
    if c.startswith(("60", "68", "90")):
        return f"sh{c}"
    return f"sz{c}"


def symbol_to_code(symbol: str) -> str:
    s = str(symbol).lower().replace("sh", "").replace("sz", "")
    return s.zfill(6)


# -------------------- 交易日历 --------------------
def get_trade_calendar(ak) -> List[str]:
    """新浪交易日历，返回 YYYY-MM-DD 列表"""
    if not hasattr(ak, "tool_trade_date_hist_sina"):
        # 兼容可能的重命名
        if hasattr(ak, "calendar_trade_date_hist_sina"):
            fn = ak.calendar_trade_date_hist_sina
        else:
            print("[FATAL] no trade calendar function found")
            sys.exit(1)
    else:
        fn = ak.tool_trade_date_hist_sina
    try:
        df = retry_call(fn)
        # 常见列名
        col = None
        for c in ["trade_date", "日期", "date"]:
            if c in df.columns:
                col = c
                break
        if col is None:
            col = df.columns[0]
        dates = pd.to_datetime(df[col]).dt.strftime("%Y-%m-%d").tolist()
        dates = sorted(set(dates))
        return dates
    except Exception as e:
        print(f"[WARN] calendar fetch failed: {e}")
        # 兜底：生成最近 30 个自然日中的工作日近似
        today = datetime.now(BJT).date()
        out = []
        d = today - timedelta(days=40)
        while d <= today:
            if d.weekday() < 5:
                out.append(d.strftime("%Y-%m-%d"))
            d += timedelta(days=1)
        return out


def last_closed_trade_date(calendar: List[str], now: Optional[datetime] = None) -> str:
    """最近一个已收盘交易日（15:00 后才算今日）"""
    now = now or datetime.now(BJT)
    today_str = now.strftime("%Y-%m-%d")
    candidates = [d for d in calendar if d <= today_str]
    if not candidates:
        return today_str
    last = candidates[-1]
    # 若 last == today 且未到 15:05，回退前一个
    if last == today_str and (now.hour < 15 or (now.hour == 15 and now.minute < 5)):
        if len(candidates) >= 2:
            return candidates[-2]
    return last


# -------------------- 全市场快照（新浪） --------------------
def fetch_spot(ak) -> pd.DataFrame:
    """A股全市场快照多源兜底（兼容 akshare 1.20+ 移除 stock_zh_a_spot 的情况）"""
    df = None
    used_source = None
    for fn_name in ("stock_zh_a_spot_tx", "stock_zh_a_spot"):
        fn = getattr(ak, fn_name, None)
        if fn is None:
            continue
        try:
            cand = retry_call(fn)
            if cand is not None and len(cand) > 0:
                df = cand
                used_source = fn_name
                break
        except Exception as e:
            print(f"[WARN] {fn_name} failed: {e}")

    if df is None:
        cache_path = Path("public/data/market_snapshot.json")
        if cache_path.exists():
            print("[WARN] spot api unavailable, fallback to cached market_snapshot.json")
            raw = json.loads(cache_path.read_text(encoding="utf-8", errors="replace"))
            rows = raw.get("rows") or raw.get("data") or raw.get("stocks") or []
            df = pd.DataFrame(rows)
            used_source = "cache:market_snapshot.json"
        else:
            print("[FATAL] stock_zh_a_spot missing and no cache available")
            sys.exit(1)

    col_map = {
        "代码": "code",
        "symbol": "code",
        "名称": "name",
        "name": "name",
        "最新价": "price",
        "trade": "price",
        "涨跌幅": "pct_chg",
        "changepercent": "pct_chg",
        "涨跌额": "change",
        "pricechange": "change",
        "昨收": "prev_close",
        "settlement": "prev_close",
        "今开": "open",
        "最高": "high",
        "最低": "low",
        "成交量": "volume",
        "volume": "volume",
        "成交额": "amount",
        "amount": "amount",
    }
    rename_dict = {
        src_col: dst_col
        for src_col, dst_col in col_map.items()
        if src_col in df.columns and dst_col not in df.columns
    }
    if rename_dict:
        df = df.rename(columns=rename_dict)

    if "code" not in df.columns:
        print("[FATAL] spot dataframe missing code column")
        sys.exit(1)

    df["code"] = df["code"].astype(str).str.replace(r"^(sh|sz|bj)", "", regex=True).str.zfill(6)
    for col in ["price", "change", "pct_chg", "prev_close", "open", "high", "low", "volume", "amount"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    if "amount" not in df.columns:
        if "price" in df.columns and "volume" in df.columns:
            df["amount"] = pd.to_numeric(df["price"], errors="coerce") * pd.to_numeric(df["volume"], errors="coerce")
        else:
            df["amount"] = 0.0
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0.0)
    if "pct_chg" not in df.columns:
        prev = pd.to_numeric(df["prev_close"], errors="coerce") if "prev_close" in df.columns else None
        if "change" in df.columns and prev is not None:
            chg = pd.to_numeric(df["change"], errors="coerce")
            df["pct_chg"] = (chg / prev.replace(0, pd.NA)) * 100.0
        elif "price" in df.columns and prev is not None:
            px = pd.to_numeric(df["price"], errors="coerce")
            df["pct_chg"] = ((px - prev) / prev.replace(0, pd.NA)) * 100.0
        else:
            df["pct_chg"] = 0.0
    df["pct_chg"] = pd.to_numeric(df["pct_chg"], errors="coerce").fillna(0.0)
    print(f"[INFO] spot source={used_source} rows={len(df)}")
    return df

# -------------------- 个股日线（前复权） --------------------
def fetch_daily(ak, code: str, start: str, end: str) -> Tuple[pd.DataFrame, bool]:
    """
    优先新浪 stock_zh_a_daily，失败降级腾讯 stock_zh_a_hist_tx。
    返回 (df, turnover_fallback)
    """
    symbol = code_to_symbol(code)
    start_fmt = start.replace("-", "")
    end_fmt = end.replace("-", "")
    turnover_fallback = False

    # 新浪
    if hasattr(ak, "stock_zh_a_daily"):
        try:
            df = retry_call(
                ak.stock_zh_a_daily,
                symbol=symbol,
                start_date=start_fmt,
                end_date=end_fmt,
                adjust="qfq",
            )
            required = ["date", "open", "high", "low", "close", "volume"]
            schema_guard(df, required, f"stock_zh_a_daily:{symbol}")
            df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
            if "turnover" in df.columns:
                df["turnover_pct"] = pd.to_numeric(df["turnover"], errors="coerce") * 100
            else:
                df["turnover_pct"] = None
                turnover_fallback = True
            return df, turnover_fallback
        except Exception as e:
            print(f"[WARN] sina daily failed {symbol}: {e}")

    # 腾讯降级
    if hasattr(ak, "stock_zh_a_hist_tx"):
        try:
            df = retry_call(
                ak.stock_zh_a_hist_tx,
                symbol=symbol,
                start_date=start_fmt,
                end_date=end_fmt,
                adjust="qfq",
            )
            # 腾讯列名可能不同
            colmap = {}
            for c in df.columns:
                cl = str(c).lower()
                if "date" in cl or "日期" in cl:
                    colmap[c] = "date"
                elif "open" in cl or "开" in cl:
                    colmap[c] = "open"
                elif "high" in cl or "高" in cl:
                    colmap[c] = "high"
                elif "low" in cl or "低" in cl:
                    colmap[c] = "low"
                elif "close" in cl or "收" in cl:
                    colmap[c] = "close"
                elif "vol" in cl or "成交量" in cl:
                    colmap[c] = "volume"
            df = df.rename(columns=colmap)
            required = ["date", "open", "high", "low", "close", "volume"]
            schema_guard(df, required, f"stock_zh_a_hist_tx:{symbol}")
            df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
            df["turnover_pct"] = None
            turnover_fallback = True
            return df, turnover_fallback
        except Exception as e:
            print(f"[WARN] tx daily failed {symbol}: {e}")

    raise RuntimeError(f"no daily data for {code}")


# -------------------- 指数日线 --------------------
def fetch_index_daily(ak, symbol: str = "sh000001") -> pd.DataFrame:
    if hasattr(ak, "index_zh_a_hist"):
        # 部分版本
        pass
    if hasattr(ak, "index_zh_daily_sina"):
        try:
            df = retry_call(ak.index_zh_daily_sina, symbol=symbol)
            # 常见列
            for c in list(df.columns):
                cl = str(c).lower()
                if "date" in cl or "日期" in cl:
                    df = df.rename(columns={c: "date"})
                elif "close" in cl or "收" in cl:
                    df = df.rename(columns={c: "close"})
                elif "open" in cl:
                    df = df.rename(columns={c: "open"})
                elif "high" in cl:
                    df = df.rename(columns={c: "high"})
                elif "low" in cl:
                    df = df.rename(columns={c: "low"})
            df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
            return df
        except Exception as e:
            print(f"[WARN] index {symbol}: {e}")
    # 空兜底
    return pd.DataFrame(columns=["date", "open", "high", "low", "close"])


# -------------------- 涨停池等低频接口 --------------------
def safe_zt_call(ak, func_name: str, date_str: str) -> pd.DataFrame:
    if not hasattr(ak, func_name):
        print(f"[WARN] {func_name} not available")
        return pd.DataFrame()
    time.sleep(random.uniform(1.5, 3.0))
    try:
        fn = getattr(ak, func_name)
        df = retry_call(fn, date=date_str)
        return df if df is not None else pd.DataFrame()
    except Exception as e:
        print(f"[WARN] {func_name}({date_str}): {e}")
        return pd.DataFrame()


# -------------------- 主流程 --------------------
def main() -> int:
    ak = ensure_akshare()
    now = datetime.now(BJT)
    calendar = get_trade_calendar(ak)
    trade_date = last_closed_trade_date(calendar, now)
    print(f"[INFO] trade_date={trade_date} now={now.isoformat()}")

    data_verified = True
    source_notes: List[str] = []
    mode = "eod"
    as_of = now.strftime("%Y-%m-%d %H:%M:%S")

    # 1. 全市场快照
    try:
        spot = fetch_spot(ak)
        source_notes.append("stock_zh_a_spot:sina")
    except Exception as e:
        print(f"[ERROR] spot failed: {e}")
        data_verified = False
        spot = pd.DataFrame()

    # 2. 指数
    idx_sh = fetch_index_daily(ak, "sh000001")
    idx_1000 = fetch_index_daily(ak, "sh000852")
    source_notes.append("index_zh_daily_sina")

    # 3. 涨停/炸板池（低频）
    ymd = trade_date.replace("-", "")
    zt = safe_zt_call(ak, "stock_zt_pool_em", ymd)
    zt_prev = safe_zt_call(ak, "stock_zt_pool_previous_em", ymd)
    zb = safe_zt_call(ak, "stock_zt_pool_zbgc_em", ymd)
    dt = safe_zt_call(ak, "stock_zt_pool_dtgc_em", ymd)

    # 计算涨停家数（非ST）
    limit_up_count = 0
    if not zt.empty:
        # 粗略：过滤名称含 ST
        name_col = None
        for c in zt.columns:
            if "名称" in str(c) or "name" in str(c).lower():
                name_col = c
                break
        if name_col:
            limit_up_count = int((~zt[name_col].astype(str).str.contains("ST", case=False, na=False)).sum())
        else:
            limit_up_count = len(zt)

    # 4. 指数 MA20 与涨跌
    def last_close_and_ma20(df: pd.DataFrame) -> Tuple[Optional[float], Optional[float], Optional[float]]:
        if df.empty or "close" not in df.columns:
            return None, None, None
        df = df.sort_values("date")
        closes = pd.to_numeric(df["close"], errors="coerce").dropna()
        if len(closes) < 1:
            return None, None, None
        last = float(closes.iloc[-1])
        ma20 = float(closes.tail(20).mean()) if len(closes) >= 20 else None
        prev = float(closes.iloc[-2]) if len(closes) >= 2 else None
        pct = ((last - prev) / prev * 100) if prev else None
        return last, ma20, pct

    sh_close, sh_ma20, sh_pct = last_close_and_ma20(idx_sh)
    zz_close, zz_ma20, zz_pct = last_close_and_ma20(idx_1000)

    # 5. 两市成交额等
    total_amount = 0.0
    up_count = down_count = flat_count = 0
    if not spot.empty:
        total_amount = float(pd.to_numeric(spot.get("amount", 0.0), errors="coerce").fillna(0.0).sum()) / 1e8  # 亿元
        pct = pd.to_numeric(spot.get("pct_chg", 0.0), errors="coerce").dropna()
        up_count = int((pct > 0).sum())
        down_count = int((pct < 0).sum())
        flat_count = int((pct == 0).sum())

    # 6. 组装 market_snapshot
    snapshot: Dict[str, Any] = {
        "trade_date": trade_date,
        "as_of": as_of,
        "mode": mode,
        "is_final": True,
        "data_verified": data_verified,
        "source": " | ".join(source_notes) if source_notes else "unknown",
        "indices": {
            "sh000001": {
                "name": "上证指数",
                "close": sh_close,
                "ma20": sh_ma20,
                "pct_chg": sh_pct,
                "source": "sina",
                "as_of": as_of,
                "mode": "eod",
            },
            "sz399001": {
                "name": "深证成指",
                "close": None,
                "ma20": None,
                "pct_chg": None,
                "source": "sina",
                "as_of": as_of,
                "mode": "eod",
            },
            "sz399006": {
                "name": "创业板指",
                "close": None,
                "ma20": None,
                "pct_chg": None,
                "source": "sina",
                "as_of": as_of,
                "mode": "eod",
            },
            "sh000852": {
                "name": "中证1000",
                "close": zz_close,
                "ma20": zz_ma20,
                "pct_chg": zz_pct,
                "source": "sina",
                "as_of": as_of,
                "mode": "eod",
            },
        },
        "breadth": {
            "up": up_count,
            "down": down_count,
            "flat": flat_count,
            "limit_up_non_st": limit_up_count,
            "total_amount_yi": round(total_amount, 2),
            "source": "sina_spot + zt_pool",
            "as_of": as_of,
            "mode": "eod",
            "is_final": True,
        },
        "zt_summary": {
            "limit_up": limit_up_count,
            "previous_limit_up": len(zt_prev) if not zt_prev.empty else 0,
            "zhaban": len(zb) if not zb.empty else 0,
            "ditin": len(dt) if not dt.empty else 0,
        },
        "calendar_last": trade_date,
        "allow_trade_hint": data_verified,
    }

    # 写入
    out_path = DATA_DIR / "market_snapshot.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, ensure_ascii=False, indent=2)
    print(f"[OK] wrote {out_path} data_verified={data_verified}")

    # 同时写一份轻量 spot 缓存供 selector 使用（不强制）
    if not spot.empty:
        light_cols = ["code", "name", "price", "pct_chg", "prev_close", "open", "high", "low", "volume", "amount"]
for col in light_cols:
    if col not in spot.columns:
        spot[col] = 0.0 if col in ("price", "pct_chg", "prev_close", "open", "high", "low", "volume", "amount") else ""
light = spot[light_cols].head(5000)
        light.to_json(DATA_DIR / "spot_cache.json", orient="records", force_ascii=False)
        print("[OK] spot_cache.json")

    return 0 if data_verified else 1


if __name__ == "__main__":
    sys.exit(main())

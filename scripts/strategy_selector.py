#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
strategy_selector.py — STRONG_PULLBACK_5D 强势首板后缩量回踩低吸（5日版）
漏斗预剪枝 + 硬过滤 + 止盈止损与 5 日到期锚全部写死在 Python。
"""
from __future__ import annotations

import json
import random
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import pytz

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "public" / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
BJT = pytz.timezone("Asia/Shanghai")

MAX_CANDIDATES = 2
MAX_DAILY_REQUESTS = 120
REQUEST_INTERVAL = 0.30


def ensure_akshare():
    import akshare as ak
    return ak


def code_to_symbol(code: str) -> str:
    c = str(code).zfill(6)
    if c.startswith(("60", "68", "90")):
        return f"sh{c}"
    return f"sz{c}"


def is_main_board(code: str) -> bool:
    c = str(code).zfill(6)
    return c.startswith(("60", "00"))


def is_chinext(code: str) -> bool:
    return str(code).zfill(6).startswith("30")


def limit_up_threshold(code: str) -> float:
    """主板 9.8%，创业板 19.8%（用于历史涨停识别）"""
    if is_chinext(code):
        return 19.8
    return 9.8


def calc_high_low_limit(prev_close: float, code: str) -> Tuple[float, float]:
    """自主计算涨跌停价"""
    c = str(code).zfill(6)
    if c.startswith("30"):
        high = round(prev_close * 1.20, 2)
        low = round(prev_close * 0.80, 2)
    else:
        high = round(prev_close * 1.10, 2)
        low = round(prev_close * 0.90, 2)
    return high, low


def schema_guard(df: pd.DataFrame, required: List[str], iface: str) -> None:
    if df is None or df.empty:
        raise ValueError(f"empty {iface}")
    cols = set(str(c).strip() for c in df.columns)
    missing = [c for c in required if c not in cols]
    if missing:
        print(f"[SCHEMA_MISMATCH] {iface} | 缺失: {missing} | 实际: {list(df.columns)}")
        raise ValueError("schema mismatch")


def fetch_daily(ak, code: str, start: str, end: str) -> Tuple[pd.DataFrame, bool]:
    symbol = code_to_symbol(code)
    start_fmt = start.replace("-", "")
    end_fmt = end.replace("-", "")
    turnover_fallback = False

    if hasattr(ak, "stock_zh_a_daily"):
        try:
            df = ak.stock_zh_a_daily(symbol=symbol, start_date=start_fmt, end_date=end_fmt, adjust="qfq")
            schema_guard(df, ["date", "open", "high", "low", "close", "volume"], f"daily:{symbol}")
            df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
            if "turnover" in df.columns:
                df["turnover_pct"] = pd.to_numeric(df["turnover"], errors="coerce") * 100
            else:
                df["turnover_pct"] = None
                turnover_fallback = True
            return df.sort_values("date").reset_index(drop=True), turnover_fallback
        except Exception as e:
            print(f"[WARN] sina daily {symbol}: {e}")

    if hasattr(ak, "stock_zh_a_hist_tx"):
        try:
            df = ak.stock_zh_a_hist_tx(symbol=symbol, start_date=start_fmt, end_date=end_fmt, adjust="qfq")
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
            schema_guard(df, ["date", "open", "high", "low", "close", "volume"], f"tx:{symbol}")
            df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
            df["turnover_pct"] = None
            return df.sort_values("date").reset_index(drop=True), True
        except Exception as e:
            print(f"[WARN] tx daily {symbol}: {e}")

    raise RuntimeError(f"no daily for {code}")


def load_snapshot() -> Dict[str, Any]:
    p = DATA_DIR / "market_snapshot.json"
    if not p.exists():
        return {}
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def load_spot_cache() -> pd.DataFrame:
    p = DATA_DIR / "spot_cache.json"
    if p.exists():
        return pd.read_json(p)
    return pd.DataFrame()


def get_trade_dates_around(ak, end_date: str, lookback: int = 30) -> List[str]:
    """获取 end_date 及之前的交易日列表"""
    try:
        if hasattr(ak, "tool_trade_date_hist_sina"):
            df = ak.tool_trade_date_hist_sina()
        elif hasattr(ak, "calendar_trade_date_hist_sina"):
            df = ak.calendar_trade_date_hist_sina()
        else:
            raise RuntimeError("no calendar")
        col = None
        for c in ["trade_date", "日期", "date"]:
            if c in df.columns:
                col = c
                break
        if col is None:
            col = df.columns[0]
        dates = sorted(pd.to_datetime(df[col]).dt.strftime("%Y-%m-%d").unique().tolist())
        dates = [d for d in dates if d <= end_date]
        return dates[-lookback:]
    except Exception:
        # 兜底
        d = datetime.strptime(end_date, "%Y-%m-%d")
        out = []
        for i in range(lookback * 2):
            dd = d - timedelta(days=i)
            if dd.weekday() < 5:
                out.append(dd.strftime("%Y-%m-%d"))
            if len(out) >= lookback:
                break
        return sorted(out)


def ma(series: pd.Series, n: int) -> float:
    s = pd.to_numeric(series, errors="coerce").dropna()
    if len(s) < n:
        return float("nan")
    return float(s.tail(n).mean())


def main() -> int:
    ak = ensure_akshare()
    snap = load_snapshot()
    trade_date = snap.get("trade_date") or datetime.now(BJT).strftime("%Y-%m-%d")
    data_verified = bool(snap.get("data_verified", False))
    breadth = snap.get("breadth") or {}
    indices = snap.get("indices") or {}

    print(f"[INFO] selector trade_date={trade_date} verified={data_verified}")

    # 市场门控
    limit_up_non_st = int(breadth.get("limit_up_non_st") or 0)
    sh = indices.get("sh000001") or {}
    zz = indices.get("sh000852") or {}
    sh_close = sh.get("close")
    sh_ma20 = sh.get("ma20")
    zz_close = zz.get("close")
    zz_ma20 = zz.get("ma20")

    market_ok = True
    gate_reason = ""
    if limit_up_non_st < 30:
        market_ok = False
        gate_reason = f"limit_up_non_st={limit_up_non_st}<30"
    if sh_close is not None and sh_ma20 is not None and sh_close < sh_ma20:
        if zz_close is not None and zz_ma20 is not None and zz_close < zz_ma20:
            market_ok = False
            gate_reason = (gate_reason + "; " if gate_reason else "") + "SH & ZZ1000 both below MA20"

    candidates: List[Dict[str, Any]] = []
    if not market_ok or not data_verified:
        print(f"[GATE] market_ok={market_ok} reason={gate_reason} -> empty pool")
        out = {
            "trade_date": trade_date,
            "strategy": "STRONG_PULLBACK_5D",
            "data_verified": data_verified,
            "market_gate_ok": market_ok,
            "gate_reason": gate_reason,
            "candidates": [],
            "as_of": datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S"),
            "mode": "eod",
        }
        with open(DATA_DIR / "selector_raw.json", "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        return 0

    # 漏斗预剪枝：从 spot 取候选池
    spot = load_spot_cache()
    if spot.empty:
        try:
            spot = ak.stock_zh_a_spot()
            spot = spot.rename(columns={
                "代码": "code", "名称": "name", "最新价": "price", "涨跌幅": "pct_chg",
                "昨收": "prev_close", "今开": "open", "最高": "high", "最低": "low",
                "成交量": "volume", "成交额": "amount",
            })
            spot["code"] = spot["code"].astype(str).str.zfill(6)
        except Exception as e:
            print(f"[ERROR] spot: {e}")
            data_verified = False
            spot = pd.DataFrame()

    if spot.empty:
        out = {
            "trade_date": trade_date,
            "strategy": "STRONG_PULLBACK_5D",
            "data_verified": False,
            "market_gate_ok": market_ok,
            "candidates": [],
            "as_of": datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S"),
        }
        with open(DATA_DIR / "selector_raw.json", "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        return 1

    # 硬过滤
    def keep_row(r) -> bool:
        code = str(r["code"]).zfill(6)
        name = str(r.get("name", ""))
        if "ST" in name.upper() or "*ST" in name.upper():
            return False
        if code.startswith(("688", "8", "4", "92")):  # 科创/北交
            return False
        price = float(r.get("price") or 0)
        if not (5.0 <= price <= 45.0):
            return False
        pct = float(r.get("pct_chg") or 0)
        # 当日涨幅 > 3% 或跌幅 > 6% 非回踩
        if pct > 3.0 or pct < -6.0:
            return False
        return True

    pool = spot[spot.apply(keep_row, axis=1)].copy()
    pool = pool.head(MAX_DAILY_REQUESTS)
    print(f"[INFO] prefilter pool size={len(pool)}")

    trade_dates = get_trade_dates_around(ak, trade_date, 25)
    if trade_date not in trade_dates:
        trade_dates.append(trade_date)
        trade_dates = sorted(set(trade_dates))

    # 需要至少 T-7 到 T
    if len(trade_dates) < 10:
        print("[WARN] insufficient trade dates")
        data_verified = False

    start_hist = trade_dates[0] if trade_dates else (datetime.strptime(trade_date, "%Y-%m-%d") - timedelta(days=40)).strftime("%Y-%m-%d")

    scored: List[Dict[str, Any]] = []
    req_count = 0

    for _, row in pool.iterrows():
        if req_count >= MAX_DAILY_REQUESTS:
            break
        code = str(row["code"]).zfill(6)
        name = str(row.get("name", ""))
        try:
            df, turnover_fb = fetch_daily(ak, code, start_hist, trade_date)
            req_count += 1
            time.sleep(REQUEST_INTERVAL)
        except Exception as e:
            print(f"[SKIP] {code}: {e}")
            continue

        if df.empty or len(df) < 12:
            continue

        df = df[df["date"] <= trade_date].copy()
        if df.empty:
            continue
        last = df.iloc[-1]
        if str(last["date"]) != trade_date:
            # 无当日数据则跳过
            continue

        close = float(last["close"])
        open_ = float(last["open"])
        high = float(last["high"])
        low = float(last["low"])
        vol = float(last["volume"])
        prev_close = float(df.iloc[-2]["close"]) if len(df) >= 2 else close

        # 振幅
        amp = (high - low) / prev_close * 100 if prev_close else 0
        if amp > 6.5:
            continue
        # 非跌停
        _, low_limit = calc_high_low_limit(prev_close, code)
        if close <= low_limit * 1.001:
            continue

        # 找 T-7 到 T-2 的涨停日
        hist = df.iloc[:-1].tail(8)  # 大约 T-1 到更早
        limit_days = []
        thr = limit_up_threshold(code)
        for i in range(len(hist)):
            r = hist.iloc[i]
            pc = float(hist.iloc[i - 1]["close"]) if i > 0 else float(r["open"])
            if pc <= 0:
                continue
            pct = (float(r["close"]) - pc) / pc * 100
            if pct >= thr:
                to = r.get("turnover_pct")
                if to is not None and not pd.isna(to) and float(to) < 5.0 and not turnover_fb:
                    continue  # 无量一字排除（有换手率时）
                limit_days.append({
                    "date": str(r["date"]),
                    "open": float(r["open"]),
                    "high": float(r["high"]),
                    "low": float(r["low"]),
                    "close": float(r["close"]),
                    "volume": float(r["volume"]),
                    "turnover_pct": float(to) if to is not None and not pd.isna(to) else None,
                })

        if not limit_days:
            continue

        # 取最近一次涨停
        zt = limit_days[-1]
        zt_vol = zt["volume"]
        if zt_vol <= 0:
            continue
        vol_ratio = vol / zt_vol
        if vol_ratio > 0.55:
            continue

        # 收盘价 > 涨停日开盘价
        if close <= zt["open"]:
            continue

        # MA10
        ma10 = ma(df["close"], 10)
        if pd.isna(ma10) or ma10 <= 0:
            continue
        dev = (close - ma10) / ma10
        if not (-0.015 <= dev <= 0.020):
            continue

        # alpha_score
        vol_score = (1 - min(vol_ratio, 1.0)) * 40
        ma_score = (1 - min(abs(dev) * 10, 1.0)) * 35
        sector_rank_score = 0.5  # 无板块数据时中性
        alpha = vol_score + ma_score + sector_rank_score * 25

        entry_ref = round(close, 2)
        stop_loss = round(max(zt["low"], entry_ref * 0.945), 2)
        take_profit = round(entry_ref * 1.10, 2)
        breakeven_trigger = round(entry_ref * 1.05, 2)

        # 第 5 个交易日到期
        try:
            idx = trade_dates.index(trade_date)
            expire_idx = min(idx + 5, len(trade_dates) - 1)
            # 实际持仓从次日买入起算 5 日，这里用 trade_date 后第 5 个交易日
            future = [d for d in trade_dates if d > trade_date]
            if len(future) >= 5:
                expire_trade_date = future[4]
            elif future:
                expire_trade_date = future[-1]
            else:
                expire_trade_date = trade_date
        except Exception:
            expire_trade_date = trade_date

        scored.append({
            "code": code,
            "name": name,
            "entry_ref_price": entry_ref,
            "stop_loss_price": stop_loss,
            "take_profit_price": take_profit,
            "breakeven_trigger_price": breakeven_trigger,
            "expire_trade_date": expire_trade_date,
            "alpha_score": round(alpha, 2),
            "vol_ratio": round(vol_ratio, 3),
            "ma10_dev": round(dev * 100, 2),
            "limit_up_date": zt["date"],
            "limit_up_low": zt["low"],
            "turnover_fallback": turnover_fb,
            "status": "PENDING_PREMARKET",
            "strategy": "STRONG_PULLBACK_5D",
        })

    scored.sort(key=lambda x: x["alpha_score"], reverse=True)
    candidates = scored[:MAX_CANDIDATES]
    print(f"[OK] candidates={len(candidates)} from {req_count} requests")

    out = {
        "trade_date": trade_date,
        "strategy": "STRONG_PULLBACK_5D",
        "data_verified": data_verified,
        "market_gate_ok": market_ok,
        "gate_reason": gate_reason,
        "candidates": candidates,
        "as_of": datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S"),
        "mode": "eod",
        "source": "sina_daily/tx_fallback + spot",
    }
    with open(DATA_DIR / "selector_raw.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    return 0 if data_verified else 1


if __name__ == "__main__":
    sys.exit(main())

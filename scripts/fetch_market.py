#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
盘后真值抓取 + 交易日严格校验 + 非 push2 降级兜底。
失败 / 空表 / 缺关键字段 → data_verified=false，禁止造假/插值/旧快照冒充。
时区统一 Asia/Shanghai。
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import pytz
import requests

BJ = pytz.timezone("Asia/Shanghai")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "public", "data")
SNAPSHOT_PATH = os.path.join(DATA_DIR, "market_snapshot.json")
COOLDOWN_PATH = os.path.join(ROOT, ".cache", "push2_cooldown.json")

REQUIRED_INDEX_CODES = ("sh000001", "sz399001", "sz399006", "sh000688")
THROTTLE_KEYWORDS = (
    "push2",
    "限流",
    "断开",
    "连接",
    "timeout",
    "timed out",
    "429",
    "too many requests",
    "connection aborted",
    "remote end closed",
    "max retries exceeded",
)


def now_bj() -> datetime:
    return datetime.now(BJ)


def today_str() -> str:
    return now_bj().strftime("%Y-%m-%d")


def ensure_data_dir() -> None:
    os.makedirs(DATA_DIR, exist_ok=True)


def is_throttle_error(msg: str) -> bool:
    low = (msg or "").lower()
    return any(k in low for k in THROTTLE_KEYWORDS)


def load_cooldown() -> Tuple[bool, int]:
    if not os.path.exists(COOLDOWN_PATH):
        return False, 0
    try:
        with open(COOLDOWN_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        remain = float(data.get("blocked_until_ts", 0.0)) - time.time()
        if remain > 0:
            return True, int(remain)
    except Exception:
        pass
    return False, 0


def record_cooldown(reason: str) -> int:
    strikes = 1
    try:
        if os.path.exists(COOLDOWN_PATH):
            with open(COOLDOWN_PATH, "r", encoding="utf-8") as f:
                old = json.load(f)
            if float(old.get("blocked_until_ts", 0.0)) + 1800 > time.time():
                strikes = int(old.get("strikes", 0)) + 1
    except Exception:
        strikes = 1

    cooldown_sec = min(45 * 60, 5 * 60 * (2 ** min(strikes - 1, 3)))
    try:
        os.makedirs(os.path.dirname(COOLDOWN_PATH), exist_ok=True)
        with open(COOLDOWN_PATH, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "blocked_until_ts": time.time() + cooldown_sec,
                    "strikes": strikes,
                    "last_reason": reason[:300],
                    "updated_at": now_bj().isoformat(timespec="seconds"),
                },
                f,
                ensure_ascii=False,
                indent=2,
            )
    except Exception:
        pass
    return cooldown_sec


def fail_snapshot(reason: str, trade_date: Optional[str] = None) -> Dict[str, Any]:
    return {
        "data_verified": False,
        "fail_reason": reason,
        "trade_date": trade_date,
        "as_of": now_bj().isoformat(timespec="seconds"),
        "mode": "missing",
        "source": "fetch_market",
        "indices": {},
        "breadth": {},
        "limit_up_pool": [],
        "limit_down_pool": [],
        "board_ladder": [],
        "prev_limit_up_performance": {
            "mode": "missing",
            "sample_size": 0,
            "items": [],
            "note": "抓取失败，禁止使用旧日数据冒充",
        },
    }


def _normalize_trade_dates(df) -> Tuple[Optional[List[str]], Optional[str]]:
    if df is None or getattr(df, "empty", True):
        return None, "交易日历接口返回空表"

    cols = list(df.columns)
    candidates = ("trade_date", "日历日期", "date", "日期", "trading_date", "tradeDate")
    col = next((name for name in candidates if name in df.columns), None)
    if col is None:
        if len(cols) == 1:
            col = cols[0]
        else:
            print(f"[fetch_market] 交易日历列名未识别，实际字段: {cols}", file=sys.stderr)
            return None, f"无法识别交易日历日期列，字段={cols}"

    normalized: List[str] = []
    for raw in df[col].astype(str).str.strip().tolist():
        s = raw.replace("/", "-").replace(".", "-")
        if len(s) == 8 and s.isdigit():
            s = f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
        s = s.split(" ")[0].split("T")[0][:10]
        if len(s) == 10:
            normalized.append(s)

    dates = sorted(set(normalized))
    if not dates:
        return None, "交易日历解析后无有效日期"
    return dates, None


def get_latest_trade_date() -> Tuple[Optional[str], Optional[str]]:
    import akshare as ak

    df = None
    errors: List[str] = []
    for name in ("calendar_trade_date_hist_sina", "tool_trade_date_hist_sina"):
        fn = getattr(ak, name, None)
        if fn is None:
            continue
        try:
            df = fn()
            if df is not None and not getattr(df, "empty", True):
                break
            errors.append(f"{name}: 返回空表")
            df = None
        except Exception as e:
            errors.append(f"{name}: {type(e).__name__}: {e}")
            df = None

    if df is None:
        return None, "; ".join(errors) or "交易日历接口不可用"

    print(f"[fetch_market] 交易日历字段: {list(df.columns)}", file=sys.stderr)
    dates, err = _normalize_trade_dates(df)
    if err or not dates:
        return None, err or "交易日历无有效历史日期"

    today = today_str()
    past = [d for d in dates if d <= today]
    if not past:
        return None, "交易日历无 <= 今日 的有效日期"
    return past[-1], None


def fetch_indices_tencent() -> Tuple[Dict[str, Any], Optional[str]]:
    """非 push2 降级：腾讯 qt.gtimg.cn 拉四大指数"""
    url = "https://qt.gtimg.cn/q=" + ",".join(REQUIRED_INDEX_CODES)
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"},
            timeout=15,
        )
        resp.encoding = "gbk"
        text = resp.text or ""
    except Exception as e:
        return {}, f"tencent_qt 请求失败: {type(e).__name__}: {e}"

    result: Dict[str, Any] = {}
    as_of = now_bj().isoformat(timespec="seconds")
    for line in text.splitlines():
        m = re.match(r'^v_([a-z0-9]+)="(.*)";?$', line.strip())
        if not m:
            continue
        code, payload = m.group(1), m.group(2)
        if code not in REQUIRED_INDEX_CODES:
            continue
        parts = payload.split("~")
        if len(parts) < 33:
            continue
        try:
            price = float(parts[3] or 0)
            prev_close = float(parts[4] or 0)
            pct = float(parts[32] or 0)
            if pct == 0.0 and prev_close > 0 and price > 0:
                pct = (price - prev_close) / prev_close * 100.0
            amount = float(parts[37] or 0) * 10000.0 if len(parts) > 37 else 0.0
            result[code] = {
                "code": code,
                "name": parts[1],
                "price": price,
                "pct": round(pct, 4),
                "amount": amount,
                "source": "tencent_qt",
                "as_of": as_of,
                "mode": "degraded",
            }
        except Exception:
            continue

    if len(result) < 3:
        return result, f"tencent_qt 指数条数不足: {len(result)}"
    return result, None


def fetch_indices() -> Tuple[Dict[str, Any], Optional[str]]:
    """四大指数快照：优先 akshare push2，冷却/失败时自动降级到 tencent_qt"""
    blocked, remain = load_cooldown()
    if blocked:
        fallback, fb_err = fetch_indices_tencent()
        if fallback:
            return fallback, f"push2 冷却中（剩余约 {remain}s），已降级 tencent_qt"
        return {}, f"push2 冷却中（剩余约 {remain}s）；{fb_err}"

    try:
        import akshare as ak

        df = None
        used_api = ""
        errors: List[str] = []
        for name in ("index_zh_spot_em", "stock_zh_index_spot_em"):
            fn = getattr(ak, name, None)
            if fn is None:
                continue
            try:
                try:
                    df = fn(symbol="沪深重要指数")
                except TypeError:
                    df = fn()
                if df is not None and not getattr(df, "empty", True):
                    used_api = name
                    break
                errors.append(f"{name}: 空表")
                df = None
            except Exception as e:
                msg = f"{name}: {type(e).__name__}: {e}"
                errors.append(msg)
                if is_throttle_error(msg):
                    cd = record_cooldown(msg)
                    fallback, fb_err = fetch_indices_tencent()
                    if fallback:
                        return fallback, f"push2 限流暂停 {cd}s，已降级 tencent_qt"
                    return {}, f"push2 限流暂停 {cd}s；{fb_err}"

        if df is None:
            fallback, fb_err = fetch_indices_tencent()
            if fallback:
                return fallback, f"akshare 指数空表，已降级 tencent_qt"
            return {}, "; ".join(errors) + (f"; {fb_err}" if fb_err else "")

        code_col = next((c for c in ("代码", "symbol", "code") if c in df.columns), None)
        name_col = next((c for c in ("名称", "name") if c in df.columns), None)
        price_col = next((c for c in ("最新价", "price", "close") if c in df.columns), None)
        pct_col = next((c for c in ("涨跌幅", "pct_chg") if c in df.columns), None)
        amount_col = next((c for c in ("成交额", "amount") if c in df.columns), None)
        if not (code_col and price_col):
            return {}, f"指数列不匹配({used_api}): {list(df.columns)}"

        result: Dict[str, Any] = {}
        for code in REQUIRED_INDEX_CODES:
            row = df[df[code_col].astype(str).str.endswith(code[-6:])]
            if row.empty:
                row = df[df[code_col].astype(str).str.lower() == code]
            if row.empty:
                continue
            r = row.iloc[0]
            result[code] = {
                "code": code,
                "name": str(r.get(name_col, "") if name_col else ""),
                "price": float(r.get(price_col, 0) or 0),
                "pct": float(r.get(pct_col, 0) or 0) if pct_col else 0.0,
                "amount": float(r.get(amount_col, 0) or 0) if amount_col else 0.0,
                "source": f"akshare.{used_api}",
                "as_of": now_bj().isoformat(timespec="seconds"),
                "mode": "eod",
            }
        if len(result) < 3:
            return result, f"指数有效条数不足: {len(result)}"
        return result, None
    except Exception as e:
        msg = f"指数抓取失败: {type(e).__name__}: {e}"
        if is_throttle_error(msg):
            record_cooldown(msg)
        fallback, fb_err = fetch_indices_tencent()
        if fallback:
            return fallback, f"{msg}；已降级 tencent_qt"
        return {}, f"{msg}；{fb_err}"


def fetch_breadth_and_limit(trade_date: str) -> Tuple[Dict[str, Any], List[Dict], List[Dict], Optional[str]]:
    breadth: Dict[str, Any] = {
        "limit_up_count": None,
        "limit_down_count": None,
        "total_amount": None,
        "up_count": None,
        "down_count": None,
        "flat_count": None,
        "source": "missing",
        "mode": "missing",
        "as_of": now_bj().isoformat(timespec="seconds"),
    }
    limit_up: List[Dict] = []
    limit_down: List[Dict] = []
    date_compact = trade_date.replace("-", "")

    blocked, remain = load_cooldown()
    if blocked:
        return breadth, [], [], f"push2 冷却中（剩余约 {remain}s），跳过涨跌停与全市场统计"

    try:
        import akshare as ak

        try:
            df_up = ak.stock_zt_pool_em(date=date_compact)
            if df_up is not None and not df_up.empty:
                for _, r in df_up.iterrows():
                    limit_up.append({
                        "code": str(r.get("代码", r.get("code", ""))),
                        "name": str(r.get("名称", r.get("name", ""))),
                        "pct": float(r.get("涨跌幅", r.get("pct", 0)) or 0),
                        "amount": float(r.get("成交额", r.get("amount", 0)) or 0),
                        "first_limit_time": str(r.get("首次封板时间", "")),
                        "last_limit_time": str(r.get("最后封板时间", "")),
                        "open_times": int(r.get("炸板次数", 0) or 0),
                        "source": "akshare.stock_zt_pool_em",
                        "mode": "eod",
                    })
        except Exception as e:
            msg = f"涨停池: {e}"
            print(f"[warn] {msg}", file=sys.stderr)
            if is_throttle_error(msg):
                cd = record_cooldown(msg)
                return breadth, [], [], f"push2 限流暂停 {cd}s"

        try:
            df_down = ak.stock_zt_pool_dtgc_em(date=date_compact)
            if df_down is not None and not df_down.empty:
                for _, r in df_down.iterrows():
                    limit_down.append({
                        "code": str(r.get("代码", r.get("code", ""))),
                        "name": str(r.get("名称", r.get("name", ""))),
                        "pct": float(r.get("涨跌幅", r.get("pct", 0)) or 0),
                        "amount": float(r.get("成交额", r.get("amount", 0)) or 0),
                        "source": "akshare.stock_zt_pool_dtgc_em",
                        "mode": "eod",
                    })
        except Exception as e:
            print(f"[warn] 跌停池: {e}", file=sys.stderr)

        breadth["limit_up_count"] = len(limit_up)
        breadth["limit_down_count"] = len(limit_down)
        breadth["source"] = "akshare.zt_pool"
        breadth["mode"] = "eod"

        try:
            df_a = ak.stock_zh_a_spot_em()
            if df_a is not None and not df_a.empty:
                amount_col = "成交额" if "成交额" in df_a.columns else None
                pct_col = "涨跌幅" if "涨跌幅" in df_a.columns else None
                if amount_col:
                    breadth["total_amount"] = float(df_a[amount_col].fillna(0).sum())
                if pct_col:
                    pcts = df_a[pct_col].fillna(0)
                    breadth["up_count"] = int((pcts > 0).sum())
                    breadth["down_count"] = int((pcts < 0).sum())
                    breadth["flat_count"] = int((pcts == 0).sum())
                breadth["source"] = "akshare.stock_zh_a_spot_em"
        except Exception as e:
            msg = f"全市场统计: {e}"
            print(f"[warn] {msg}", file=sys.stderr)
            if is_throttle_error(msg):
                cd = record_cooldown(msg)
                return breadth, limit_up, limit_down, f"push2 限流暂停 {cd}s"

        return breadth, limit_up, limit_down, None
    except Exception as e:
        return breadth, [], [], f"涨跌停/广度抓取失败: {type(e).__name__}: {e}"


def fetch_board_ladder(limit_up: List[Dict]) -> List[Dict]:
    ladder = []
    for item in limit_up:
        lb = item.get("连续涨停天数") or item.get("连板数") or 1
        try:
            lb = int(lb)
        except Exception:
            lb = 1
        ladder.append({
            "code": item.get("code"),
            "name": item.get("name"),
            "board_count": lb,
            "pct": item.get("pct"),
            "source": item.get("source", "derived"),
            "mode": "eod",
        })
    ladder.sort(key=lambda x: x.get("board_count", 0), reverse=True)
    return ladder[:30]


def build_snapshot(trade_date: str) -> Dict[str, Any]:
    indices, err_idx = fetch_indices()
    breadth, limit_up, limit_down, err_br = fetch_breadth_and_limit(trade_date)
    board_ladder = fetch_board_ladder(limit_up)

    fail_reasons: List[str] = []
    if not indices or len(indices) < 3:
        fail_reasons.append("指数数据不足")
    if breadth.get("total_amount") is None:
        fail_reasons.append("全市场成交额缺失")
    if breadth.get("up_count") is None or breadth.get("down_count") is None:
        fail_reasons.append("涨跌家数缺失")
    if not limit_up and breadth.get("limit_up_count") is None:
        fail_reasons.append("涨停池缺失")
    for e in (err_idx, err_br):
        if e:
            fail_reasons.append(e)

    modes = {v.get("mode") for v in indices.values() if isinstance(v, dict)}
    snapshot_mode = "eod" if modes == {"eod"} else ("degraded" if indices else "missing")

    return {
        "data_verified": len(fail_reasons) == 0,
        "fail_reason": "; ".join(dict.fromkeys(fail_reasons)) if fail_reasons else None,
        "trade_date": trade_date,
        "as_of": now_bj().isoformat(timespec="seconds"),
        "mode": snapshot_mode,
        "source": "fetch_market",
        "indices": indices,
        "breadth": breadth,
        "limit_up_pool": limit_up,
        "limit_down_pool": limit_down,
        "board_ladder": board_ladder,
        "prev_limit_up_performance": {
            "mode": "eod",
            "sample_size": 0,
            "items": [],
            "note": "需昨日涨停池与今日收盘价对齐后计算；当前版本仅占位结构，禁止前端当最终收益展示",
            "source": "pending_calc",
            "as_of": now_bj().isoformat(timespec="seconds"),
        },
        "is_final": snapshot_mode == "eod" and len(fail_reasons) == 0,
    }


def main() -> int:
    ensure_data_dir()
    print(f"[fetch_market] start {now_bj().isoformat()}")

    trade_date, err = get_latest_trade_date()
    if err or not trade_date:
        snap = fail_snapshot(err or "无法确定交易日")
        with open(SNAPSHOT_PATH, "w", encoding="utf-8") as f:
            json.dump(snap, f, ensure_ascii=False, indent=2)
        print(f"[fetch_market] FAIL: {err}", file=sys.stderr)
        return 1

    print(f"[fetch_market] trade_date={trade_date}")
    snap = build_snapshot(trade_date)

    with open(SNAPSHOT_PATH, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=2)

    if not snap["data_verified"]:
        print(f"[fetch_market] data_verified=false reason={snap.get('fail_reason')}", file=sys.stderr)
        return 2

    print(f"[fetch_market] OK trade_date={trade_date} limit_up={len(snap['limit_up_pool'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
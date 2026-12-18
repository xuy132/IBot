from __future__ import annotations

# SAFE_ST_EM_GUARD: ???? push2 ????????????
def _safe_fetch_st_em(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        print(f"[WARN] skip st_em due to rate limit/error: {exc}")
        return None

# SAFE_ST_EM_GUARD: ???? push2 ????????????
def _safe_fetch_st_em(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        print(f"[WARN] skip st_em due to rate limit/error: {exc}")
        return None

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
premarket_check.py — 06:45 BJT 盘前公告/停复牌/ST 排雷 + 离场清单
结果写入 premarket_report.json，严禁覆盖 market_snapshot.json。
"""

import json
import random
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytz

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "public" / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
BJT = pytz.timezone("Asia/Shanghai")

HIGH_RISK_KEYWORDS = [
    "立案", "退市", "减持", "问询", "停牌", "警示", "风险提示",
    "被查", "处罚", "审计意见", "非标", "重大诉讼", "破产",
]


def load_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default if default is not None else {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, obj: Any) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def ensure_akshare():
    try:
        import akshare as ak
        return ak
    except Exception:
        return None


def safe_call(ak, name: str, **kwargs):
    if ak is None or not hasattr(ak, name):
        return None
    time.sleep(random.uniform(1.0, 2.0))
    try:
        return getattr(ak, name)(**kwargs)
    except Exception as e:
        print(f"[WARN] {name}: {e}")
        return None


def check_code(ak, code: str, name: str, trade_date: str) -> Dict[str, Any]:
    """返回排雷结果"""
    result = {
        "code": code,
        "name": name,
        "status": "CLEARED_FOR_AUCTION",
        "reasons": [],
        "manual_check": False,
    }
    ymd = trade_date.replace("-", "")

    # 停复牌
    tfp = safe_call(ak, "stock_tfp_em", date=ymd)
    if tfp is not None and not tfp.empty:
        # 查找代码
        code_col = None
        for c in tfp.columns:
            if "代码" in str(c) or "code" in str(c).lower():
                code_col = c
                break
        if code_col:
            hit = tfp[tfp[code_col].astype(str).str.zfill(6) == code]
            if not hit.empty:
                result["status"] = "REJECTED_PREMARKET"
                result["reasons"].append("停复牌名单")
                return result

    # ST 列表
    st = safe_call(ak, "stock_zh_a_st_em")
    if st is not None and not st.empty:
        code_col = None
        for c in st.columns:
            if "代码" in str(c) or "code" in str(c).lower():
                code_col = c
                break
        if code_col:
            hit = st[st[code_col].astype(str).str.zfill(6) == code]
            if not hit.empty:
                result["status"] = "REJECTED_PREMARKET"
                result["reasons"].append("ST/*ST 风险警示")
                return result

    # 公告
    notice = safe_call(ak, "stock_notice_report", symbol="全部", date=ymd)
    if notice is not None and not notice.empty:
        # 粗匹配标题
        title_col = None
        code_col = None
        for c in notice.columns:
            cl = str(c)
            if "标题" in cl or "title" in cl.lower():
                title_col = c
            if "代码" in cl or "code" in cl.lower():
                code_col = c
        rows = notice
        if code_col:
            rows = notice[notice[code_col].astype(str).str.contains(code[-6:], na=False)]
        if title_col is not None and not rows.empty:
            for _, r in rows.iterrows():
                title = str(r[title_col])
                for kw in HIGH_RISK_KEYWORDS:
                    if kw in title:
                        result["status"] = "REJECTED_PREMARKET"
                        result["reasons"].append(f"公告含高危词:{kw} | {title[:40]}")
                        return result
    elif notice is None:
        result["manual_check"] = True
        result["status"] = "MANUAL_CHECK_REQUIRED"
        result["reasons"].append("公告接口超时/不可用")

    return result


def main() -> int:
    ak = ensure_akshare()
    signal = load_json(DATA_DIR / "signal.json", {})
    ledger = load_json(DATA_DIR / "ledger_state.json", {})
    snap = load_json(DATA_DIR / "market_snapshot.json", {})

    trade_date = signal.get("trade_date") or snap.get("trade_date") or datetime.now(BJT).strftime("%Y-%m-%d")
    # 盘前对应的是“今日”交易日，signal 是昨日盘后生成的
    # 简化：用 signal 的 trade_date 作为计划日，实际运行日由 Actions 决定
    as_of = datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S")

    checked: List[Dict] = []
    for c in signal.get("candidates") or []:
        code = str(c.get("code") or "").zfill(6)
        name = c.get("name") or ""
        if not code:
            continue
        r = check_code(ak, code, name, trade_date)
        r["entry_ref_price"] = c.get("entry_ref_price")
        r["stop_loss_price"] = c.get("stop_loss_price")
        r["take_profit_price"] = c.get("take_profit_price")
        r["alpha_score"] = c.get("alpha_score")
        checked.append(r)

    # 离场清单来自 ledger
    exit_watchlist = ledger.get("exit_watchlist") or []
    # 也把持仓里 pending_exit 的补进去
    for p in ledger.get("positions") or []:
        if p.get("pending_exit_reason"):
            exit_watchlist.append({
                "code": p["code"],
                "name": p.get("name"),
                "shares": p.get("shares"),
                "reason": p["pending_exit_reason"],
                "cost_price": p.get("cost_price"),
                "stop_loss_price": p.get("stop_loss_price"),
                "take_profit_price": p.get("take_profit_price"),
                "breakeven_armed": p.get("breakeven_armed"),
            })

    report = {
        "trade_date": trade_date,
        "as_of": as_of,
        "mode": "premarket",
        "data_verified": bool(signal.get("data_verified", True)),
        "candidates_checked": checked,
        "exit_watchlist": exit_watchlist,
        "allow_trade": bool(ledger.get("allow_trade", True)) and not bool(ledger.get("selector_quarantine")),
        "source": "tfp + st + notice",
        "notes": [],
    }
    if ak is None:
        report["notes"].append("akshare unavailable — all MANUAL_CHECK_REQUIRED")
        for c in checked:
            c["status"] = "MANUAL_CHECK_REQUIRED"
            c["manual_check"] = True

    save_json(DATA_DIR / "premarket_report.json", report)
    print(f"[OK] premarket_report.json checked={len(checked)} exits={len(exit_watchlist)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

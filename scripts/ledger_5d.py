#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ledger_5d.py — 5万本金账本 + 双边税费精算 + 模拟撮合 + 5日倒计时 + 浮盈5%移动保本 + 熔断隔离状态机
所有风控写死在 Python，前端禁止第二套计算。
"""
from __future__ import annotations

import json
import sys
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytz

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "public" / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
BJT = pytz.timezone("Asia/Shanghai")

INITIAL_CASH = 50000.00
MAX_HOLDINGS = 2
MAX_POSITION_PCT = 0.50
MAX_HOLD_DAYS = 5
COMMISSION_RATE = 0.00025
COMMISSION_MIN = 5.0
STAMP_TAX_RATE = 0.0005  # 仅卖出
TRANSFER_FEE_RATE = 0.00001
BREAKEVEN_TRIGGER_PCT = 0.05  # 收盘 >= cost*1.05 或 high >= cost*1.055
BREAKEVEN_STOP_PCT = 0.003  # +0.3%
HARD_STOP_PCT = 0.055  # cost * 0.945
TAKE_PROFIT_PCT = 0.10
MAX_DRAWDOWN = 0.12
MONTHLY_LOSS_LIMIT = 0.08
QUARANTINE_CONSEC_LOSS = 2
QUARANTINE_WINRATE_WINDOW = 10
QUARANTINE_WINRATE_THR = 0.30
QUARANTINE_DAYS = 3


def round2(x: float) -> float:
    return round(float(x) + 1e-10, 2)


def calc_commission(amount: float) -> float:
    return max(amount * COMMISSION_RATE, COMMISSION_MIN)


def calc_transfer(amount: float) -> float:
    return amount * TRANSFER_FEE_RATE


def buy_cost(price: float, shares: int) -> Tuple[float, float, float, float]:
    """返回 (成交额, 佣金, 过户费, 总扣款)"""
    amount = price * shares
    commission = calc_commission(amount)
    transfer = calc_transfer(amount)
    total = amount + commission + transfer
    return amount, commission, transfer, total


def sell_proceeds(price: float, shares: int) -> Tuple[float, float, float, float, float]:
    """返回 (成交额, 佣金, 印花税, 过户费, 净入账)"""
    amount = price * shares
    commission = calc_commission(amount)
    stamp = amount * STAMP_TAX_RATE
    transfer = calc_transfer(amount)
    net = amount - commission - stamp - transfer
    return amount, commission, stamp, transfer, net


def max_shares_for_cash(cash: float, price: float, nav: float) -> int:
    """单票不超过净资产 50%，且为 100 股整数倍，扣费后资金足够"""
    if price <= 0 or cash <= 0:
        return 0
    max_by_nav = nav * MAX_POSITION_PCT
    budget = min(cash, max_by_nav)
    # 估算：预留最低佣金+过户
    rough = budget / (price * (1 + COMMISSION_RATE + TRANSFER_FEE_RATE))
    shares = int(rough // 100) * 100
    while shares >= 100:
        _, _, _, total = buy_cost(price, shares)
        if total <= cash + 1e-6 and total <= max_by_nav + 1e-6:
            return shares
        shares -= 100
    return 0


def load_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default if default is not None else {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, obj: Any) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def default_ledger() -> Dict[str, Any]:
    return {
        "version": 1,
        "initial_capital": INITIAL_CASH,
        "cash": INITIAL_CASH,
        "positions": [],
        "closed_trades": [],
        "pending_buys": [],
        "allow_trade": True,
        "selector_quarantine": False,
        "quarantine_until": None,
        "consec_loss_trades": 0,
        "max_drawdown_pct": 0.0,
        "peak_nav": INITIAL_CASH,
        "monthly_pnl": {},
        "unlock_epoch": 0,
        "data_verified": True,
        "last_trade_date": None,
        "as_of": None,
        "notes": [],
    }


def calc_nav(ledger: Dict[str, Any], marks: Optional[Dict[str, float]] = None) -> float:
    nav = float(ledger.get("cash") or 0)
    for p in ledger.get("positions") or []:
        code = p["code"]
        shares = int(p["shares"])
        px = marks.get(code) if marks else None
        if px is None:
            px = float(p.get("last_close") or p.get("cost_price") or 0)
        nav += px * shares
    return round2(nav)


def update_drawdown(ledger: Dict[str, Any], nav: float) -> None:
    peak = float(ledger.get("peak_nav") or INITIAL_CASH)
    if nav > peak:
        ledger["peak_nav"] = nav
        peak = nav
    dd = (peak - nav) / peak if peak > 0 else 0
    ledger["max_drawdown_pct"] = round(max(float(ledger.get("max_drawdown_pct") or 0), dd), 4)
    if dd >= MAX_DRAWDOWN:
        ledger["allow_trade"] = False
        ledger["notes"] = ledger.get("notes") or []
        ledger["notes"].append(f"MAX_DRAWDOWN_HIT {dd:.2%}")


def month_key(date_str: str) -> str:
    return date_str[:7]


def check_monthly_lock(ledger: Dict[str, Any], trade_date: str) -> None:
    mk = month_key(trade_date)
    mp = ledger.get("monthly_pnl") or {}
    pnl = float(mp.get(mk) or 0)
    if pnl <= -INITIAL_CASH * MONTHLY_LOSS_LIMIT:
        ledger["allow_trade"] = False
        ledger["notes"] = ledger.get("notes") or []
        ledger["notes"].append(f"MONTHLY_LOSS_LOCK {mk} pnl={pnl:.2f}")


def check_quarantine(ledger: Dict[str, Any], trade_date: str) -> None:
    """连续 2 笔亏损 或 近10笔胜率<30%且净值负 -> 隔离"""
    closed = ledger.get("closed_trades") or []
    # 连续亏损交易
    consec = 0
    for t in reversed(closed):
        if float(t.get("net_pnl") or 0) < 0:
            consec += 1
        else:
            break
    ledger["consec_loss_trades"] = consec
    if consec >= QUARANTINE_CONSEC_LOSS:
        ledger["selector_quarantine"] = True
        ledger["allow_trade"] = False
        # 冷静 3 个交易日（简化用日期字符串）
        ledger["quarantine_until"] = trade_date  # 实际由后续交易日推进
        ledger["notes"] = ledger.get("notes") or []
        ledger["notes"].append(f"SELECTOR_QUARANTINE consec_loss={consec}")

    # 近 10 笔胜率
    recent = closed[-QUARANTINE_WINRATE_WINDOW:]
    if len(recent) >= QUARANTINE_WINRATE_WINDOW:
        wins = sum(1 for t in recent if float(t.get("net_pnl") or 0) > 0)
        wr = wins / len(recent)
        nav = calc_nav(ledger)
        if wr < QUARANTINE_WINRATE_THR and nav < INITIAL_CASH:
            ledger["selector_quarantine"] = True
            ledger["allow_trade"] = False
            ledger["notes"] = ledger.get("notes") or []
            ledger["notes"].append(f"SELECTOR_QUARANTINE winrate={wr:.1%} nav={nav}")


def process_exits(ledger: Dict[str, Any], trade_date: str, marks: Dict[str, Dict[str, float]]) -> List[Dict]:
    """
    盘后按收盘价判定次日开盘离场。
    marks: code -> {open, high, low, close, prev_close}
    返回 exit_watchlist（供 premarket / 次日撮合）
    """
    exit_list = []
    positions = ledger.get("positions") or []
    remain = []
    for p in positions:
        code = p["code"]
        m = marks.get(code) or {}
        close = m.get("close")
        high = m.get("high")
        if close is None:
            # 无行情，仅推进 hold_days
            p["hold_days"] = int(p.get("hold_days") or 0) + 1
            remain.append(p)
            continue

        p["last_close"] = close
        p["hold_days"] = int(p.get("hold_days") or 0) + 1
        cost = float(p["cost_price"])
        shares = int(p["shares"])

        # 移动保本：单向不可逆
        if not p.get("breakeven_armed"):
            if (high is not None and high >= cost * 1.055) or (close >= cost * 1.05):
                p["breakeven_armed"] = True
                p["stop_loss_price"] = round2(cost * 1.003)
                p["notes"] = (p.get("notes") or []) + [f"BREAKEVEN_ARMED on {trade_date}"]

        reason = None
        # 优先级：止盈 > 止损 > 时间
        if close >= float(p["take_profit_price"]):
            reason = "REASON_TAKE_PROFIT"
        elif close <= float(p["stop_loss_price"]):
            reason = "REASON_BREAKEVEN_STOP" if p.get("breakeven_armed") else "REASON_HARD_STOP"
        elif p["hold_days"] >= MAX_HOLD_DAYS:
            # 净盈利判断：用收盘估算卖出净收益
            _, _, _, _, net = sell_proceeds(close, shares)
            cost_total = float(p.get("cost_total") or cost * shares)
            net_pnl = net - cost_total
            if net_pnl <= 0:
                reason = "REASON_TIME_STOP"

        if reason:
            exit_list.append({
                "code": code,
                "name": p.get("name"),
                "shares": shares,
                "cost_price": cost,
                "reason": reason,
                "signal_date": trade_date,
                "planned_exit_date": None,  # 次日开盘
                "stop_loss_price": p["stop_loss_price"],
                "take_profit_price": p["take_profit_price"],
                "breakeven_armed": p.get("breakeven_armed", False),
            })
            # 不在当日平仓，标记待次日开盘卖
            p["pending_exit_reason"] = reason
            p["pending_exit_date"] = trade_date
        remain.append(p)

    ledger["positions"] = remain
    return exit_list


def execute_pending_exits(ledger: Dict[str, Any], trade_date: str, marks: Dict[str, Dict[str, float]]) -> None:
    """次日开盘按 open 卖出（一字跌停顺延）"""
    positions = ledger.get("positions") or []
    remain = []
    closed = ledger.get("closed_trades") or []
    for p in positions:
        if not p.get("pending_exit_reason"):
            remain.append(p)
            continue
        code = p["code"]
        m = marks.get(code) or {}
        open_px = m.get("open")
        low_limit = m.get("low_limit")
        if open_px is None:
            remain.append(p)
            continue
        # 一字跌停顺延
        if low_limit is not None and open_px <= low_limit:
            p["notes"] = (p.get("notes") or []) + [f"LIMIT_DOWN_DEFER {trade_date}"]
            remain.append(p)
            continue

        shares = int(p["shares"])
        cost = float(p["cost_price"])
        amount, commission, stamp, transfer, net = sell_proceeds(open_px, shares)
        cost_total = float(p.get("cost_total") or cost * shares)
        net_pnl = round2(net - cost_total)
        trade = {
            "code": code,
            "name": p.get("name"),
            "side": "SELL",
            "shares": shares,
            "price": open_px,
            "amount": round2(amount),
            "commission": round2(commission),
            "stamp_tax": round2(stamp),
            "transfer_fee": round2(transfer),
            "net_amount": round2(net),
            "cost_price": cost,
            "cost_total": round2(cost_total),
            "net_pnl": net_pnl,
            "pnl_pct": round(net_pnl / cost_total * 100, 2) if cost_total else 0,
            "reason": p["pending_exit_reason"],
            "entry_date": p.get("entry_date"),
            "exit_date": trade_date,
            "hold_days": p.get("hold_days"),
            "breakeven_armed": p.get("breakeven_armed", False),
        }
        closed.append(trade)
        ledger["cash"] = round2(float(ledger["cash"]) + net)

        # 月度盈亏
        mk = month_key(trade_date)
        mp = ledger.get("monthly_pnl") or {}
        mp[mk] = round2(float(mp.get(mk) or 0) + net_pnl)
        ledger["monthly_pnl"] = mp

        if net_pnl < 0:
            ledger["consec_loss_trades"] = int(ledger.get("consec_loss_trades") or 0) + 1
        else:
            ledger["consec_loss_trades"] = 0

    ledger["positions"] = remain
    ledger["closed_trades"] = closed


def execute_pending_buys(ledger: Dict[str, Any], trade_date: str, marks: Dict[str, Dict[str, float]], signal: Dict) -> None:
    """盘后计划的次日买入，在次日盘后校验时按开盘价成交"""
    pending = ledger.get("pending_buys") or []
    if not pending:
        return
    new_pending = []
    positions = ledger.get("positions") or []
    if len(positions) >= MAX_HOLDINGS:
        ledger["pending_buys"] = []
        return

    for pb in pending:
        code = pb["code"]
        # 仅处理计划买入日 == 今日 或 更早未成交的
        if pb.get("planned_date") and pb["planned_date"] > trade_date:
            new_pending.append(pb)
            continue
        m = marks.get(code) or {}
        open_px = m.get("open")
        high_limit = m.get("high_limit")
        if open_px is None:
            new_pending.append(pb)
            continue
        # 一字涨停不买
        if high_limit is not None and open_px >= high_limit:
            pb["status"] = "REJECTED_LIMIT_UP"
            continue
        entry_ref = float(pb.get("entry_ref_price") or open_px)
        stop = float(pb.get("stop_loss_price") or entry_ref * 0.945)
        # 竞价防踩踏：stop < open < entry_ref * 1.045
        if not (stop < open_px < entry_ref * 1.045):
            pb["status"] = "AUCTION_INVALIDATED"
            continue

        nav = calc_nav(ledger, {c: marks[c]["close"] for c in marks if "close" in marks[c]})
        shares = max_shares_for_cash(float(ledger["cash"]), open_px, nav)
        if shares < 100:
            pb["status"] = "INSUFFICIENT_CASH"
            continue

        amount, commission, transfer, total = buy_cost(open_px, shares)
        if total > float(ledger["cash"]) + 1e-6:
            pb["status"] = "INSUFFICIENT_CASH"
            continue

        # 重算锚点基于实际成交价
        cost_price = open_px
        take_profit = round2(cost_price * (1 + TAKE_PROFIT_PCT))
        stop_loss = round2(max(float(pb.get("limit_up_low") or 0), cost_price * (1 - HARD_STOP_PCT)))
        if stop_loss >= cost_price:
            stop_loss = round2(cost_price * 0.945)

        pos = {
            "code": code,
            "name": pb.get("name"),
            "shares": shares,
            "cost_price": cost_price,
            "cost_total": round2(total),
            "entry_date": trade_date,
            "entry_open": open_px,
            "stop_loss_price": stop_loss,
            "take_profit_price": take_profit,
            "breakeven_trigger_price": round2(cost_price * 1.05),
            "breakeven_armed": False,
            "hold_days": 0,
            "last_close": m.get("close") or open_px,
            "expire_trade_date": pb.get("expire_trade_date"),
            "strategy": pb.get("strategy", "STRONG_PULLBACK_5D"),
            "status": "OPEN",
        }
        positions.append(pos)
        ledger["cash"] = round2(float(ledger["cash"]) - total)
        # 记录买入流水
        closed = ledger.get("closed_trades") or []
        closed.append({
            "code": code,
            "name": pb.get("name"),
            "side": "BUY",
            "shares": shares,
            "price": open_px,
            "amount": round2(amount),
            "commission": round2(commission),
            "stamp_tax": 0.0,
            "transfer_fee": round2(transfer),
            "net_amount": round2(-total),
            "entry_date": trade_date,
            "reason": "ENTRY",
        })
        ledger["closed_trades"] = closed

    ledger["positions"] = positions
    ledger["pending_buys"] = new_pending


def plan_new_buys(ledger: Dict[str, Any], trade_date: str, signal: Dict) -> None:
    """盘后根据 signal 生成次日 PENDING 买入计划"""
    if not ledger.get("allow_trade", True):
        return
    if ledger.get("selector_quarantine"):
        return
    positions = ledger.get("positions") or []
    if len(positions) >= MAX_HOLDINGS:
        return
    cands = (signal.get("candidates") or [])[: MAX_HOLDINGS - len(positions)]
    pending = ledger.get("pending_buys") or []
    existing_codes = {p["code"] for p in positions} | {p["code"] for p in pending}
    for c in cands:
        code = c.get("code")
        if not code or code in existing_codes:
            continue
        if c.get("status") in ("REJECTED_PREMARKET", "AUCTION_INVALIDATED"):
            continue
        pending.append({
            "code": code,
            "name": c.get("name"),
            "entry_ref_price": c.get("entry_ref_price"),
            "stop_loss_price": c.get("stop_loss_price"),
            "take_profit_price": c.get("take_profit_price"),
            "breakeven_trigger_price": c.get("breakeven_trigger_price"),
            "expire_trade_date": c.get("expire_trade_date"),
            "limit_up_low": c.get("limit_up_low"),
            "planned_date": None,  # 次日
            "signal_date": trade_date,
            "status": "PENDING_PREMARKET",
            "strategy": c.get("strategy", "STRONG_PULLBACK_5D"),
            "alpha_score": c.get("alpha_score"),
        })
        existing_codes.add(code)
    ledger["pending_buys"] = pending


def build_marks_from_spot(spot_path: Path, codes: List[str]) -> Dict[str, Dict[str, float]]:
    marks = {}
    if not spot_path.exists():
        return marks
    try:
        rows = json.loads(spot_path.read_text(encoding="utf-8"))
        by_code = {str(r["code"]).zfill(6): r for r in rows}
        for code in codes:
            r = by_code.get(code)
            if not r:
                continue
            prev = float(r.get("prev_close") or r.get("price") or 0)
            high_limit, low_limit = (0, 0)
            if prev > 0:
                from strategy_selector import calc_high_low_limit  # type: ignore
                high_limit, low_limit = calc_high_low_limit(prev, code)
            marks[code] = {
                "open": float(r.get("open") or 0),
                "high": float(r.get("high") or 0),
                "low": float(r.get("low") or 0),
                "close": float(r.get("price") or r.get("close") or 0),
                "prev_close": prev,
                "high_limit": high_limit,
                "low_limit": low_limit,
            }
    except Exception as e:
        print(f"[WARN] marks: {e}")
    return marks


def main() -> int:
    snap = load_json(DATA_DIR / "market_snapshot.json", {})
    trade_date = snap.get("trade_date") or datetime.now(BJT).strftime("%Y-%m-%d")
    data_verified = bool(snap.get("data_verified", False))

    ledger_path = DATA_DIR / "ledger_state.json"
    ledger = load_json(ledger_path, None)
    if not ledger:
        ledger = default_ledger()

    signal = load_json(DATA_DIR / "signal.json", {})
    # 若 signal 尚未生成，尝试 selector_raw
    if not signal.get("candidates"):
        raw = load_json(DATA_DIR / "selector_raw.json", {})
        if raw.get("candidates"):
            signal = {
                "trade_date": raw.get("trade_date"),
                "candidates": raw.get("candidates"),
                "data_verified": raw.get("data_verified", False),
                "ai_review": None,
            }

    # 收集需要行情的代码
    codes = set()
    for p in ledger.get("positions") or []:
        codes.add(p["code"])
    for p in ledger.get("pending_buys") or []:
        codes.add(p["code"])
    for c in signal.get("candidates") or []:
        codes.add(c.get("code"))

    marks = build_marks_from_spot(DATA_DIR / "spot_cache.json", list(codes))

    # 1) 执行昨日挂起的卖出（按今日开盘）
    execute_pending_exits(ledger, trade_date, marks)

    # 2) 执行昨日挂起的买入（按今日开盘）
    execute_pending_buys(ledger, trade_date, marks, signal)

    # 3) 盘后校验持仓：推进 hold_days、移动保本、生成离场清单
    exit_watchlist = process_exits(ledger, trade_date, marks)

    # 4) 生成次日买入计划
    plan_new_buys(ledger, trade_date, signal)

    # 5) 风控检查
    nav = calc_nav(ledger, {c: marks[c]["close"] for c in marks if "close" in marks[c]})
    update_drawdown(ledger, nav)
    check_monthly_lock(ledger, trade_date)
    check_quarantine(ledger, trade_date)

    # 若隔离且冷静期逻辑简化：手动 unlock_epoch 才能解除
    if ledger.get("selector_quarantine") and not ledger.get("allow_trade"):
        pass  # 保持锁死，需改 unlock_epoch

    ledger["data_verified"] = data_verified
    ledger["last_trade_date"] = trade_date
    ledger["as_of"] = datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S")
    ledger["nav"] = nav
    ledger["exit_watchlist"] = exit_watchlist
    ledger["position_count"] = len(ledger.get("positions") or [])
    ledger["pending_buy_count"] = len(ledger.get("pending_buys") or [])

    # 胜率统计
    closed = [t for t in (ledger.get("closed_trades") or []) if t.get("side") == "SELL"]
    wins = sum(1 for t in closed if float(t.get("net_pnl") or 0) > 0)
    losses = sum(1 for t in closed if float(t.get("net_pnl") or 0) < 0)
    ledger["stats"] = {
        "closed_count": len(closed),
        "wins": wins,
        "losses": losses,
        "winrate": round(wins / len(closed), 3) if closed else None,
        "total_pnl": round2(sum(float(t.get("net_pnl") or 0) for t in closed)),
        "nav": nav,
        "return_pct": round((nav - INITIAL_CASH) / INITIAL_CASH * 100, 2),
    }

    save_json(ledger_path, ledger)
    print(f"[OK] ledger_state.json nav={nav} allow_trade={ledger.get('allow_trade')} positions={ledger['position_count']}")
    return 0 if data_verified else 1


if __name__ == "__main__":
    sys.exit(main())

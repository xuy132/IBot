#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
5万账本 + 双边税费 + 10日硬时间止损 + 熔断/隔离状态机。
所有熔断权写死在 Python，前端只读不计算第二套风控。
"""
from __future__ import annotations

import json
import os
import sys
from copy import deepcopy
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import pytz

BJ = pytz.timezone("Asia/Shanghai")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "public", "data")
LEDGER_PATH = os.path.join(DATA_DIR, "ledger.json")
SNAPSHOT_PATH = os.path.join(DATA_DIR, "market_snapshot.json")
SIGNAL_PATH = os.path.join(DATA_DIR, "signal.json")

# ========== 硬契约常量 ==========
INITIAL_CASH = 50_000.0
MAX_POSITIONS = 2
MAX_HOLD_DAYS = 10
# 单笔最大亏损占权益比例（以损定仓参考）
MAX_RISK_PER_TRADE = 0.02
# 硬止损
HARD_STOP_PCT = -0.05
# 选股器隔离
QUARANTINE_LOSS_STREAK = 2          # 连续亏损笔数
QUARANTINE_WINRATE_WINDOW = 10      # 最近 N 笔
QUARANTINE_WINRATE_THRESHOLD = 0.30
# 月度红线：连续亏损交易日 / 自然月回撤
MAX_CONSECUTIVE_LOSS_DAYS = 20      # 约1个月交易日上限保护
MONTHLY_DRAWDOWN_HALT = 0.12       # 单月回撤超过 12% 强制降级

# 税费（近似，A股）
COMMISSION_RATE = 0.00025          # 佣金万2.5，单边，最低5元
MIN_COMMISSION = 5.0
STAMP_TAX_RATE = 0.0005            # 印花税 万5，仅卖出
TRANSFER_FEE_RATE = 0.00001        # 过户费 万0.1，双边（沪市为主，简化双边）


def now_bj() -> datetime:
    return datetime.now(BJ)


def load_json(path: str, default: Any = None) -> Any:
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str, obj: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def calc_buy_cost(price: float, shares: int) -> Dict[str, float]:
    amount = price * shares
    commission = max(amount * COMMISSION_RATE, MIN_COMMISSION)
    transfer = amount * TRANSFER_FEE_RATE
    total = amount + commission + transfer
    return {
        "amount": round(amount, 2),
        "commission": round(commission, 2),
        "transfer": round(transfer, 2),
        "stamp": 0.0,
        "total": round(total, 2),
    }


def calc_sell_proceeds(price: float, shares: int) -> Dict[str, float]:
    amount = price * shares
    commission = max(amount * COMMISSION_RATE, MIN_COMMISSION)
    stamp = amount * STAMP_TAX_RATE
    transfer = amount * TRANSFER_FEE_RATE
    net = amount - commission - stamp - transfer
    return {
        "amount": round(amount, 2),
        "commission": round(commission, 2),
        "stamp": round(stamp, 2),
        "transfer": round(transfer, 2),
        "net": round(net, 2),
    }


def empty_ledger() -> Dict[str, Any]:
    return {
        "version": "1.0.0",
        "initial_cash": INITIAL_CASH,
        "cash": INITIAL_CASH,
        "equity": INITIAL_CASH,
        "peak_equity": INITIAL_CASH,
        "positions": [],          # 当前持仓
        "closed_trades": [],      # 已平仓记录
        "daily_pnl": [],          # 按交易日
        "state": {
            "allow_trade": True,
            "selector_quarantine": False,
            "quarantine_reason": None,
            "consecutive_loss_trades": 0,
            "consecutive_loss_days": 0,
            "month_start_equity": INITIAL_CASH,
            "month_label": now_bj().strftime("%Y-%m"),
            "force_exit_codes": [],   # 次日必须离场的代码（时间止损等）
            "last_trade_date": None,
            "updated_at": now_bj().isoformat(timespec="seconds"),
        },
        "config": {
            "max_positions": MAX_POSITIONS,
            "max_hold_days": MAX_HOLD_DAYS,
            "hard_stop_pct": HARD_STOP_PCT,
            "max_risk_per_trade": MAX_RISK_PER_TRADE,
        },
    }


def position_hold_days(entry_date: str, trade_date: str) -> int:
    """简单按日历日差估算持仓交易日（生产应接入交易日历精确计数）"""
    try:
        d0 = datetime.strptime(entry_date, "%Y-%m-%d")
        d1 = datetime.strptime(trade_date, "%Y-%m-%d")
        return max(0, (d1 - d0).days)
    except Exception:
        return 0


def update_quarantine(ledger: Dict[str, Any]) -> None:
    """根据已平仓记录更新隔离与熔断状态"""
    state = ledger["state"]
    closed = ledger.get("closed_trades", [])

    # 连续亏损笔数
    streak = 0
    for t in reversed(closed):
        if t.get("net_pnl", 0) < 0:
            streak += 1
        else:
            break
    state["consecutive_loss_trades"] = streak

    # 最近窗口胜率
    window = closed[-QUARANTINE_WINRATE_WINDOW:]
    quarantine = False
    reason = None
    if streak >= QUARANTINE_LOSS_STREAK:
        quarantine = True
        reason = f"连续亏损{streak}笔 ≥ {QUARANTINE_LOSS_STREAK}"
    if len(window) >= QUARANTINE_WINRATE_WINDOW:
        wins = sum(1 for t in window if t.get("net_pnl", 0) > 0)
        wr = wins / len(window)
        equity = ledger.get("equity", INITIAL_CASH)
        if wr < QUARANTINE_WINRATE_THRESHOLD and equity < INITIAL_CASH:
            quarantine = True
            reason = (reason or "") + f" | 近{len(window)}笔胜率{wr:.0%}<{QUARANTINE_WINRATE_THRESHOLD:.0%}且净值亏损"

    # 月度回撤
    month_label = now_bj().strftime("%Y-%m")
    if state.get("month_label") != month_label:
        state["month_label"] = month_label
        state["month_start_equity"] = ledger.get("equity", INITIAL_CASH)
    month_start = state.get("month_start_equity") or INITIAL_CASH
    equity = ledger.get("equity", INITIAL_CASH)
    month_dd = (month_start - equity) / month_start if month_start > 0 else 0
    if month_dd >= MONTHLY_DRAWDOWN_HALT:
        quarantine = True
        reason = (reason or "") + f" | 月度回撤{month_dd:.1%}≥{MONTHLY_DRAWDOWN_HALT:.0%}"

    # 连续亏损交易日
    if state.get("consecutive_loss_days", 0) >= MAX_CONSECUTIVE_LOSS_DAYS:
        quarantine = True
        reason = (reason or "") + f" | 连续亏损交易日≥{MAX_CONSECUTIVE_LOSS_DAYS}（约1个月红线）"

    state["selector_quarantine"] = quarantine
    state["quarantine_reason"] = reason
    # 熔断时仓位上限归零 → allow_trade=false
    if quarantine:
        state["allow_trade"] = False
    # 注意：时间止损只影响强制离场，不直接改 allow_trade（由仓位清空后恢复逻辑处理）


def scan_time_stops(ledger: Dict[str, Any], trade_date: str) -> List[str]:
    """扫描持仓，满 MAX_HOLD_DAYS 且净利未实现 → 标记次日离场"""
    force_exit = []
    for pos in ledger.get("positions", []):
        days = position_hold_days(pos.get("entry_date", trade_date), trade_date)
        pos["hold_days"] = days
        pos["days_left"] = max(0, MAX_HOLD_DAYS - days)
        # 未实现盈亏
        cost = pos.get("cost_total", 0) or 0
        mark = (pos.get("last_price") or pos.get("entry_price") or 0) * pos.get("shares", 0)
        unrealized = mark - cost
        if days >= MAX_HOLD_DAYS and unrealized <= 0:
            pos["exit_reason"] = "REASON_TIME_STOP"
            force_exit.append(pos["code"])
        elif days >= MAX_HOLD_DAYS:
            # 已盈利但到时，也建议离场（契约：硬性时间止损）
            pos["exit_reason"] = "REASON_TIME_STOP"
            force_exit.append(pos["code"])
    ledger["state"]["force_exit_codes"] = list(dict.fromkeys(force_exit))
    return force_exit


def mark_to_market(ledger: Dict[str, Any], price_map: Dict[str, float]) -> None:
    """用最新价更新持仓市值与权益"""
    equity = ledger.get("cash", 0)
    for pos in ledger.get("positions", []):
        code = pos["code"]
        px = price_map.get(code)
        if px is not None:
            pos["last_price"] = px
        last = pos.get("last_price") or pos.get("entry_price") or 0
        mv = last * pos.get("shares", 0)
        pos["market_value"] = round(mv, 2)
        cost = pos.get("cost_total") or (pos.get("entry_price", 0) * pos.get("shares", 0))
        pos["unrealized_pnl"] = round(mv - cost, 2)
        pos["unrealized_pct"] = round((mv - cost) / cost, 4) if cost else 0
        equity += mv
    ledger["equity"] = round(equity, 2)
    if equity > ledger.get("peak_equity", 0):
        ledger["peak_equity"] = round(equity, 2)
    dd = 0.0
    peak = ledger.get("peak_equity") or equity
    if peak > 0:
        dd = (peak - equity) / peak
    ledger["drawdown"] = round(dd, 4)


def apply_hard_stops(ledger: Dict[str, Any]) -> List[str]:
    """检查硬止损，触发则加入 force_exit"""
    extra = []
    for pos in ledger.get("positions", []):
        pct = pos.get("unrealized_pct")
        if pct is not None and pct <= HARD_STOP_PCT:
            pos["exit_reason"] = "REASON_HARD_STOP"
            extra.append(pos["code"])
    if extra:
        codes = set(ledger["state"].get("force_exit_codes") or [])
        codes.update(extra)
        ledger["state"]["force_exit_codes"] = list(codes)
    return extra


def rebuild_allow_trade(ledger: Dict[str, Any], data_verified: bool) -> None:
    """最终交易许可：数据未校验 or 隔离 → 禁止新开仓"""
    state = ledger["state"]
    if not data_verified:
        state["allow_trade"] = False
        if not state.get("quarantine_reason"):
            state["quarantine_reason"] = "data_verified=false，禁止新开仓"
        return
    if state.get("selector_quarantine"):
        state["allow_trade"] = False
        return
    # 持仓已满也不开新仓，但 allow_trade 仍可为 True（仅禁止加仓逻辑在信号层处理）
    state["allow_trade"] = True


def run_ledger(trade_date: str, price_map: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    ledger = load_json(LEDGER_PATH, None)
    if not ledger:
        ledger = empty_ledger()

    price_map = price_map or {}
    mark_to_market(ledger, price_map)
    scan_time_stops(ledger, trade_date)
    apply_hard_stops(ledger)
    update_quarantine(ledger)

    # 读快照校验位
    snap = load_json(SNAPSHOT_PATH, {})
    data_verified = bool(snap.get("data_verified"))
    rebuild_allow_trade(ledger, data_verified)

    ledger["state"]["last_trade_date"] = trade_date
    ledger["state"]["updated_at"] = now_bj().isoformat(timespec="seconds")
    ledger["state"]["data_verified"] = data_verified

    save_json(LEDGER_PATH, ledger)
    return ledger


def main() -> int:
    snap = load_json(SNAPSHOT_PATH, {})
    trade_date = snap.get("trade_date")
    if not trade_date:
        print("[ledger] 无 trade_date，跳过", file=sys.stderr)
        # 仍写出空账本结构，避免前端崩
        if not os.path.exists(LEDGER_PATH):
            save_json(LEDGER_PATH, empty_ledger())
        return 1

    # 从快照提取可能的价格（指数不用于个股；个股价需另源，此处留扩展点）
    price_map: Dict[str, float] = {}
    # 若 signal 或外部传入持仓价，可在此合并

    ledger = run_ledger(trade_date, price_map)
    print(
        f"[ledger] equity={ledger['equity']:.2f} "
        f"positions={len(ledger['positions'])} "
        f"allow_trade={ledger['state']['allow_trade']} "
        f"quarantine={ledger['state']['selector_quarantine']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

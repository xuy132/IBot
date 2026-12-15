#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
观澜量化 · 无人干预自动投资账簿后端引擎 (scripts/run_strategy.py)

核心机制：
1. 北京时间 (Asia/Shanghai) 交易日历校验：自动识别周六/周日及常见法定休市日，非交易日跳过新增交易结算。
2. 幂等结算保护：同一交易日重复执行时保持账簿状态幂等，杜绝“运行一次持仓变一次”。
3. “盘后定调生成明日计划 + 次日按最新行情验证撮合”闭环：
   - 买入开盘安全走廊：相对昨收涨跌幅需在 [-3.0%, +4.0%]（创业板/科创板上限 +5.5%）内，低开过大防飞刀、高开过多防追高；
   - 一字涨停规则：计划买入遇一字涨停自动作废（买不进）；持仓股遇一字涨停暂不卖出（让利润奔跑）；
   - 一字跌停规则：持仓股触发止损但遇一字跌停顺延至下一开板交易日卖出（还原真实流动性）；
   - 维稳主动换股：严格 T+1，优先风控止损（-6%）/止盈（+12%），非冰点期允许明显高分候选（分差 >= 10 分）替换最弱未浮盈持仓，先算释放资金与槽位再生成买入计划，杜绝满仓乱买。
4. 双轨运行周期：2026-12-31 前为试运行期，2027-01-01 起自动切换为正式运行期，持续输出“今日买卖、明日计划、累计盈亏与费用总和、月历日明细”。
"""

from __future__ import annotations

import copy
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

BJ_TZ = timezone(timedelta(hours=8))

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "public" / "data"
LEDGER_PATH = DATA_DIR / "ledger_journal.json"
MARKET_STATE_PATH = DATA_DIR / "market_state.json"
SPOT_CACHE_PATH = DATA_DIR / "spot_cache.json"

INITIAL_CAPITAL = 100000.0
COMMISSION_RATE = 0.0005  # 万五
MIN_COMMISSION_PER_SIDE = 5.0  # 单边最低 5 元
MIN_COMMISSION_NOTIONAL = 10000.0  # 不足 1 万元按 1 万元计
MAX_POSITIONS = 6
STOP_LOSS_PCT = -0.06  # -6% 硬止损
TAKE_PROFIT_PCT = 0.12  # +12% 止盈
ACTIVE_SWAP_SCORE_GAP = 10.0  # 主动换股最低评分优势
MAX_DAILY_ACTIVE_SWAPS = 1  # 维稳限制：单日主动换股最多 1 只
OFFICIAL_START_DATE = "2027-01-01"

# 次日开盘安全走廊（相对昨收涨跌幅）
OPEN_MIN_PCT = -0.030  # 低开超过 -3.0% 放弃（防飞刀）
OPEN_MAX_PCT_MAIN = 0.040  # 主板高开超过 +4.0% 放弃（防追高）
OPEN_MAX_PCT_STAR_CHINEXT = 0.055  # 创业板/科创板高开超过 +5.5% 放弃

# 市场温度区间 -> (情绪标签, 仓位上限, 是否允许主动换股)
REGIME_RULES = [
    (75.0, "主升", 0.75, True),
    (60.0, "过热", 0.35, False),
    (45.0, "震荡", 0.50, True),
    (35.0, "启动", 0.45, True),
    (-999.0, "冰点", 0.25, False),
]

# 常见 A 股法定节假日休市日期表（可随交易所年度公告补充）
NON_TRADING_HOLIDAYS = {
    "2026-01-01", "2026-01-02",
    "2026-02-16", "2026-02-17", "2026-02-18", "2026-02-19", "2026-02-20",
    "2026-04-06",
    "2026-05-01",
    "2026-06-19",
    "2026-09-25",
    "2026-10-01", "2026-10-02", "2026-10-05", "2026-10-06", "2026-10-07",
    "2027-01-01",
}


def now_beijing() -> datetime:
    return datetime.now(BJ_TZ)


def is_trading_day(d: date) -> bool:
    """判断北京时间自然日是否为 A 股真实交易日（排除周六、周日与法定休市日）。"""
    if d.weekday() >= 5:
        return False
    if d.isoformat() in NON_TRADING_HOLIDAYS:
        return False
    return True


def next_trading_day(d: date) -> date:
    """获取 d 之后的下一个真实交易日（节假日/周末自动顺延）。"""
    cur = d + timedelta(days=1)
    while not is_trading_day(cur):
        cur += timedelta(days=1)
    return cur


def is_star_or_chinext(code: str) -> bool:
    c = code.lower()
    return c.startswith(("sz300", "sz301", "sh688", "sh689"))


def calc_commission(notional: float) -> float:
    """计算单边佣金：买卖双向万五，不足 1 万元按 1 万元计，单边最低 5 元。"""
    if notional <= 0:
        return 0.0
    effective_notional = max(notional, MIN_COMMISSION_NOTIONAL)
    fee = effective_notional * COMMISSION_RATE
    return round(max(fee, MIN_COMMISSION_PER_SIDE), 2)


def regime_from_temp(temp: float) -> tuple[str, float, bool]:
    for threshold, label, max_pos, allow_swap in REGIME_RULES:
        if temp >= threshold:
            return label, max_pos, allow_swap
    return "冰点", 0.25, False


def load_json_safe(path: Path, default: Any) -> Any:
    if not path.exists():
        return copy.deepcopy(default)
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return copy.deepcopy(default)


def save_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    tmp_path.replace(path)


def parse_float(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    if isinstance(val, (int, float)):
        return float(val)
    cleaned = str(val).replace("¥", "").replace("￥", "").replace("%", "").replace(",", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return default


def extract_quote_bars(spot_data: Any, market_state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """
    提取个股盘口快照（昨收、开盘、最高、最低、现价/收盘、涨跌幅、一字涨跌停判定）。
    兼容 spot_cache.json 多种字段命名及 market_state.json 候选列表。
    """
    quotes: dict[str, dict[str, Any]] = {}

    def normalize_bar(code: str, raw: dict[str, Any]) -> dict[str, Any] | None:
        price = 0.0
        for k in ("price", "last_price", "close", "current", "now"):
            v = parse_float(raw.get(k), 0.0)
            if v > 0:
                price = v
                break
        if price <= 0:
            return None

        prev_close = 0.0
        for k in ("prev_close", "pre_close", "yesterday_close", "last_close", "yc"):
            v = parse_float(raw.get(k), 0.0)
            if v > 0:
                prev_close = v
                break

        pct = parse_float(raw.get("pct") or raw.get("change_pct") or raw.get("chg_pct"), 0.0)
        if prev_close <= 0 and pct != 0.0:
            prev_close = round(price / (1.0 + pct / 100.0), 3)
        if prev_close <= 0:
            prev_close = price

        open_p = parse_float(raw.get("open") or raw.get("open_price"), price)
        high_p = parse_float(raw.get("high") or raw.get("high_price"), max(open_p, price))
        low_p = parse_float(raw.get("low") or raw.get("low_price"), min(open_p, price))
        if open_p <= 0:
            open_p = price
        if high_p <= 0:
            high_p = max(open_p, price)
        if low_p <= 0:
            low_p = min(open_p, price)

        limit_ratio = 0.20 if is_star_or_chinext(code) else 0.10
        up_limit_price = round(prev_close * (1.0 + limit_ratio), 2)
        down_limit_price = round(prev_close * (1.0 - limit_ratio), 2)

        # 一字板判定：开盘 == 最高 == 最低，且触及涨停或跌停价
        is_flat_bar = abs(high_p - low_p) <= 1e-4 and abs(open_p - price) <= 1e-4
        is_one_word_limit_up = bool(raw.get("is_one_word_limit_up")) or (
            is_flat_bar and price >= up_limit_price - 0.015 and price > prev_close * 1.04
        )
        is_one_word_limit_down = bool(raw.get("is_one_word_limit_down")) or (
            is_flat_bar and price <= down_limit_price + 0.015 and price < prev_close * 0.96
        )

        open_pct = (open_p - prev_close) / prev_close if prev_close > 0 else 0.0
        close_pct = (price - prev_close) / prev_close if prev_close > 0 else 0.0

        return {
            "code": code,
            "prev_close": round(prev_close, 3),
            "open": round(open_p, 2),
            "high": round(high_p, 2),
            "low": round(low_p, 2),
            "price": round(price, 2),
            "open_pct": open_pct,
            "close_pct": close_pct,
            "is_one_word_limit_up": is_one_word_limit_up,
            "is_one_word_limit_down": is_one_word_limit_down,
        }

    if isinstance(spot_data, dict):
        items = spot_data.get("data") if isinstance(spot_data.get("data"), dict) else spot_data
        if isinstance(items, dict):
            for raw_code, info in items.items():
                if isinstance(info, dict):
                    c = str(raw_code).lower()
                    bar = normalize_bar(c, info)
                    if bar:
                        quotes[c] = bar

    candidates = market_state.get("candidates") or market_state.get("signals") or []
    if isinstance(candidates, list):
        for row in candidates:
            if isinstance(row, dict) and row.get("code"):
                c = str(row["code"]).lower()
                if c not in quotes:
                    bar = normalize_bar(c, row)
                    if bar:
                        quotes[c] = bar

    return quotes


def default_seed_journal() -> dict[str, Any]:
    """
    以 2026-12-14 建仓的 6 只标的作为试运行期基准账簿起点。
    """
    seed_positions = [
        {
            "code": "sz002685",
            "name": "华东重机",
            "shares": 900,
            "sellable_shares": 900,
            "buy_date": "2026-12-14",
            "last_buy_date": "2026-12-14",
            "avg_cost_with_fee": 10.296,
            "raw_cost": 10.29,
            "last_price": 10.30,
            "stop_loss": round(10.296 * (1 + STOP_LOSS_PCT), 2),
            "take_profit": round(10.296 * (1 + TAKE_PROFIT_PCT), 2),
            "strategy": "放量趋势突破",
            "entry_score": 80.0,
            "opened_at": "2026-12-14 15:52:57",
        },
        {
            "code": "sh600150",
            "name": "中国船舶",
            "shares": 200,
            "sellable_shares": 200,
            "buy_date": "2026-12-14",
            "last_buy_date": "2026-12-14",
            "avg_cost_with_fee": 36.895,
            "raw_cost": 36.87,
            "last_price": 36.90,
            "stop_loss": round(36.895 * (1 + STOP_LOSS_PCT), 2),
            "take_profit": round(36.895 * (1 + TAKE_PROFIT_PCT), 2),
            "strategy": "均线多头蓄势",
            "entry_score": 80.0,
            "opened_at": "2026-12-14 15:52:57",
        },
        {
            "code": "sz000158",
            "name": "常山北明",
            "shares": 300,
            "sellable_shares": 300,
            "buy_date": "2026-12-14",
            "last_buy_date": "2026-12-14",
            "avg_cost_with_fee": 25.197,
            "raw_cost": 25.18,
            "last_price": 25.20,
            "stop_loss": round(25.197 * (1 + STOP_LOSS_PCT), 2),
            "take_profit": round(25.197 * (1 + TAKE_PROFIT_PCT), 2),
            "strategy": "均线多头蓄势",
            "entry_score": 80.0,
            "opened_at": "2026-12-14 15:52:57",
        },
        {
            "code": "sz301316",
            "name": "慧博云通",
            "shares": 100,
            "sellable_shares": 100,
            "buy_date": "2026-12-14",
            "last_buy_date": "2026-12-14",
            "avg_cost_with_fee": 60.050,
            "raw_cost": 60.00,
            "last_price": 60.05,
            "stop_loss": round(60.050 * (1 + STOP_LOSS_PCT), 2),
            "take_profit": round(60.050 * (1 + TAKE_PROFIT_PCT), 2),
            "strategy": "均线多头蓄势",
            "entry_score": 80.0,
            "opened_at": "2026-12-14 15:52:57",
        },
        {
            "code": "sz002268",
            "name": "电科网安",
            "shares": 300,
            "sellable_shares": 300,
            "buy_date": "2026-12-14",
            "last_buy_date": "2026-12-14",
            "avg_cost_with_fee": 25.747,
            "raw_cost": 25.73,
            "last_price": 25.75,
            "stop_loss": round(25.747 * (1 + STOP_LOSS_PCT), 2),
            "take_profit": round(25.747 * (1 + TAKE_PROFIT_PCT), 2),
            "strategy": "均线多头蓄势",
            "entry_score": 80.0,
            "opened_at": "2026-12-14 15:52:57",
        },
        {
            "code": "sz300766",
            "name": "每日互动",
            "shares": 300,
            "sellable_shares": 300,
            "buy_date": "2026-12-14",
            "last_buy_date": "2026-12-14",
            "avg_cost_with_fee": 25.437,
            "raw_cost": 25.42,
            "last_price": 25.44,
            "stop_loss": round(25.437 * (1 + STOP_LOSS_PCT), 2),
            "take_profit": round(25.437 * (1 + TAKE_PROFIT_PCT), 2),
            "strategy": "放量趋势突破",
            "entry_score": 80.0,
            "opened_at": "2026-12-14 15:52:57",
        },
    ]

    day_1214_actions = [
        {
            "date": "2026-12-14",
            "side": "BUY",
            "action_type": "新开仓",
            "status": "已成交",
            "code": p["code"],
            "name": p["name"],
            "shares": p["shares"],
            "price": p["last_price"],
            "amount": round(p["shares"] * p["last_price"], 2),
            "fee": 5.0,
            "swap_pair": None,
            "reason": f"主升情绪建仓 · {p['strategy']}",
        }
        for p in seed_positions
    ]

    calendar_days = {
        "2026-12-14": {
            "date": "2026-12-14",
            "is_trading_day": True,
            "summary_tag": "建仓买入",
            "pct_display": "+0.00%",
            "net_asset": 100000.07,
            "cash": 54436.00,
            "market_value": 45564.07,
            "total_fee": 30.00,
            "actions": day_1214_actions,
            "skipped_notes": [],
            "plan_note": "建仓 6 只底仓标的，严格执行 T+1 规则与 -6% 止损 / +12% 止盈。",
        },
        "2026-12-15": {
            "date": "2026-12-15",
            "is_trading_day": True,
            "summary_tag": "持仓 T+1",
            "pct_display": "+0.00%",
            "net_asset": 100000.07,
            "cash": 54436.00,
            "market_value": 45564.07,
            "total_fee": 0.00,
            "actions": [],
            "skipped_notes": [],
            "plan_note": "市场温度 25.4°（冰点，仓位上限 25%），现有持仓 T+1 观察，暂不盲目加仓。",
        },
    }

    return {
        "meta": {
            "brand": "观澜量化",
            "module": "观澜量化 · 投资账簿",
            "mode": "无人干预自动模拟账簿",
            "phase": "试运行期（至 2026-12-31）",
            "trial_end_date": "2026-12-31",
            "official_start_date": OFFICIAL_START_DATE,
            "initial_capital": INITIAL_CAPITAL,
            "commission_rule": "买卖双向万五佣金（不足 1 万元按 1 万元计，单边最低 5 元）",
            "open_guard_rule": "次日开盘走廊 [-3.0%, +4.0%]（双创 +5.5%），一字涨停买不进/持仓不卖，一字跌停顺延开板止损",
            "last_settled_trading_day": "2026-12-15",
            "updated_at": now_beijing().strftime("%Y-%m-%d %H:%M:%S"),
        },
        "cash": 54436.00,
        "realized_pnl": 0.00,
        "total_buy_fee": 30.00,
        "total_sell_fee": 0.00,
        "win_count": 0,
        "loss_count": 0,
        "positions": seed_positions,
        "today_actions": {
            "trading_day": "2026-12-15",
            "is_trading_day": True,
            "status_label": "今日无成交 · 持仓 T+1 观察",
            "actions": [],
            "skipped_notes": [],
        },
        "tomorrow_plan": {
            "target_trading_day": "2026-12-16",
            "regime": "冰点",
            "max_position_pct": 25,
            "sell_plan": [],
            "buy_plan": [],
            "swap_plan": [],
            "summary": "当前市场温度 25.4°（冰点，仓位上限 25%），已持仓 45.6% 暂不新增开仓；若次日出现破位止损（-6%）或非一字板止盈（+12%）再行处理。",
        },
        "calendar_days": calendar_days,
        "trade_history": day_1214_actions,
    }


def evaluate_open_buy_eligibility(code: str, bar: dict[str, Any] | None) -> tuple[bool, float, str]:
    """
    校验次日开盘是否允许买入（防止一字板买不进、高开追高、大幅低开接飞刀）。
    返回: (是否可成交, 成交价, 判定说明)
    """
    if not bar:
        return False, 0.0, "次日缺少有效行情快照，放弃买入"

    if bar.get("is_one_word_limit_up"):
        return False, 0.0, "次日全天一字涨停封死，无法买入（未成交）"

    if bar.get("is_one_word_limit_down"):
        return False, 0.0, "次日全天一字跌停，放弃接飞刀（未成交）"

    open_pct = float(bar.get("open_pct") or 0.0)
    max_open = OPEN_MAX_PCT_STAR_CHINEXT if is_star_or_chinext(code) else OPEN_MAX_PCT_MAIN

    if open_pct < OPEN_MIN_PCT:
        return (
            False,
            0.0,
            f"次日低开 {open_pct * 100:.2f}%（低于 {OPEN_MIN_PCT * 100:.1f}% 防飞刀下限），放弃买入",
        )
    if open_pct > max_open:
        return (
            False,
            0.0,
            f"次日高开 +{open_pct * 100:.2f}%（高于 +{max_open * 100:.1f}% 防追高上限），放弃买入",
        )

    exec_price = float(bar.get("open") or bar.get("price") or 0.0)
    if exec_price <= 0:
        return False, 0.0, "次日开盘价无效，放弃买入"

    if open_pct < -0.015:
        tag = f"温和低开 {open_pct * 100:.2f}% · 择优低吸成交"
    elif open_pct > 0.020:
        tag = f"可控高开 +{open_pct * 100:.2f}% · 安全走廊内成交"
    else:
        tag = f"平开 {open_pct * 100:+.2f}% · 正常开盘价成交"

    return True, round(exec_price, 2), tag


def build_tomorrow_plan(
    target_day: date,
    temp: float,
    regime: str,
    max_pos_limit: float,
    allow_active_swap: bool,
    cash: float,
    positions: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    quotes: dict[str, dict[str, Any]],
    current_net_asset: float,
) -> dict[str, Any]:
    """
    盘后定调生成下一交易日作战计划：
    1. 优先识别触发止损（-6%）或非一字板止盈（+12%）的 T+1 可卖持仓；
       若持仓当日处于一字涨停，则标记继续持有让利润奔跑。
    2. 在非防守期（allow_active_swap=True）且满足“赢多亏少”条件时，若存在评分高出最弱可卖非浮盈持仓 >= 10 分的新候选，
       生成维稳主动换股卖出名额（单日最多 1 只）。
    3. 严格扣减卖出释放后的仓位与资金，再按槽位与仓位上限规划次日买入，杜绝全仓继续乱买。
    """
    sell_plan: list[dict[str, Any]] = []
    hold_notes: list[str] = []
    projected_release_cash = 0.0
    projected_sell_codes: set[str] = set()

    # 第一步：风控止损 / 止盈检查（仅限 T+1 可卖股份）
    for pos in positions:
        code = str(pos.get("code") or "").lower()
        bar = quotes.get(code)
        price = float((bar or {}).get("price") or pos.get("last_price") or pos.get("avg_cost_with_fee") or 0.0)
        cost = float(pos.get("avg_cost_with_fee") or price or 1.0)
        sellable = int(pos.get("sellable_shares") or 0)
        if sellable <= 0 or price <= 0:
            continue

        pnl_pct = (price - cost) / cost
        is_limit_up = bool((bar or {}).get("is_one_word_limit_up"))
        is_limit_down = bool((bar or {}).get("is_one_word_limit_down"))

        if is_limit_up:
            hold_notes.append(f"{pos['name']}({code}) 一字涨停封死，继续持有让利润奔跑")
            continue

        reason = ""
        if pnl_pct <= STOP_LOSS_PCT:
            suffix = "（今日一字跌停未出，次日开板立即止损）" if is_limit_down else ""
            reason = f"触发硬止损线（浮亏 {pnl_pct * 100:.2f}% <= {STOP_LOSS_PCT * 100:.0f}%）{suffix}"
        elif pnl_pct >= TAKE_PROFIT_PCT:
            reason = f"触发止盈线（浮盈 +{pnl_pct * 100:.2f}% >= +{TAKE_PROFIT_PCT * 100:.0f}%，非一字板兑现利润）"

        if reason:
            est_gross = round(sellable * price, 2)
            est_fee = calc_commission(est_gross)
            projected_release_cash += max(0.0, est_gross - est_fee)
            projected_sell_codes.add(code)
            sell_plan.append({
                "code": code,
                "name": pos["name"],
                "action_type": "清仓",
                "shares": sellable,
                "ref_price": round(price, 2),
                "est_amount": est_gross,
                "est_fee": est_fee,
                "reason": reason,
            })

    # 整理候选池（剔除已在持仓或拟卖出列表中的标的）
    held_codes = {str(p.get("code") or "").lower() for p in positions}
    sorted_cands = sorted(
        [c for c in (candidates or []) if isinstance(c, dict) and str(c.get("code") or "").lower() not in held_codes],
        key=lambda x: parse_float(x.get("score"), 0.0),
        reverse=True,
    )

    # 第二步：维稳主动换股检查（赢多亏少：仅在允许轮动期、未满额触发风控卖出时，用明显更优候选替换最弱未浮盈持仓）
    if allow_active_swap and sorted_cands and len(sell_plan) < MAX_DAILY_ACTIVE_SWAPS:
        top_cand = sorted_cands[0]
        top_score = parse_float(top_cand.get("score"), 0.0)
        weak_candidates: list[tuple[float, float, dict[str, Any]]] = []
        for pos in positions:
            code = str(pos.get("code") or "").lower()
            if code in projected_sell_codes:
                continue
            sellable = int(pos.get("sellable_shares") or 0)
            if sellable <= 0:
                continue
            bar = quotes.get(code)
            if (bar or {}).get("is_one_word_limit_up"):
                continue
            price = float((bar or {}).get("price") or pos.get("last_price") or 0.0)
            cost = float(pos.get("avg_cost_with_fee") or price or 1.0)
            pnl_pct = (price - cost) / cost if cost > 0 else 0.0
            entry_score = parse_float(pos.get("entry_score"), 80.0)
            # 保护正在盈利走强的持仓（浮盈 > +2% 不主动换出，只替换滞涨/浮亏弱势仓）
            if pnl_pct <= 0.02 and (top_score - entry_score) >= ACTIVE_SWAP_SCORE_GAP:
                weak_candidates.append((pnl_pct, entry_score, pos))

        if weak_candidates:
            weak_candidates.sort(key=lambda x: (x[0], x[1]))
            _, weak_score, victim = weak_candidates[0]
            v_code = str(victim.get("code") or "").lower()
            v_price = float(victim.get("last_price") or victim.get("avg_cost_with_fee") or 0.0)
            v_shares = int(victim.get("sellable_shares") or 0)
            if v_price > 0 and v_shares > 0:
                est_gross = round(v_shares * v_price, 2)
                est_fee = calc_commission(est_gross)
                projected_release_cash += max(0.0, est_gross - est_fee)
                projected_sell_codes.add(v_code)
                sell_plan.append({
                    "code": v_code,
                    "name": victim["name"],
                    "action_type": "卖出换股",
                    "shares": v_shares,
                    "ref_price": round(v_price, 2),
                    "est_amount": est_gross,
                    "est_fee": est_fee,
                    "reason": (
                        f"维稳主动换股：候选 {top_cand.get('name')} 评分 {top_score:.0f} "
                        f"高于当前弱势持仓 {weak_score:.0f} 分，且次日开盘需满足 [-3%, +4%] 安全走廊"
                    ),
                })

    # 第三步：严格按释放后的仓位与资金上限规划次日买入（防全仓乱买）
    remaining_positions_count = len([p for p in positions if str(p.get("code") or "").lower() not in projected_sell_codes])
    available_slots = max(0, MAX_POSITIONS - remaining_positions_count)
    projected_cash = round(cash + projected_release_cash, 2)
    max_allowed_mv = round(current_net_asset * max_pos_limit, 2)
    current_kept_mv = round(
        sum(
            float(p.get("last_price") or p.get("avg_cost_with_fee") or 0.0) * int(p.get("shares") or 0)
            for p in positions
            if str(p.get("code") or "").lower() not in projected_sell_codes
        ),
        2,
    )
    buyable_budget = max(0.0, min(projected_cash, max_allowed_mv - current_kept_mv))

    buy_plan: list[dict[str, Any]] = []
    if available_slots > 0 and buyable_budget >= 5000.0 and sorted_cands:
        per_ticket = min(10000.0, buyable_budget / max(1, available_slots))
        for cand in sorted_cands:
            if len(buy_plan) >= available_slots or buyable_budget < 5000.0:
                break
            code = str(cand.get("code") or "").lower()
            ref_price = parse_float(cand.get("price"), 0.0)
            if not code or ref_price <= 0:
                continue

            ticket = min(per_ticket, buyable_budget)
            shares = int(ticket // ref_price // 100) * 100
            if shares < 100:
                continue

            est_amount = round(shares * ref_price, 2)
            est_fee = calc_commission(est_amount)
            if est_amount + est_fee > buyable_budget:
                shares -= 100
                if shares < 100:
                    continue
                est_amount = round(shares * ref_price, 2)
                est_fee = calc_commission(est_amount)

            buyable_budget = round(buyable_budget - est_amount - est_fee, 2)
            is_swap_buy = len(sell_plan) > 0
            max_open_str = "+5.5%" if is_star_or_chinext(code) else "+4.0%"
            buy_plan.append({
                "code": code,
                "name": cand.get("name", code),
                "action_type": "卖出换股" if is_swap_buy else "新开仓",
                "shares": shares,
                "ref_price": round(ref_price, 2),
                "est_amount": est_amount,
                "est_fee": est_fee,
                "score": parse_float(cand.get("score"), 80.0),
                "strategy": cand.get("tag", "多策略共振"),
                "open_condition": f"次日开盘需在 [-3.0%, {max_open_str}] 且非一字涨停",
                "reason": f"评分 {cand.get('score', '--')} · {cand.get('tag', '多策略共振')}",
            })

    # 若原计划为主动换股但最终无合适可买标的（如预算不足），则撤回非风控主动换股单，避免空仓踏空
    if not buy_plan:
        sell_plan = [s for s in sell_plan if s.get("action_type") != "卖出换股"]

    swap_plan: list[dict[str, Any]] = []
    if sell_plan and buy_plan:
        for s_item, b_item in zip(sell_plan, buy_plan):
            s_item["action_type"] = "卖出换股"
            b_item["action_type"] = "卖出换股"
            swap_plan.append({
                "sell_code": s_item["code"],
                "sell_name": s_item["name"],
                "buy_code": b_item["code"],
                "buy_name": b_item["name"],
                "note": f"卖出 {s_item['name']}({s_item['code']}) 换入 {b_item['name']}({b_item['code']})",
            })

    if sell_plan and buy_plan:
        summary = (
            f"计划 {target_day.isoformat()} 卖出换股 {len(swap_plan)} 组（卖出优先释放仓位，"
            f"买入需满足次日开盘 [-3%, +4%] 且非一字涨停）。"
        )
    elif sell_plan:
        summary = f"计划 {target_day.isoformat()} 卖出 {len(sell_plan)} 只触发风控标的（一字跌停则顺延开板执行），暂不新增买入。"
    elif buy_plan:
        summary = f"计划 {target_day.isoformat()} 在 {regime}（仓位上限 {int(max_pos_limit * 100)}%）内新开仓 {len(buy_plan)} 只。"
    else:
        extra = f"（{'；'.join(hold_notes)}）" if hold_notes else ""
        summary = (
            f"市场温度 {temp:.1f}°（{regime}，仓位上限 {int(max_pos_limit * 100)}%），"
            f"暂无触发止损/止盈的 T+1 卖出标的，亦不超仓位开新仓，维持观察{extra}。"
        )

    return {
        "target_trading_day": target_day.isoformat(),
        "regime": regime,
        "max_position_pct": int(round(max_pos_limit * 100)),
        "sell_plan": sell_plan,
        "buy_plan": buy_plan,
        "swap_plan": swap_plan,
        "hold_notes": hold_notes,
        "summary": summary,
    }


def settle_for_beijing_day(journal: dict[str, Any], market_state: dict[str, Any], spot_data: Any) -> dict[str, Any]:
    """按北京时间交易日历推进并结算；非交易日跳过新增交易结算，同日重复运行保持幂等。"""
    now_bj = now_beijing()
    today_bj = now_bj.date()
    today_str = today_bj.isoformat()
    trading_today = is_trading_day(today_bj)

    meta = journal.setdefault("meta", {})
    meta["updated_at"] = now_bj.strftime("%Y-%m-%d %H:%M:%S")
    meta["phase"] = "正式运行期（无人干预）" if today_str >= OFFICIAL_START_DATE else "试运行期（至 2026-12-31）"

    quotes = extract_quote_bars(spot_data, market_state)

    # 刷新现有持仓最新价格与 T+1 可卖股数
    for pos in journal.get("positions", []):
        code = str(pos.get("code") or "").lower()
        bar = quotes.get(code)
        if bar and bar.get("price", 0) > 0:
            pos["last_price"] = round(float(bar["price"]), 2)
        buy_date = str(pos.get("buy_date") or "")
        if trading_today and buy_date and buy_date < today_str:
            pos["sellable_shares"] = int(pos.get("shares") or 0)

    # 非交易日（周六/周日/法定休市日）：不执行买卖结算，日历标记为“休市”
    if not trading_today:
        next_td = next_trading_day(today_bj)
        net_asset_holiday = round(
            float(journal.get("cash") or 0.0)
            + sum(
                float(p.get("last_price") or p.get("avg_cost_with_fee") or 0.0) * int(p.get("shares") or 0)
                for p in journal.get("positions", [])
            ),
            2,
        )
        journal["today_actions"] = {
            "trading_day": today_str,
            "is_trading_day": False,
            "status_label": "休市 · 非交易日不执行买卖",
            "actions": [],
            "skipped_notes": [],
        }
        journal.setdefault("tomorrow_plan", {})["target_trading_day"] = next_td.isoformat()
        journal.setdefault("calendar_days", {})[today_str] = {
            "date": today_str,
            "is_trading_day": False,
            "summary_tag": "休市",
            "pct_display": "—",
            "net_asset": net_asset_holiday,
            "cash": round(float(journal.get("cash") or 0.0), 2),
            "market_value": round(net_asset_holiday - float(journal.get("cash") or 0.0), 2),
            "total_fee": 0.0,
            "actions": [],
            "skipped_notes": [],
            "plan_note": f"非交易日休市，作战计划自动顺延至下一交易日 {next_td.isoformat()}。",
        }
        return journal

    # 交易日且尚未结算 today_str 时，按昨日计划 + 今日真实盘口完成撮合结算
    if meta.get("last_settled_trading_day") != today_str:
        cash = float(journal.get("cash") or INITIAL_CAPITAL)
        positions = journal.get("positions", [])
        today_actions: list[dict[str, Any]] = []
        skipped_notes: list[str] = []

        prev_plan = journal.get("tomorrow_plan") or {}
        planned_sells = prev_plan.get("sell_plan") or []
        planned_buys = prev_plan.get("buy_plan") or []

        sold_today_items: list[dict[str, Any]] = []
        bought_today_items: list[dict[str, Any]] = []
        deferred_sells: list[dict[str, Any]] = []

        # 1. 先执行计划卖出（严格校验 T+1 与一字跌停流动性锁定）
        remaining_positions: list[dict[str, Any]] = []
        sell_map = {str(s.get("code") or "").lower(): s for s in planned_sells}

        for pos in positions:
            code = str(pos.get("code") or "").lower()
            sellable = int(pos.get("sellable_shares") or 0)
            total_shares = int(pos.get("shares") or 0)
            bar = quotes.get(code)

            if code in sell_map and sellable > 0:
                s_req = sell_map[code]
                if (bar or {}).get("is_one_word_limit_down"):
                    note = f"{pos['name']}({code}) 今日全天一字跌停无法卖出，顺延至下一开板交易日执行止损"
                    skipped_notes.append(note)
                    deferred_sells.append(s_req)
                    remaining_positions.append(pos)
                    continue

                if (bar or {}).get("is_one_word_limit_up"):
                    note = f"{pos['name']}({code}) 今日一字涨停封死，取消卖出继续持有让利润奔跑"
                    skipped_notes.append(note)
                    remaining_positions.append(pos)
                    continue

                sell_shares = min(sellable, int(s_req.get("shares") or sellable))
                exec_price = float((bar or {}).get("open") or (bar or {}).get("price") or pos.get("last_price") or s_req.get("ref_price") or 0.0)
                if sell_shares > 0 and exec_price > 0:
                    gross = round(sell_shares * exec_price, 2)
                    fee = calc_commission(gross)
                    net_in = round(gross - fee, 2)
                    cash = round(cash + net_in, 2)

                    avg_cost = float(pos.get("avg_cost_with_fee") or exec_price)
                    trade_pnl = round((exec_price - avg_cost) * sell_shares - fee, 2)
                    journal["realized_pnl"] = round(float(journal.get("realized_pnl") or 0.0) + trade_pnl, 2)
                    journal["total_sell_fee"] = round(float(journal.get("total_sell_fee") or 0.0) + fee, 2)
                    if trade_pnl >= 0:
                        journal["win_count"] = int(journal.get("win_count") or 0) + 1
                    else:
                        journal["loss_count"] = int(journal.get("loss_count") or 0) + 1

                    act = {
                        "date": today_str,
                        "side": "SELL",
                        "action_type": "清仓",
                        "status": "已成交",
                        "code": code,
                        "name": pos["name"],
                        "shares": sell_shares,
                        "price": round(exec_price, 2),
                        "amount": gross,
                        "fee": fee,
                        "realized_pnl": trade_pnl,
                        "swap_pair": None,
                        "reason": s_req.get("reason", "风控卖出"),
                    }
                    today_actions.append(act)
                    sold_today_items.append(act)

                    left_shares = total_shares - sell_shares
                    if left_shares > 0:
                        pos["shares"] = left_shares
                        pos["sellable_shares"] = max(0, sellable - sell_shares)
                        remaining_positions.append(pos)
                    continue

            remaining_positions.append(pos)

        positions = remaining_positions
        pos_by_code = {str(p.get("code") or "").lower(): p for p in positions}

        # 2. 再执行计划买入（校验高开/平开/低开安全走廊、一字板过滤、现金与槽位上限）
        for b_req in planned_buys:
            code = str(b_req.get("code") or "").lower()
            if not code:
                continue
            bar = quotes.get(code)
            eligible, exec_price, open_note = evaluate_open_buy_eligibility(code, bar)
            if not eligible:
                skipped_notes.append(f"{b_req.get('name', code)}({code})：{open_note}")
                continue

            if code not in pos_by_code and len(positions) >= MAX_POSITIONS:
                skipped_notes.append(f"{b_req.get('name', code)}({code})：持仓已达 {MAX_POSITIONS} 只上限，跳过开仓")
                continue

            shares = int(b_req.get("shares") or 0)
            if shares < 100:
                continue

            gross = round(shares * exec_price, 2)
            fee = calc_commission(gross)
            total_cost = round(gross + fee, 2)
            if total_cost > cash:
                # 资金略微不足时按整手向下适配
                affordable_shares = int((cash - MIN_COMMISSION_PER_SIDE) // exec_price // 100) * 100
                if affordable_shares < 100:
                    skipped_notes.append(f"{b_req.get('name', code)}({code})：可用现金不足以覆盖最小一手（含佣金），放弃买入")
                    continue
                shares = affordable_shares
                gross = round(shares * exec_price, 2)
                fee = calc_commission(gross)
                total_cost = round(gross + fee, 2)
                if total_cost > cash:
                    continue

            cash = round(cash - total_cost, 2)
            journal["total_buy_fee"] = round(float(journal.get("total_buy_fee") or 0.0) + fee, 2)

            if code in pos_by_code:
                existing = pos_by_code[code]
                old_shares = int(existing.get("shares") or 0)
                old_cost_total = float(existing.get("avg_cost_with_fee") or exec_price) * old_shares
                new_shares = old_shares + shares
                new_avg_cost = round((old_cost_total + total_cost) / new_shares, 3)
                existing["shares"] = new_shares
                # 新增买入部分严格遵守 T+1，当日不可卖出
                existing["sellable_shares"] = int(existing.get("sellable_shares") or 0)
                existing["last_buy_date"] = today_str
                existing["last_price"] = round(float((bar or {}).get("price") or exec_price), 2)
                existing["avg_cost_with_fee"] = new_avg_cost
                existing["stop_loss"] = round(new_avg_cost * (1 + STOP_LOSS_PCT), 2)
                existing["take_profit"] = round(new_avg_cost * (1 + TAKE_PROFIT_PCT), 2)
                action_type = "卖出换股" if sold_today_items else "加仓"
            else:
                new_avg_cost = round(total_cost / shares, 3)
                close_p = round(float((bar or {}).get("price") or exec_price), 2)
                new_pos = {
                    "code": code,
                    "name": b_req.get("name", code),
                    "shares": shares,
                    "sellable_shares": 0,  # 当日买入严格 T+1 锁定
                    "buy_date": today_str,
                    "last_buy_date": today_str,
                    "avg_cost_with_fee": new_avg_cost,
                    "raw_cost": round(exec_price, 2),
                    "last_price": close_p,
                    "stop_loss": round(new_avg_cost * (1 + STOP_LOSS_PCT), 2),
                    "take_profit": round(new_avg_cost * (1 + TAKE_PROFIT_PCT), 2),
                    "strategy": b_req.get("strategy", "多策略共振"),
                    "entry_score": parse_float(b_req.get("score"), 80.0),
                    "opened_at": now_bj.strftime("%Y-%m-%d %H:%M:%S"),
                }
                positions.append(new_pos)
                pos_by_code[code] = new_pos
                action_type = "卖出换股" if sold_today_items else "新开仓"

            swap_pair = None
            if sold_today_items and action_type == "卖出换股":
                ref_sell = sold_today_items[0]
                ref_sell["action_type"] = "卖出换股"
                swap_pair = f"{ref_sell['name']}({ref_sell['code']}) → {b_req.get('name', code)}({code})"
                ref_sell["swap_pair"] = swap_pair

            act = {
                "date": today_str,
                "side": "BUY",
                "action_type": action_type,
                "status": "已成交",
                "code": code,
                "name": b_req.get("name", code),
                "shares": shares,
                "price": round(exec_price, 2),
                "amount": gross,
                "fee": fee,
                "swap_pair": swap_pair,
                "reason": f"{open_note} · {b_req.get('reason', '计划执行')}",
            }
            today_actions.append(act)
            bought_today_items.append(act)

        journal["cash"] = cash
        journal["positions"] = positions
        meta["last_settled_trading_day"] = today_str

        if today_actions:
            journal.setdefault("trade_history", []).extend(today_actions)

        market_mv = round(
            sum(
                float(p.get("last_price") or p.get("avg_cost_with_fee") or 0.0) * int(p.get("shares") or 0)
                for p in positions
            ),
            2,
        )
        net_asset = round(cash + market_mv, 2)
        cum_pct = ((net_asset - INITIAL_CAPITAL) / INITIAL_CAPITAL) * 100.0
        day_fee = round(sum(float(a.get("fee") or 0.0) for a in today_actions), 2)

        if sold_today_items and bought_today_items:
            summary_tag = "卖出换股"
        elif bought_today_items:
            summary_tag = "加仓买入" if any(x["action_type"] == "加仓" for x in bought_today_items) else "新开仓"
        elif sold_today_items:
            summary_tag = "卖出清仓"
        else:
            summary_tag = "持仓 T+1"

        journal.setdefault("calendar_days", {})[today_str] = {
            "date": today_str,
            "is_trading_day": True,
            "summary_tag": summary_tag,
            "pct_display": f"{cum_pct:+.2f}%",
            "net_asset": net_asset,
            "cash": cash,
            "market_value": market_mv,
            "total_fee": day_fee,
            "actions": today_actions,
            "skipped_notes": skipped_notes,
            "plan_note": (
                f"当日结算完成，总资产 ¥{net_asset:,.2f}，当笔手续费 ¥{day_fee:.2f}。"
                + (f" 盘口过滤提示：{'；'.join(skipped_notes)}" if skipped_notes else "")
            ),
        }

        journal["today_actions"] = {
            "trading_day": today_str,
            "is_trading_day": True,
            "status_label": (
                f"今日成交 {len(today_actions)} 笔（卖出 {len(sold_today_items)} / 买入 {len(bought_today_items)}）"
                if today_actions
                else "今日无成交 · 持仓 T+1 观察"
            ),
            "actions": today_actions,
            "skipped_notes": skipped_notes,
        }

    # 3. 盘后定调：生成下一交易日作战计划
    sentiment = market_state.get("sentiment") or {}
    temp = parse_float(sentiment.get("temperature"), 25.4)
    regime, max_pos_limit, allow_active_swap = regime_from_temp(temp)

    cash_now = float(journal.get("cash") or 0.0)
    mv_now = round(
        sum(
            float(p.get("last_price") or p.get("avg_cost_with_fee") or 0.0) * int(p.get("shares") or 0)
            for p in journal.get("positions", [])
        ),
        2,
    )
    net_asset_now = round(cash_now + mv_now, 2)
    next_td = next_trading_day(today_bj)
    candidates = market_state.get("candidates") or []

    journal["tomorrow_plan"] = build_tomorrow_plan(
        target_day=next_td,
        temp=temp,
        regime=regime,
        max_pos_limit=max_pos_limit,
        allow_active_swap=allow_active_swap,
        cash=cash_now,
        positions=journal.get("positions", []),
        candidates=candidates,
        quotes=quotes,
        current_net_asset=net_asset_now,
    )

    # 同步刷新当日日历格子净值
    today_cal = journal.setdefault("calendar_days", {}).get(today_str)
    if today_cal and today_cal.get("is_trading_day"):
        cum_pct_now = ((net_asset_now - INITIAL_CAPITAL) / INITIAL_CAPITAL) * 100.0
        today_cal["net_asset"] = net_asset_now
        today_cal["cash"] = cash_now
        today_cal["market_value"] = mv_now
        today_cal["pct_display"] = f"{cum_pct_now:+.2f}%"

    return journal


def main() -> None:
    journal = load_json_safe(LEDGER_PATH, default_seed_journal())
    if not journal.get("positions") and not journal.get("calendar_days"):
        journal = default_seed_journal()

    market_state = load_json_safe(MARKET_STATE_PATH, {})
    spot_data = load_json_safe(SPOT_CACHE_PATH, {})

    updated_journal = settle_for_beijing_day(journal, market_state, spot_data)
    save_json_atomic(LEDGER_PATH, updated_journal)

    # 同步回写兼容字段到 market_state.json
    cash_now = float(updated_journal.get("cash") or 0.0)
    mv_now = round(
        sum(
            float(p.get("last_price") or p.get("avg_cost_with_fee") or 0.0) * int(p.get("shares") or 0)
            for p in updated_journal.get("positions", [])
        ),
        2,
    )
    net_asset_now = round(cash_now + mv_now, 2)
    total_fee = round(
        float(updated_journal.get("total_buy_fee") or 0.0)
        + float(updated_journal.get("total_sell_fee") or 0.0),
        2,
    )
    net_pnl = round(net_asset_now - INITIAL_CAPITAL, 2)
    net_pnl_pct = (net_pnl / INITIAL_CAPITAL) * 100.0

    market_state["ledger"] = {
        "module_title": "观澜量化 · 投资账簿",
        "phase_label": updated_journal["meta"].get("phase", "试运行期（至 2026-12-31）"),
        "trial_end_date": "2026-12-31",
        "official_start_date": OFFICIAL_START_DATE,
        "initial_capital": INITIAL_CAPITAL,
        "net_asset": net_asset_now,
        "cash": cash_now,
        "market_value": mv_now,
        "net_pnl": net_pnl,
        "net_pnl_pct": round(net_pnl_pct, 2),
        "realized_pnl": round(float(updated_journal.get("realized_pnl") or 0.0), 2),
        "unrealized_pnl": round(net_pnl - float(updated_journal.get("realized_pnl") or 0.0), 2),
        "total_fee": total_fee,
        "buy_fee": round(float(updated_journal.get("total_buy_fee") or 0.0), 2),
        "sell_fee": round(float(updated_journal.get("total_sell_fee") or 0.0), 2),
        "win_count": int(updated_journal.get("win_count") or 0),
        "loss_count": int(updated_journal.get("loss_count") or 0),
        "position_count": len(updated_journal.get("positions", [])),
        "max_positions": MAX_POSITIONS,
        "today_actions": updated_journal.get("today_actions", {}),
        "tomorrow_plan": updated_journal.get("tomorrow_plan", {}),
        "updated_at": updated_journal["meta"].get("updated_at", ""),
    }
    if isinstance(market_state, dict) and market_state:
        save_json_atomic(MARKET_STATE_PATH, market_state)

    print(
        f"[OK] 观澜量化 · 投资账簿已更新 | 日期: {updated_journal['today_actions'].get('trading_day')} | "
        f"状态: {updated_journal['today_actions'].get('status_label')} | "
        f"净值: ¥{net_asset_now:,.2f} | 累计费用: ¥{total_fee:.2f} | "
        f"明日计划({updated_journal['tomorrow_plan'].get('target_trading_day')}): "
        f"买{len(updated_journal['tomorrow_plan'].get('buy_plan', []))} / 卖{len(updated_journal['tomorrow_plan'].get('sell_plan', []))}"
    )


if __name__ == "__main__":
    main()
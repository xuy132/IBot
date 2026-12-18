import json
import math
import os
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path

BJ_TZ = timezone(timedelta(hours=8))

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "public" / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

MARKET_STATE_PATH = DATA_DIR / "market_state.json"
LEDGER_JOURNAL_PATH = DATA_DIR / "ledger_journal.json"
OVERNIGHT_RISK_PATH = DATA_DIR / "overnight_risks.json"

# 关键交易与风控配置（围绕“赢多亏少、资金做大做强”）
CONFIG = {
    "initial_capital": 100000.0,
    "single_stock_mode": True,      # 默认开启单一主攻模式（True=单槽位集中；False=多票模式）
    "multi_max_positions": 6,       # 多票模式最大持仓数
    "commission_rate": 0.0005,      # 双向万五 (0.05%)
    "min_notional_for_fee": 10000.0,# 不足 1 万元按 1 万元计
    "min_fee_per_side": 5.0,        # 单边最低 5 元
    "buy_band_low_pct": -0.02,      # 建仓价格区间下沿：参考价 -2.0%
    "buy_band_high_pct": 0.02,      # 建仓价格区间软上限：参考价 +2.0%
    "open_corridor_low_pct": -0.03, # 开盘安全走廊下沿：-3.0%
    "open_corridor_high_pct": 0.04,# 开盘安全走廊上限：+4.0%
    "low_open_dump_pct": -0.03,     # 开盘跌幅 <= -3.0% 视为大幅低开，直接触发清仓卖出
    "stop_loss_pct": -0.06,         # 止损线：-6.0%
    "take_profit_pct": 0.12,        # 止盈线：+12.0%
    "trial_end_date": "2026-12-31", # 试运行截止日
    "official_start_date": "2027-01-01", # 正式起算日
}

# 2026-2027 法定休市日（补充周末自动识别）
HOLIDAY_SET = {
    "2026-01-01", "2026-01-02",
    "2026-02-16", "2026-02-17", "2026-02-18", "2026-02-19", "2026-02-20",
    "2026-04-06", "2026-05-01", "2026-06-19", "2026-09-25",
    "2026-10-01", "2026-10-02", "2026-10-05", "2026-10-06", "2026-10-07",
    "2027-01-01",
}


def bj_now() -> datetime:
    return datetime.now(BJ_TZ)


def clean_code(raw_code: str) -> str:
    s = str(raw_code or "").strip().lower()
    s = re.sub(r"^(sh|sz|bj)", "", s)
    digits = re.findall(r"\d{6}", s)
    return digits[0] if digits else s


def is_trading_day(date_str: str) -> bool:
    if date_str in HOLIDAY_SET:
        return False
    dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=BJ_TZ)
    return dt.weekday() < 5


def next_trading_day(date_str: str) -> str:
    dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=BJ_TZ)
    while True:
        dt += timedelta(days=1)
        cand = dt.strftime("%Y-%m-%d")
        if is_trading_day(cand):
            return cand


def calc_side_fee(notional: float) -> float:
    if notional <= 0:
        return 0.0
    base = max(float(notional), CONFIG["min_notional_for_fee"])
    return round(max(base * CONFIG["commission_rate"], CONFIG["min_fee_per_side"]), 2)


def parse_price_num(val, fallback: float = 0.0) -> float:
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(val) and val > 0 else fallback
    if isinstance(val, str):
        m = re.findall(r"\d+(?:\.\d+)?", val.replace(",", ""))
        if m:
            num = float(m[0])
            if math.isfinite(num) and num > 0:
                return num
    return fallback


def parse_pct_num(val, fallback: float = 0.0) -> float:
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(val) else fallback
    if isinstance(val, str):
        m = re.findall(r"[+-]?\d+(?:\.\d+)?", val.replace("%", ""))
        if m:
            return float(m[0])
    return fallback


def load_json_safe(path: Path, default):
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def build_default_positions() -> list[dict]:
    return [
        {"code": "sz002685", "name": "华东重机", "shares": 900, "sellable_shares": 900, "buy_date": "2026-12-14", "avg_cost_with_fee": 10.296, "last_price": 10.30, "open_price": 10.30, "stop_loss": 9.67, "take_profit": 11.52, "strategy": "放量趋势突破", "opened_at": "2026-12-14 15:52:57"},
        {"code": "sh600150", "name": "中国船舶", "shares": 200, "sellable_shares": 200, "buy_date": "2026-12-14", "avg_cost_with_fee": 36.895, "last_price": 36.90, "open_price": 36.90, "stop_loss": 34.66, "take_profit": 41.29, "strategy": "均线多头蓄势", "opened_at": "2026-12-14 15:52:57"},
        {"code": "sz000158", "name": "常山北明", "shares": 300, "sellable_shares": 300, "buy_date": "2026-12-14", "avg_cost_with_fee": 25.197, "last_price": 25.20, "open_price": 25.20, "stop_loss": 23.67, "take_profit": 28.20, "strategy": "均线多头蓄势", "opened_at": "2026-12-14 15:52:57"},
        {"code": "sz301316", "name": "慧博云通", "shares": 100, "sellable_shares": 100, "buy_date": "2026-12-14", "avg_cost_with_fee": 60.050, "last_price": 60.05, "open_price": 60.05, "stop_loss": 56.40, "take_profit": 67.20, "strategy": "均线多头蓄势", "opened_at": "2026-12-14 15:52:57"},
        {"code": "sz002268", "name": "电科网安", "shares": 300, "sellable_shares": 300, "buy_date": "2026-12-14", "avg_cost_with_fee": 25.747, "last_price": 25.75, "open_price": 25.75, "stop_loss": 24.19, "take_profit": 28.82, "strategy": "均线多头蓄势", "opened_at": "2026-12-14 15:52:57"},
        {"code": "sz300766", "name": "每日互动", "shares": 300, "sellable_shares": 300, "buy_date": "2026-12-14", "avg_cost_with_fee": 25.437, "last_price": 25.44, "open_price": 25.44, "stop_loss": 23.89, "take_profit": 28.47, "strategy": "放量趋势突破", "opened_at": "2026-12-14 15:52:57"},
    ]


def build_default_candidates() -> list[dict]:
    return [
        {"name": "二六三", "code": "sz002467", "tag": "2策略共振·趋势回踩+资金活跃", "score": 82, "detail": "量比1.1倍，换手20.06%", "price": "¥6.32", "pct": "+9.15%", "turnover": "20.06%", "overhang": "5% 轻套牢", "stop": "¥5.94", "target": "¥7.08", "isUp": True, "category": "多策略共振"},
        {"name": "福莱新材", "code": "sh605488", "tag": "2策略共振·趋势回踩+资金活跃", "score": 82, "detail": "量比1.1倍，换手13.25%", "price": "¥53.84", "pct": "+7.00%", "turnover": "13.25%", "overhang": "10% 轻套牢", "stop": "¥50.61", "target": "¥60.30", "isUp": True, "category": "趋势回踩"},
        {"name": "托伦斯", "code": "sz301583", "tag": "2策略共振·趋势回踩+资金活跃", "score": 82, "detail": "量比1.1倍，换手20.55%", "price": "¥123.79", "pct": "+5.61%", "turnover": "20.55%", "overhang": "14% 轻套牢", "stop": "¥116.36", "target": "¥138.64", "isUp": True, "category": "多策略共振"},
        {"name": "天博智能", "code": "sh603448", "tag": "2策略共振·趋势回踩+资金活跃", "score": 82, "detail": "量比1.1倍，换手26.05%", "price": "¥53.28", "pct": "+7.27%", "turnover": "26.05%", "overhang": "10% 轻套牢", "stop": "¥50.08", "target": "¥59.67", "isUp": True, "category": "放量突破"},
        {"name": "安培龙", "code": "sz301413", "tag": "2策略共振·趋势回踩+资金活跃", "score": 82, "detail": "量比1.1倍，换手10.88%", "price": "¥99.70", "pct": "+8.38%", "turnover": "10.88%", "overhang": "7% 轻套牢", "stop": "¥93.72", "target": "¥111.66", "isUp": True, "category": "多策略共振"},
        {"name": "南宁百货", "code": "sh600712", "tag": "2策略共振·趋势回踩+资金活跃", "score": 82, "detail": "量比1.1倍，换手15.85%", "price": "¥5.29", "pct": "+5.38%", "turnover": "15.85%", "overhang": "15% 轻套牢", "stop": "¥4.97", "target": "¥5.92", "isUp": True, "category": "均线多头"},
        {"name": "精锻科技", "code": "sz300258", "tag": "2策略共振·趋势回踩+资金活跃", "score": 82, "detail": "量比1.1倍，换手12.93%", "price": "¥10.78", "pct": "+5.69%", "turnover": "12.93%", "overhang": "14% 轻套牢", "stop": "¥10.13", "target": "¥12.07", "isUp": True, "category": "趋势回踩"},
        {"name": "积成电子", "code": "sz002339", "tag": "2策略共振·趋势回踩+资金活跃", "score": 82, "detail": "量比1.1倍，换手13.82%", "price": "¥7.36", "pct": "+5.60%", "turnover": "13.82%", "overhang": "14% 轻套牢", "stop": "¥6.92", "target": "¥8.24", "isUp": True, "category": "均线多头"},
    ]


def rank_candidates_for_win_ratio(candidates: list[dict], blocked_code6_set: set[str], available_cash: float, max_slot_budget: float) -> tuple[list[dict], list[str]]:
    """同分打破平局排序 + 夜间高危公告拦截 + 100 股整手资金适配度过滤"""
    skipped = []
    usable = []

    for c in candidates:
        code = str(c.get("code") or "")
        code6 = clean_code(code)
        name = str(c.get("name") or code)
        price = parse_price_num(c.get("price"), 0.0)

        if code6 in blocked_code6_set:
            skipped.append(f"{name}({code}) 命中夜间高危公告风险，已自动拦截")
            continue

        if price <= 0:
            skipped.append(f"{name}({code}) 价格无效，已跳过")
            continue

        lot_cost = price * 100.0 + calc_side_fee(price * 100.0)
        budget_cap = max(min(available_cash, max_slot_budget), 0.0)
        if budget_cap < lot_cost:
            skipped.append(
                f"{name}({code}) 单手成本约 ¥{lot_cost:.0f} 超出当前槽位预算/现金（¥{budget_cap:.0f}），已跳过"
            )
            continue

        overhang_pct = parse_pct_num(c.get("overhang"), 20.0)
        turnover_pct = parse_pct_num(c.get("turnover"), 0.0)
        score = float(c.get("score") or 0)
        # 综合排序分：主看策略评分，其次看上方套牢盘越轻越好，再次看换手活跃度
        tie_breaker = score * 100.0 - overhang_pct * 10.0 + min(turnover_pct, 30.0) * 1.5
        usable.append({**c, "_price": price, "_tie_breaker": tie_breaker, "_overhang_pct": overhang_pct})

    usable.sort(key=lambda x: x["_tie_breaker"], reverse=True)
    return usable, skipped


def build_buy_band(ref_price: float) -> tuple[float, float, float]:
    """返回 (区间下沿, 区间软上限, 硬追高上限)"""
    low_px = round(ref_price * (1.0 + CONFIG["buy_band_low_pct"]), 2)
    soft_high_px = round(ref_price * (1.0 + CONFIG["buy_band_high_pct"]), 2)
    hard_cap_px = round(ref_price * (1.0 + CONFIG["open_corridor_high_pct"]), 2)
    high_px = min(soft_high_px, hard_cap_px)
    if high_px < low_px:
        high_px = low_px
    return low_px, high_px, hard_cap_px


def run_engine():
    now_dt = bj_now()
    today_str = os.environ.get("LEDGER_DATE", "").strip() or now_dt.strftime("%Y-%m-%d")
    now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")
    trading_today = is_trading_day(today_str)
    next_day = next_trading_day(today_str)

    market_state = load_json_safe(MARKET_STATE_PATH, {})
    prev_journal = load_json_safe(LEDGER_JOURNAL_PATH, {})
    overnight_risks = load_json_safe(OVERNIGHT_RISK_PATH, {})

    blocked_code6_set = {
        clean_code(x.get("code6") or x.get("code"))
        for x in (overnight_risks.get("blocked_buys") or [])
    }

    single_stock_mode = bool(CONFIG["single_stock_mode"])
    max_positions = 1 if single_stock_mode else int(CONFIG["multi_max_positions"])

    initial_capital = float(prev_journal.get("meta", {}).get("initial_capital") or CONFIG["initial_capital"])
    cash = float(prev_journal.get("cash") if prev_journal.get("cash") is not None else 54436.0)
    positions = prev_journal.get("positions") or build_default_positions()

    total_buy_fee = float(prev_journal.get("total_buy_fee") or 30.0)
    total_sell_fee = float(prev_journal.get("total_sell_fee") or 0.0)
    win_count = int(prev_journal.get("win_count") or 0)
    loss_count = int(prev_journal.get("loss_count") or 0)

    # 读取当前情绪温度与建议仓位上限
    snap_curr = ((market_state.get("snapshots") or {}).get(today_str)) or market_state or {}
    sent = snap_curr.get("sentiment") or {}
    regime = str(sent.get("regime") or "冰点")
    temperature = float(sent.get("temperature") if sent.get("temperature") is not None else 25.4)
    max_pos_pct = float(sent.get("max_position_pct") if sent.get("max_position_pct") is not None else 25.0)

    today_actions = []
    skipped_notes = []

    # 1. 若非交易日：直接休市处理，不乱跳交易日
    if not trading_today:
        status_label = "今日休市 · 非交易日无成交"
    else:
        # 2. 先检查现有持仓的 T+1 可卖、低开 <= -3% 直接清仓、止损/止盈、一字跌停顺延
        kept_positions = []
        for pos in positions:
            shares = int(pos.get("shares") or 0)
            buy_date = str(pos.get("buy_date") or "")
            sellable = shares if (buy_date and buy_date < today_str) else int(pos.get("sellable_shares") or 0)
            pos["sellable_shares"] = sellable

            last_px = parse_price_num(pos.get("last_price"), 0.0)
            open_px = parse_price_num(pos.get("open_price"), last_px)
            stop_px = parse_price_num(pos.get("stop_loss"), last_px * 0.94 if last_px else 0.0)
            target_px = parse_price_num(pos.get("take_profit"), last_px * 1.12 if last_px else 0.0)
            is_limit_down_locked = bool(pos.get("is_limit_down_locked", False))

            open_chg_pct = ((open_px - last_px) / last_px) if (last_px > 0 and open_px > 0) else 0.0
            hit_low_open_dump = open_chg_pct <= CONFIG["low_open_dump_pct"]
            hit_stop = last_px > 0 and stop_px > 0 and last_px <= stop_px
            hit_target = last_px > 0 and target_px > 0 and last_px >= target_px

            should_exit = sellable > 0 and (hit_low_open_dump or hit_stop or hit_target)
            if should_exit:
                if is_limit_down_locked:
                    skipped_notes.append(f"{pos.get('name')}({pos.get('code')}) 触发卖出条件但一字跌停封死，顺延下一交易日优先卖出")
                    kept_positions.append(pos)
                    continue

                sell_px = open_px if hit_low_open_dump else last_px
                gross_sell = round(sell_px * sellable, 2)
                fee = calc_side_fee(gross_sell)
                net_in = round(gross_sell - fee, 2)
                cash = round(cash + net_in, 2)
                total_sell_fee = round(total_sell_fee + fee, 2)

                cost_px = parse_price_num(pos.get("avg_cost_with_fee"), sell_px)
                realized_pnl = round((sell_px - cost_px) * sellable - fee, 2)
                if realized_pnl > 0:
                    win_count += 1
                elif realized_pnl < 0:
                    loss_count += 1

                reason_txt = (
                    f"开盘低开 {open_chg_pct*100:.2f}% 触发硬清仓纪律"
                    if hit_low_open_dump
                    else ("触及止损线，执行硬止损清仓" if hit_stop else "触及止盈锚点，执行止盈离场")
                )
                today_actions.append({
                    "action_type": "清仓卖出",
                    "name": pos.get("name"),
                    "code": pos.get("code"),
                    "shares": sellable,
                    "price": round(sell_px, 2),
                    "fee": fee,
                    "realized_pnl": realized_pnl,
                    "reason": reason_txt,
                })

                remain = shares - sellable
                if remain > 0:
                    pos["shares"] = remain
                    pos["sellable_shares"] = 0
                    kept_positions.append(pos)
            else:
                kept_positions.append(pos)

        positions = kept_positions

        # 3. 评估是否适合开仓（仓位槽位未满、情绪允许、区间内且无高危风险）
        market_val_now = sum(parse_price_num(p.get("last_price"), 0.0) * int(p.get("shares") or 0) for p in positions)
        net_asset_now = round(cash + market_val_now, 2)
        target_max_pos_val = round(net_asset_now * (max_pos_pct / 100.0), 2)
        remaining_pos_quota = max(round(target_max_pos_val - market_val_now, 2), 0.0)

        raw_candidates = snap_curr.get("candidates") or market_state.get("candidates") or build_default_candidates()
        ranked_cands, cand_skips = rank_candidates_for_win_ratio(
            raw_candidates,
            blocked_code6_set=blocked_code6_set,
            available_cash=cash,
            max_slot_budget=remaining_pos_quota if single_stock_mode else max(remaining_pos_quota / max(max_positions - len(positions), 1), 0.0),
        )
        skipped_notes.extend(cand_skips)

        if len(positions) >= max_positions:
            skipped_notes.append(
                f"当前持仓 {len(positions)}/{max_positions} 已达{'单一主攻槽位' if single_stock_mode else '仓位槽位'}上限，本轮不新增开仓"
            )
        elif remaining_pos_quota < 100.0:
            skipped_notes.append(
                f"当前持仓市值已接近情绪仓位上限（{max_pos_pct:.0f}%），不适合强行开仓，保留现金防守"
            )
        elif ranked_cands:
            top_pick = ranked_cands[0]
            ref_px = top_pick["_price"]
            band_low, band_high, hard_cap = build_buy_band(ref_px)
            # 模拟盘后/日结复核时，默认以参考价或区间中枢校验是否落入建仓区间
            sim_exec_px = round(min(max(ref_px, band_low), band_high), 2)
            in_band = (band_low <= sim_exec_px <= band_high) and (sim_exec_px <= hard_cap)

            if not in_band:
                skipped_notes.append(
                    f"{top_pick.get('name')}({top_pick.get('code')}) 价格超出建仓区间 [¥{band_low:.2f}, ¥{band_high:.2f}]，放弃追高开仓"
                )
            else:
                slot_cap = remaining_pos_quota if single_stock_mode else min(remaining_pos_quota, cash)
                shares_to_buy = int(math.floor(slot_cap / sim_exec_px / 100.0) * 100)
                if shares_to_buy >= 100:
                    gross_buy = round(sim_exec_px * shares_to_buy, 2)
                    fee = calc_side_fee(gross_buy)
                    if cash >= gross_buy + fee:
                        cash = round(cash - gross_buy - fee, 2)
                        total_buy_fee = round(total_buy_fee + fee, 2)
                        avg_cost_with_fee = round((gross_buy + fee) / shares_to_buy, 3)
                        stop_px = round(sim_exec_px * (1.0 + CONFIG["stop_loss_pct"]), 2)
                        target_px = round(sim_exec_px * (1.0 + CONFIG["take_profit_pct"]), 2)

                        positions.append({
                            "code": top_pick.get("code"),
                            "name": top_pick.get("name"),
                            "shares": shares_to_buy,
                            "sellable_shares": 0,  # 当天买入严格 T+1 不可卖
                            "buy_date": today_str,
                            "avg_cost_with_fee": avg_cost_with_fee,
                            "last_price": sim_exec_px,
                            "open_price": sim_exec_px,
                            "stop_loss": stop_px,
                            "take_profit": target_px,
                            "strategy": top_pick.get("tag") or "多策略共振优选",
                            "opened_at": now_str,
                        })

                        today_actions.append({
                            "action_type": "新开仓",
                            "name": top_pick.get("name"),
                            "code": top_pick.get("code"),
                            "shares": shares_to_buy,
                            "price": sim_exec_px,
                            "fee": fee,
                            "reason": f"建仓区间 [¥{band_low:.2f}, ¥{band_high:.2f}] 内达标开仓（{'单一主攻模式' if single_stock_mode else '多票模式'}）",
                        })

        if today_actions:
            status_label = f"今日执行 {len(today_actions)} 笔自动交易"
        elif positions:
            status_label = "今日无成交 · 持仓 T+1 观察"
        else:
            status_label = "今日无成交 · 空仓防守观望"

    # 4. 生成“计划明天买卖什么”（含建仓价格区间、放弃/低开清仓条件、公告风险过滤）
    market_val = round(sum(parse_price_num(p.get("last_price"), 0.0) * int(p.get("shares") or 0) for p in positions), 2)
    net_asset = round(cash + market_val, 2)
    total_fee = round(total_buy_fee + total_sell_fee, 2)
    net_pnl = round(net_asset - initial_capital, 2)
    net_pnl_pct = round((net_pnl / initial_capital) * 100.0, 2) if initial_capital > 0 else 0.0

    tomorrow_sell_plan = []
    for p in positions:
        sellable = int(p.get("sellable_shares") or 0)
        if sellable <= 0 and str(p.get("buy_date") or "") < today_str:
            sellable = int(p.get("shares") or 0)
        if sellable > 0:
            ref_px = parse_price_num(p.get("last_price"), 0.0)
            stop_px = parse_price_num(p.get("stop_loss"), ref_px * 0.94)
            target_px = parse_price_num(p.get("take_profit"), ref_px * 1.12)
            tomorrow_sell_plan.append({
                "action_type": "风控/低开清仓预案",
                "name": p.get("name"),
                "code": p.get("code"),
                "shares": sellable,
                "ref_price": round(ref_px, 2),
                "reason": (
                    f"若次日低开 ≤ -3.0%（约 ≤ ¥{ref_px * 0.97:.2f}）或跌破止损 ¥{stop_px:.2f} 直接清仓；"
                    f"冲高达止盈 ¥{target_px:.2f} 锁盈；一字跌停则顺延"
                ),
            })

    tomorrow_buy_plan = []
    quota_tomorrow = max(round(net_asset * (max_pos_pct / 100.0) - market_val, 2), 0.0)
    raw_cands_next = snap_curr.get("candidates") or market_state.get("candidates") or build_default_candidates()
    ranked_next, _ = rank_candidates_for_win_ratio(
        raw_cands_next,
        blocked_code6_set=blocked_code6_set,
        available_cash=cash,
        max_slot_budget=quota_tomorrow if single_stock_mode else max(quota_tomorrow / max(max_positions - len(positions), 1), 0.0),
    )

    if len(positions) < max_positions and quota_tomorrow >= 100.0 and ranked_next:
        pick = ranked_next[0]
        ref_px = pick["_price"]
        band_low, band_high, hard_cap = build_buy_band(ref_px)
        plan_shares = int(math.floor(quota_tomorrow / ref_px / 100.0) * 100)
        if plan_shares >= 100:
            tomorrow_buy_plan.append({
                "action_type": "区间拟买入",
                "name": pick.get("name"),
                "code": pick.get("code"),
                "shares": plan_shares,
                "ref_price": round(ref_px, 2),
                "buy_band": f"¥{band_low:.2f} - ¥{band_high:.2f}",
                "open_condition": (
                    f"建仓区间 [¥{band_low:.2f}, ¥{band_high:.2f}]（开盘安全走廊上限 ¥{hard_cap:.2f}）；"
                    f"早盘须通过夜间公告风控，高开超上限或低开破位则放弃开仓"
                ),
            })

    if tomorrow_sell_plan and tomorrow_buy_plan:
        tomorrow_summary = (
            f"市场温度 {temperature:.1f}°（{regime}，仓位上限 {max_pos_pct:.0f}%）· "
            f"{'单一主攻模式' if single_stock_mode else '多票模式'}：现有持仓按低开/止损/止盈纪律执行，"
            f"新开仓严格卡建仓价格区间与早盘公告风控。"
        )
    elif tomorrow_sell_plan:
        tomorrow_summary = (
            f"市场温度 {temperature:.1f}°（{regime}，仓位上限 {max_pos_pct:.0f}%）：当前仓位已贴近或处于防守状态，"
            f"重点盯防持仓低开 ≥ 3% 直接清仓与止损/止盈线，暂不盲目加仓。"
        )
    elif tomorrow_buy_plan:
        b0 = tomorrow_buy_plan[0]
        tomorrow_summary = (
            f"市场温度 {temperature:.1f}°（{regime}，仓位上限 {max_pos_pct:.0f}%）：优选 {b0['name']}({b0['code']}) "
            f"建仓区间 {b0['buy_band']}，早盘先过夜间公告风控，不达区间或风险触发则放弃开仓。"
        )
    else:
        tomorrow_summary = (
            f"市场温度 {temperature:.1f}°（{regime}，仓位上限 {max_pos_pct:.0f}%），暂无满足仓位与区间准入的新开仓计划，"
            f"维持现有持仓纪律观察，宁可观望不硬做低胜率单。"
        )

    # 5. 更新交易日历记录
    calendar_days = dict(prev_journal.get("calendar_days") or {})
    day_fee = round(sum(float(a.get("fee") or 0.0) for a in today_actions), 2)
    summary_tag = (
        today_actions[0]["action_type"]
        if today_actions
        else ("休市" if not trading_today else ("持仓 T+1" if positions else "空仓观望"))
    )
    calendar_days[today_str] = {
        "date": today_str,
        "is_trading_day": trading_today,
        "summary_tag": summary_tag,
        "pct_display": f"{net_pnl_pct:+.2f}%" if trading_today else "—",
        "net_asset": net_asset,
        "total_fee": day_fee,
        "actions": today_actions,
        "plan_note": f"{status_label}；{tomorrow_summary}",
    }

    ledger_journal = {
        "meta": {
            "initial_capital": initial_capital,
            "single_stock_mode": single_stock_mode,
            "max_positions": max_positions,
            "trial_end_date": CONFIG["trial_end_date"],
            "official_start_date": CONFIG["official_start_date"],
            "last_settled_trading_day": today_str,
            "updated_at": now_str,
        },
        "cash": cash,
        "market_value": market_val,
        "net_asset": net_asset,
        "net_pnl": net_pnl,
        "net_pnl_pct": net_pnl_pct,
        "total_buy_fee": total_buy_fee,
        "total_sell_fee": total_sell_fee,
        "total_fee": total_fee,
        "win_count": win_count,
        "loss_count": loss_count,
        "positions": positions,
        "today_actions": {
            "trading_day": today_str,
            "is_trading_day": trading_today,
            "status_label": status_label,
            "actions": today_actions,
            "skipped_notes": skipped_notes,
        },
        "tomorrow_plan": {
            "target_trading_day": next_day,
            "regime": regime,
            "max_position_pct": max_pos_pct,
            "sell_plan": tomorrow_sell_plan,
            "buy_plan": tomorrow_buy_plan,
            "swap_plan": [],
            "summary": tomorrow_summary,
        },
        "calendar_days": calendar_days,
    }

    with LEDGER_JOURNAL_PATH.open("w", encoding="utf-8") as f:
        json.dump(ledger_journal, f, ensure_ascii=False, indent=2)

    # 同步回写 market_state.json 的账簿摘要
    market_state["ledger"] = {
        "initial_capital": initial_capital,
        "single_stock_mode": single_stock_mode,
        "max_positions": max_positions,
        "cash": cash,
        "market_value": market_val,
        "net_asset": net_asset,
        "net_pnl": net_pnl,
        "net_pnl_pct": net_pnl_pct,
        "buy_fee": total_buy_fee,
        "sell_fee": total_sell_fee,
        "total_fee": total_fee,
        "win_count": win_count,
        "loss_count": loss_count,
        "updated_at": now_str,
        "positions": positions,
        "today_actions": ledger_journal["today_actions"],
        "tomorrow_plan": ledger_journal["tomorrow_plan"],
    }
    if market_state.get("snapshots") and today_str in market_state["snapshots"]:
        market_state["snapshots"][today_str]["ledger"] = market_state["ledger"]

    with MARKET_STATE_PATH.open("w", encoding="utf-8") as f:
        json.dump(market_state, f, ensure_ascii=False, indent=2)

    print(
        f"[OK] 观澜量化 · 投资账簿已更新 | 日期: {today_str} | "
        f"模式: {'单一主攻(1槽)' if single_stock_mode else f'多票({max_positions}槽)'} | "
        f"状态: {status_label} | 净值: ¥{net_asset:,.2f} | "
        f"累计费用: ¥{total_fee:,.2f} | 明日计划({next_day}): 买{len(tomorrow_buy_plan)} / 卖{len(tomorrow_sell_plan)}"
    )


if __name__ == "__main__":
    run_engine()
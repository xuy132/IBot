import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import akshare as ak
import numpy as np
import pandas as pd
import requests

# 输出路径（对应 Cloudflare Pages 静态目录）
OUTPUT_PATH = os.path.join("public", "data", "market_state.json")
MAX_SNAPSHOT_DAYS = 30

# 北京时间 (UTC+8)
BJ_TZ = timezone(timedelta(hours=8))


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
    """判断是否为沪深京 A 股 6 位代码"""
    c = str(code).strip().zfill(6)
    if len(c) != 6 or not c.isdigit():
        return False
    return c.startswith(("60", "68", "00", "30", "43", "83", "87", "92"))


def to_exchange_symbol(code: str) -> str:
    """将 6 位数字代码转换为 sh600519 / sz000001 / bj830001 格式"""
    c = str(code).strip().zfill(6)
    if c.startswith(("60", "68")):
        return f"sh{c}"
    if c.startswith(("00", "30")):
        return f"sz{c}"
    if c.startswith(("43", "83", "87", "92")):
        return f"bj{c}"
    return f"sz{c}"


def get_board_limit_ratio(code: str) -> float:
    """返回板块涨跌幅限制比例"""
    c = str(code).strip().zfill(6)
    if c.startswith(("30", "68")):
        return 0.20
    if c.startswith(("43", "83", "87", "92")):
        return 0.30
    return 0.10


def calc_limit_prices(prev_close: float, code: str) -> tuple[float, float]:
    """按交易所四舍五入至分规则计算理论涨停价与跌停价"""
    ratio = get_board_limit_ratio(code)
    up_px = round(prev_close * (1.0 + ratio) + 1e-8, 2)
    down_px = round(prev_close * (1.0 - ratio) + 1e-8, 2)
    return up_px, down_px


def get_a_share_trade_calendar(target_date: str) -> tuple[bool, list[str]]:
    """
    获取 A 股真实交易日历，校验 target_date 是否为真实交易日，
    并返回截止 target_date 的最近 45 个真实交易日列表（升序）。
    """
    try:
        cal_df = ak.tool_trade_date_hist_sina()
        if cal_df is not None and not cal_df.empty:
            dates = sorted(
                pd.to_datetime(cal_df["trade_date"]).dt.strftime("%Y-%m-%d").unique().tolist()
            )
            recent_dates = [d for d in dates if d <= target_date][-45:]
            is_trade_day = target_date in set(dates)
            return is_trade_day, recent_dates
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 获取新浪交易日历接口异常，启用工作日+指数成交校验兜底: {e}")

    # 兜底：先排除周末，再通过上证指数当日是否产生有效成交确认
    dt = datetime.strptime(target_date, "%Y-%m-%d")
    if dt.weekday() >= 5:
        return False, []
    try:
        resp = requests.get(
            "https://qt.gtimg.cn/q=sh000001",
            headers={"Referer": "https://gu.qq.com/", "User-Agent": "Mozilla/5.0"},
            timeout=6,
        )
        text = resp.content.decode("gbk", errors="ignore")
        parts = text.split('="', 1)[1].rstrip('";\n').split("~")
        quote_date_raw = str(parts[30])[:8]  # YYYYMMDD
        quote_date = f"{quote_date_raw[:4]}-{quote_date_raw[4:6]}-{quote_date_raw[6:8]}"
        return quote_date == target_date, [target_date] if quote_date == target_date else []
    except Exception:
        return False, []


def fetch_tencent_batch_spot() -> pd.DataFrame:
    """
    第三重保底源：直接并发请求腾讯 qt.gtimg.cn 批量接口获取沪深京全部 A 股行情
    返回字段包含：代码、名称、最新价、昨收、今开、最高、最低、涨跌幅、换手率、成交量、成交额
    """
    print(f"[{now_bj_str()}] 正在启用第三重保底源: 腾讯财经沪深京批量行情快照...")
    all_codes = set()

    # 沪深 A 股列表
    try:
        df_sh_sz = ak.stock_info_a_code_name()
        if df_sh_sz is not None and not df_sh_sz.empty:
            for c in df_sh_sz["code"].astype(str):
                c6 = c.strip().zfill(6)
                if is_a_share_code(c6):
                    all_codes.add(c6)
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 获取沪深代码列表异常: {e}")

    # 北交所 A 股列表
    try:
        df_bj = ak.stock_info_bj_name_code()
        if df_bj is not None and not df_bj.empty:
            code_col = "证券代码" if "证券代码" in df_bj.columns else df_bj.columns[0]
            for c in df_bj[code_col].astype(str):
                c6 = c.strip().zfill(6)
                if is_a_share_code(c6):
                    all_codes.add(c6)
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 获取北交所代码列表异常: {e}")

    if not all_codes:
        raise ValueError("无法获取沪深京 A 股代码列表")

    symbols = [to_exchange_symbol(c) for c in sorted(all_codes)]
    rows = []
    batch_size = 80
    headers = {"Referer": "https://gu.qq.com/", "User-Agent": "Mozilla/5.0"}

    for i in range(0, len(symbols), batch_size):
        chunk = symbols[i : i + batch_size]
        url = f"https://qt.gtimg.cn/q={','.join(chunk)}"
        try:
            resp = requests.get(url, headers=headers, timeout=8)
            text = resp.content.decode("gbk", errors="ignore")
            for line in text.split(";"):
                line = line.strip()
                if not line or '="' not in line:
                    continue
                parts = line.split('="', 1)[1].rstrip('"').split("~")
                if len(parts) < 38:
                    continue
                price = float(parts[3] or 0)
                prev_close = float(parts[4] or 0)
                vol = float(parts[6] or 0)
                if price <= 0 or prev_close <= 0:
                    continue
                code = str(parts[2]).zfill(6)
                name = parts[1]
                open_px = float(parts[5] or price)
                change_pct = float(parts[32] or 0)
                high = float(parts[33] or price)
                low = float(parts[34] or price)
                amount_wan = float(parts[37] or 0)
                turnover = float(parts[38]) if len(parts) > 38 and parts[38] else 0.0
                rows.append(
                    {
                        "代码": code,
                        "名称": name,
                        "最新价": price,
                        "昨收": prev_close,
                        "今开": open_px,
                        "最高": high,
                        "最低": low,
                        "涨跌幅": change_pct,
                        "换手率": turnover,
                        "成交量": vol,
                        "成交额": amount_wan * 10000.0,
                    }
                )
        except Exception:
            continue
        time.sleep(0.03)

    if len(rows) < 1000:
        raise RuntimeError(f"腾讯批量接口返回有效股票数量过少 ({len(rows)})")

    print(f"[{now_bj_str()}] ✅ 腾讯保底源获取成功，共 {len(rows)} 条原始记录")
    return pd.DataFrame(rows)


def fetch_spot_with_fallback() -> pd.DataFrame:
    """
    获取沪深京全市场 A 股实时快照（东财 -> 新浪 -> 腾讯批量接口）
    """
    required = ["代码", "名称", "最新价", "昨收", "今开", "最高", "最低", "涨跌幅", "换手率", "成交量", "成交额"]

    # 1. 主源：东方财富沪深京全市场快照
    try:
        print(f"[{now_bj_str()}] 尝试主源: 东方财富沪深京 A 股全市场快照...")
        df_em = ak.stock_zh_a_spot_em()
        if df_em is not None and not df_em.empty:
            for col in required:
                if col not in df_em.columns:
                    df_em[col] = 0.0
            print(f"[{now_bj_str()}] ✅ 东财主源获取成功，共 {len(df_em)} 条原始记录")
            return df_em[required]
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 东财主源不可用（海外IP常见限流）: {e}")

    # 2. 备源：新浪财经 + 北交所补充
    print(f"[{now_bj_str()}] 正在切换备源: 新浪财经 stock_zh_a_spot_sina...")
    try:
        df_sina = ak.stock_zh_a_spot_sina()
        if df_sina is not None and not df_sina.empty:
            df = df_sina.copy()
            df["代码"] = df["代码"].astype(str).str.replace(r"^(sh|sz|bj)", "", regex=True).str.zfill(6)
            if "换手率" not in df.columns:
                df["换手率"] = 0.0
            for col in required:
                if col not in df.columns:
                    df[col] = 0.0
            print(f"[{now_bj_str()}] ✅ 新浪备源获取成功，共 {len(df)} 条原始记录")
            return df[required]
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 新浪备源失败: {e}")

    # 3. 保底源：腾讯财经沪深京全量批量行情
    return fetch_tencent_batch_spot()


def filter_valid_a_share_pool(raw_df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """
    严格执行股票池过滤规则：
    1. 范围：沪深京全部 A 股（60/68/00/30/43/83/87/92）
    2. 排除：ST、*ST、退市整理、成交量为 0 的停牌股
    返回：(过滤后的有效 DataFrame, 过滤统计信息)
    """
    df = raw_df.copy()
    raw_total = len(df)

    df["代码"] = df["代码"].astype(str).str.replace(r"^(sh|sz|bj)", "", regex=True).str.zfill(6)
    df["名称"] = df["名称"].astype(str).str.strip()

    for col in ["最新价", "昨收", "今开", "最高", "最低", "涨跌幅", "换手率", "成交量", "成交额"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    # 1) 仅保留沪深京 A 股代码
    df = df[df["代码"].map(is_a_share_code)].copy()
    after_scope = len(df)

    # 2) 排除 ST、*ST、退市整理
    is_st_or_delist = df["名称"].str.contains(r"ST|退", case=False, regex=True, na=True)
    excluded_st_delist = int(is_st_or_delist.sum())
    df = df[~is_st_or_delist].copy()

    # 3) 排除成交量为 0 或价格无效的停牌股
    is_suspended = (df["成交量"] <= 0) | (df["最新价"] <= 0) | (df["昨收"] <= 0)
    excluded_suspended = int(is_suspended.sum())
    df = df[~is_suspended].copy()

    # 按代码去重
    df = df.drop_duplicates(subset=["代码"], keep="first").reset_index(drop=True)

    stats = {
        "raw_total": raw_total,
        "after_scope": after_scope,
        "excluded_st_delist": excluded_st_delist,
        "excluded_suspended": excluded_suspended,
        "valid_sample_count": int(len(df)),
    }
    return df, stats


def fetch_kline_with_fallback(code: str, count: int = 45) -> pd.DataFrame:
    """获取单只股票前复权日 K 线（腾讯直连主源 + 东财备用）"""
    sym = to_exchange_symbol(code)
    try:
        url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,{count},qfq"
        resp = requests.get(
            url,
            headers={"Referer": "https://gu.qq.com/", "User-Agent": "Mozilla/5.0"},
            timeout=6,
        )
        data = resp.json()
        stock_node = data.get("data", {}).get(sym, {})
        raw_list = stock_node.get("qfqday") or stock_node.get("day") or []
        if len(raw_list) >= 2:
            rows = []
            for item in raw_list:
                if len(item) >= 6:
                    rows.append(
                        {
                            "日期": str(item[0])[:10],
                            "开盘": float(item[1]),
                            "收盘": float(item[2]),
                            "最高": float(item[3]),
                            "最低": float(item[4]),
                            "成交量": float(item[5]),
                        }
                    )
            return pd.DataFrame(rows)
    except Exception:
        pass

    end_date = now_bj().strftime("%Y%m%d")
    start_date = (now_bj() - timedelta(days=max(count * 2, 30))).strftime("%Y%m%d")
    return ak.stock_zh_a_hist(
        symbol=code,
        period="daily",
        start_date=start_date,
        end_date=end_date,
        adjust="qfq",
    )


def calc_ths_streak_days(code: str, today_str: str, today_close: float, today_prev_close: float) -> int:
    """
    对齐同花顺口径计算连续涨停板数：
    - 沿实际成交日 K 线序列逐日回溯；
    - 每日收盘价达到前收理论涨停价（允许 0.01 元精度误差）即计为 1 板；
    - 遇停牌无 K 线自动跳过，遇到非涨停交易日立即终止计数。
    """
    try:
        hist = fetch_kline_with_fallback(code, count=18)
        records = []
        if hist is not None and not hist.empty:
            for _, r in hist.iterrows():
                d_str = str(r["日期"])[:10]
                c_px = float(r["收盘"])
                v_vol = float(r["成交量"])
                if c_px > 0 and v_vol > 0:
                    records.append((d_str, c_px))

        # 确保最新交易日实时收盘价纳入序列末尾
        if not records or records[-1][0] < today_str:
            if today_prev_close > 0:
                records.append(("0000-00-00", today_prev_close))
            records.append((today_str, today_close))
        elif records[-1][0] == today_str:
            records[-1] = (today_str, today_close)

        if len(records) < 2:
            return 1

        streak = 0
        for idx in range(len(records) - 1, 0, -1):
            prev_close = records[idx - 1][1]
            cur_close = records[idx][1]
            if prev_close <= 0:
                break
            limit_up_px, _ = calc_limit_prices(prev_close, code)
            if cur_close >= limit_up_px - 0.01:
                streak += 1
            else:
                break
        return max(streak, 1)
    except Exception:
        return 1


def load_existing_store() -> dict:
    """读取现有 market_state.json，兼容旧版单日格式"""
    if not os.path.exists(OUTPUT_PATH):
        return {"latest": "", "trading_calendar": [], "snapshots": {}}
    try:
        with open(OUTPUT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("snapshots"), dict):
            return {
                "latest": data.get("latest", ""),
                "trading_calendar": data.get("trading_calendar", []),
                "snapshots": data["snapshots"],
            }
        if isinstance(data, dict) and "market" in data:
            old_date = str(data.get("updated_at") or today_bj_str())[:10]
            return {"latest": old_date, "trading_calendar": [old_date], "snapshots": {old_date: data}}
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 读取历史 snapshots 失败，将初始化新结构: {e}")
    return {"latest": "", "trading_calendar": [], "snapshots": {}}


def compute_market_and_micro(
    valid_df: pd.DataFrame,
    pool_stats: dict,
    today_str: str,
    prev_snapshot: dict | None,
    history_snapshots: dict,
) -> tuple[dict, dict, list[str]]:
    """
    基于严格过滤后的沪深京有效样本计算 market 与 micro 指标
    """
    df = valid_df.copy()
    valid_count = int(len(df))

    # 1. 涨/平/跌家数与成交额（基于有效样本）
    up_count = int((df["涨跌幅"] > 0.001).sum())
    down_count = int((df["涨跌幅"] < -0.001).sum())
    flat_count = int(valid_count - up_count - down_count)
    up_ratio = round(up_count / max(valid_count, 1), 3)
    total_amount_yi = round(float(df["成交额"].sum()) / 1e8, 1)

    # 2. 7档涨跌幅分布直方图
    pct = df["涨跌幅"]
    distribution = [
        {"bucket": "≤-7%", "count": int((pct <= -7.0).sum()), "type": "down_heavy"},
        {"bucket": "-7~-3%", "count": int(((pct > -7.0) & (pct <= -3.0)).sum()), "type": "down_mid"},
        {"bucket": "-3~0%", "count": int(((pct > -3.0) & (pct < -0.001)).sum()), "type": "down_light"},
        {"bucket": "平盘", "count": flat_count, "type": "flat"},
        {"bucket": "0~3%", "count": int(((pct > 0.001) & (pct < 3.0)).sum()), "type": "up_light"},
        {"bucket": "3~7%", "count": int(((pct >= 3.0) & (pct < 7.0)).sum()), "type": "up_mid"},
        {"bucket": "≥7%", "count": int((pct >= 7.0).sum()), "type": "up_heavy"},
    ]

    # 3. 精确计算每只有效样本的理论涨跌停价（排除 N / C 无涨跌幅限制新股）
    has_limit = ~df["名称"].str.startswith(("N", "C"))
    limit_df = df[has_limit].copy()

    limit_prices = [
        calc_limit_prices(prev_c, c)
        for prev_c, c in zip(limit_df["昨收"].tolist(), limit_df["代码"].tolist())
    ]
    limit_df["涨停价"] = [p[0] for p in limit_prices]
    limit_df["跌停价"] = [p[1] for p in limit_prices]

    is_limit_up = limit_df["最新价"] >= (limit_df["涨停价"] - 0.001)
    is_limit_down = limit_df["最新价"] <= (limit_df["跌停价"] + 0.001)

    limit_up_df = limit_df[is_limit_up].copy()
    limit_down_df = limit_df[is_limit_down].copy()

    limit_up_non_st = int(len(limit_up_df))
    limit_down_non_st = int(len(limit_down_df))

    # 一字涨停 / 一字跌停（全程最高价 == 最低价）
    limit_up_one_word = int(
        ((limit_up_df["最高"] > 0) & ((limit_up_df["最高"] - limit_up_df["最低"]).abs() < 1e-4)).sum()
    )
    limit_down_one_word = int(
        ((limit_down_df["最高"] > 0) & ((limit_down_df["最高"] - limit_down_df["最低"]).abs() < 1e-4)).sum()
    )

    # 炸板数与封板率：盘中最高价触及涨停价但当前未封住
    touched_limit_up = (limit_df["最高"] >= (limit_df["涨停价"] - 0.001)) & (~is_limit_up)
    broken_count = int(touched_limit_up.sum())
    seal_denom = limit_up_non_st + broken_count
    seal_rate = round((limit_up_non_st / seal_denom * 100.0), 1) if seal_denom > 0 else 0.0

    # 4. 连板梯队（对齐同花顺口径，遍历所有非ST涨停股统计连板高度）
    ladder_buckets = {5: [], 4: [], 3: [], 2: []}
    max_streak = 1 if limit_up_non_st > 0 else 0

    # 按成交额降序扫描涨停股（通常全市场非ST涨停 30~120 只，全量或前 120 只全覆盖）
    scan_df = limit_up_df.sort_values(by="成交额", ascending=False).head(120)
    for _, row in scan_df.iterrows():
        c = row["代码"]
        nm = row["名称"]
        st = calc_ths_streak_days(
            code=c,
            today_str=today_str,
            today_close=float(row["最新价"]),
            today_prev_close=float(row["昨收"]),
        )
        if st > max_streak:
            max_streak = st
        if st >= 5:
            ladder_buckets[5].append((st, nm))
        elif st in ladder_buckets:
            ladder_buckets[st].append((st, nm))
        time.sleep(0.025)

    # 5板+ 按连板高度降序排列展示龙头名称
    ladder_buckets[5].sort(key=lambda x: x[0], reverse=True)
    five_plus_names = [f"{nm}({st}板)" if st > 5 else nm for st, nm in ladder_buckets[5]]

    streak_ladder = [
        {"height": "5板+", "count": len(ladder_buckets[5]), "stocks": five_plus_names[:4]},
        {"height": "4板", "count": len(ladder_buckets[4]), "stocks": [nm for _, nm in ladder_buckets[4]][:4]},
        {"height": "3板", "count": len(ladder_buckets[3]), "stocks": [nm for _, nm in ladder_buckets[3]][:4]},
        {"height": "2板", "count": len(ladder_buckets[2]), "stocks": [nm for _, nm in ladder_buckets[2]][:4]},
    ]

    # 5. 昨日涨停今日表现 & 连板晋级率
    prev_codes = []
    if prev_snapshot and isinstance(prev_snapshot.get("micro"), dict):
        prev_codes = prev_snapshot["micro"].get("limit_up_codes") or []

    today_limit_up_codes = limit_up_df["代码"].tolist()
    today_limit_up_set = set(today_limit_up_codes)

    if prev_codes:
        prev_today_df = df[df["代码"].isin(set(prev_codes))]
        if not prev_today_df.empty:
            prev_limit_up_today_pct = round(float(prev_today_df["涨跌幅"].mean()), 2)
            promoted = sum(1 for c in prev_codes if c in today_limit_up_set)
            promotion_rate = round(promoted / len(prev_codes) * 100.0, 1)
        else:
            prev_limit_up_today_pct = 0.0
            promotion_rate = 0.0
    else:
        two_plus = sum(len(v) for v in ladder_buckets.values())
        promotion_rate = round(min(two_plus / max(limit_up_non_st, 1) * 100.0, 65.0), 1)
        prev_limit_up_today_pct = round(float(limit_up_df["涨跌幅"].mean() * 0.25), 2) if not limit_up_df.empty else 0.0

    # 6. 市场综合温度 (0~100) 与情绪阶段及动态仓位建议
    ratio_score = up_ratio * 100.0
    limit_net = max(limit_up_non_st - limit_down_non_st * 1.5, 0)
    limit_score = min((limit_net / 65.0) * 100.0, 100.0)
    amount_score = min((total_amount_yi / 13000.0) * 100.0, 100.0)
    temperature = round(float(np.clip(ratio_score * 0.45 + limit_score * 0.35 + amount_score * 0.20, 0.0, 100.0)), 1)

    if temperature >= 76:
        tag = "过热"
        suggested_pos_pct = 35
        advice = "情绪过热 · 建议上限仓位 35%，高位分歧加剧期收缩防线、锁定浮盈"
    elif temperature >= 56:
        tag = "主升"
        suggested_pos_pct = 75
        advice = "主升多头 · 建议上限仓位 75%，积极围绕主线高标与均线放量突破出击"
    elif temperature >= 44:
        tag = "分歧"
        suggested_pos_pct = 50
        advice = "震荡分歧 · 建议上限仓位 50%，去弱留强低吸前排换手核心"
    elif temperature >= 30:
        tag = "启动"
        suggested_pos_pct = 45
        advice = "情绪启动 · 建议上限仓位 45%，试错首板及均线多头拐点"
    else:
        tag = "冰点"
        suggested_pos_pct = 25
        advice = "冰点低吸 · 建议上限仓位 25%，分批低吸超跌核心等待放量破局"

    # 7. 近 5 个真实交易日情绪周期轨迹
    recent_tags = []
    hist_keys = sorted([k for k in history_snapshots.keys() if k < today_str])[-4:]
    for k in hist_keys:
        snap_m = history_snapshots[k].get("market", {})
        recent_tags.append(
            {
                "date": k[5:],
                "tag": snap_m.get("tag", "震荡"),
                "temp": snap_m.get("temperature", 50.0),
            }
        )
    recent_tags.append({"date": today_str[5:], "tag": tag, "temp": temperature})

    market_dict = {
        "temperature": temperature,
        "tag": tag,
        "advice": advice,
        "suggested_pos_pct": suggested_pos_pct,
        "valid_sample_count": valid_count,
        "pool_stats": pool_stats,
        "up_count": up_count,
        "flat_count": flat_count,
        "down_count": down_count,
        "up_ratio": up_ratio,
        "total_amount_yi": total_amount_yi,
    }

    micro_dict = {
        "valid_sample_count": valid_count,
        "distribution": distribution,
        "limit_up_non_st": limit_up_non_st,
        "limit_down_non_st": limit_down_non_st,
        "limit_up_one_word": limit_up_one_word,
        "limit_down_one_word": limit_down_one_word,
        "seal_rate": seal_rate,
        "broken_count": broken_count,
        "max_streak": max_streak,
        "streak_ladder": streak_ladder,
        "prev_limit_up_today_pct": prev_limit_up_today_pct,
        "promotion_rate": promotion_rate,
        "recent_tags": recent_tags,
        "limit_up_codes": today_limit_up_codes[:150],
    }

    return market_dict, micro_dict, today_limit_up_codes


def select_signals(valid_df: pd.DataFrame, today_str: str, gen_time: str, max_signals: int = 8) -> list:
    """从沪深京有效股票池筛选策略候选标的"""
    df = valid_df.copy()
    df = df[~df["名称"].str.startswith(("N", "C"))]

    pool = df[
        (df["最新价"] >= 5.0)
        & (df["最新价"] <= 260.0)
        & (df["涨跌幅"] >= 1.5)
        & (df["涨跌幅"] <= 8.2)
        & (df["最高"] > df["最低"])
    ].copy()

    if pool.empty:
        pool = df[(df["涨跌幅"] > 0.2) & (df["涨跌幅"] < 8.8)].copy()

    candidates = pool.sort_values(by="成交额", ascending=False).head(28)
    signals = []

    for _, row in candidates.iterrows():
        code = str(row["代码"]).zfill(6)
        name = str(row["名称"])
        price = float(row["最新价"])
        change_pct = round(float(row["涨跌幅"]), 2)
        turnover = round(float(row["换手率"]), 2)

        try:
            hist = fetch_kline_with_fallback(code, count=40)
            if hist is None or len(hist) < 20:
                continue

            closes = pd.to_numeric(hist["收盘"], errors="coerce").dropna()
            vols = pd.to_numeric(hist["成交量"], errors="coerce").dropna()
            if len(closes) < 20 or len(vols) < 6:
                continue

            ma5 = closes.tail(5).mean()
            ma10 = closes.tail(10).mean()
            ma20 = closes.tail(20).mean()
            vol_5_avg = vols.iloc[-6:-1].mean()
            today_vol = vols.iloc[-1]

            is_bull_ma = (price >= ma5) and (ma5 >= ma10 * 0.995) and (ma10 >= ma20 * 0.99)
            vol_ratio = (today_vol / vol_5_avg) if vol_5_avg > 0 else 1.0

            if not is_bull_ma:
                continue

            score = 65
            if ma5 > ma10 > ma20:
                score += 10
            if 1.2 <= vol_ratio <= 3.0:
                score += 10
            if 3.0 <= turnover <= 12.0:
                score += 5
            score = min(int(score), 95)

            strategy = "放量趋势突破" if vol_ratio >= 1.3 else "均线多头蓄势"
            reason = (
                f"5/10/20日均线多头排列，换手率{turnover}%，"
                f"量比{vol_ratio:.1f}倍温和放量，站稳短期均线"
            )

            signals.append(
                {
                    "id": f"{today_str}-{code}",
                    "symbol": to_exchange_symbol(code),
                    "code": code,
                    "name": name,
                    "price": round(price, 2),
                    "change_pct": change_pct,
                    "turnover": turnover,
                    "strategy": strategy,
                    "stop_loss": round(price * 0.94, 2),
                    "take_profit": round(price * 1.12, 2),
                    "reason": reason,
                    "score": score,
                    "generated_at": gen_time,
                }
            )

            time.sleep(0.08)
            if len(signals) >= max_signals:
                break
        except Exception as e:
            print(f"[{now_bj_str()}] 跳过个股 {code}({name}) K线校验: {e}")
            continue

    signals.sort(key=lambda x: x["score"], reverse=True)
    return signals


def main():
    gen_time = now_bj_str()
    today_str = today_bj_str()
    print(f"[{gen_time}] ====================================================")
    print(f"[{gen_time}] 观澜量化 · 启动全市场微观盘面与策略快照生成 ({today_str})")

    # 1. 严格校验 A 股真实交易日历
    is_trade_day, recent_trade_days = get_a_share_trade_calendar(today_str)
    if not is_trade_day:
        print(f"[{now_bj_str()}] ⏸️ 今日 ({today_str}) 为 A 股休市日（非真实交易日），跳过快照生成并保持现有数据不变。")
        sys.exit(0)

    # 2. 读取已有快照仓库，并剔除历史中可能误入的非交易日快照
    store = load_existing_store()
    snapshots = store.get("snapshots", {})
    valid_cal_set = set(recent_trade_days) if recent_trade_days else set()
    if valid_cal_set:
        for k in list(snapshots.keys()):
            if k not in valid_cal_set:
                print(f"[{now_bj_str()}] 🧹 清理非交易日历史快照: {k}")
                del snapshots[k]

    prev_keys = sorted([k for k in snapshots.keys() if k < today_str])
    prev_snapshot = snapshots[prev_keys[-1]] if prev_keys else None

    # 3. 获取并严格过滤沪深京有效股票池
    raw_spot_df = fetch_spot_with_fallback()
    valid_df, pool_stats = filter_valid_a_share_pool(raw_spot_df)

    if pool_stats["valid_sample_count"] < 2000:
        raise RuntimeError(f"有效样本数异常过低 ({pool_stats['valid_sample_count']})，拒绝写入！")

    # 4. 计算市场温度 + 微观结构
    market_info, micro_info, _ = compute_market_and_micro(
        valid_df=valid_df,
        pool_stats=pool_stats,
        today_str=today_str,
        prev_snapshot=prev_snapshot,
        history_snapshots=snapshots,
    )

    # 5. 筛选策略决策流信号
    signals = select_signals(valid_df, today_str=today_str, gen_time=gen_time, max_signals=8)

    # 6. 日志打印完整核对信息
    ladder_summary = " | ".join(
        f"{item['height']}: {item['count']}家({','.join(item['stocks']) or '-'})"
        for item in micro_info["streak_ladder"]
    )
    print(f"[{now_bj_str()}] ---------------- 观澜量化 · 盘面核对报告 ----------------")
    print(
        f"[{now_bj_str()}] [股票池核对] 原始记录={pool_stats['raw_total']} | 沪深京范围={pool_stats['after_scope']} | "
        f"剔除ST/退市={pool_stats['excluded_st_delist']} | 剔除停牌0成交={pool_stats['excluded_suspended']} | "
        f"有效样本数={pool_stats['valid_sample_count']}"
    )
    print(
        f"[{now_bj_str()}] [涨跌与量能] 涨={market_info['up_count']} | 平={market_info['flat_count']} | "
        f"跌={market_info['down_count']} | 上涨占比={market_info['up_ratio']*100:.1f}% | "
        f"两市成交={market_info['total_amount_yi']}亿 | 综合温度={market_info['temperature']}°({market_info['tag']})"
    )
    print(
        f"[{now_bj_str()}] [涨跌停微观] 非ST涨停={micro_info['limit_up_non_st']} (一字={micro_info['limit_up_one_word']}) | "
        f"非ST跌停={micro_info['limit_down_non_st']} (一字={micro_info['limit_down_one_word']}) | "
        f"炸板={micro_info['broken_count']} | 封板率={micro_info['seal_rate']}% | "
        f"昨停今表现={micro_info['prev_limit_up_today_pct']}% | 晋级率={micro_info['promotion_rate']}%"
    )
    print(f"[{now_bj_str()}] [连板高度] 最高={micro_info['max_streak']}连板 | {ladder_summary}")
    print(f"[{now_bj_str()}] [策略信号] 筛选出 {len(signals)} 只趋势候选标的")
    print(f"[{now_bj_str()}] ---------------------------------------------------------")

    # 7. 写入当日快照并保留最近 MAX_SNAPSHOT_DAYS 个真实交易日
    snapshots[today_str] = {
        "date": today_str,
        "updated_at": gen_time,
        "session": current_session_label(),
        "market": market_info,
        "micro": micro_info,
        "signals": signals,
    }

    sorted_dates = sorted(snapshots.keys())
    if len(sorted_dates) > MAX_SNAPSHOT_DAYS:
        for old_k in sorted_dates[:-MAX_SNAPSHOT_DAYS]:
            del snapshots[old_k]

    final_payload = {
        "latest": today_str,
        "trading_calendar": recent_trade_days[-30:] if recent_trade_days else sorted_dates,
        "snapshots": snapshots,
    }

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    tmp_path = f"{OUTPUT_PATH}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(final_payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, OUTPUT_PATH)
    print(f"[{now_bj_str()}] ✅ 已成功写入 {OUTPUT_PATH} (最新交易日: {today_str}，累计 {len(snapshots)} 个交易日快照)")


if __name__ == "__main__":
    main()

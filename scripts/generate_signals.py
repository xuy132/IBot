import json
import os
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


def to_exchange_symbol(code: str) -> str:
    """将 6 位数字代码转换为 sh600519 / sz000001 格式"""
    c = str(code).strip().zfill(6)
    if c.startswith("6"):
        return f"sh{c}"
    if c.startswith(("0", "3")):
        return f"sz{c}"
    if c.startswith(("4", "8", "9")):
        return f"bj{c}"
    return f"sz{c}"


def get_limit_threshold(code: str) -> float:
    """根据板块返回涨跌停判定阈值（略留 0.2% 精度容差）"""
    c = str(code).strip().zfill(6)
    if c.startswith(("30", "68")):
        return 19.7
    if c.startswith(("4", "8", "9")):
        return 29.7
    return 9.8


def fetch_tencent_batch_spot() -> pd.DataFrame:
    """
    第三重保底源：直接并发请求腾讯 qt.gtimg.cn 批量接口获取全市场核心股票行情
    返回字段包含：代码、名称、最新价、昨收、今开、最高、最低、涨跌幅、换手率、成交额
    """
    print(f"[{now_bj_str()}] 正在启用第三重保底源: 腾讯财经批量行情快照...")
    code_df = ak.stock_info_a_code_name()
    if code_df is None or code_df.empty:
        raise ValueError("无法获取 A 股代码列表")

    symbols = [
        to_exchange_symbol(c)
        for c in code_df["code"].astype(str)
        if str(c).startswith(("60", "00", "30", "68"))
    ]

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
                if price <= 0 or prev_close <= 0:
                    continue
                code = str(parts[2]).zfill(6)
                name = parts[1]
                open_px = float(parts[5] or price)
                change_pct = float(parts[32] or 0)
                high = float(parts[33] or price)
                low = float(parts[34] or price)
                amount_wan = float(parts[37] or 0)
                turnover = float(parts[38]) if len(parts) > 38 and parts[38] else 3.0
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
                        "成交额": amount_wan * 10000.0,
                    }
                )
        except Exception:
            continue
        time.sleep(0.04)

    if len(rows) < 500:
        raise RuntimeError(f"腾讯批量接口返回有效股票数量过少 ({len(rows)})")

    print(f"[{now_bj_str()}] ✅ 腾讯保底源获取成功，共 {len(rows)} 条记录")
    return pd.DataFrame(rows)


def fetch_spot_with_fallback() -> pd.DataFrame:
    """
    获取全市场 A 股实时快照（东财 -> 新浪 stock_zh_a_spot_sina -> 腾讯批量接口）
    """
    required = ["代码", "名称", "最新价", "昨收", "今开", "最高", "最低", "涨跌幅", "换手率", "成交额"]

    # 1. 主源：东方财富
    try:
        print(f"[{now_bj_str()}] 尝试主源: 东方财富 A 股全市场快照...")
        df_em = ak.stock_zh_a_spot_em()
        if df_em is not None and not df_em.empty:
            for col in required:
                if col not in df_em.columns:
                    df_em[col] = 0.0
            print(f"[{now_bj_str()}] ✅ 东财主源获取成功，共 {len(df_em)} 条记录")
            return df_em
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 东财主源不可用（海外IP常见限流）: {e}")

    # 2. 备源：新浪财经
    print(f"[{now_bj_str()}] 正在切换备源: 新浪财经 stock_zh_a_spot_sina...")
    try:
        df_sina = ak.stock_zh_a_spot_sina()
        if df_sina is not None and not df_sina.empty:
            df = df_sina.copy()
            df["代码"] = df["代码"].astype(str).str.replace(r"^(sh|sz|bj)", "", regex=True).str.zfill(6)
            if "换手率" not in df.columns:
                df["换手率"] = 3.5
            for col in required:
                if col not in df.columns:
                    df[col] = 0.0
            print(f"[{now_bj_str()}] ✅ 新浪备源获取成功，共 {len(df)} 条记录")
            return df[required]
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 新浪备源失败: {e}")

    # 3. 保底源：腾讯财经批量行情
    return fetch_tencent_batch_spot()


def fetch_kline_with_fallback(code: str, count: int = 60) -> pd.DataFrame:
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
        if len(raw_list) >= 5:
            rows = []
            for item in raw_list:
                if len(item) >= 6:
                    rows.append(
                        {
                            "日期": item[0],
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


def calc_streak_days(code: str, threshold: float) -> int:
    """通过最近 10 日 K 线回溯当前连续涨停板数"""
    try:
        hist = fetch_kline_with_fallback(code, count=12)
        if hist is None or len(hist) < 2:
            return 1
        closes = pd.to_numeric(hist["收盘"], errors="coerce").dropna().tolist()
        if len(closes) < 2:
            return 1
        streak = 0
        for idx in range(len(closes) - 1, 0, -1):
            prev_c = closes[idx - 1]
            cur_c = closes[idx]
            if prev_c <= 0:
                break
            pct = (cur_c - prev_c) / prev_c * 100.0
            if pct >= threshold:
                streak += 1
            else:
                break
        return max(streak, 1)
    except Exception:
        return 1


def load_existing_store() -> dict:
    """读取现有 market_state.json，兼容旧版单日格式"""
    if not os.path.exists(OUTPUT_PATH):
        return {"latest": "", "snapshots": {}}
    try:
        with open(OUTPUT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("snapshots"), dict):
            return {
                "latest": data.get("latest", ""),
                "snapshots": data["snapshots"],
            }
        # 兼容旧单日结构迁移
        if isinstance(data, dict) and "market" in data:
            old_date = str(data.get("updated_at") or today_bj_str())[:10]
            return {"latest": old_date, "snapshots": {old_date: data}}
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 读取历史 snapshots 失败，将初始化新结构: {e}")
    return {"latest": "", "snapshots": {}}


def compute_market_and_micro(spot_df: pd.DataFrame, prev_snapshot: dict | None, history_snapshots: dict) -> tuple[dict, dict, list[str]]:
    """
    计算 market（综合温度与广度）和 micro（微观盘面结构）
    返回: (market_dict, micro_dict, today_limit_up_codes)
    """
    df = spot_df.copy()
    for col in ["最新价", "昨收", "今开", "最高", "最低", "涨跌幅", "成交额"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["最新价", "涨跌幅"])
    df["代码"] = df["代码"].astype(str).str.zfill(6)
    df["名称"] = df["名称"].astype(str)
    df["阈值"] = df["代码"].map(get_limit_threshold)
    df["is_st"] = df["名称"].str.contains("ST", case=False, na=False)

    # 1. 全市场涨/平/跌家数与成交额
    up_count = int((df["涨跌幅"] > 0.001).sum())
    down_count = int((df["涨跌幅"] < -0.001).sum())
    flat_count = int(len(df) - up_count - down_count)
    total_valid = max(up_count + flat_count + down_count, 1)
    up_ratio = round(up_count / total_valid, 3)
    total_amount_yi = round(float(df["成交额"].fillna(0).sum()) / 1e8, 1)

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

    # 3. 非ST涨停/跌停 & 一字板 & 炸板率
    non_st = df[~df["is_st"]].copy()
    is_limit_up = non_st["涨跌幅"] >= non_st["阈值"]
    is_limit_down = non_st["涨跌幅"] <= -non_st["阈值"]

    limit_up_df = non_st[is_limit_up].copy()
    limit_down_df = non_st[is_limit_down].copy()

    limit_up_non_st = int(len(limit_up_df))
    limit_down_non_st = int(len(limit_down_df))

    # 一字涨停 / 跌停：最高价 == 最低价（且有有效成交）
    limit_up_one_word = int(
        ((limit_up_df["最高"] > 0) & ((limit_up_df["最高"] - limit_up_df["最低"]).abs() < 1e-4)).sum()
    )
    limit_down_one_word = int(
        ((limit_down_df["最高"] > 0) & ((limit_down_df["最高"] - limit_down_df["最低"]).abs() < 1e-4)).sum()
    )

    # 炸板数：盘中最高涨幅达到涨停阈值，但当前涨幅未封住
    valid_prev = non_st["昨收"] > 0
    high_pct = pd.Series(0.0, index=non_st.index)
    high_pct[valid_prev] = (non_st.loc[valid_prev, "最高"] - non_st.loc[valid_prev, "昨收"]) / non_st.loc[valid_prev, "昨收"] * 100.0
    touched_limit_up = valid_prev & (high_pct >= non_st["阈值"]) & (~is_limit_up)
    broken_count = int(touched_limit_up.sum())

    seal_denom = limit_up_non_st + broken_count
    seal_rate = round((limit_up_non_st / seal_denom * 100.0), 1) if seal_denom > 0 else 0.0

    # 4. 连板梯队（对非ST涨停股统计连板天数，最多检查前 65 只以控制耗时）
    ladder_buckets = {5: [], 4: [], 3: [], 2: []}
    max_streak = 1 if limit_up_non_st > 0 else 0

    check_df = limit_up_df.sort_values(by="成交额", ascending=False).head(65)
    for _, row in check_df.iterrows():
        c = row["代码"]
        nm = row["名称"]
        th = float(row["阈值"])
        st = calc_streak_days(c, th)
        if st > max_streak:
            max_streak = st
        if st >= 5:
            ladder_buckets[5].append(nm)
        elif st in ladder_buckets:
            ladder_buckets[st].append(nm)
        time.sleep(0.03)

    streak_ladder = [
        {"height": "5板+" if max_streak > 5 else "5板", "count": len(ladder_buckets[5]), "stocks": ladder_buckets[5][:4]},
        {"height": "4板", "count": len(ladder_buckets[4]), "stocks": ladder_buckets[4][:4]},
        {"height": "3板", "count": len(ladder_buckets[3]), "stocks": ladder_buckets[3][:4]},
        {"height": "2板", "count": len(ladder_buckets[2]), "stocks": ladder_buckets[2][:4]},
    ]

    # 5. 昨日涨停今日表现 & 晋级率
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
        # 首次冷启动无昨日快照时，用2板以上晋级比例近似估算
        two_plus = sum(len(v) for v in ladder_buckets.values())
        promotion_rate = round(min(two_plus / max(limit_up_non_st, 1) * 100.0, 60.0), 1)
        prev_limit_up_today_pct = round(float(limit_up_df["涨跌幅"].mean() * 0.28), 2) if not limit_up_df.empty else 0.0

    # 6. 市场综合温度 (0~100) 与情绪阶段标签
    ratio_score = up_ratio * 100.0
    limit_net = max(limit_up_non_st - limit_down_non_st * 1.5, 0)
    limit_score = min((limit_net / 65.0) * 100.0, 100.0)
    amount_score = min((total_amount_yi / 13000.0) * 100.0, 100.0)
    temperature = round(float(np.clip(ratio_score * 0.45 + limit_score * 0.35 + amount_score * 0.20, 0.0, 100.0)), 1)

    if temperature >= 76:
        tag = "过热"
        advice = "情绪高潮 · 谨防高位一致后分歧，去弱留强锁定核心"
    elif temperature >= 56:
        tag = "主升"
        advice = "多头主导 · 建议仓位 60%~75%，聚焦主线连板与均线趋势突破"
    elif temperature >= 44:
        tag = "分歧"
        advice = "震荡分化 · 建议仓位 35%~50%，控仓低吸前排换手核心"
    elif temperature >= 30:
        tag = "启动"
        advice = "情绪回暖 · 建议仓位 30%~45%，试错首板及均线多头拐点"
    else:
        tag = "冰点"
        advice = "冰点防守 · 建议仓位 ≤20%，严格控制回撤等待放量破局"

    # 7. 近几日情绪周期标签序列
    today_str = today_bj_str()
    recent_tags = []
    hist_keys = sorted([k for k in history_snapshots.keys() if k != today_str])[-4:]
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
        "up_count": up_count,
        "flat_count": flat_count,
        "down_count": down_count,
        "up_ratio": up_ratio,
        "total_amount_yi": total_amount_yi,
    }

    micro_dict = {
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
        "limit_up_codes": today_limit_up_codes[:120],
    }

    return market_dict, micro_dict, today_limit_up_codes


def select_signals(spot_df: pd.DataFrame, today_str: str, gen_time: str, max_signals: int = 8) -> list:
    """筛选具备短线趋势突破特征的候选标的（带唯一信号 id 供自动建仓去重）"""
    df = spot_df.copy()
    df = df[~df["名称"].astype(str).str.contains("ST|退|N|C", regex=True, na=True)]
    df = df[df["代码"].astype(str).str.startswith(("60", "00", "30", "68"))]

    numeric_cols = ["最新价", "涨跌幅", "换手率", "成交额", "最高", "最低"]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=numeric_cols)

    pool = df[
        (df["最新价"] >= 5.0)
        & (df["最新价"] <= 260.0)
        & (df["涨跌幅"] >= 1.5)
        & (df["涨跌幅"] <= 7.8)
        & (df["换手率"] >= 2.0)
        & (df["换手率"] <= 20.0)
        & (df["最高"] > df["最低"])
    ].copy()

    if pool.empty:
        print(f"[{now_bj_str()}] ⚠️ 粗筛候选池为空，放宽条件取成交额前排活跃股...")
        pool = df[(df["涨跌幅"] > 0) & (df["涨跌幅"] < 8.5)].copy()

    candidates = pool.sort_values(by="成交额", ascending=False).head(25)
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

            closes = pd.to_numeric(hist["收盘"], errors="coerce")
            vols = pd.to_numeric(hist["成交量"], errors="coerce")

            ma5 = closes.tail(5).mean()
            ma10 = closes.tail(10).mean()
            ma20 = closes.tail(20).mean()
            vol_5_avg = vols.iloc[-6:-1].mean() if len(vols) >= 6 else vols.mean()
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
            if 3.0 <= turnover <= 10.0:
                score += 5
            score = min(int(score), 95)

            strategy = "放量趋势突破" if vol_ratio >= 1.3 else "均线多头蓄势"
            reason = (
                f"5/10/20日均线多头排列，换手率{turnover}%，"
                f"量比{vol_ratio:.1f}倍温和放量，股价站稳短期均线"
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

            time.sleep(0.1)
            if len(signals) >= max_signals:
                break
        except Exception as e:
            print(f"[{now_bj_str()}] 跳过个股 {code}({name}) 历史K线校验: {e}")
            continue

    signals.sort(key=lambda x: x["score"], reverse=True)
    return signals


def main():
    gen_time = now_bj_str()
    today_str = today_bj_str()
    print(f"[{gen_time}] === 开始生成观澜量化微观盘面与策略快照 ({today_str}) ===")

    # 1. 读取已有快照仓库
    store = load_existing_store()
    snapshots = store.get("snapshots", {})
    prev_keys = sorted([k for k in snapshots.keys() if k < today_str])
    prev_snapshot = snapshots[prev_keys[-1]] if prev_keys else None

    # 2. 获取全市场快照
    spot_df = fetch_spot_with_fallback()

    # 3. 计算市场温度 + 微观结构
    market_info, micro_info, _ = compute_market_and_micro(spot_df, prev_snapshot, snapshots)
    print(
        f"[{now_bj_str()}] 市场温度: {market_info['temperature']}° ({market_info['tag']}) | "
        f"非ST涨/跌停: {micro_info['limit_up_non_st']}/{micro_info['limit_down_non_st']} | "
        f"封板率: {micro_info['seal_rate']}% | 最高连板: {micro_info['max_streak']}板"
    )

    # 4. 筛选策略决策流信号
    signals = select_signals(spot_df, today_str=today_str, gen_time=gen_time, max_signals=8)
    print(f"[{now_bj_str()}] 策略选股完成: 共筛选出 {len(signals)} 只标的")

    if market_info["up_count"] == 0 and market_info["down_count"] == 0:
        raise RuntimeError("市场涨跌统计异常为 0，拒绝覆盖现有 market_state.json")

    # 5. 写入当日快照并保留最近 MAX_SNAPSHOT_DAYS 个交易日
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
        "snapshots": snapshots,
    }

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    tmp_path = f"{OUTPUT_PATH}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(final_payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, OUTPUT_PATH)
    print(f"[{now_bj_str()}] ✅ 已成功写入多日期快照 {OUTPUT_PATH} (当前共 {len(snapshots)} 日)")


if __name__ == "__main__":
    main()

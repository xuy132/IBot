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

# 北京时间 (UTC+8)
BJ_TZ = timezone(timedelta(hours=8))


def now_bj_str() -> str:
    return datetime.now(BJ_TZ).strftime("%Y-%m-%d %H:%M:%S")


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


def fetch_tencent_batch_spot() -> pd.DataFrame:
    """
    第三重保底源：直接并发请求腾讯 qt.gtimg.cn 批量接口获取全市场核心股票行情
    无需依赖东财或新浪分页接口，GitHub Actions 海外节点连通率接近 100%
    """
    print(f"[{now_bj_str()}] 正在启用第三重保底源: 腾讯财经批量行情快照...")
    # 获取全市场 A 股代码表（基于上交所/深交所公开列表接口，极少限流）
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
                if price <= 0:
                    continue
                code = str(parts[2]).zfill(6)
                name = parts[1]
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
                        "涨跌幅": change_pct,
                        "换手率": turnover,
                        "成交额": amount_wan * 10000.0,
                        "最高": high,
                        "最低": low,
                    }
                )
        except Exception:
            continue
        time.sleep(0.05)

    if len(rows) < 500:
        raise RuntimeError(f"腾讯批量接口返回有效股票数量过少 ({len(rows)})")

    print(f"[{now_bj_str()}] ✅ 腾讯保底源获取成功，共 {len(rows)} 条记录")
    return pd.DataFrame(rows)


def fetch_spot_with_fallback() -> pd.DataFrame:
    """
    获取全市场 A 股实时快照（东财 -> 新浪 stock_zh_a_spot_sina -> 腾讯批量接口）
    """
    required = ["代码", "名称", "最新价", "涨跌幅", "换手率", "成交额", "最高", "最低"]

    # 1. 主源：东方财富（仅尝试 1 次，避免被封 IP 时无效等待）
    try:
        print(f"[{now_bj_str()}] 尝试主源: 东方财富 A 股全市场快照...")
        df_em = ak.stock_zh_a_spot_em()
        if df_em is not None and not df_em.empty:
            print(f"[{now_bj_str()}] ✅ 东财主源获取成功，共 {len(df_em)} 条记录")
            return df_em
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 东财主源不可用（海外IP常见限流）: {e}")

    # 2. 备源：新浪财经新版接口 stock_zh_a_spot_sina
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

    # 3. 第三重保底：腾讯财经批量行情直连
    return fetch_tencent_batch_spot()


def fetch_kline_with_fallback(code: str, start_date: str, end_date: str) -> pd.DataFrame:
    """
    获取单只股票前复权日 K 线（腾讯直连主源 + 东财备用）
    """
    sym = to_exchange_symbol(code)

    try:
        url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,60,qfq"
        resp = requests.get(
            url,
            headers={"Referer": "https://gu.qq.com/", "User-Agent": "Mozilla/5.0"},
            timeout=8,
        )
        data = resp.json()
        stock_node = data.get("data", {}).get(sym, {})
        raw_list = stock_node.get("qfqday") or stock_node.get("day") or []
        if len(raw_list) >= 20:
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

    return ak.stock_zh_a_hist(
        symbol=code,
        period="daily",
        start_date=start_date,
        end_date=end_date,
        adjust="qfq",
    )


def calc_market_temperature(spot_df: pd.DataFrame) -> dict:
    """
    计算全市场温度 (0 ~ 100) 与交易建议
    1. 涨跌家数比 (权重 45%)
    2. 涨跌停剪刀差情绪 (权重 35%)
    3. 全市场成交额活跃度 (权重 20%，基准万亿)
    """
    df = spot_df.copy()
    df["涨跌幅"] = pd.to_numeric(df["涨跌幅"], errors="coerce")
    df["成交额"] = pd.to_numeric(df["成交额"], errors="coerce").fillna(0)
    df = df.dropna(subset=["涨跌幅"])

    up_count = int((df["涨跌幅"] > 0).sum())
    down_count = int((df["涨跌幅"] < 0).sum())
    total_valid = max(up_count + down_count, 1)
    up_ratio = round(up_count / total_valid, 3)

    limit_up = int((df["涨跌幅"] >= 9.8).sum())
    limit_down = int((df["涨跌幅"] <= -9.8).sum())

    total_amount_yi = round(float(df["成交额"].sum()) / 1e8, 1)

    ratio_score = up_ratio * 100.0
    limit_net = max(limit_up - limit_down * 1.5, 0)
    limit_score = min((limit_net / 60.0) * 100.0, 100.0)
    amount_score = min((total_amount_yi / 12000.0) * 100.0, 100.0)

    temperature = round(ratio_score * 0.45 + limit_score * 0.35 + amount_score * 0.20, 1)
    temperature = float(np.clip(temperature, 0.0, 100.0))

    if temperature >= 75:
        advice = "情绪亢奋 · 聚焦核心主线，警惕高位分歧"
    elif temperature >= 55:
        advice = "多头主导 · 积极做多主线趋势核心"
    elif temperature >= 40:
        advice = "震荡分化 · 控仓低吸，切忌盲目追高"
    elif temperature >= 25:
        advice = "情绪偏弱 · 减少出手频率，等待企稳信号"
    else:
        advice = "冰点防守 · 严格空仓或轻仓试错超跌反弹"

    return {
        "temperature": temperature,
        "advice": advice,
        "up_count": up_count,
        "down_count": down_count,
        "limit_up": limit_up,
        "limit_down": limit_down,
        "total_amount_yi": total_amount_yi,
        "up_ratio": up_ratio,
    }


def select_signals(spot_df: pd.DataFrame, max_signals: int = 8) -> list:
    """
    筛选具备短线趋势突破特征的候选标的
    """
    df = spot_df.copy()

    df = df[~df["名称"].astype(str).str.contains("ST|退|N|C", regex=True, na=True)]
    df = df[df["代码"].astype(str).str.startswith(("60", "00", "30", "68"))]

    numeric_cols = ["最新价", "涨跌幅", "换手率", "成交额", "最高", "最低"]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=numeric_cols)

    pool = df[
        (df["最新价"] >= 5.0)
        & (df["最新价"] <= 300.0)
        & (df["涨跌幅"] >= 1.5)
        & (df["涨跌幅"] <= 7.5)
        & (df["换手率"] >= 2.0)
        & (df["换手率"] <= 20.0)
        & (df["最高"] > df["最低"])
    ].copy()

    if pool.empty:
        print(f"[{now_bj_str()}] ⚠️ 粗筛候选池为空，放宽条件取成交额前排活跃股...")
        pool = df[(df["涨跌幅"] > 0) & (df["涨跌幅"] < 8.5)].copy()

    candidates = pool.sort_values(by="成交额", ascending=False).head(25)

    end_date = datetime.now(BJ_TZ).strftime("%Y%m%d")
    start_date = (datetime.now(BJ_TZ) - timedelta(days=90)).strftime("%Y%m%d")

    signals = []
    for _, row in candidates.iterrows():
        code = str(row["代码"]).zfill(6)
        name = str(row["名称"])
        price = float(row["最新价"])
        change_pct = round(float(row["涨跌幅"]), 2)
        turnover = round(float(row["换手率"]), 2)

        try:
            hist = fetch_kline_with_fallback(code, start_date, end_date)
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
                }
            )

            time.sleep(0.15)

            if len(signals) >= max_signals:
                break
        except Exception as e:
            print(f"[{now_bj_str()}] 跳过个股 {code}({name}) 历史K线校验: {e}")
            continue

    signals.sort(key=lambda x: x["score"], reverse=True)
    return signals


def main():
    print(f"[{now_bj_str()}] === 开始生成量化看板 market_state.json ===")

    # 1. 获取全市场快照（东财 -> 新浪 stock_zh_a_spot_sina -> 腾讯批量接口）
    spot_df = fetch_spot_with_fallback()

    # 2. 计算市场温度
    market_info = calc_market_temperature(spot_df)
    print(f"[{now_bj_str()}] 市场温度计算完成: {market_info['temperature']}分 | {market_info['advice']}")

    # 3. 筛选策略决策流信号（腾讯日 K 主源 + 东财备用）
    signals = select_signals(spot_df, max_signals=8)
    print(f"[{now_bj_str()}] 策略选股完成: 共筛选出 {len(signals)} 只标的")

    if market_info["up_count"] == 0 and market_info["down_count"] == 0:
        raise RuntimeError("市场涨跌统计异常为 0，拒绝覆盖现有 market_state.json")

    payload = {
        "updated_at": now_bj_str(),
        "market": market_info,
        "signals": signals,
    }

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    tmp_path = f"{OUTPUT_PATH}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, OUTPUT_PATH)

    print(f"[{now_bj_str()}] ✅ 已成功写入 {OUTPUT_PATH}")


if __name__ == "__main__":
    main()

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


def fetch_spot_with_fallback() -> pd.DataFrame:
    """
    获取全市场 A 股实时快照（东财主源 + 新浪备用源自动切换）
    统一输出标准列名: ['代码', '名称', '最新价', '涨跌幅', '换手率', '成交额', '最高', '最低']
    """
    # 1. 主源：东方财富（仅尝试 1 次，避免被封 IP 时无效等待）
    try:
        print(f"[{now_bj_str()}] 尝试主源: 东方财富 A 股全市场快照...")
        df_em = ak.stock_zh_a_spot_em()
        if df_em is not None and not df_em.empty:
            print(f"[{now_bj_str()}] ✅ 东财主源获取成功，共 {len(df_em)} 条记录")
            return df_em
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 东财主源不可用（海外IP常见限流）: {e}")

    # 2. 备源：新浪财经全市场快照（海外节点连通率极高）
    print(f"[{now_bj_str()}] 正在切换备源: 新浪财经 A 股全市场快照...")
    for attempt in range(1, 3):
        try:
            df_sina = ak.stock_zh_a_spot()
            if df_sina is None or df_sina.empty:
                raise ValueError("新浪接口返回空数据")

            # 标准化字段对齐东财格式
            # 新浪返回列名通常为: 代码(sh600000), 名称, 最新价, 涨跌额, 涨跌幅, 买入, 卖出, 昨收, 今开, 最高, 最低, 成交量, 成交额...
            df = df_sina.copy()
            df["代码"] = df["代码"].astype(str).str.replace(r"^(sh|sz|bj)", "", regex=True).str.zfill(6)

            # 新浪快照接口有时不含换手率列，做安全兜底填充
            if "换手率" not in df.columns:
                df["换手率"] = 3.5

            required = ["代码", "名称", "最新价", "涨跌幅", "换手率", "成交额", "最高", "最低"]
            for col in required:
                if col not in df.columns:
                    df[col] = 0.0

            print(f"[{now_bj_str()}] ✅ 新浪备源获取成功，共 {len(df)} 条记录")
            return df[required]
        except Exception as e:
            print(f"[{now_bj_str()}] ⚠️ 新浪备源第 {attempt} 次失败: {e}")
            if attempt < 2:
                time.sleep(3)

    raise RuntimeError("东财与新浪全市场行情接口均不可用，保留原有 market_state.json")


def fetch_kline_with_fallback(code: str, start_date: str, end_date: str) -> pd.DataFrame:
    """
    获取单只股票前复权日 K 线（腾讯直连主源 + 东财备用）
    GitHub Actions 海外节点直连腾讯 web.ifzq.gtimg.cn 速度极快且几乎不限流
    """
    sym = to_exchange_symbol(code)

    # 1. 优先直连腾讯前复权日 K 接口（轻量、稳定、抗海外限流）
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

    # 2. 备选：AKShare 东财日 K 接口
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

    # 1. 获取全市场快照（东财主源 + 新浪备源自动切换）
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

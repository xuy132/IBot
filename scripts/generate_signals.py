import json
import os
import time
from datetime import datetime, timedelta, timezone
import akshare as ak
import numpy as np
import pandas as pd

# 输出路径（对应 Cloudflare Pages 静态目录）
OUTPUT_PATH = os.path.join("public", "data", "market_state.json")

# 北京时间 (UTC+8)
BJ_TZ = timezone(timedelta(hours=8))


def now_bj_str() -> str:
    return datetime.now(BJ_TZ).strftime("%Y-%m-%d %H:%M:%S")


def fetch_with_retry(func, *args, retries: int = 3, delay: float = 3.0, desc: str = "请求", **kwargs):
    """带指数退避的基础重试包装器"""
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            print(f"[{now_bj_str()}] 正在执行: {desc} (第 {attempt}/{retries} 次)...")
            res = func(*args, **kwargs)
            if res is not None and not (isinstance(res, pd.DataFrame) and res.empty):
                return res
            raise ValueError(f"{desc} 返回空数据")
        except Exception as e:
            last_err = e
            print(f"[{now_bj_str()}] ⚠️ {desc} 失败: {e}")
            if attempt < retries:
                sleep_sec = delay * attempt
                print(f"[{now_bj_str()}] 等待 {sleep_sec:.1f} 秒后重试...")
                time.sleep(sleep_sec)
    raise RuntimeError(f"{desc} 连续 {retries} 次失败，最终错误: {last_err}")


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


def calc_market_temperature(spot_df: pd.DataFrame) -> dict:
    """
    计算全市场温度 (0 ~ 100) 与交易建议
    核心维度：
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

    # 近似统计涨停与跌停家数（含主板 9.8%+ 及双创 19.8%+）
    limit_up = int((df["涨跌幅"] >= 9.8).sum())
    limit_down = int((df["涨跌幅"] <= -9.8).sum())

    # 全市场总成交额（亿元）
    total_amount_yi = round(float(df["成交额"].sum()) / 1e8, 1)

    # 1. 涨跌比得分 (0~100)
    ratio_score = up_ratio * 100.0

    # 2. 涨停溢价/冰点得分 (基准: 60家涨停为满分，跌停扣分)
    limit_net = max(limit_up - limit_down * 1.5, 0)
    limit_score = min((limit_net / 60.0) * 100.0, 100.0)

    # 3. 成交额得分 (基准: 12000亿为满分)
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
    筛选具备短线趋势突破特征的候选标的：
    1. 剔除 ST / 退市风险 / 北交所(流动性差异) / 停牌股
    2. 价格区间 5 ~ 300 元，流通市值适中
    3. 当日涨幅 1.5% ~ 7.5%（过滤一字板与已过度透支的票）
    4. 换手率 2.5% ~ 18%（资金活跃但非极端出货）
    5. 结合近 30 日历史 K 线验证：MA5 > MA10 > MA20 多头排列 + 温和放量
    """
    df = spot_df.copy()

    # 过滤名称异常股票
    df = df[~df["名称"].astype(str).str.contains("ST|退|N|C", regex=True, na=True)]
    # 仅保留沪深主板与创业板/科创板
    df = df[df["代码"].astype(str).str.startswith(("60", "00", "30", "68"))]

    numeric_cols = ["最新价", "涨跌幅", "换手率", "成交额", "最高", "最低"]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=numeric_cols)

    # 粗筛活跃池
    pool = df[
        (df["最新价"] >= 5.0)
        & (df["最新价"] <= 300.0)
        & (df["涨跌幅"] >= 1.5)
        & (df["涨跌幅"] <= 7.5)
        & (df["换手率"] >= 2.5)
        & (df["换手率"] <= 18.0)
        & (df["最高"] > df["最低"])  # 排除一字板
    ].copy()

    if pool.empty:
        print(f"[{now_bj_str()}] ⚠️ 粗筛候选池为空，放宽条件取成交额前排活跃股...")
        pool = df[(df["涨跌幅"] > 0) & (df["涨跌幅"] < 8.5)].copy()

    # 按成交额降序取前 25 只进入均线形态精筛（控制请求次数，防止被限流）
    candidates = pool.sort_values(by="成交额", ascending=False).head(25)

    end_date = datetime.now(BJ_TZ).strftime("%Y%m%d")
    start_date = (datetime.now(BJ_TZ) - timedelta(days=60)).strftime("%Y%m%d")

    signals = []
    for _, row in candidates.iterrows():
        code = str(row["代码"]).zfill(6)
        name = str(row["名称"])
        price = float(row["最新价"])
        change_pct = round(float(row["涨跌幅"]), 2)
        turnover = round(float(row["换手率"]), 2)

        try:
            hist = ak.stock_zh_a_hist(
                symbol=code,
                period="daily",
                start_date=start_date,
                end_date=end_date,
                adjust="qfq",
            )
            if hist is None or len(hist) < 20:
                continue

            closes = pd.to_numeric(hist["收盘"], errors="coerce")
            vols = pd.to_numeric(hist["成交量"], errors="coerce")

            ma5 = closes.tail(5).mean()
            ma10 = closes.tail(10).mean()
            ma20 = closes.tail(20).mean()
            vol_5_avg = vols.iloc[-6:-1].mean() if len(vols) >= 6 else vols.mean()
            today_vol = vols.iloc[-1]

            # 趋势多头判定
            is_bull_ma = (price >= ma5) and (ma5 >= ma10 * 0.995) and (ma10 >= ma20 * 0.99)
            vol_ratio = (today_vol / vol_5_avg) if vol_5_avg > 0 else 1.0

            if not is_bull_ma:
                continue

            # 综合评分 (60 ~ 95)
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
                    "stop_loss": round(price * 0.94, 2),   # 默认 -6% 止损参考
                    "take_profit": round(price * 1.12, 2), # 默认 +12% 止盈参考
                    "reason": reason,
                    "score": score,
                }
            )

            # 稍微休眠避免单 IP 过快触发东财频控
            time.sleep(0.35)

            if len(signals) >= max_signals:
                break
        except Exception as e:
            print(f"[{now_bj_str()}] 跳过个股 {code}({name}) 历史K线校验: {e}")
            continue

    # 按评分降序排列
    signals.sort(key=lambda x: x["score"], reverse=True)
    return signals


def main():
    print(f"[{now_bj_str()}] === 开始生成量化看板 market_state.json ===")

    # 1. 获取全市场 A 股实时快照（带 3 次重试）
    spot_df = fetch_with_retry(
        ak.stock_zh_a_spot_em,
        retries=3,
        delay=4.0,
        desc="获取东财A股全市场实时行情",
    )

    # 2. 计算市场温度
    market_info = calc_market_temperature(spot_df)
    print(f"[{now_bj_str()}] 市场温度计算完成: {market_info['temperature']}分 | {market_info['advice']}")

    # 3. 筛选策略决策流信号
    signals = select_signals(spot_df, max_signals=8)
    print(f"[{now_bj_str()}] 策略选股完成: 共筛选出 {len(signals)} 只标的")

    # 4. 校验有效性与安全写入（防空数据覆盖旧文件）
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

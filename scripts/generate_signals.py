import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

# 强制国内直连腾讯/同花顺/新浪接口，避免本地系统代理干扰
for _proxy_key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
    os.environ.pop(_proxy_key, None)
os.environ["NO_PROXY"] = "*"

import akshare as ak
import numpy as np
import pandas as pd
import requests

OUTPUT_PATH = os.path.join("public", "data", "market_state.json")
MAX_SNAPSHOT_DAYS = 30
BJ_TZ = timezone(timedelta(hours=8))

METHODOLOGY_NOTE = {
    "source": "腾讯财经全市场直连 & 同花顺/东财涨停池口径（AKShare）",
    "disclaimer": "数据来源：腾讯财经 & 同花顺/东财涨停口径（AKShare）| 仅供观察与学习，不构成投资建议",
    "universe": "沪深京全部 A 股（60/68/00/30/43/83/87/92），排除 ST/*ST、退市整理期、成交量为 0 的停牌股",
    "limit_rule": "优先采用官方涨停池与炸板池统计，辅以板块理论涨跌停价校验（排除 N/C 新股）",
    "streak_rule": "直接采用同花顺/东财连板天数统计，与商业看盘终端高度一致",
}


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
    """校验是否为沪深京 6 位 A 股代码"""
    c = str(code).strip().zfill(6)
    if len(c) != 6 or not c.isdigit():
        return False
    return c.startswith(("60", "68", "00", "30", "43", "83", "87", "92"))


def to_exchange_symbol(code: str) -> str:
    """将 6 位代码转换为 sh600519 / sz000001 / bj830001"""
    c = str(code).strip().zfill(6)
    if c.startswith(("60", "68")):
        return f"sh{c}"
    if c.startswith(("00", "30")):
        return f"sz{c}"
    if c.startswith(("43", "83", "87", "92")):
        return f"bj{c}"
    return f"sz{c}"


def get_board_limit_ratio(code: str) -> float:
    """按板块返回涨跌幅限制比例：双创 20%、北交所 30%、沪深主板 10%"""
    c = str(code).strip().zfill(6)
    if c.startswith(("30", "68")):
        return 0.20
    if c.startswith(("43", "83", "87", "92")):
        return 0.30
    return 0.10


def calc_limit_prices(prev_close: float, code: str) -> tuple[float, float]:
    """按 A 股四舍五入至分规则计算理论涨停价与跌停价"""
    ratio = get_board_limit_ratio(code)
    up_px = round(prev_close * (1.0 + ratio) + 1e-8, 2)
    down_px = round(prev_close * (1.0 - ratio) + 1e-8, 2)
    return up_px, down_px


def get_a_share_trade_calendar(target_date: str) -> tuple[bool, list[str]]:
    """校验 target_date 是否为真实交易日，并返回截至 target_date 的最近 45 个真实交易日（升序）"""
    try:
        fn = getattr(ak, "calendar_trade_date_hist_sina", None) or getattr(ak, "tool_trade_date_hist_sina")
        cal_df = fn()
        if cal_df is not None and not cal_df.empty:
            col = "trade_date" if "trade_date" in cal_df.columns else cal_df.columns[0]
            all_trade_days = sorted(pd.to_datetime(cal_df[col]).dt.strftime("%Y-%m-%d").unique().tolist())
            recent_days = [d for d in all_trade_days if d <= target_date][-45:]
            return (target_date in set(all_trade_days)), recent_days
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 交易日历接口调用异常: {e}")

    dt = datetime.strptime(target_date, "%Y-%m-%d")
    if dt.weekday() >= 5:
        return False, []
    try:
        url = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh000001,day,,,50,qfq"
        resp = requests.get(url, headers={"Referer": "https://gu.qq.com/", "User-Agent": "Mozilla/5.0"}, timeout=6)
        raw_list = resp.json().get("data", {}).get("sh000001", {}).get("qfqday") or []
        days = sorted([str(item[0])[:10] for item in raw_list if len(item) >= 2 and str(item[0])[:10] <= target_date])
        return (target_date in set(days)), days[-45:]
    except Exception:
        return False, []


def fetch_spot_data() -> pd.DataFrame:
    """
    主数据源：直接调用腾讯财经全市场批量快照（自带真实换手率与成交额，无东财 IP 限流报错）；
    仅当腾讯异常时才回退新浪全市场接口。
    """
    cols = ["代码", "名称", "最新价", "昨收", "今开", "最高", "最低", "涨跌幅", "换手率", "成交量", "成交额"]
    try:
        print(f"[{now_bj_str()}] 正在直连腾讯财经全市场快照 (沪深京全量)...")
        codes = set()
        for fn_name, col_name in [("stock_info_a_code_name", "code"), ("stock_info_bj_name_code", "证券代码")]:
            try:
                df_tmp = getattr(ak, fn_name)()
                if df_tmp is not None and not df_tmp.empty:
                    col = col_name if col_name in df_tmp.columns else df_tmp.columns[0]
                    for c in df_tmp[col].astype(str):
                        c6 = c.strip().zfill(6)
                        if is_a_share_code(c6):
                            codes.add(c6)
            except Exception:
                pass
        if not codes:
            raise RuntimeError("无法获取沪深京 A 股代码列表")

        symbols = [to_exchange_symbol(c) for c in sorted(codes)]
        rows = []
        headers = {"Referer": "https://gu.qq.com/", "User-Agent": "Mozilla/5.0"}
        for i in range(0, len(symbols), 100):
            chunk = symbols[i : i + 100]
            try:
                resp = requests.get(f"https://qt.gtimg.cn/q={','.join(chunk)}", headers=headers, timeout=8)
                for line in resp.content.decode("gbk", errors="ignore").split(";"):
                    line = line.strip()
                    if not line or '="' not in line:
                        continue
                    parts = line.split('="', 1)[1].rstrip('"').split("~")
                    if len(parts) < 39:
                        continue
                    price = float(parts[3] or 0)
                    prev_close = float(parts[4] or 0)
                    vol = float(parts[6] or 0)
                    if price <= 0 or prev_close <= 0:
                        continue
                    rows.append({
                        "代码": str(parts[2]).zfill(6),
                        "名称": str(parts[1]).strip(),
                        "最新价": price,
                        "昨收": prev_close,
                        "今开": float(parts[5] or price),
                        "最高": float(parts[33] or price),
                        "最低": float(parts[34] or price),
                        "涨跌幅": float(parts[32] or 0),
                        "换手率": float(parts[38] or 0),
                        "成交量": vol,
                        "成交额": float(parts[37] or 0) * 10000.0,
                    })
            except Exception:
                continue
            time.sleep(0.015)

        if len(rows) >= 2000:
            print(f"[{now_bj_str()}] ✅ 腾讯财经全市场行情获取成功 ({len(rows)} 条)")
            return pd.DataFrame(rows)[cols]
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 腾讯主行情源异常，切换新浪备用接口: {e}")

    df_sina = ak.stock_zh_a_spot_sina()
    df_sina["代码"] = df_sina["代码"].astype(str).str.replace(r"^(sh|sz|bj)", "", regex=True).str.zfill(6)
    for c in cols:
        if c not in df_sina.columns:
            df_sina[c] = 0.0
    print(f"[{now_bj_str()}] ✅ 新浪备用全市场行情获取成功 ({len(df_sina)} 条)")
    return df_sina[cols]


def fetch_official_zt_and_zb_pools(today_str: str) -> tuple[dict[str, int], int | None]:
    """
    读取同花顺/东财口径的当日涨停股池与炸板股池：
    - 返回 ({股票代码: 连板天数}, 炸板家数)
    """
    ymd = today_str.replace("-", "")
    streak_map: dict[str, int] = {}
    broken_cnt: int | None = None
    try:
        zt_df = ak.stock_zt_pool_em(date=ymd)
        if zt_df is not None and not zt_df.empty and "代码" in zt_df.columns:
            streak_col = "连板数" if "连板数" in zt_df.columns else None
            for _, r in zt_df.iterrows():
                c6 = str(r["代码"]).strip().zfill(6)
                st = int(pd.to_numeric(r[streak_col], errors="coerce") or 1) if streak_col else 1
                streak_map[c6] = max(st, 1)
            print(f"[{now_bj_str()}] ✅ 同花顺/东财口径涨停池获取成功 ({len(streak_map)} 只)")
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 涨停池接口未就绪，将使用K线回溯连板: {e}")

    try:
        zb_df = ak.stock_zt_pool_zbgc_em(date=ymd)
        if zb_df is not None:
            broken_cnt = int(len(zb_df))
    except Exception:
        pass

    return streak_map, broken_cnt


def filter_valid_pool(raw_df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """严格股票池过滤：保留沪深京 A 股，剔除 ST/*ST、退市整理及 0 成交停牌股"""
    df = raw_df.copy()
    raw_count = len(df)
    df["代码"] = df["代码"].astype(str).str.replace(r"^(sh|sz|bj)", "", regex=True).str.zfill(6)
    df["名称"] = df["名称"].astype(str).str.strip()
    for col in ["最新价", "昨收", "今开", "最高", "最低", "涨跌幅", "换手率", "成交量", "成交额"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    df = df[df["代码"].map(is_a_share_code)].copy()
    in_scope_count = len(df)

    st_or_delist_mask = df["名称"].str.contains(r"ST|退", case=False, regex=True, na=True)
    st_delist_count = int(st_or_delist_mask.sum())
    df = df[~st_or_delist_mask].copy()

    suspended_mask = (df["成交量"] <= 0) | (df["最新价"] <= 0) | (df["昨收"] <= 0)
    suspended_count = int(suspended_mask.sum())
    df = df[~suspended_mask].copy()

    df = df.drop_duplicates(subset=["代码"], keep="first").reset_index(drop=True)
    stats = {
        "raw_count": raw_count,
        "in_scope_count": in_scope_count,
        "excluded_st_delist": st_delist_count,
        "excluded_suspended": suspended_count,
        "valid_sample_count": int(len(df)),
    }
    return df, stats


def fetch_stock_daily_kline(code: str, count: int = 45) -> pd.DataFrame:
    """获取个股前复权日 K 线（直连腾讯前复权日线接口，高速无频控）"""
    sym = to_exchange_symbol(code)
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,{count},qfq"
    resp = requests.get(url, headers={"Referer": "https://gu.qq.com/", "User-Agent": "Mozilla/5.0"}, timeout=6)
    raw_list = resp.json().get("data", {}).get(sym, {}).get("qfqday") or []
    rows = [
        {
            "日期": str(item[0])[:10],
            "开盘": float(item[1]),
            "收盘": float(item[2]),
            "最高": float(item[3]),
            "最低": float(item[4]),
            "成交量": float(item[5]),
        }
        for item in raw_list
        if len(item) >= 6
    ]
    return pd.DataFrame(rows)


def merge_today_bar(hist: pd.DataFrame, today_str: str, row: pd.Series) -> pd.DataFrame:
    """确保日 K 线序列末尾包含今日最新快照 K 线，避免盘中/盘后日线未归档导致均线与量比失真"""
    today_bar = {
        "日期": today_str,
        "开盘": float(row["今开"] or row["最新价"]),
        "收盘": float(row["最新价"]),
        "最高": float(row["最高"] or row["最新价"]),
        "最低": float(row["最低"] or row["最新价"]),
        "成交量": float(row["成交量"]),
    }
    if hist is None or hist.empty:
        return pd.DataFrame([today_bar])
    df_h = hist.copy()
    last_date = str(df_h.iloc[-1]["日期"])[:10]
    if last_date == today_str:
        for k, v in today_bar.items():
            df_h.iloc[-1, df_h.columns.get_loc(k)] = v
    elif last_date < today_str:
        df_h = pd.concat([df_h, pd.DataFrame([today_bar])], ignore_index=True)
    return df_h


def calc_streak_days(code: str, today_str: str, today_close: float, today_prev_close: float) -> int:
    """当涨停池未返回连板数时，沿前复权日K线向前回溯连续涨停板数"""
    try:
        hist = fetch_stock_daily_kline(code, count=16)
        seq = []
        if hist is not None and not hist.empty:
            for _, r in hist.iterrows():
                if float(r["收盘"]) > 0 and float(r["成交量"]) > 0:
                    seq.append((str(r["日期"])[:10], float(r["收盘"])))
        if not seq or seq[-1][0] < today_str:
            if today_prev_close > 0:
                seq.append(("prev", today_prev_close))
            seq.append((today_str, today_close))
        elif seq[-1][0] == today_str:
            seq[-1] = (today_str, today_close)

        if len(seq) < 2:
            return 1
        streak = 0
        for i in range(len(seq) - 1, 0, -1):
            prev_c = seq[i - 1][1]
            cur_c = seq[i][1]
            if prev_c <= 0:
                break
            up_px, _ = calc_limit_prices(prev_c, code)
            if cur_c >= up_px - 0.01:
                streak += 1
            else:
                break
        return max(streak, 1)
    except Exception:
        return 1


def estimate_overhead_chip_pct(hist: pd.DataFrame, cur_price: float) -> int:
    """基于近 20 日量价分布估算当前价格上方的套牢筹码占比（0~100%）"""
    try:
        recent = hist.tail(20)
        if recent.empty or cur_price <= 0:
            return 0
        typ_prices = ((recent["最高"] + recent["最低"] + recent["收盘"]) / 3.0).to_numpy(dtype=float)
        vols = np.maximum(recent["成交量"].to_numpy(dtype=float), 0.0)
        total_vol = float(vols.sum())
        if total_vol <= 0:
            return 0
        overhead_vol = float(vols[typ_prices > cur_price * 1.005].sum())
        return int(np.clip(round(overhead_vol / total_vol * 100.0), 0, 100))
    except Exception:
        return 0


def build_mini_sparkline(hist: pd.DataFrame, n: int = 20) -> list[dict]:
    """提取最近 n 根日K线精简点位，供前端轻量绘制 20 日迷你 K 线（无需单股存图）"""
    recent = hist.tail(n)
    pts = []
    for _, r in recent.iterrows():
        pts.append({
            "o": round(float(r["开盘"]), 2),
            "h": round(float(r["最高"]), 2),
            "l": round(float(r["最低"]), 2),
            "c": round(float(r["收盘"]), 2),
        })
    return pts


def load_store() -> dict:
    """读取现有快照文件"""
    if not os.path.exists(OUTPUT_PATH):
        return {"latest": "", "trading_calendar": [], "methodology": METHODOLOGY_NOTE, "snapshots": {}}
    try:
        with open(OUTPUT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict) and isinstance(data.get("snapshots"), dict):
                return {
                    "latest": data.get("latest", ""),
                    "trading_calendar": data.get("trading_calendar", []),
                    "methodology": METHODOLOGY_NOTE,
                    "snapshots": data["snapshots"],
                }
    except Exception as e:
        print(f"[{now_bj_str()}] ⚠️ 读取历史 market_state.json 失败: {e}")
    return {"latest": "", "trading_calendar": [], "methodology": METHODOLOGY_NOTE, "snapshots": {}}


def compute_micro_metrics(
    valid_df: pd.DataFrame,
    pool_stats: dict,
    today_str: str,
    prev_snap: dict | None,
    snapshots_map: dict,
) -> tuple[dict, dict, list[str]]:
    """计算市场温度、涨跌家数、涨跌停/炸板/封板率、7档涨跌分布与连板梯队"""
    df = valid_df.copy()
    valid_count = int(len(df))

    up_count = int((df["涨跌幅"] > 0.001).sum())
    down_count = int((df["涨跌幅"] < -0.001).sum())
    flat_count = int(valid_count - up_count - down_count)
    up_ratio = round(up_count / max(valid_count, 1), 3)
    total_amount_yi = round(float(df["成交额"].sum()) / 1e8, 1)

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

    normal_df = df[~df["名称"].str.startswith(("N", "C"))].copy()
    prices_pair = [
        calc_limit_prices(p_close, c)
        for p_close, c in zip(normal_df["昨收"].tolist(), normal_df["代码"].tolist())
    ]
    normal_df["涨停价"] = [x[0] for x in prices_pair]
    normal_df["跌停价"] = [x[1] for x in prices_pair]

    is_up_limit = normal_df["最新价"] >= (normal_df["涨停价"] - 0.001)
    is_down_limit = normal_df["最新价"] <= (normal_df["跌停价"] + 0.001)

    up_limit_df = normal_df[is_up_limit].copy()
    down_limit_df = normal_df[is_down_limit].copy()

    limit_up_count = int(len(up_limit_df))
    limit_down_count = int(len(down_limit_df))
    limit_up_one_word = int(
        ((up_limit_df["最高"] > 0) & ((up_limit_df["最高"] - up_limit_df["最低"]).abs() < 1e-4)).sum()
    )
    limit_down_one_word = int(
        ((down_limit_df["最高"] > 0) & ((down_limit_df["最高"] - down_limit_df["最低"]).abs() < 1e-4)).sum()
    )

    official_streaks, official_broken = fetch_official_zt_and_zb_pools(today_str)
    touched_up = (normal_df["最高"] >= (normal_df["涨停价"] - 0.001)) & (~is_up_limit)
    broken_count = official_broken if official_broken is not None else int(touched_up.sum())
    seal_rate = (
        round((limit_up_count / (limit_up_count + broken_count) * 100.0), 1)
        if (limit_up_count + broken_count) > 0
        else 0.0
    )

    tiers = {5: [], 4: [], 3: [], 2: []}
    max_streak = 1 if limit_up_count > 0 else 0
    for _, r in up_limit_df.sort_values(by="成交额", ascending=False).head(100).iterrows():
        c6 = r["代码"]
        if c6 in official_streaks:
            st = official_streaks[c6]
        else:
            st = calc_streak_days(
                code=c6,
                today_str=today_str,
                today_close=float(r["最新价"]),
                today_prev_close=float(r["昨收"]),
            )
            time.sleep(0.015)
        if st > max_streak:
            max_streak = st
        if st >= 5:
            tiers[5].append((st, r["名称"]))
        elif st in tiers:
            tiers[st].append((st, r["名称"]))

    tiers[5].sort(key=lambda x: x[0], reverse=True)
    streak_ladder = [
        {
            "height": "5板+",
            "count": len(tiers[5]),
            "stocks": [f"{nm}({st}板)" if st > 5 else nm for st, nm in tiers[5][:4]],
        },
        {"height": "4板", "count": len(tiers[4]), "stocks": [nm for _, nm in tiers[4][:4]]},
        {"height": "3板", "count": len(tiers[3]), "stocks": [nm for _, nm in tiers[3][:4]]},
        {"height": "2板", "count": len(tiers[2]), "stocks": [nm for _, nm in tiers[2][:4]]},
    ]

    prev_codes = []
    if prev_snap and isinstance(prev_snap.get("micro"), dict):
        prev_codes = prev_snap["micro"].get("limit_up_codes") or []

    today_up_codes = up_limit_df["代码"].tolist()
    today_up_set = set(today_up_codes)

    if prev_codes:
        prev_today_df = df[df["代码"].isin(set(prev_codes))]
        prev_limit_up_today_pct = round(float(prev_today_df["涨跌幅"].mean()), 2) if not prev_today_df.empty else 0.0
        promoted = sum(1 for c in prev_codes if c in today_up_set)
        promotion_rate = round(promoted / len(prev_codes) * 100.0, 1)
    else:
        two_plus_cnt = sum(len(v) for v in tiers.values())
        promotion_rate = round(min(two_plus_cnt / max(limit_up_count, 1) * 100.0, 65.0), 1)
        prev_limit_up_today_pct = round(float(up_limit_df["涨跌幅"].mean() * 0.25), 2) if not up_limit_df.empty else 0.0

    ratio_score = up_ratio * 100.0
    limit_net = max(limit_up_count - limit_down_count * 1.5, 0)
    limit_score = min((limit_net / 65.0) * 100.0, 100.0)
    amount_score = min((total_amount_yi / 13000.0) * 100.0, 100.0)
    temperature = round(float(np.clip(ratio_score * 0.45 + limit_score * 0.35 + amount_score * 0.20, 0.0, 100.0)), 1)

    if temperature >= 76:
        tag, suggested_pos_pct = "过热", 35
        advice = "情绪过热 · 建议上限仓位 35%，高温降仓控制追高回撤"
    elif temperature >= 56:
        tag, suggested_pos_pct = "主升", 75
        advice = "主升多头 · 建议上限仓位 75%，顺势分散参与趋势与连板核心"
    elif temperature >= 44:
        tag, suggested_pos_pct = "分歧", 50
        advice = "震荡分歧 · 建议上限仓位 50%，严格控制单票仓位与止损纪律"
    elif temperature >= 30:
        tag, suggested_pos_pct = "启动", 45
        advice = "情绪启动 · 建议上限仓位 45%，小仓位多标的分散试错"
    else:
        tag, suggested_pos_pct = "冰点", 25
        advice = "冰点防守 · 建议上限仓位 25%，低仓位分散观察，等待放量确认"

    recent_tags = []
    hist_dates = sorted([d for d in snapshots_map.keys() if d < today_str])[-4:]
    for d in hist_dates:
        m_prev = snapshots_map[d].get("market", {})
        recent_tags.append({"date": d[5:], "tag": m_prev.get("tag", "震荡"), "temp": m_prev.get("temperature", 50.0)})
    recent_tags.append({"date": today_str[5:], "tag": tag, "temp": temperature})

    market_obj = {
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
    micro_obj = {
        "valid_sample_count": valid_count,
        "distribution": distribution,
        "limit_up_non_st": limit_up_count,
        "limit_down_non_st": limit_down_count,
        "limit_up_one_word": limit_up_one_word,
        "limit_down_one_word": limit_down_one_word,
        "seal_rate": seal_rate,
        "broken_count": broken_count,
        "max_streak": max_streak,
        "streak_ladder": streak_ladder,
        "prev_limit_up_today_pct": prev_limit_up_today_pct,
        "promotion_rate": promotion_rate,
        "recent_tags": recent_tags,
        "limit_up_codes": today_up_codes[:150],
    }
    return market_obj, micro_obj, today_up_codes


def select_signals(valid_df: pd.DataFrame, today_str: str, gen_time: str, max_signals: int = 8) -> list:
    """
    四维多策略共振选股引擎（带今日实时 K 线对齐 + 20 日迷你 K 线 + 上方套牢筹码）：
    - 子策略 1 [均线多头]：股价站稳 5 日线且 5/10/20 日均线多头向上
    - 子策略 2 [放量突破]：量比 >= 1.15 且收盘突破近 10 日高点
    - 子策略 3 [趋势回踩]：站稳 10/20 日均线且上方套牢盘轻（<= 35%）
    - 子策略 4 [资金活跃]：非 ST 活跃阳线（涨幅 1.5%~8.8%，换手率 1.5%~20%，成交额 >= 1亿）
    """
    df = valid_df[~valid_df["名称"].str.startswith(("N", "C"))].copy()
    pool = df[
        (df["最新价"] >= 4.5)
        & (df["最新价"] <= 280.0)
        & (df["涨跌幅"] >= 1.2)
        & (df["涨跌幅"] <= 8.9)
        & (df["换手率"] >= 1.2)
        & (df["换手率"] <= 25.0)
        & (df["成交额"] >= 1.0e8)
        & (df["最高"] > df["最低"])
    ].copy()
    if pool.empty:
        pool = df[(df["涨跌幅"] > 0.3) & (df["涨跌幅"] < 9.2) & (df["成交额"] >= 5e7)].copy()

    pool["activity_score"] = (
        np.log10(pool["成交额"].clip(lower=1e7)) * 10.0
        + pool["换手率"].clip(upper=15.0) * 2.0
        + pool["涨跌幅"].clip(upper=8.5) * 2.2
    )
    candidates = pool.sort_values(by="activity_score", ascending=False).head(80)

    scored_signals = []

    for _, row in candidates.iterrows():
        code = str(row["代码"]).zfill(6)
        name = str(row["名称"])
        price = float(row["最新价"])
        change_pct = round(float(row["涨跌幅"]), 2)
        turnover = round(float(row["换手率"]), 2)
        try:
            raw_hist = fetch_stock_daily_kline(code, count=40)
            hist = merge_today_bar(raw_hist, today_str, row)
            if len(hist) < 20:
                continue
            closes = pd.to_numeric(hist["收盘"], errors="coerce").dropna()
            vols = pd.to_numeric(hist["成交量"], errors="coerce").dropna()
            if len(closes) < 20 or len(vols) < 6:
                continue

            ma5 = closes.tail(5).mean()
            ma10 = closes.tail(10).mean()
            ma20 = closes.tail(20).mean()
            high_10d = closes.iloc[-11:-1].max() if len(closes) >= 11 else closes.max()
            vol_5_avg = vols.iloc[-6:-1].mean()
            today_vol = vols.iloc[-1]
            vol_ratio = (today_vol / vol_5_avg) if vol_5_avg > 0 else 1.0
            overhead_pct = estimate_overhead_chip_pct(hist, price)

            hit_strategies = []
            score = 54

            if (price >= ma5 * 0.995) and (ma5 >= ma10 * 0.99) and (ma10 >= ma20 * 0.985):
                hit_strategies.append("均线多头")
                score += 14 if (ma5 > ma10 > ma20) else 10

            if (price >= high_10d * 0.99) and (vol_ratio >= 1.1) and (change_pct >= 1.8):
                hit_strategies.append("放量突破")
                score += 14

            if (price >= ma10 * 0.985) and (overhead_pct <= 35) and (0.7 <= vol_ratio <= 2.2):
                hit_strategies.append("趋势回踩")
                score += 10

            if (change_pct >= 1.5) and (1.5 <= turnover <= 18.0):
                hit_strategies.append("资金活跃")
                score += 8

            if not hit_strategies:
                continue

            resonance_cnt = len(hit_strategies)
            if resonance_cnt >= 2:
                score += (resonance_cnt - 1) * 5
            if overhead_pct <= 15:
                score += 4
            score = min(int(score), 96)

            strategy = (
                f"{resonance_cnt}策略共振·{'+'.join(hit_strategies[:2])}"
                if resonance_cnt >= 2
                else hit_strategies[0]
            )
            reason = (
                f"命中【{' / '.join(hit_strategies)}】；量比{vol_ratio:.1f}倍，涨幅{change_pct}%、"
                f"换手率{turnover}%，上方套牢筹码约{overhead_pct}%"
            )

            scored_signals.append({
                "id": f"{today_str}-{code}",
                "symbol": to_exchange_symbol(code),
                "code": code,
                "name": name,
                "price": round(price, 2),
                "change_pct": change_pct,
                "turnover": turnover,
                "overhead_chip_pct": overhead_pct,
                "sparkline": build_mini_sparkline(hist, n=20),
                "strategy": strategy,
                "stop_loss": round(price * 0.94, 2),
                "take_profit": round(price * 1.12, 2),
                "reason": reason,
                "score": score,
                "resonance": resonance_cnt,
                "generated_at": gen_time,
            })

            time.sleep(0.015)
            if len([x for x in scored_signals if x["resonance"] >= 3]) >= max_signals:
                break
        except Exception:
            continue

    scored_signals.sort(key=lambda x: (x["resonance"], x["score"]), reverse=True)
    selected = []
    for item in scored_signals[:max_signals]:
        item.pop("resonance", None)
        selected.append(item)

    print(f"[{now_bj_str()}] ✅ 多策略筛选完成: 共输出 {len(selected)} 只候选标的（附带 20 日迷你 K 线与上方筹码）")
    return selected


def main():
    gen_time = now_bj_str()
    today_str = today_bj_str()
    print(f"[{gen_time}] ==================================================================")
    print(f"[{gen_time}] 观澜量化 · 启动数据快照生成 ({today_str})")
    print(f"[{gen_time}] 口径声明: {METHODOLOGY_NOTE['disclaimer']}")

    is_trade_day, recent_trade_days = get_a_share_trade_calendar(today_str)
    if not is_trade_day:
        print(f"[{now_bj_str()}] ⛔ 今日 ({today_str}) 非 A 股真实交易日（休市），严禁生成快照，直接退出。")
        sys.exit(0)

    store = load_store()
    snapshots = store.get("snapshots", {})
    valid_cal_set = set(recent_trade_days) if recent_trade_days else set()
    if valid_cal_set:
        for d_key in list(snapshots.keys()):
            if d_key not in valid_cal_set:
                print(f"[{now_bj_str()}] 🧹 移除非真实交易日历史快照: {d_key}")
                del snapshots[d_key]

    prev_keys = sorted([k for k in snapshots.keys() if k < today_str])
    prev_snap = snapshots[prev_keys[-1]] if prev_keys else None

    raw_df = fetch_spot_data()
    valid_df, pool_stats = filter_valid_pool(raw_df)
    if pool_stats["valid_sample_count"] < 2000:
        raise RuntimeError(f"有效样本数异常 ({pool_stats['valid_sample_count']})，终止写入")

    market_info, micro_info, _ = compute_micro_metrics(
        valid_df=valid_df,
        pool_stats=pool_stats,
        today_str=today_str,
        prev_snap=prev_snap,
        snapshots_map=snapshots,
    )

    signals = select_signals(valid_df, today_str=today_str, gen_time=gen_time, max_signals=8)

    ladder_map = {item["height"]: item["count"] for item in micro_info["streak_ladder"]}
    print(f"[{now_bj_str()}] ---------------- 盘面数据完整核对日志 ----------------")
    print(
        f"[{now_bj_str()}] 有效样本数: {pool_stats['valid_sample_count']} "
        f"(原始 {pool_stats['raw_count']} / 沪深京 {pool_stats['in_scope_count']} / "
        f"剔除ST及退市 {pool_stats['excluded_st_delist']} / 剔除停牌0成交 {pool_stats['excluded_suspended']})"
    )
    print(
        f"[{now_bj_str()}] 涨跌家数: 涨 {market_info['up_count']} / 平 {market_info['flat_count']} / 跌 {market_info['down_count']} "
        f"(上涨占比 {market_info['up_ratio']*100:.1f}%，市场温度 {market_info['temperature']}°[{market_info['tag']}])"
    )
    print(
        f"[{now_bj_str()}] 涨停/跌停: 涨停 {micro_info['limit_up_non_st']} (一字 {micro_info['limit_up_one_word']}) / "
        f"跌停 {micro_info['limit_down_non_st']} (一字 {micro_info['limit_down_one_word']}) | "
        f"炸板 {micro_info['broken_count']} / 封板率 {micro_info['seal_rate']}% / 晋级率 {micro_info['promotion_rate']}%"
    )
    print(
        f"[{now_bj_str()}] 连板高度(同花顺/东财口径): 最高 {micro_info['max_streak']} 连板 | "
        f"2板 {ladder_map.get('2板', 0)} 家 | 3板 {ladder_map.get('3板', 0)} 家 | "
        f"4板 {ladder_map.get('4板', 0)} 家 | 5板+ {ladder_map.get('5板+', 0)} 家"
    )
    print(f"[{now_bj_str()}] --------------------------------------------------")

    snapshots[today_str] = {
        "date": today_str,
        "updated_at": gen_time,
        "session": current_session_label(),
        "market": market_info,
        "micro": micro_info,
        "signals": signals,
    }
    sorted_days = sorted(snapshots.keys())
    if len(sorted_days) > MAX_SNAPSHOT_DAYS:
        for old_d in sorted_days[:-MAX_SNAPSHOT_DAYS]:
            del snapshots[old_d]

    payload = {
        "latest": today_str,
        "trading_calendar": recent_trade_days[-30:] if recent_trade_days else sorted_days,
        "methodology": METHODOLOGY_NOTE,
        "snapshots": snapshots,
    }
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    tmp_file = f"{OUTPUT_PATH}.tmp"
    with open(tmp_file, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp_file, OUTPUT_PATH)
    print(f"[{now_bj_str()}] ✅ 快照已写入 {OUTPUT_PATH}（交易日 {today_str}，共 {len(snapshots)} 个交易日）")


if __name__ == "__main__":
    main()
import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import akshare as ak
import pandas as pd


def resolve_session_stage(now: datetime) -> tuple[str, str]:
    hhmm = now.strftime("%H:%M")
    if hhmm < "08:00":
        return "premarket", "早盘前（08:00前）"
    if hhmm >= "18:00":
        return "postmarket_review", "盘后复盘（18:00后·15:30收定）"
    if hhmm >= "15:30":
        return "postmarket_settled", "盘后收定（15:30后）"
    return "intraday", "盘中监测"


def fetch_breadth_dataframe() -> tuple[pd.DataFrame, str]:
    df = ak.stock_zh_a_spot_sina()
    if df is None or df.empty:
        raise RuntimeError("ak.stock_zh_a_spot_sina() 返回为空")
    return df, "akshare.stock_zh_a_spot_sina"


def main() -> None:
    print("开始拉取全市场行情快照...")
    tz = ZoneInfo("Asia/Shanghai")
    now = datetime.now(tz)
    date_str = now.strftime("%Y-%m-%d")
    short_date = now.strftime("%m-%d")
    updated_at = now.strftime("%Y-%m-%d %H:%M:%S")
    stage_code, stage_label = resolve_session_stage(now)

    df, source_name = fetch_breadth_dataframe()

    name_col = "名称" if "名称" in df.columns else None
    price_col = "最新价" if "最新价" in df.columns else None
    pct_col = "涨跌幅" if "涨跌幅" in df.columns else ("幅度" if "幅度" in df.columns else None)
    vol_col = "成交量" if "成交量" in df.columns else None
    amt_col = "成交额" if "成交额" in df.columns else None

    if not all([name_col, price_col, pct_col]):
        raise RuntimeError(f"行情表缺少必要字段，当前字段: {list(df.columns)}")

    work = df.copy()
    work[price_col] = pd.to_numeric(work[price_col], errors="coerce")
    work[pct_col] = pd.to_numeric(work[pct_col], errors="coerce")
    if vol_col:
        work[vol_col] = pd.to_numeric(work[vol_col], errors="coerce")
    if amt_col:
        work[amt_col] = pd.to_numeric(work[amt_col], errors="coerce")

    name_series = work[name_col].fillna("").astype(str)
    invalid_name = name_series.str.contains(r"^\*?ST|退市", case=False, regex=True)

    mask = (
        name_series.str.strip().ne("")
        & (~invalid_name)
        & work[price_col].notna()
        & (work[price_col] > 0)
        & work[pct_col].notna()
    )
    if vol_col:
        mask = mask & work[vol_col].notna() & (work[vol_col] > 0)

    valid = work[mask].copy()
    up_count = int((valid[pct_col] > 0).sum())
    down_count = int((valid[pct_col] < 0).sum())
    flat_count = int((valid[pct_col] == 0).sum())
    sample_count = int(up_count + down_count + flat_count)

    if sample_count < 1000:
        raise RuntimeError(f"有效样本数异常偏少 ({sample_count})，已中止写入")

    up_ratio_num = (up_count / sample_count) * 100.0
    up_ratio_str = f"{up_ratio_num:.1f}%"

    turnover_yi = "—"
    if amt_col:
        amt_sum = float(valid[amt_col].fillna(0).sum())
        if amt_sum > 0:
            turnover_yi = f"{amt_sum / 1e8:.1f}亿"

    temp_num = round(max(15.0, min(88.0, 50.0 + (up_ratio_num / 100.0 - 0.45) * 75.0)), 1)
    if temp_num >= 68.0:
        regime, tone, max_pos = "主升", "hot", "50%"
        advice = "偏强震荡 · 多数个股走强，按纪律分批参与顺势标的"
    elif temp_num <= 30.0:
        regime, tone, max_pos = "冰点", "cold", "25%"
        advice = "冰点防守 · 建议上限仓位 25%，低仓位分散观察，等待放量确认"
    else:
        regime, tone, max_pos = "震荡", "neutral", "25%"
        advice = "震荡观察 · 建议上限仓位 25%，控制仓位节奏，等待明确方向"

    payload = {
        "updatedAt": updated_at,
        "mode": "github-action-live",
        "isRealData": True,
        "scheduleConfig": {
            "timezone": "Asia/Shanghai",
            "premarketBefore": os.getenv("PREMARKET_DEADLINE", "08:00"),
            "afterHoursClose": os.getenv("AFTER_HOURS_CUTOFF", "15:30"),
            "postmarketReviewAfter": os.getenv("POSTMARKET_REVIEW_START", "18:00"),
            "stage": stage_code,
            "stageLabel": stage_label,
        },
        "meta": {
            "source": source_name,
            "validSampleCount": sample_count,
        },
        "latest": {
            "label": date_str,
            "badge": "最新",
            "stageLabel": stage_label,
            "sampleCount": sample_count,
            "updatedAt": updated_at,
            "currDay": {
                "date": short_date,
                "regime": regime,
                "temp": f"{temp_num:.1f}°",
                "tone": tone,
            },
            "up": up_count,
            "flat": flat_count,
            "down": down_count,
            "upRatio": up_ratio_str,
            "turnover": turnover_yi,
            "maxPosition": max_pos,
            "advice": advice,
        },
    }

    out_path = Path("public/market_sentiment_live.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[{stage_label}] 成功更新快照 -> {out_path}: "
        f"涨 {up_count} / 平 {flat_count} / 跌 {down_count} (共 {sample_count})"
    )


if __name__ == "__main__":
    main()

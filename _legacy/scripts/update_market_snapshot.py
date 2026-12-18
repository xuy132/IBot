import json
import os
import re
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


def normalize_symbol(raw: object) -> str:
    s = str(raw or "").strip().lower()
    s = re.sub(r"^(sh|sz|bj)", "", s)
    return s


def pick_col(df: pd.DataFrame, candidates: list[str]) -> str | None:
    for col in candidates:
        if col in df.columns:
            return col
    return None


def standardize_df(df: pd.DataFrame, market_tag: str) -> pd.DataFrame:
    code_col = pick_col(df, ["代码", "symbol", "证券代码"])
    name_col = pick_col(df, ["名称", "name", "证券简称"])
    price_col = pick_col(df, ["最新价", "trade", "收盘价"])
    pct_col = pick_col(df, ["涨跌幅", "changepercent", "幅度"])
    vol_col = pick_col(df, ["成交量", "volume"])
    amt_col = pick_col(df, ["成交额", "amount"])

    if not all([name_col, price_col, pct_col]):
        raise RuntimeError(f"[{market_tag}] 缺少必要字段，当前字段: {list(df.columns)}")

    out = pd.DataFrame()
    out["symbol"] = (
        df[code_col].map(normalize_symbol)
        if code_col
        else df[name_col].astype(str).str.strip()
    )
    out["name"] = df[name_col].fillna("").astype(str).str.strip()
    out["price"] = pd.to_numeric(df[price_col], errors="coerce")
    out["pct"] = pd.to_numeric(df[pct_col], errors="coerce")
    out["vol"] = pd.to_numeric(df[vol_col], errors="coerce") if vol_col else pd.NA
    out["amt"] = pd.to_numeric(df[amt_col], errors="coerce") if amt_col else 0.0
    out["market"] = market_tag
    return out


def fetch_hs_and_bjs() -> tuple[pd.DataFrame, str]:
    hs_raw = ak.stock_zh_a_spot_sina()
    if hs_raw is None or hs_raw.empty:
        raise RuntimeError("沪深行情接口 ak.stock_zh_a_spot_sina() 返回为空")

    hs_df = standardize_df(hs_raw, "HS")
    sources = ["akshare.stock_zh_a_spot_sina"]

    # 尝试补充北交所行情（兼容新号段 920 及常见接口命名）
    bjs_df = pd.DataFrame()
    for fn_name in ("stock_bjs_spot_sina", "stock_bj_a_spot_sina"):
        fn = getattr(ak, fn_name, None)
        if callable(fn):
            try:
                raw_bjs = fn()
                if raw_bjs is not None and not raw_bjs.empty:
                    bjs_df = standardize_df(raw_bjs, "BJS")
                    sources.append(f"akshare.{fn_name}")
                    break
            except Exception as exc:
                print(f"[提示] 尝试 {fn_name} 补充北交所失败（已跳过不中断主流程）: {exc}")

    if not bjs_df.empty:
        merged = pd.concat([hs_df, bjs_df], ignore_index=True)
        merged = merged.drop_duplicates(subset=["symbol"], keep="last")
    else:
        # 若独立北交所接口不可用，仍保留主表中可能已含有的 bj / 920 标的并去重
        merged = hs_df.drop_duplicates(subset=["symbol"], keep="last")

    return merged, "+".join(sources)


def main() -> None:
    print("开始拉取全市场行情快照（含北交所补全尝试）...")
    tz = ZoneInfo("Asia/Shanghai")
    now = datetime.now(tz)
    date_str = now.strftime("%Y-%m-%d")
    short_date = now.strftime("%m-%d")
    updated_at = now.strftime("%Y-%m-%d %H:%M:%S")
    stage_code, stage_label = resolve_session_stage(now)

    merged, source_name = fetch_hs_and_bjs()

    # 仅保留有效名称、有效价格、有效涨跌幅，并剔除零成交停牌股
    mask = (
        merged["name"].ne("")
        & merged["price"].notna()
        & (merged["price"] > 0)
        & merged["pct"].notna()
        & (merged["vol"].isna() | (merged["vol"] > 0))
    )
    valid = merged[mask].copy()

    up_count = int((valid["pct"] > 0).sum())
    down_count = int((valid["pct"] < 0).sum())
    flat_count = int((valid["pct"] == 0).sum())
    sample_count = int(up_count + down_count + flat_count)

    if sample_count < 1000:
        raise RuntimeError(f"有效样本数异常偏少 ({sample_count})，已中止写入")

    bjs_valid_count = int(valid["symbol"].astype(str).str.startswith("920").sum())

    up_ratio_num = (up_count / sample_count) * 100.0
    up_ratio_str = f"{up_ratio_num:.1f}%"

    amt_sum = float(pd.to_numeric(valid["amt"], errors="coerce").fillna(0).sum())
    turnover_yi = f"{amt_sum / 1e8:.1f}亿" if amt_sum > 0 else "—"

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
            "bjs920Count": bjs_valid_count,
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
        f"涨 {up_count} / 平 {flat_count} / 跌 {down_count} (共 {sample_count}, 920北交所样本 {bjs_valid_count}) | 来源: {source_name}"
    )


if __name__ == "__main__":
    main()

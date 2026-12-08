#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
盘前预测今日 + 当日复盘（支持每日盘后落盘行情，任务流优先直读本地文件）
"""

import os
import json
import time
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import akshare as ak
from openai import OpenAI

BASE_DIR = Path(__file__).resolve().parent
STOCK_DIR = BASE_DIR / "stock"
POOL_FILE = STOCK_DIR / "pool.json"

MARKET_DIR = STOCK_DIR / "market"
SPOT_LATEST_PARQUET = MARKET_DIR / "latest_spot.parquet"
SPOT_LATEST_JSON = MARKET_DIR / "latest_spot.json"

PRED_LATEST = STOCK_DIR / "predictions" / "latest"
PRED_ARCHIVE = STOCK_DIR / "predictions" / "archive"

VERI_LATEST = STOCK_DIR / "verifications" / "latest.md"
VERI_LATEST_JSON = STOCK_DIR / "verifications" / "latest.json"
VERI_ARCHIVE = STOCK_DIR / "verifications" / "archive"

LEARN_LATEST = STOCK_DIR / "learning" / "latest.md"
LEARN_ARCHIVE = STOCK_DIR / "learning" / "archive"

STATS_DIR = STOCK_DIR / "stats"
WINRATE_FILE = STATS_DIR / "winrate.md"
SPOT_CACHE = STOCK_DIR / "spot_cache.parquet"
HIST_CACHE_DIR = STOCK_DIR / "hist_cache"

LLM_API_KEY = (os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY") or "").strip()
LLM_BASE_URL = (os.getenv("LLM_BASE_URL") or "https://api.groq.com/openai/v1").strip()
RAW_MODELS = (
    os.getenv("LLM_MODEL")
    or os.getenv("GROQ_MODEL")
    or "llama-3.1-8b-instant,llama-3.3-70b-versatile"
)
MODEL_CANDIDATES = [m.strip() for m in RAW_MODELS.split(",") if m.strip()]

TARGET_BULLISH = int(os.getenv("TARGET_BULLISH", "12"))
QUANT_TOP_N = int(os.getenv("QUANT_TOP_N", "36"))
HIST_SCORE_TOP_N = int(os.getenv("HIST_SCORE_TOP_N", "30"))
MIN_AMOUNT = float(os.getenv("MIN_AMOUNT", "8e7"))
USE_ALPHASIFT = os.getenv("USE_ALPHASIFT", "1").strip() not in ("0", "false", "False")
ALPHASIFT_STRATEGY = os.getenv("ALPHASIFT_STRATEGY", "balanced_alpha").strip()
BJ = ZoneInfo("Asia/Shanghai")

DISCLAIMER = """
【重要免责声明】
本系统仅供学习与研究使用，不构成任何投资建议。
「今日上涨推荐池」仅为公开数据与模型给出的候选，不保证当日上涨。
股市有风险，投资需谨慎。请独立判断并自行承担一切后果。
"""

ACTIVE_MODEL = None
LLM_OK = 0
LLM_FAIL = 0
LLM_FIRST_ERROR = ""


def log(msg: str):
    print(msg, flush=True)


def now_bj() -> datetime:
    return datetime.now(BJ)


def ensure_dirs():
    for d in [MARKET_DIR, PRED_LATEST, PRED_ARCHIVE, VERI_ARCHIVE, LEARN_ARCHIVE, STATS_DIR, HIST_CACHE_DIR]:
        d.mkdir(parents=True, exist_ok=True)


def day_parts(dt: datetime | None = None):
    dt = dt or now_bj()
    return dt.strftime("%Y"), dt.strftime("%m"), dt.strftime("%d"), dt.strftime("%Y-%m-%d")


def archive_dir(root: Path, dt: datetime | None = None) -> Path:
    y, m, d, _ = day_parts(dt)
    p = root / y / m / d
    p.mkdir(parents=True, exist_ok=True)
    return p


def write_text(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def save_prediction_bundle(today: str, today_md: str, today_meta: dict, full_md: str, full_meta: dict):
    y, m, d = today.split("-")[0], today.split("-")[1], today.split("-")[2]
    arch = PRED_ARCHIVE / y / m / d
    arch.mkdir(parents=True, exist_ok=True)

    write_text(PRED_LATEST / "today.md", today_md)
    write_json(PRED_LATEST / "today.json", today_meta)
    write_text(PRED_LATEST / "full.md", full_md)
    write_json(PRED_LATEST / "full.json", full_meta)

    write_text(arch / "today.md", today_md)
    write_json(arch / "today.json", today_meta)
    write_text(arch / "full.md", full_md)
    write_json(arch / "full.json", full_meta)

    old = STOCK_DIR / "predictions"
    write_text(old / f"{today}-today.md", today_md)
    write_json(old / f"{today}-today.json", today_meta)
    write_text(old / f"{today}-bullish.md", today_md)
    write_json(old / f"{today}-bullish.json", today_meta)


def load_watch_pool():
    if not POOL_FILE.exists():
        return []
    with open(POOL_FILE, "r", encoding="utf-8") as f:
        return json.load(f).get("stocks", [])


def _normalize_df(df):
    col_map = {
        "code": "代码",
        "name": "名称",
        "trade": "最新价",
        "price": "最新价",
        "changepercent": "涨跌幅",
        "change": "涨跌幅",
        "volume": "成交量",
        "amount": "成交额",
        "high": "最高",
        "low": "最低",
        "open": "今开",
        "settlement": "昨收",
    }
    df = df.copy()
    for old, new in col_map.items():
        if old in df.columns and new not in df.columns:
            df.rename(columns={old: new}, inplace=True)
    if "代码" in df.columns:
        df["代码"] = df["代码"].astype(str).str.zfill(6)
    return df


def save_spot_snapshot(df: pd.DataFrame):
    """将全市场行情落盘为最新行情文件，供任务流直接读取"""
    if df is None or len(df) == 0:
        return
    clean_df = _normalize_df(df)
    try:
        clean_df.to_parquet(SPOT_LATEST_PARQUET, index=False)
        clean_df.to_parquet(SPOT_CACHE, index=False)
        log(f"已落盘最新全市场行情: {SPOT_LATEST_PARQUET}（{len(clean_df)} 条）")
    except Exception as e:
        log(f"落盘 parquet 失败，改写 json: {e}")
        try:
            payload = {
                "saved_at": now_bj().strftime("%Y-%m-%d %H:%M:%S"),
                "count": len(clean_df),
                "rows": clean_df.to_dict(orient="records"),
            }
            write_json(SPOT_LATEST_JSON, payload)
            log(f"已落盘最新全市场行情 JSON: {SPOT_LATEST_JSON}")
        except Exception as je:
            log(f"落盘行情失败（忽略）: {je}")


def load_local_spot_snapshot() -> pd.DataFrame | None:
    """直接从本地落盘文件读取全市场行情"""
    if SPOT_LATEST_PARQUET.exists():
        try:
            df = pd.read_parquet(SPOT_LATEST_PARQUET)
            if df is not None and len(df) > 2000:
                log(f"直接读取本地行情快照: {SPOT_LATEST_PARQUET}（{len(df)} 条）")
                return _normalize_df(df)
        except Exception as e:
            log(f"读取本地 parquet 快照失败: {e}")

    if SPOT_LATEST_JSON.exists():
        try:
            data = json.loads(SPOT_LATEST_JSON.read_text(encoding="utf-8"))
            rows = data.get("rows") or []
            if len(rows) > 2000:
                log(f"直接读取本地行情 JSON 快照: {SPOT_LATEST_JSON}（{len(rows)} 条）")
                return _normalize_df(pd.DataFrame(rows))
        except Exception as e:
            log(f"读取本地 JSON 快照失败: {e}")

    if SPOT_CACHE.exists():
        try:
            df = pd.read_parquet(SPOT_CACHE)
            if df is not None and len(df) > 2000:
                log(f"读取缓存行情: {SPOT_CACHE}（{len(df)} 条）")
                return _normalize_df(df)
        except Exception:
            pass
    return None


def get_spot_df(prefer_local: bool = False, save_after_fetch: bool = False):
    """
    prefer_local=True：优先直接读本地盘后落盘文件（适合盘前选股，避免重复下载）
    save_after_fetch=True：在线拉取成功后写入本地落盘文件（适合盘后归档/更新快照）
    """
    if prefer_local:
        local_df = load_local_spot_snapshot()
        if local_df is not None:
            return local_df
        log("本地尚无可用行情快照，回退在线拉取...")

    sources = []
    if hasattr(ak, "stock_zh_a_spot_sina"):
        sources.append(("新浪", ak.stock_zh_a_spot_sina))
    if hasattr(ak, "stock_zh_a_spot"):
        sources.append(("新浪spot", ak.stock_zh_a_spot))
    if hasattr(ak, "stock_zh_a_spot_em"):
        sources.append(("东财", ak.stock_zh_a_spot_em))

    errors = []
    for name, func in sources:
        for attempt in range(3):
            try:
                log(f"{name}行情 第{attempt + 1}次...")
                df = _normalize_df(func())
                if df is not None and len(df) > 2000:
                    log(f"{name}成功 {len(df)} 条")
                    if save_after_fetch:
                        save_spot_snapshot(df)
                    else:
                        try:
                            df.to_parquet(SPOT_CACHE)
                        except Exception:
                            pass
                    return df
            except Exception as e:
                err = str(e)
                errors.append(f"{name}-{attempt + 1}: {err}")
                log(f"{name}失败: {err}")
                time.sleep(20 if ("限流" in err or "断开" in err) else 3 + attempt * 2)

    local_df = load_local_spot_snapshot()
    if local_df is not None:
        return local_df

    log("行情全部失败: " + " | ".join(errors))
    return None


def extract_row(df, code: str):
    if df is None:
        return None
    code = str(code).zfill(6)
    row = df[df["代码"] == code]
    if row.empty:
        return None
    r = row.iloc[0]

    def f(key, default=0.0):
        try:
            if key not in r.index:
                return default
            val = r.get(key, default)
            return float(val) if val is not None and val == val else default
        except Exception:
            return default

    return {
        "代码": code,
        "名称": str(r.get("名称", code)),
        "最新价": f("最新价"),
        "涨跌幅": f("涨跌幅"),
        "振幅": f("振幅"),
        "最高": f("最高"),
        "最低": f("最低"),
        "今开": f("今开"),
        "昨收": f("昨收"),
        "量比": f("量比"),
        "换手率": f("换手率"),
        "成交量": f("成交量"),
        "成交额": f("成交额"),
        "市盈率-动态": f("市盈率-动态"),
        "市净率": f("市净率"),
    }


def _to_prefixed_code(code: str) -> str:
    c = str(code).zfill(6)
    if c.startswith("6"):
        return "sh" + c
    if c.startswith(("8", "4", "92")):
        return "bj" + c
    return "sz" + c


def try_alphasift_candidates(limit: int) -> list[dict]:
    if not USE_ALPHASIFT:
        return []
    cmd = ["alphasift", "screen", ALPHASIFT_STRATEGY, "--market", "cn", "--no-llm", "--json"]
    try:
        log(f"[AlphaSift] 尝试调用: {' '.join(cmd)}")
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        if proc.returncode != 0 or not proc.stdout.strip():
            log(f"[AlphaSift] 未返回有效结果（rc={proc.returncode}），切换本地选股")
            return []
        raw_text = proc.stdout.strip()
        start_idx = raw_text.find("[")
        end_idx = raw_text.rfind("]")
        if start_idx == -1 or end_idx == -1:
            log("[AlphaSift] 输出非 JSON 数组，切换本地选股")
            return []
        parsed = json.loads(raw_text[start_idx : end_idx + 1])
        out = []
        for idx, entry in enumerate(parsed[:limit]):
            if not isinstance(entry, dict):
                continue
            raw_code = str(entry.get("symbol") or entry.get("code") or "").strip()
            digits = "".join(ch for ch in raw_code if ch.isdigit())
            if len(digits) != 6:
                continue
            name = str(entry.get("name") or digits).strip()
            score = entry.get("score")
            try:
                q_score = round(float(score), 2) if score is not None else round(90.0 - idx * 1.5, 2)
            except Exception:
                q_score = round(90.0 - idx * 1.5, 2)
            out.append(
                {
                    "code": digits,
                    "name": name,
                    "source": f"AlphaSift·{ALPHASIFT_STRATEGY}",
                    "q_score": q_score,
                    "trend_info": str(entry.get("reason") or f"策略 {ALPHASIFT_STRATEGY} 入选"),
                }
            )
        log(f"[AlphaSift] 成功获取 {len(out)} 只候选")
        return out
    except FileNotFoundError:
        log("[AlphaSift] 未安装 alphasift 命令，使用本地高胜率选股")
        return []
    except Exception as e:
        log(f"[AlphaSift] 调用异常（{e}），使用本地高胜率选股")
        return []


def score_bullish_candidate(code: str, name: str, row, today_str: str) -> tuple[float, str]:
    def f(key, default=0.0):
        try:
            v = row.get(key, default)
            return float(v) if v is not None and v == v else default
        except Exception:
            return default

    chg = f("涨跌幅")
    amount = f("成交额")
    pe = f("市盈率-动态", 999)
    pb = f("市净率", 999)

    score = 30.0
    reasons = []

    if 1.5 <= chg <= 6.0:
        score += 24.0 - abs(chg - 3.5) * 2.0
        reasons.append(f"前日承接+{chg:.1f}%")
    elif 0.5 <= chg < 1.5:
        score += 15.0 + chg * 4.0
        reasons.append(f"前日微涨+{chg:.1f}%")
    elif 6.0 < chg <= 8.5:
        score += 10.0 - (chg - 6.0) * 3.0
        reasons.append(f"前日偏强+{chg:.1f}%")
    elif chg > 9.2:
        score -= 18.0
        reasons.append("前日涨停追高风险")
    elif -2.0 <= chg < 0.5:
        score += 8.0 + chg * 2.0
        reasons.append(f"前日震荡{chg:+.1f}%")
    else:
        score -= 20.0
        reasons.append(f"前日走弱{chg:+.1f}%")

    amt_yi = amount / 1e8
    if amt_yi >= 2.0:
        score += min(18.0, 10.0 + (amt_yi ** 0.3) * 2.5)
        reasons.append(f"成交{amt_yi:.1f}亿")
    elif amt_yi >= 0.8:
        score += 6.0 + (amt_yi - 0.8) * 3.0
        reasons.append(f"成交{amt_yi:.1f}亿")
    else:
        score -= 15.0

    if 0 < pe <= 35:
        score += 5.0
    elif pe < 0 or pe > 180:
        score -= 8.0
    if 0 < pb <= 5.0:
        score += 3.0

    closes = []
    cache_file = HIST_CACHE_DIR / f"{code}_{today_str}.json"
    if cache_file.exists():
        try:
            closes = json.loads(cache_file.read_text(encoding="utf-8")).get("closes", [])
        except Exception:
            pass

    if len(closes) < 20:
        start_date = (now_bj() - timedelta(days=65)).strftime("%Y%m%d")
        end_date = now_bj().strftime("%Y%m%d")
        try:
            if hasattr(ak, "stock_zh_a_daily"):
                df_h = ak.stock_zh_a_daily(
                    symbol=_to_prefixed_code(code),
                    start_date=start_date,
                    end_date=end_date,
                    adjust="qfq",
                )
                if df_h is not None and len(df_h) >= 20:
                    closes = [float(x) for x in df_h["close"].tail(25).tolist() if x is not None and x == x]
        except Exception:
            pass

        if len(closes) < 20:
            try:
                if hasattr(ak, "stock_zh_a_hist"):
                    df_h = ak.stock_zh_a_hist(
                        symbol=code,
                        period="daily",
                        start_date=start_date,
                        end_date=end_date,
                        adjust="qfq",
                    )
                    if df_h is not None and len(df_h) >= 20:
                        c_col = "收盘" if "收盘" in df_h.columns else "close"
                        closes = [float(x) for x in df_h[c_col].tail(25).tolist() if x is not None and x == x]
            except Exception:
                pass

        if len(closes) >= 20:
            try:
                cache_file.write_text(json.dumps({"closes": closes}, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass

    if len(closes) >= 20:
        last_c = closes[-1]
        ma5 = sum(closes[-5:]) / 5.0
        ma10 = sum(closes[-10:]) / 10.0
        ma20 = sum(closes[-20:]) / 20.0
        high_20d = max(closes[-20:])
        dd_20d = ((last_c - high_20d) / high_20d * 100.0) if high_20d > 0 else 0.0
        base_5d = closes[-6] if len(closes) >= 6 and closes[-6] > 0 else closes[0]
        chg_5d = ((last_c - base_5d) / base_5d * 100.0) if base_5d > 0 else 0.0

        if last_c >= ma5 > ma10 > ma20:
            score += 14.0
            reasons.append("均线多头")
        elif last_c >= ma10 and ma5 >= ma20:
            score += 8.0
            reasons.append("趋势向上")
        elif last_c < ma20 * 0.94:
            score -= 10.0
            reasons.append("跌破20日线")

        if 1.5 <= chg_5d <= 12.0:
            score += 7.0
            reasons.append(f"5日+{chg_5d:.1f}%")
        elif chg_5d > 22.0:
            score -= 10.0
            reasons.append("5日涨幅偏大")

        if -7.0 <= dd_20d <= 0.0:
            score += 6.0
        elif dd_20d < -15.0:
            score -= 6.0

    return round(score, 2), " / ".join(reasons)


def build_local_candidates(df, top_n=QUANT_TOP_N, today_str: str = "") -> list[dict]:
    if df is None or len(df) == 0:
        return []
    sub = df.copy()
    sub = sub[~sub["名称"].astype(str).str.contains(r"ST|退|N|\*ST", case=False, na=False)]
    sub = sub[sub["最新价"] > 2.0]
    if "成交额" in sub.columns:
        sub = sub[sub["成交额"] >= MIN_AMOUNT]

    def quick_pre_rank(r):
        chg = float(r.get("涨跌幅", 0) or 0)
        amt = float(r.get("成交额", 0) or 0)
        zone_bonus = 20.0 if 1.5 <= chg <= 6.0 else (10.0 if -1.0 <= chg < 1.5 else -15.0)
        return zone_bonus + min(25.0, (amt / 1e8) ** 0.4 * 5.0)

    sub["_pre"] = sub.apply(quick_pre_rank, axis=1)
    sub = sub.sort_values("_pre", ascending=False).head(max(top_n, HIST_SCORE_TOP_N))

    scored = []
    for idx, (_, r) in enumerate(sub.iterrows()):
        code = str(r["代码"]).zfill(6)
        name = str(r.get("名称", ""))
        if idx < HIST_SCORE_TOP_N:
            s, info = score_bullish_candidate(code, name, r, today_str)
            time.sleep(0.05)
        else:
            s = round(float(r["_pre"]) + 35.0, 2)
            info = "流动性与承接初筛"
        scored.append(
            {
                "code": code,
                "name": name,
                "source": "顺势承接精选",
                "q_score": s,
                "trend_info": info,
            }
        )

    scored.sort(key=lambda x: x["q_score"], reverse=True)
    return scored[:top_n]


def pick_model(client: OpenAI) -> str:
    global ACTIVE_MODEL
    if ACTIVE_MODEL:
        return ACTIVE_MODEL
    for mid in MODEL_CANDIDATES:
        try:
            log(f"探测模型: {mid}")
            resp = client.chat.completions.create(
                model=mid,
                messages=[{"role": "user", "content": "只回复：OK"}],
                max_tokens=8,
                temperature=0,
            )
            text = (resp.choices[0].message.content or "").strip()
            log(f"模型可用: {mid} → {text[:30]}")
            ACTIVE_MODEL = mid
            return mid
        except Exception as e:
            log(f"模型不可用 {mid}: {e}")
    raise RuntimeError("没有可用 LLM 模型")


def call_llm(prompt: str, temperature=0.25, max_tokens=400) -> str:
    global LLM_OK, LLM_FAIL, LLM_FIRST_ERROR
    if not LLM_API_KEY:
        LLM_FAIL += 1
        return "【分析失败】未配置 API KEY"
    client = OpenAI(api_key=LLM_API_KEY, base_url=LLM_BASE_URL)
    try:
        model = pick_model(client)
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "你是谨慎的A股短线研究助手，只挑高确定性标的，严格按格式输出。"},
                {"role": "user", "content": prompt},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        text = (resp.choices[0].message.content or "").strip()
        if not text:
            raise RuntimeError("空回复")
        LLM_OK += 1
        return text
    except Exception as e:
        LLM_FAIL += 1
        if not LLM_FIRST_ERROR:
            LLM_FIRST_ERROR = str(e)
        return f"【分析失败】{e}"


def analyze_one(data: dict, q_score: float = 0, trend_info: str = "") -> str:
    prompt = f"""盘前研究：判断该股「今日」相对更容易上涨的概率与风险。
股票：{data['名称']}（{data['代码']}）
参考价：{data['最新价']}  前日涨跌幅：{data['涨跌幅']}%  成交额：{data.get('成交额', 0):.0f}
综合得分：{q_score}  特征：{trend_info}

严格格式：
【今日判断】看涨 / 中性 / 看跌
【是否可买】可考虑 / 观望 / 不建议
【建议仓位】0% / 3% / 5%
【信心】高 / 中 / 低
【核心理由】1-2句话
【主要风险】1-2点
"""
    return call_llm(prompt)


def parse_fields(text: str) -> dict:
    result = {"judgment": "看涨", "buyable": "可考虑", "position": "3%", "confidence": "中"}
    if not text or "【分析失败】" in text:
        return result
    for line in text.splitlines():
        if "今日判断" in line or "次日判断" in line:
            if "看跌" in line:
                result["judgment"] = "看跌"
            elif "中性" in line:
                result["judgment"] = "中性"
            elif "看涨" in line:
                result["judgment"] = "看涨"
        if "是否可买" in line:
            if "不建议" in line:
                result["buyable"] = "不建议"
            elif "观望" in line:
                result["buyable"] = "观望"
            elif "可考虑" in line:
                result["buyable"] = "可考虑"
        if "建议仓位" in line:
            for p in ("5%", "3%", "0%"):
                if p in line:
                    result["position"] = p
                    break
        if "信心" in line:
            if "高" in line:
                result["confidence"] = "高"
            elif "低" in line:
                result["confidence"] = "低"
            elif "中" in line:
                result["confidence"] = "中"
    return result


def conf_score(c: str) -> int:
    return {"高": 3, "中": 2, "低": 1}.get(c, 1)


def run_premarket():
    global LLM_OK, LLM_FAIL, LLM_FIRST_ERROR
    LLM_OK = LLM_FAIL = 0
    LLM_FIRST_ERROR = ""
    ensure_dirs()

    watch = load_watch_pool()
    df = get_spot_df(prefer_local=True, save_after_fetch=False)
    today = now_bj().strftime("%Y-%m-%d")

    candidates = try_alphasift_candidates(QUANT_TOP_N)
    if not candidates:
        candidates = build_local_candidates(df, QUANT_TOP_N, today)

    seen = {c["code"] for c in candidates}
    for item in watch:
        code = str(item.get("code", "")).zfill(6)
        if code not in seen:
            row = extract_row(df, code)
            s, info = score_bullish_candidate(code, item.get("name", code), row or {}, today)
            candidates.append(
                {
                    "code": code,
                    "name": item.get("name", code),
                    "source": "跟踪池",
                    "q_score": s,
                    "trend_info": info,
                }
            )
            seen.add(code)

    log(f"[盘前] 候选 {len(candidates)} 只，精选目标 {TARGET_BULLISH} 只")

    full_lines = [
        f"# 今日完整分析 {today}",
        "",
        f"生成：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间",
        "",
        DISCLAIMER,
        "",
        "---",
        "",
    ]

    all_items, bullish_list = [], []
    llm_limit = min(len(candidates), max(TARGET_BULLISH, 16))

    for i, item in enumerate(candidates, 1):
        code, name, source = item["code"], item["name"], item["source"]
        q_score = item.get("q_score", 0.0)
        trend_info = item.get("trend_info", "")
        data = extract_row(df, code) if df is not None else None

        if not data:
            data = {"代码": code, "名称": name, "最新价": 0, "涨跌幅": 0, "成交额": 0}
            analysis = (
                f"【今日判断】中性\n【是否可买】观望\n【建议仓位】0%\n【信心】低\n"
                f"【核心理由】{trend_info}（得分 {q_score}）。\n"
                f"【主要风险】缺少最新行情快照，注意开盘波动。"
            )
            llm_used = False
        elif LLM_API_KEY and i <= llm_limit:
            analysis = analyze_one(data, q_score, trend_info)
            llm_used = "【分析失败】" not in analysis
            if not llm_used:
                analysis = (
                    f"【今日判断】看涨\n【是否可买】可考虑\n【建议仓位】3%\n【信心】中\n"
                    f"【核心理由】{trend_info}，综合得分 {q_score}。\n"
                    f"【主要风险】短线波动风险，严格控制仓位。"
                )
            time.sleep(0.2)
        else:
            analysis = (
                f"【今日判断】看涨\n【是否可买】可考虑\n【建议仓位】3%\n【信心】中\n"
                f"【核心理由】{trend_info}，综合得分 {q_score}。\n"
                f"【主要风险】短线波动风险，注意大盘情绪与量能。"
            )
            llm_used = False

        fields = parse_fields(analysis)
        full_lines.append(
            f"## {data['名称']}（{data['代码']}）\n\n"
            f"- 来源：{source} 得分：{q_score} 特征：{trend_info}\n"
            f"- 参考价：{data['最新价']} 前日涨跌幅：{data['涨跌幅']}%\n\n"
            f"{analysis}\n\n---\n"
        )

        rec = {
            "code": data["代码"],
            "name": data["名称"],
            "source": source,
            "q_score": q_score,
            "trend_info": trend_info,
            "price": data["最新价"],
            "change_pct": data["涨跌幅"],
            "judgment": fields["judgment"],
            "buyable": fields["buyable"],
            "position": fields["position"],
            "confidence": fields["confidence"],
            "analysis": analysis,
            "llm": llm_used,
        }
        all_items.append(rec)
        if fields["judgment"] == "看涨" and fields["buyable"] != "不建议" and rec["price"] > 0:
            bullish_list.append(rec)

    bullish_list.sort(
        key=lambda x: (
            1 if x["buyable"] == "可考虑" else 0,
            conf_score(x["confidence"]),
            x.get("q_score", 0),
        ),
        reverse=True,
    )
    bullish_pool = bullish_list[:TARGET_BULLISH]
    if len(bullish_pool) < TARGET_BULLISH:
        already = {x["code"] for x in bullish_pool}
        for rec in sorted([x for x in all_items if x.get("price", 0) > 0], key=lambda x: x.get("q_score", 0), reverse=True):
            if rec["code"] not in already:
                bullish_pool.append(rec)
                already.add(rec["code"])
            if len(bullish_pool) >= TARGET_BULLISH:
                break

    llm_selected = sum(1 for x in bullish_pool if x.get("llm"))

    today_lines = [
        f"# 今日上涨推荐股 {today}",
        "",
        f"共 {len(bullish_pool)} 只（目标 {TARGET_BULLISH}）",
        f"生成：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间 · 盘前",
        f"模型：{ACTIVE_MODEL or '顺势承接量化'}",
        "",
        DISCLAIMER,
        "",
        "| 序号 | 代码 | 名称 | 来源 | 参考价 | 仓位 | 信心 | 得分 |",
        "|------|------|------|------|--------|------|------|------|",
    ]
    for idx, b in enumerate(bullish_pool, 1):
        today_lines.append(
            f"| {idx} | {b['code']} | {b['name']} | {b['source']} | {b['price']} | "
            f"{b['position']} | {b['confidence']} | {b.get('q_score', 0)} |"
        )
    today_lines.append("")
    for b in bullish_pool:
        today_lines.append(f"## {b['name']}（{b['code']}）\n\n来源：{b['source']}\n\n{b['analysis']}\n\n---\n")

    updated_str = now_bj().strftime("%Y-%m-%d %H:%M:%S")
    today_meta = {
        "date": today,
        "updated_at": updated_str,
        "mode": "premarket",
        "count": len(bullish_pool),
        "llm_ok": LLM_OK,
        "llm_fail": LLM_FAIL,
        "llm_selected": llm_selected,
        "model": ACTIVE_MODEL or "顺势承接量化",
        "items": bullish_pool,
    }
    full_meta = {
        "date": today,
        "updated_at": updated_str,
        "items": all_items,
        "llm_ok": LLM_OK,
        "llm_fail": LLM_FAIL,
    }
    save_prediction_bundle(today, "\n".join(today_lines), today_meta, "\n".join(full_lines), full_meta)
    log(f"[盘前] 已生成 {len(bullish_pool)} 只推荐 → latest + archive/{today.replace('-', '/')}")


def run_review():
    ensure_dirs()
    today = now_bj().strftime("%Y-%m-%d")
    path = PRED_LATEST / "today.json"
    if not path.exists():
        legacy = STOCK_DIR / "predictions" / f"{today}-today.json"
        path = legacy if legacy.exists() else STOCK_DIR / "predictions" / f"{today}-bullish.json"
    if not path.exists():
        log("无今日推荐池，跳过复盘")
        return

    pred_meta = json.loads(path.read_text(encoding="utf-8"))
    pred_date = pred_meta.get("date", today)
    items = pred_meta.get("items", [])
    if not items:
        log("推荐池为空")
        return

    log(f"[复盘] {today}（对应推荐池 {pred_date}）共 {len(items)} 只")
    df = get_spot_df(prefer_local=False, save_after_fetch=True)
    correct = total_valid = 0
    details, fails, review_items = [], [], []

    for item in items:
        code, name = item["code"], item["name"]
        old_price = item.get("price", 0)
        data = extract_row(df, code)
        if not data:
            details.append(f"- {name}（{code}）：无收盘数据")
            review_items.append(
                {
                    "code": code,
                    "name": name,
                    "ref_price": old_price,
                    "close_price": None,
                    "change_pct": None,
                    "actual": "无数据",
                    "hit": False,
                }
            )
            continue

        change = data["涨跌幅"]
        actual = "上涨" if change > 0 else ("下跌" if change < 0 else "平盘")
        hit = change > 0
        total_valid += 1
        if hit:
            correct += 1
            details.append(f"- ✓ {name}（{code}）：看涨 → {actual} {change}%")
        else:
            details.append(f"- ✗ {name}（{code}）：看涨 → {actual} {change}%")
            if LLM_API_KEY and ACTIVE_MODEL:
                fails.append(
                    f"## {name}（{code}）\n\n实际：{actual} {change}%\n\n"
                    + call_llm(
                        f"失败复盘：{name}({code}) 盘前看涨 参考价{old_price} 今日{change}% 现价{data['最新价']}。"
                        "输出：【失败类型】…\n【可能原因】2句\n【以后注意】1句",
                        temperature=0.4,
                        max_tokens=250,
                    )
                    + "\n\n---\n"
                )
                time.sleep(0.25)

        review_items.append(
            {
                "code": code,
                "name": name,
                "ref_price": old_price,
                "close_price": data["最新价"],
                "change_pct": change,
                "actual": actual,
                "hit": hit,
            }
        )

    winrate = (correct / total_valid * 100) if total_valid else 0.0
    updated_str = now_bj().strftime("%Y-%m-%d %H:%M:%S")
    report = [
        f"# 今日推荐复盘 {today}",
        "",
        f"时间：{updated_str} 北京时间",
        f"推荐池日期：{pred_date}",
        f"样本：{total_valid} 正确：{correct} 胜率：{winrate:.1f}%",
        "",
        DISCLAIMER,
        "",
        "## 明细",
        "",
    ] + details

    text = "\n".join(report)
    write_text(VERI_LATEST, text)
    write_text(archive_dir(VERI_ARCHIVE) / "review.md", text)

    review_meta = {
        "date": today,
        "pred_date": pred_date,
        "updated_at": updated_str,
        "total": total_valid,
        "correct": correct,
        "winrate": round(winrate, 1),
        "items": review_items,
    }
    write_json(VERI_LATEST_JSON, review_meta)
    write_json(archive_dir(VERI_ARCHIVE) / "review.json", review_meta)

    valid_fails = [f for f in fails if "【分析失败】" not in f]
    if valid_fails:
        learn = f"# 失败学习 {today}\n\n{DISCLAIMER}\n\n" + "\n".join(valid_fails)
    else:
        reason = "今日有效样本全部上涨，无失败案例" if total_valid > 0 else "今日无有效收盘样本"
        learn = (
            f"# 复盘学习 {today}\n\n"
            f"时间：{updated_str} 北京时间\n\n"
            f"说明：{reason}（有效样本 {total_valid}，正确 {correct}，胜率 {winrate:.1f}%）。\n"
        )
    write_text(LEARN_LATEST, learn)
    write_text(archive_dir(LEARN_ARCHIVE) / "learning.md", learn)

    line = f"| {today} | {correct} | {total_valid} | {winrate:.1f}% |"
    if not WINRATE_FILE.exists():
        write_text(
            WINRATE_FILE,
            "# 胜率（盘前→当日复盘）\n\n| 日期 | 正确 | 有效样本 | 胜率 |\n|------|------|----------|------|\n" + line + "\n",
        )
    else:
        with open(WINRATE_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    log(f"[复盘] 胜率 {winrate:.1f}% → verifications/latest.md + latest.json")


def main():
    log("=" * 50)
    log("盘后落盘行情 + 盘前直读选股 + 当日复盘归档")
    log("=" * 50)
    ensure_dirs()

    mode = os.getenv("JOB_MODE", "").strip().lower()
    if mode not in ("premarket", "review"):
        mode = "review" if now_bj().hour >= 15 else "premarket"

    log(f"模式={mode} 时间={now_bj().strftime('%Y-%m-%d %H:%M:%S')}")
    if mode == "review":
        run_review()
    else:
        run_premarket()
    log("完成")


if __name__ == "__main__":
    main()

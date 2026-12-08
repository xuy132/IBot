#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
盘前预测今日 + 当日复盘（多策略组合打分 + 行业分散版）
"""

import os
import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import akshare as ak
from openai import OpenAI

BASE_DIR = Path(__file__).resolve().parent
STOCK_DIR = BASE_DIR / "stock"
POOL_FILE = STOCK_DIR / "pool.json"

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
INDUSTRY_CACHE_FILE = STOCK_DIR / "industry_map.json"

LLM_API_KEY = (os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY") or "").strip()
LLM_BASE_URL = (os.getenv("LLM_BASE_URL") or "https://api.groq.com/openai/v1").strip()
RAW_MODELS = (
    os.getenv("LLM_MODEL")
    or os.getenv("GROQ_MODEL")
    or "llama-3.1-8b-instant,llama-3.3-70b-versatile"
)
MODEL_CANDIDATES = [m.strip() for m in RAW_MODELS.split(",") if m.strip()]

TARGET_BULLISH = int(os.getenv("TARGET_BULLISH", "25"))
QUANT_TOP_N = int(os.getenv("QUANT_TOP_N", "70"))
HIST_SCORE_TOP_N = int(os.getenv("HIST_SCORE_TOP_N", "50"))
MAX_PER_SECTOR = int(os.getenv("MAX_PER_SECTOR", "3"))
MIN_AMOUNT = float(os.getenv("MIN_AMOUNT", "5e7"))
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
    for d in [PRED_LATEST, PRED_ARCHIVE, VERI_ARCHIVE, LEARN_ARCHIVE, STATS_DIR, HIST_CACHE_DIR]:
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


def get_spot_df():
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
                    try:
                        df.to_parquet(SPOT_CACHE)
                    except Exception as e:
                        log(f"写缓存失败（忽略）: {e}")
                    return df
            except Exception as e:
                err = str(e)
                errors.append(f"{name}-{attempt + 1}: {err}")
                log(f"{name}失败: {err}")
                time.sleep(20 if ("限流" in err or "断开" in err) else 3 + attempt * 2)

    if SPOT_CACHE.exists():
        try:
            df = pd.read_parquet(SPOT_CACHE)
            log(f"使用缓存行情 {len(df)} 条")
            return df
        except Exception as e:
            errors.append(f"缓存: {e}")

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


def infer_sector(code: str, name: str, sector_map: dict) -> str:
    c = str(code).zfill(6)
    if c in sector_map and sector_map[c]:
        return str(sector_map[c])
    n = str(name)
    keywords = [
        ("银行", ["银行"]),
        ("券商/多元金融", ["证券", "期货", "信托", "金控"]),
        ("医药/医疗", ["药", "医疗", "生物", "制药", "医院"]),
        ("半导体/芯片", ["微", "芯", "半导体", "集成", "电子"]),
        ("AI/算力/软件", ["软件", "信息", "科技", "数据", "云", "智"]),
        ("新能源/电网", ["电", "能", "光", "风", "锂", "电池", "储能"]),
        ("汽车/零部件", ["汽", "车", "动力", "零部件"]),
        ("白酒/食品饮料", ["酒", "食品", "饮料", "味业", "乳", "茶"]),
        ("机械/制造/军工", ["机械", "装备", "制造", "重工", "航", "军"]),
        ("化工/材料", ["化工", "新材", "材料", "石化", "塑", "玻"]),
        ("交运/基建/地产", ["交运", "物流", "建", "路桥", "港", "地产"]),
    ]
    for sec, kws in keywords:
        if any(k in n for k in kws):
            return sec
    if c.startswith("600") or c.startswith("601") or c.startswith("603"):
        return "沪市主板"
    if c.startswith("000") or c.startswith("001") or c.startswith("002"):
        return "深市主板"
    if c.startswith("300") or c.startswith("301"):
        return "创业板"
    return "其他"


def load_sector_map() -> dict:
    if INDUSTRY_CACHE_FILE.exists():
        try:
            data = json.loads(INDUSTRY_CACHE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def evaluate_multi_strategy(code: str, name: str, row, today_str: str) -> dict:
    """
    多策略组合打分：
    1. 趋势顺势策略（均线排列 + 20日位置）
    2. 温和放量突破策略（前日涨幅甜点区 + 量能温和放大）
    3. 低位回踩企稳策略（阶段回撤适中 + 估值合理）
    输出综合得分 q_score、主策略名称 strategy_tag 与摘要 trend_info。
    """
    def f(key, default=0.0):
        try:
            v = row.get(key, default)
            return float(v) if v is not None and v == v else default
        except Exception:
            return default

    chg = f("涨跌幅")
    amount = f("成交额")
    price = f("最新价")
    pe = f("市盈率-动态", 999)
    pb = f("市净率", 999)

    # 基础流动性与估值分（0~30分）
    base = 12.0
    amt_yi = amount / 1e8
    if amt_yi >= 1.5:
        base += min(12.0, 6.0 + (amt_yi ** 0.3) * 2.5)
    elif amt_yi >= 0.5:
        base += 4.0 + (amt_yi - 0.5) * 4.0
    else:
        base -= 10.0

    if 0 < pe <= 30:
        base += 4.0
    elif pe > 150 or pe < 0:
        base -= 4.0
    if 0 < pb <= 4.0:
        base += 2.0

    if chg > 9.5:
        base -= 12.0
    elif chg < -3.5:
        base -= 14.0

    # 拉取近 30 个交易日历史日线
    closes = []
    volumes = []
    cache_file = HIST_CACHE_DIR / f"{code}_{today_str}.json"
    if cache_file.exists():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            closes = cached.get("closes", [])
            volumes = cached.get("volumes", [])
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
                    vol_col = "volume" if "volume" in df_h.columns else ("amount" if "amount" in df_h.columns else None)
                    if vol_col:
                        volumes = [float(x) for x in df_h[vol_col].tail(20).tolist() if x is not None and x == x]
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
                        v_col = "成交量" if "成交量" in df_h.columns else "volume"
                        closes = [float(x) for x in df_h[c_col].tail(25).tolist() if x is not None and x == x]
                        if v_col in df_h.columns:
                            volumes = [float(x) for x in df_h[v_col].tail(20).tolist() if x is not None and x == x]
            except Exception:
                pass

        if len(closes) >= 20:
            try:
                cache_file.write_text(
                    json.dumps({"closes": closes, "volumes": volumes}, ensure_ascii=False),
                    encoding="utf-8",
                )
            except Exception:
                pass

    trend_score = 0.0
    breakout_score = 0.0
    pullback_score = 0.0
    notes = []

    if len(closes) >= 20:
        last_c = closes[-1]
        ma5 = sum(closes[-5:]) / 5.0
        ma10 = sum(closes[-10:]) / 10.0
        ma20 = sum(closes[-20:]) / 20.0
        high_20d = max(closes[-20:])
        dd_20d = ((last_c - high_20d) / high_20d * 100.0) if high_20d > 0 else 0.0
        base_5d = closes[-6] if len(closes) >= 6 and closes[-6] > 0 else closes[0]
        chg_5d = ((last_c - base_5d) / base_5d * 100.0) if base_5d > 0 else 0.0

        v_ratio = 1.0
        if len(volumes) >= 15:
            v_recent = sum(volumes[-5:]) / 5.0
            v_prior = sum(volumes[-15:-5]) / 10.0
            if v_prior > 0:
                v_ratio = v_recent / v_prior

        # 策略1：趋势顺势
        if last_c >= ma5 > ma10 > ma20:
            trend_score += 18.0
            notes.append("均线多头")
        elif last_c >= ma10 and ma5 >= ma20:
            trend_score += 11.0
            notes.append("趋势偏多")
        elif last_c < ma20 * 0.95:
            trend_score -= 8.0
            notes.append("均线偏弱")

        if 2.0 <= chg_5d <= 12.0:
            trend_score += 8.0
        elif chg_5d > 22.0:
            trend_score -= 8.0

        # 策略2：温和放量突破/承接
        if 1.5 <= chg <= 6.5 and 1.1 <= v_ratio <= 2.3:
            breakout_score += 20.0
            notes.append(f"温和放量{v_ratio:.1f}x")
        elif 0.5 <= chg <= 7.5 and v_ratio >= 1.0:
            breakout_score += 12.0
            notes.append(f"量能{v_ratio:.1f}x")
        if -5.0 <= dd_20d <= 0.0 and chg > 0:
            breakout_score += 6.0

        # 策略3：低位/中期回踩企稳
        if -9.0 <= dd_20d <= -2.5 and last_c >= ma10 * 0.98 and -2.5 <= chg <= 2.5:
            pullback_score += 18.0
            notes.append(f"回踩企稳({dd_20d:.1f}%)")
        elif -14.0 <= dd_20d < -9.0 and -1.5 <= chg <= 3.0:
            pullback_score += 10.0
            notes.append(f"超跌反弹({dd_20d:.1f}%)")
    else:
        # 无历史K线时的快照兜底分
        if 1.5 <= chg <= 6.0:
            breakout_score += 14.0
            notes.append(f"前日+{chg:.1f}%")
        elif -1.5 <= chg < 1.5:
            pullback_score += 9.0
            notes.append(f"前日{chg:+.1f}%")

    strategy_scores = {
        "趋势顺势": trend_score,
        "温和放量": breakout_score,
        "回踩企稳": pullback_score,
    }
    best_strategy = max(strategy_scores, key=strategy_scores.get)
    best_sub_score = strategy_scores[best_strategy]
    if best_sub_score <= 0:
        best_strategy = "均衡量化"

    total_score = round(base + best_sub_score + 0.25 * (trend_score + breakout_score + pullback_score), 2)
    trend_info = f"{best_strategy}" + (f"（{' / '.join(notes)}）" if notes else "")
    return {
        "q_score": total_score,
        "strategy_tag": best_strategy,
        "trend_info": trend_info,
    }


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


def call_llm(prompt: str, temperature=0.3, max_tokens=450) -> str:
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
                {"role": "system", "content": "你是谨慎的A股短线研究助手，按给定结构输出精炼分析。"},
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
    prompt = f"""盘前研究：评估该股「今日」相对表现。
股票：{data['名称']}（{data['代码']}）
参考价：{data['最新价']}  前日涨跌幅：{data['涨跌幅']}%  成交额：{data.get('成交额', 0):.0f}
综合策略得分：{q_score}  策略特征：{trend_info}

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


def build_quant_candidates(df, top_n=QUANT_TOP_N, today_str: str = "", sector_map: dict | None = None):
    if df is None or len(df) == 0:
        return []
    sector_map = sector_map or {}
    sub = df.copy()
    sub = sub[~sub["名称"].astype(str).str.contains(r"ST|退|N|\*ST", case=False, na=False)]
    sub = sub[sub["最新价"] > 1.5]
    if "成交额" in sub.columns:
        sub = sub[sub["成交额"] >= MIN_AMOUNT]

    # 先按流动性与涨跌幅做粗排，挑出前 HIST_SCORE_TOP_N 做多策略历史日线评分
    def quick_rank(r):
        chg = float(r.get("涨跌幅", 0) or 0)
        amt = float(r.get("成交额", 0) or 0)
        penalty = -20 if chg > 9.5 or chg < -4 else 0
        return amt / 1e8 + (15 if 1.0 <= chg <= 6.5 else 0) + penalty

    sub["_quick"] = sub.apply(quick_rank, axis=1)
    sub = sub.sort_values("_quick", ascending=False).head(max(top_n, HIST_SCORE_TOP_N))

    scored = []
    for idx, (_, r) in enumerate(sub.iterrows()):
        code = str(r["代码"]).zfill(6)
        name = str(r.get("名称", ""))
        sector = infer_sector(code, name, sector_map)
        if idx < HIST_SCORE_TOP_N:
            ev = evaluate_multi_strategy(code, name, r, today_str)
            time.sleep(0.06)
        else:
            ev = {
                "q_score": round(float(r["_quick"]), 2),
                "strategy_tag": "均衡量化",
                "trend_info": "均衡量化（流动性与涨跌幅筛选）",
            }
        scored.append(
            {
                "code": code,
                "name": name,
                "sector": sector,
                "source": f"{ev['strategy_tag']}策略",
                "q_score": ev["q_score"],
                "trend_info": ev["trend_info"],
            }
        )

    scored.sort(key=lambda x: x["q_score"], reverse=True)
    return scored[:top_n]


def select_with_sector_cap(items: list[dict], limit: int, max_per_sector: int = MAX_PER_SECTOR) -> list[dict]:
    """按综合分排序并施加行业分散上限，满额后再放宽上限补齐"""
    picked = []
    used = set()
    sec_count = {}

    for item in items:
        c = item["code"]
        sec = item.get("sector", "其他")
        if c in used:
            continue
        if sec_count.get(sec, 0) < max_per_sector:
            picked.append(item)
            used.add(c)
            sec_count[sec] = sec_count.get(sec, 0) + 1
            if len(picked) >= limit:
                return picked

    for item in items:
        c = item["code"]
        if c not in used and item.get("price", 1) > 0:
            picked.append(item)
            used.add(c)
            if len(picked) >= limit:
                break

    return picked


def run_premarket():
    global LLM_OK, LLM_FAIL, LLM_FIRST_ERROR
    LLM_OK = LLM_FAIL = 0
    LLM_FIRST_ERROR = ""
    ensure_dirs()

    watch = load_watch_pool()
    sector_map = load_sector_map()
    df = get_spot_df()
    today = now_bj().strftime("%Y-%m-%d")

    candidates = build_quant_candidates(df, QUANT_TOP_N, today, sector_map)
    seen = {c["code"] for c in candidates}
    for item in watch:
        code = str(item.get("code", "")).zfill(6)
        if code not in seen:
            row = extract_row(df, code)
            ev = evaluate_multi_strategy(code, item.get("name", code), row or {}, today)
            candidates.append(
                {
                    "code": code,
                    "name": item.get("name", code),
                    "sector": infer_sector(code, item.get("name", code), sector_map),
                    "source": f"跟踪池·{ev['strategy_tag']}",
                    "q_score": ev["q_score"],
                    "trend_info": ev["trend_info"],
                }
            )
            seen.add(code)

    log(f"[盘前] 候选 {len(candidates)} 只，目标精选 {TARGET_BULLISH} 只（单行业上限 {MAX_PER_SECTOR} 只）")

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
    llm_limit = min(len(candidates), max(TARGET_BULLISH, 25))

    for i, item in enumerate(candidates, 1):
        code, name, source = item["code"], item["name"], item["source"]
        q_score = item.get("q_score", 0.0)
        trend_info = item.get("trend_info", "")
        data = extract_row(df, code) if df is not None else None

        if not data:
            data = {"代码": code, "名称": name, "最新价": 0, "涨跌幅": 0, "成交额": 0}
            analysis = (
                f"【今日判断】中性\n【是否可买】观望\n【建议仓位】0%\n【信心】低\n"
                f"【核心理由】{trend_info}，综合分 {q_score}。\n"
                f"【主要风险】缺少最新行情快照，注意开盘波动。"
            )
            llm_used = False
        elif LLM_API_KEY and i <= llm_limit:
            analysis = analyze_one(data, q_score, trend_info)
            llm_used = "【分析失败】" not in analysis
            if not llm_used:
                analysis = (
                    f"【今日判断】看涨\n【是否可买】可考虑\n【建议仓位】3%\n【信心】中\n"
                    f"【核心理由】命中 {trend_info}，多策略综合得分 {q_score}。\n"
                    f"【主要风险】短线波动风险，注意大盘情绪与量能配合。"
                )
            time.sleep(0.25)
        else:
            analysis = (
                f"【今日判断】看涨\n【是否可买】可考虑\n【建议仓位】3%\n【信心】中\n"
                f"【核心理由】命中 {trend_info}，多策略综合得分 {q_score}。\n"
                f"【主要风险】短线波动风险，注意大盘情绪与量能配合。"
            )
            llm_used = False

        fields = parse_fields(analysis)
        full_lines.append(
            f"## {data['名称']}（{data['代码']}）\n\n"
            f"- 来源：{source} 行业：{item.get('sector', '其他')} 得分：{q_score}\n"
            f"- 参考价：{data['最新价']} 前日涨跌幅：{data['涨跌幅']}%\n\n"
            f"{analysis}\n\n---\n"
        )

        rec = {
            "code": data["代码"],
            "name": data["名称"],
            "sector": item.get("sector", "其他"),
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
    bullish_pool = select_with_sector_cap(bullish_list, TARGET_BULLISH, MAX_PER_SECTOR)
    if len(bullish_pool) < TARGET_BULLISH:
        fallback_sorted = sorted(
            [x for x in all_items if x.get("price", 0) > 0],
            key=lambda x: x.get("q_score", 0),
            reverse=True,
        )
        bullish_pool = select_with_sector_cap(bullish_pool + fallback_sorted, TARGET_BULLISH, MAX_PER_SECTOR)

    llm_selected = sum(1 for x in bullish_pool if x.get("llm"))

    today_lines = [
        f"# 今日上涨推荐股 {today}",
        "",
        f"共 {len(bullish_pool)} 只（目标 {TARGET_BULLISH}，单行业上限 {MAX_PER_SECTOR} 只）",
        f"生成：{now_bj().strftime('%Y-%m-%d %H:%M:%S')} 北京时间 · 盘前",
        f"多策略组合 + 行业分散 · 模型：{ACTIVE_MODEL or '多策略量化'}",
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
        "model": ACTIVE_MODEL or "多策略量化",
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
    log(f"[盘前] 已生成 {len(bullish_pool)} 只多策略推荐 → latest + archive/{today.replace('-', '/')}")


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
    df = get_spot_df()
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
    log("多策略组合选股 + 行业分散 + 当日复盘归档")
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

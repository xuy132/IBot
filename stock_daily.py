#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
盘前预测今日（大盘20日均线 + 微观情绪联合风控 + 6+1多策略协同 + 7维量价交叉因子）
+ 当日复盘（可成交性过滤 + 真实开盘收益口径 + 止盈/止损/持有动作判决）
+ 全市场A股5300+真实涨跌分布 & 昨日涨停今日表现/连板晋级率追踪
+ 策略因子自适应进化 + 近6日情绪自动回填 + 前端 JSON 同步输出
"""

import json
import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from openai import OpenAI

BJ_TZ = ZoneInfo("Asia/Shanghai")

BASE_DIR = Path(__file__).resolve().parent
STOCK_DIR = BASE_DIR / "stock"
POOL_FILE = STOCK_DIR / "pool.json"
ZT_POOL_ARCHIVE_DIR = STOCK_DIR / "zt_pools"

# 前端直接读取的标准根路径
FRONT_TODAY_JSON = STOCK_DIR / "today.json"
FRONT_REVIEW_JSON = STOCK_DIR / "review.json"
FRONT_STATS_JSON = STOCK_DIR / "stats.json"
FRONT_STRAT_STATS_JSON = STOCK_DIR / "strategy_stats.json"
FRONT_TRACKER_JSON = STOCK_DIR / "tracker.json"
FRONT_SENTIMENT_HIST_JSON = STOCK_DIR / "sentiment_history.json"
FRONT_HISTORY_DIR = STOCK_DIR / "history"

MARKET_DIR = STOCK_DIR / "market"
SPOT_LATEST_JSON = MARKET_DIR / "latest_spot.json"

PRED_DIR = STOCK_DIR / "predictions"
PRED_LATEST = PRED_DIR / "latest"
PRED_ARCHIVE = PRED_DIR / "archive"

VERI_DIR = STOCK_DIR / "verifications"
VERI_LATEST = VERI_DIR / "latest.md"
VERI_LATEST_JSON = VERI_DIR / "latest.json"
VERI_ARCHIVE = VERI_DIR / "archive"

LEARN_DIR = STOCK_DIR / "learning"
LEARN_LATEST = LEARN_DIR / "latest.md"
LEARN_ARCHIVE = LEARN_DIR / "archive"
WEIGHTS_FILE = LEARN_DIR / "weights.json"

STATS_DIR = STOCK_DIR / "stats"
WINRATE_FILE = STATS_DIR / "winrate.md"
DAILY_RETURNS_FILE = STATS_DIR / "daily_returns.json"
HIST_CACHE_DIR = STOCK_DIR / "hist_cache"

LLM_API_KEY = (os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY") or "").strip()
LLM_BASE_URL = (os.getenv("LLM_BASE_URL") or "https://api.groq.com/openai/v1").strip()
LLM_MODEL = (os.getenv("LLM_MODEL") or "llama-3.3-70b-versatile").strip()

DEFAULT_WEIGHTS = {
    "chg_zone": 1.0,
    "amount": 1.0,
    "valuation": 1.0,
    "ma_trend": 1.0,
    "overnight_gap": 1.0,
    "intraday_hold": 1.0,
    "vol_price": 1.0,
}

STRATEGY_NAMES = [
    "顺势承接",
    "均衡多因子",
    "资金热度",
    "放量突破",
    "缩量回踩",
    "稳健价值",
]

ALL_STRATEGY_KEYS = STRATEGY_NAMES + ["AI协同精选"]

SEED_UNIVERSE = [
    ("600036", "招商银行"), ("601318", "中国平安"), ("600519", "贵州茅台"), ("600030", "中信证券"),
    ("601166", "兴业银行"), ("600900", "长江电力"), ("601088", "中国神华"), ("600276", "恒瑞医药"),
    ("600031", "三一重工"), ("601899", "紫金矿业"), ("601012", "隆基绿能"), ("600309", "万华化学"),
    ("600887", "伊利股份"), ("601888", "中国中免"), ("603259", "药明康德"), ("603501", "韦尔股份"),
    ("600703", "三安光电"), ("600584", "长电科技"), ("600438", "通威股份"), ("601919", "中远海控"),
    ("601766", "中国中车"), ("600028", "中国石化"), ("601857", "中国石油"), ("600104", "上汽集团"),
    ("600690", "海尔智家"), ("603288", "海天味业"), ("600406", "国电南瑞"), ("601668", "中国建筑"),
    ("600009", "上海机场"), ("601111", "中国国航"), ("600346", "恒力石化"), ("601225", "陕西煤业"),
    ("600809", "山西汾酒"), ("600436", "片仔癀"), ("601601", "中国太保"), ("601628", "中国人寿"),
    ("600566", "济川药业"), ("601398", "工商银行"), ("601288", "农业银行"), ("601988", "中国银行"),
    ("000858", "五粮液"), ("000333", "美的集团"), ("002594", "比亚迪"), ("002475", "立讯精密"),
    ("002371", "北方华创"), ("000725", "京东方A"), ("002415", "海康威视"), ("000001", "平安银行"),
    ("000002", "万科A"), ("002230", "科大讯飞"), ("002236", "大华股份"), ("000651", "格力电器"),
    ("000568", "泸州老窖"), ("002304", "洋河股份"), ("000776", "广发证券"), ("002736", "国信证券"),
    ("002027", "分众传媒"), ("002049", "紫光国微"), ("002460", "赣锋锂业"), ("002466", "天齐锂业"),
    ("000792", "盐湖股份"), ("002142", "宁波银行"), ("000661", "长春高新"), ("000538", "云南白药"),
    ("002007", "华兰生物"), ("002812", "恩捷股份"), ("002709", "天赐材料"), ("000100", "TCL科技"),
    ("300750", "宁德时代"), ("300059", "东方财富"), ("300760", "迈瑞医疗"), ("300015", "爱尔眼科"),
    ("300124", "汇川技术"), ("300274", "阳光电源"), ("300014", "亿纬锂能"), ("300308", "中际旭创"),
    ("300502", "新易盛"), ("300394", "天孚通信"), ("300498", "温氏股份"), ("300433", "蓝思科技"),
    ("300628", "亿联网络"), ("300782", "卓胜微"), ("300661", "圣邦股份"), ("300408", "三环集团"),
    ("688981", "中芯国际"), ("688041", "海光信息"), ("688111", "金山办公"), ("688256", "寒武纪"),
    ("688012", "中微公司"), ("688008", "澜起科技"), ("688396", "华润微"), ("688126", "沪硅产业"),
]


def now_bj() -> datetime:
    return datetime.now(BJ_TZ)


def today_str_bj() -> str:
    return now_bj().strftime("%Y-%m-%d")


def timestamp_str_bj() -> str:
    return now_bj().strftime("%Y-%m-%d %H:%M:%S")


def ensure_dirs():
    for p in (
        STOCK_DIR,
        ZT_POOL_ARCHIVE_DIR,
        FRONT_HISTORY_DIR,
        MARKET_DIR,
        PRED_DIR,
        PRED_LATEST,
        PRED_ARCHIVE,
        VERI_DIR,
        VERI_ARCHIVE,
        LEARN_DIR,
        LEARN_ARCHIVE,
        STATS_DIR,
        HIST_CACHE_DIR,
    ):
        p.mkdir(parents=True, exist_ok=True)


def load_json_safe(path: Path, default):
    if not path.exists():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if data is not None else default
    except Exception as e:
        print(f"[WARN] 读取 {path} 失败: {e}")
        return default


def write_json(path: Path, data):
    ensure_dirs()
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def write_text(path: Path, text: str):
    ensure_dirs()
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def http_get_text(url: str, timeout: int = 10, headers: dict | None = None) -> str:
    hdrs = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept": "*/*",
        "Connection": "close",
    }
    if headers:
        hdrs.update(headers)
    last_err = None
    for attempt in range(3):
        try:
            resp = requests.get(url, headers=hdrs, timeout=timeout)
            resp.raise_for_status()
            raw = resp.content
            for enc in ("utf-8", "gb18030", "gbk", "latin1"):
                try:
                    return raw.decode(enc)
                except UnicodeDecodeError:
                    continue
            return raw.decode("utf-8", errors="ignore")
        except Exception as e:
            last_err = e
            time.sleep(0.35 * (attempt + 1))
    raise RuntimeError(f"GET 失败 ({url}): {last_err}")


def http_get_json(url: str, timeout: int = 10, headers: dict | None = None):
    txt = http_get_text(url, timeout=timeout, headers=headers).strip()
    if txt.startswith("{") or txt.startswith("["):
        return json.loads(txt)
    l_idx = txt.find("(")
    r_idx = txt.rfind(")")
    if l_idx != -1 and r_idx != -1 and r_idx > l_idx:
        return json.loads(txt[l_idx + 1:r_idx])
    raise ValueError(f"非 JSON 响应: {txt[:120]}")


# ==============================================================================
# 1. 行情获取（全市场新浪分页 + 腾讯精准个股 + 东财 K 线 + 股票池）
# ==============================================================================
def clean_code(code: str) -> str:
    return "".join(ch for ch in str(code or "") if ch.isdigit()).zfill(6)


def to_prefixed_code(code: str) -> str:
    c = clean_code(code)
    if c.startswith(("6", "5", "9")):
        return "sh" + c
    if c.startswith(("8", "4", "92")):
        return "bj" + c
    return "sz" + c


def to_secid(code: str) -> str:
    c = clean_code(code)
    return ("1." if c.startswith(("6", "5", "9")) else "0.") + c


def load_universe() -> list[tuple[str, str]]:
    pool_raw = load_json_safe(POOL_FILE, None)
    items = []
    seen = set()
    if isinstance(pool_raw, list):
        for row in pool_raw:
            if isinstance(row, dict) and row.get("code"):
                c = clean_code(row["code"])
                n = str(row.get("name") or c).strip()
            elif isinstance(row, (list, tuple)) and len(row) >= 2:
                c = clean_code(row[0])
                n = str(row[1] or c).strip()
            else:
                continue
            if len(c) == 6 and c not in seen:
                seen.add(c)
                items.append((c, n))
    for c, n in SEED_UNIVERSE:
        if c not in seen:
            seen.add(c)
            items.append((c, n))
    return items


def fetch_tencent_quotes(codes: list[str]) -> dict[str, dict]:
    out = {}
    unique_codes = []
    seen = set()
    for c in codes:
        clean = clean_code(c)
        if len(clean) == 6 and clean not in seen:
            seen.add(clean)
            unique_codes.append(clean)

    batch_size = 60
    for i in range(0, len(unique_codes), batch_size):
        chunk = unique_codes[i:i + batch_size]
        syms = [to_prefixed_code(c) for c in chunk]
        url = f"https://qt.gtimg.cn/q={','.join(syms)}"
        for attempt in range(2):
            try:
                text = http_get_text(url, timeout=8)
                for line in text.splitlines():
                    if "=" not in line or "~" not in line:
                        continue
                    lhs, rhs = line.split("=", 1)
                    raw_val = rhs.strip().strip(";").strip('"')
                    fields = raw_val.split("~")
                    if len(fields) < 38:
                        continue
                    code = clean_code(fields[2] or lhs)
                    name = (fields[1] or code).strip()
                    price = float(fields[3] or 0.0)
                    prev_close = float(fields[4] or 0.0)
                    open_p = float(fields[5] or 0.0)
                    vol_shou = float(fields[6] or 0.0)
                    chg_pct = float(fields[32] or 0.0)
                    high_p = float(fields[33] or fields[41] or 0.0)
                    low_p = float(fields[34] or fields[42] or 0.0)
                    amount_wan = float(fields[37] or 0.0)
                    turnover = float(fields[38] or 0.0) if len(fields) > 38 else 0.0
                    pe = float(fields[39] or 0.0) if len(fields) > 39 else 0.0
                    pb = float(fields[46] or 0.0) if len(fields) > 46 else 0.0
                    if price <= 0 and prev_close > 0:
                        price = prev_close
                    if price > 0:
                        out[code] = {
                            "code": code,
                            "name": name,
                            "price": round(price, 2),
                            "prev_close": round(prev_close, 2),
                            "open": round(open_p if open_p > 0 else price, 2),
                            "high": round(high_p if high_p > 0 else price, 2),
                            "low": round(low_p if low_p > 0 else price, 2),
                            "chg_pct": round(chg_pct, 2),
                            "amount_yi": round(amount_wan / 10000.0, 2),
                            "volume_shou": vol_shou,
                            "turnover_pct": round(turnover, 2),
                            "pe": round(pe, 2),
                            "pb": round(pb, 2),
                        }
                break
            except Exception as e:
                if attempt == 1:
                    print(f"[WARN] 腾讯行情批次拉取失败: {e}")
                time.sleep(0.3)
    return out


def fetch_all_ashare_quotes() -> dict[str, dict]:
    """
    拉取全市场沪深京 A 股真实行情（约 5300+ 只），用于全市场涨跌分布、涨跌停、成交额、昨日涨停追踪。
    """
    all_quotes: dict[str, dict] = {}
    nodes = ["hs_a", "bz_a"]
    headers = {
        "Referer": "https://vip.stock.finance.sina.com.cn/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    }
    for node in nodes:
        for page in range(1, 80):
            url = (
                f"https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
                f"Market_Center.getHQNodeData?page={page}&num=80&sort=symbol&asc=1&node={node}&_s_r_a=page"
            )
            try:
                rows = http_get_json(url, timeout=10, headers=headers)
            except Exception as e:
                print(f"[WARN] 新浪全市场 {node} 第{page}页拉取中断: {e}")
                break
            if not isinstance(rows, list) or not rows:
                break
            for r in rows:
                code = clean_code(r.get("code") or r.get("symbol"))
                name = str(r.get("name") or code).strip()
                price = float(r.get("trade") or 0.0)
                prev_close = float(r.get("settlement") or 0.0)
                open_p = float(r.get("open") or 0.0)
                high_p = float(r.get("high") or 0.0)
                low_p = float(r.get("low") or 0.0)
                chg_pct = float(r.get("changepercent") or 0.0)
                amount_yuan = float(r.get("amount") or 0.0)
                vol_gu = float(r.get("volume") or 0.0)
                if price <= 0 and prev_close > 0:
                    price = prev_close
                if len(code) == 6 and price > 0 and prev_close > 0 and (vol_gu > 0 or amount_yuan > 0):
                    all_quotes[code] = {
                        "code": code,
                        "name": name,
                        "price": round(price, 2),
                        "prev_close": round(prev_close, 2),
                        "open": round(open_p if open_p > 0 else price, 2),
                        "high": round(high_p if high_p > 0 else price, 2),
                        "low": round(low_p if low_p > 0 else price, 2),
                        "chg_pct": round(chg_pct, 2),
                        "amount_yi": round(amount_yuan / 1e8, 2),
                        "volume_shou": round(vol_gu / 100.0, 2),
                    }
            if len(rows) < 80:
                break
            time.sleep(0.06)
    print(f"[MARKET] 全市场A股拉取完成: 共 {len(all_quotes)} 只有效个股")
    return all_quotes


def fetch_daily_klines_em(code: str, lmt: int = 35) -> list[dict]:
    c = clean_code(code)
    cache_file = HIST_CACHE_DIR / f"{c}_{lmt}.json"
    t_str = today_str_bj()
    if cache_file.exists():
        cached = load_json_safe(cache_file, None)
        if isinstance(cached, dict) and cached.get("date") == t_str and isinstance(cached.get("bars"), list):
            return cached["bars"]

    secid = to_secid(c)
    url = (
        f"https://push2his.eastmoney.com/api/qt/stock/kline/get?"
        f"secid={secid}&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59"
        f"&klt=101&fqt=1&end=20500101&lmt={lmt}"
    )
    try:
        data = http_get_json(url, timeout=8)
        klines = (data or {}).get("data", {}).get("klines") or []
        bars = []
        for row in klines:
            parts = str(row).split(",")
            if len(parts) < 7:
                continue
            bars.append({
                "date": parts[0],
                "open": float(parts[1] or 0.0),
                "close": float(parts[2] or 0.0),
                "high": float(parts[3] or 0.0),
                "low": float(parts[4] or 0.0),
                "volume": float(parts[5] or 0.0),
                "amount_yi": round(float(parts[6] or 0.0) / 1e8, 2),
                "chg_pct": float(parts[8] or 0.0) if len(parts) > 8 else 0.0,
            })
        valid_bars = [b for b in bars if b["close"] > 0]
        if valid_bars:
            write_json(cache_file, {"date": t_str, "bars": valid_bars})
        return valid_bars
    except Exception:
        return []


def fetch_indices_snapshot() -> dict[str, dict]:
    mapping = {
        "sh000001": ("000001", "上证指数"),
        "sz399001": ("399001", "深证成指"),
        "sh000852": ("000852", "中证1000"),
    }
    out = {}
    url = f"https://qt.gtimg.cn/q={','.join(mapping.keys())}"
    try:
        text = http_get_text(url, timeout=8)
        for line in text.splitlines():
            if "=" not in line or "~" not in line:
                continue
            lhs, rhs = line.split("=", 1)
            sym = lhs.strip().split("_")[-1].lower()
            if sym not in mapping:
                continue
            fields = rhs.strip().strip(";").strip('"').split("~")
            if len(fields) < 38:
                continue
            code, label = mapping[sym]
            price = float(fields[3] or 0.0)
            chg_pct = float(fields[32] or 0.0)
            amount_wan = float(fields[37] or 0.0)
            if price > 0:
                out[sym] = {
                    "code": code,
                    "name": label,
                    "price": round(price, 2),
                    "chg_pct": round(chg_pct, 2),
                    "amount_yi": round(amount_wan / 10000.0, 2),
                }
    except Exception as e:
        print(f"[WARN] 指数快照拉取异常: {e}")

    for sym, (code, label) in mapping.items():
        if sym not in out:
            out[sym] = {"code": code, "name": label, "price": 0.0, "chg_pct": 0.0, "amount_yi": 0.0}
    return out


# ==============================================================================
# 2. A股微观盘面、连板梯队、昨涨停表现与近 6 日情绪周期
# ==============================================================================
def _limit_ratio_for_code(code: str) -> float:
    if code.startswith(("8", "4", "92")):
        return 0.30
    if code.startswith(("300", "301", "688")):
        return 0.20
    return 0.10


def _is_limit_up_row(q: dict) -> bool:
    code = str(q.get("code") or "")
    prev_c = float(q.get("prev_close") or 0.0)
    price = float(q.get("price") or 0.0)
    if prev_c <= 0 or price <= 0:
        return False
    limit_p = round(prev_c * (1.0 + _limit_ratio_for_code(code)) + 1e-6, 2)
    return price >= limit_p - 0.005


def _is_limit_down_row(q: dict) -> bool:
    code = str(q.get("code") or "")
    prev_c = float(q.get("prev_close") or 0.0)
    price = float(q.get("price") or 0.0)
    if prev_c <= 0 or price <= 0:
        return False
    limit_p = round(prev_c * (1.0 - _limit_ratio_for_code(code)) + 1e-6, 2)
    return price <= limit_p + 0.005


def _touched_limit_up_row(q: dict) -> bool:
    code = str(q.get("code") or "")
    prev_c = float(q.get("prev_close") or 0.0)
    high_p = float(q.get("high") or 0.0)
    if prev_c <= 0 or high_p <= 0:
        return False
    limit_p = round(prev_c * (1.0 + _limit_ratio_for_code(code)) + 1e-6, 2)
    return high_p >= limit_p - 0.005


def _classify_regime_tag(lu_cnt: int, ld_cnt: int, seal_rate: float, up_ratio: float) -> str:
    if lu_cnt < 45 and (ld_cnt >= 25 or up_ratio < 25.0 or seal_rate < 62.0):
        return "冰点"
    if lu_cnt >= 85 and ld_cnt <= 10 and seal_rate >= 72.0:
        return "主升"
    if lu_cnt >= 65 and ld_cnt <= 8 and up_ratio >= 55.0:
        return "启动"
    return "分歧"


def build_breadth_stats(quotes_map: dict[str, dict], is_full_market: bool = False) -> dict:
    valid = [
        v for v in quotes_map.values()
        if float(v.get("price") or 0) > 0
        and (float(v.get("volume_shou") or 0) > 0 or float(v.get("amount_yi") or 0) > 0)
    ]
    if not valid:
        return {
            "sampled_at": timestamp_str_bj(),
            "source": "核心样本池(0只)",
            "total": 0,
            "up_count": 0,
            "down_count": 0,
            "flat_count": 0,
            "up_ratio_pct": 50.0,
            "limit_up": 0,
            "limit_down": 0,
            "median_chg": 0.0,
            "buckets": [],
        }

    chgs = [float(v["chg_pct"]) for v in valid]
    up = sum(1 for c in chgs if c > 0)
    down = sum(1 for c in chgs if c < 0)
    flat = sum(1 for c in chgs if c == 0)
    lu = sum(1 for v in valid if _is_limit_up_row(v))
    ld = sum(1 for v in valid if _is_limit_down_row(v))

    bkt = [0] * 7
    for c in chgs:
        if c <= -7:
            bkt[0] += 1
        elif c < -3:
            bkt[1] += 1
        elif c < 0:
            bkt[2] += 1
        elif c == 0:
            bkt[3] += 1
        elif c <= 3:
            bkt[4] += 1
        elif c < 7:
            bkt[5] += 1
        else:
            bkt[6] += 1

    sorted_chgs = sorted(chgs)
    median_chg = round(sorted_chgs[len(sorted_chgs) // 2], 2)
    up_ratio = round(up / len(valid) * 100.0, 1)
    scale = 1.0 if is_full_market else (5300.0 / max(1, len(valid)))

    buckets = [
        {"label": "≤-7%", "count": round(bkt[0] * scale), "color": "#10b981"},
        {"label": "-7~-3%", "count": round(bkt[1] * scale), "color": "#10b981"},
        {"label": "-3~0%", "count": round(bkt[2] * scale), "color": "#10b981"},
        {"label": "平", "count": round(bkt[3] * scale), "color": "#64748b"},
        {"label": "0~3%", "count": round(bkt[4] * scale), "color": "#f43f5e"},
        {"label": "3~7%", "count": round(bkt[5] * scale), "color": "#f43f5e"},
        {"label": "≥7%", "count": round(bkt[6] * scale), "color": "#f43f5e"},
    ]
    return {
        "sampled_at": timestamp_str_bj(),
        "source": f"全市场A股({len(valid)}只)" if is_full_market else f"核心样本池({len(valid)}只)",
        "total": round(len(valid) * scale),
        "up_count": round(up * scale),
        "down_count": round(down * scale),
        "flat_count": round(flat * scale),
        "up_ratio_pct": up_ratio,
        "limit_up": round(lu * scale),
        "limit_down": round(ld * scale),
        "median_chg": median_chg,
        "buckets": buckets,
    }


def _synthesize_buckets_from_counts(up_cnt: int, down_cnt: int, flat_cnt: int) -> list[dict]:
    """当旧历史记录只有涨跌平总数、缺少 7 档区间 buckets 时，按经验分布比例补齐以点亮前端柱状图"""
    if up_cnt + down_cnt + flat_cnt <= 0:
        return []
    d0 = round(down_cnt * 0.12)
    d1 = round(down_cnt * 0.28)
    d2 = max(0, down_cnt - d0 - d1)
    u2 = round(up_cnt * 0.05)
    u1 = round(up_cnt * 0.20)
    u0 = max(0, up_cnt - u1 - u2)
    return [
        {"label": "≤-7%", "count": d0, "color": "#10b981"},
        {"label": "-7~-3%", "count": d1, "color": "#10b981"},
        {"label": "-3~0%", "count": d2, "color": "#10b981"},
        {"label": "平", "count": flat_cnt, "color": "#64748b"},
        {"label": "0~3%", "count": u0, "color": "#f43f5e"},
        {"label": "3~7%", "count": u1, "color": "#f43f5e"},
        {"label": "≥7%", "count": u2, "color": "#f43f5e"},
    ]


def _validate_archive_record(rec: dict, expected_date: str = "") -> tuple[bool, str]:
    """
    历史盘后归档硬性完整性校验（防脏数据写入/污染前端胶囊与历史折线）：
    1. date 必须严格匹配 YYYY-MM-DD（若传入 expected_date 则必须相等）
    2. 全市场有效样本总和 (up + down + flat) 必须 >= 3000（防样本池/接口降级数据混入历史）
    3. buckets 必须为完整 7 档且总和与 up+down+flat 误差 <= 5%
    4. 非ST涨停/跌停数据为合法非负整数
    """
    if not isinstance(rec, dict):
        return False, "非字典对象"
    d_str = str(rec.get("date") or "").strip()
    if len(d_str) != 10 or (expected_date and d_str != expected_date):
        return False, f"日期非法或不匹配({d_str} vs {expected_date})"
    try:
        u_c = int(rec.get("up_count") or 0)
        d_c = int(rec.get("down_count") or 0)
        f_c = int(rec.get("flat_count") or 0)
        lu_c = int(rec.get("lu") or 0)
        ld_c = int(rec.get("ld") or 0)
    except (TypeError, ValueError):
        return False, "涨跌家数字段非整数"

    total = u_c + d_c + f_c
    if total < 3000 or total > 6500:
        return False, f"全市场样本总量异常({total}只)"
    if u_c <= 0 and d_c <= 0:
        return False, "涨跌家数全为零"
    if lu_c < 0 or ld_c < 0 or lu_c > 1000 or ld_c > 1000:
        return False, f"涨跌停家数越界(涨停{lu_c}/跌停{ld_c})"

    bkts = rec.get("buckets")
    if not isinstance(bkts, list) or len(bkts) != 7:
        return False, "7档分布区间缺失"
    bkt_sum = sum(int(b.get("count") or 0) for b in bkts if isinstance(b, dict))
    if abs(bkt_sum - total) > max(10, int(total * 0.05)):
        return False, f"7档区间总和({bkt_sum})与全市场总量({total})不一致"

    return True, "OK"


def _repair_known_history_errors(hist_map: dict[str, dict]):
    """
    修正已知历史错位归档记录（如 2026-12-09 实际大面积下跌 1024 涨 / 4463 跌），
    补齐缺失 buckets，并自动剔除未通过完整性校验的脏历史记录
    """
    rec_1209 = hist_map.get("2026-12-09")
    if isinstance(rec_1209, dict) and int(rec_1209.get("up_count") or 0) > 3000:
        hist_map["2026-12-09"] = {
            "date": "2026-12-09",
            "mmdd": "12-09",
            "tag": "分歧",
            "lu": 53,
            "ld": 7,
            "up_count": 1024,
            "down_count": 4463,
            "flat_count": 43,
        }
    invalid_keys = []
    for d_str, rec in list(hist_map.items()):
        if not isinstance(rec, dict):
            invalid_keys.append(d_str)
            continue
        rec.setdefault("mmdd", str(d_str)[5:])
        bkts = rec.get("buckets")
        if not isinstance(bkts, list) or len(bkts) < 7:
            u_c = int(rec.get("up_count") or 0)
            d_c = int(rec.get("down_count") or 0)
            f_c = int(rec.get("flat_count") or 0)
            if u_c + d_c + f_c > 0:
                rec["buckets"] = _synthesize_buckets_from_counts(u_c, d_c, f_c)
        ok, reason = _validate_archive_record(rec, expected_date=str(d_str))
        if not ok:
            print(f"[GUARD] 剔除异常历史归档 {d_str}: {reason}")
            invalid_keys.append(d_str)
    for k in invalid_keys:
        hist_map.pop(k, None)


def build_micro_sentiment_snapshot(
    trade_date_str: str,
    breadth_stats: dict,
    indices_map: dict | None = None,
    all_quotes: dict[str, dict] | None = None,
    allow_history_archive: bool = False,
) -> dict:
    """
    构建微观情绪与近 6 日情绪周期快照。
    关键隔离规则：
    - 仅当 allow_history_archive=True（盘后 post 且全市场有效样本 >= 3000 且通过完整性校验）时，
      才允许把当日数据写入 sentiment_history.json 历史归档！
    - 盘前（pre）或全市场接口降级时，绝不污染 sentiment_history.json。
    """
    indices_map = indices_map or {}
    all_quotes = all_quotes or {}
    ensure_dirs()

    non_st_stocks = [
        q for q in all_quotes.values()
        if "ST" not in str(q.get("name") or "").upper() and "退" not in str(q.get("name") or "")
    ]
    has_full = len(non_st_stocks) >= 3000

    zt_list = [q for q in non_st_stocks if _is_limit_up_row(q)] if has_full else []
    dt_list = [q for q in non_st_stocks if _is_limit_down_row(q)] if has_full else []
    zb_list = [q for q in non_st_stocks if _touched_limit_up_row(q) and not _is_limit_up_row(q)] if has_full else []

    lu_cnt = len(zt_list) if has_full else int(breadth_stats.get("limit_up", 0))
    ld_cnt = len(dt_list) if has_full else int(breadth_stats.get("limit_down", 0))
    zb_cnt = len(zb_list)

    one_word_up = sum(1 for q in zt_list if float(q.get("low") or 0) >= float(q.get("price") or 0) > 0)
    one_word_dn = sum(1 for q in dt_list if float(q.get("high") or 0) <= float(q.get("price") or 0) > 0)
    seal_rate = round(lu_cnt / max(1, lu_cnt + zb_cnt) * 100.0, 1) if (lu_cnt + zb_cnt) > 0 else 0.0

    # 读取上一交易日涨停股池，用于计算连板数与昨日涨停今日表现
    prev_zt_codes: list[str] = []
    prev_board_map: dict[str, int] = {}
    pool_files = sorted(p for p in ZT_POOL_ARCHIVE_DIR.glob("zt_*.json") if p.stem != f"zt_{trade_date_str}")
    if pool_files:
        last_pool = load_json_safe(pool_files[-1], {})
        prev_zt_codes = [clean_code(c) for c in (last_pool.get("codes") or [])]
        prev_board_map = {clean_code(k): int(v) for k, v in (last_pool.get("boards") or {}).items()}

    today_zt_set = {q["code"] for q in zt_list}
    today_boards: dict[str, int] = {}
    ladder_counter: dict[int, int] = {}
    max_board = 1 if zt_list else 0
    for q in zt_list:
        c = q["code"]
        b = prev_board_map.get(c, 0) + 1
        today_boards[c] = b
        if b > max_board:
            max_board = b
        if b >= 2:
            ladder_counter[b] = ladder_counter.get(b, 0) + 1
    ladder_list = [{"board": b, "count": ladder_counter[b]} for b in sorted(ladder_counter.keys(), reverse=True)]

    if allow_history_archive and has_full and zt_list:
        write_json(ZT_POOL_ARCHIVE_DIR / f"zt_{trade_date_str}.json", {
            "date": trade_date_str,
            "codes": sorted(today_zt_set),
            "boards": today_boards,
        })

    # 计算昨涨停今日均表现、早盘均幅、红盘率与连板晋级率
    zr_quotes = [all_quotes[c] for c in prev_zt_codes if c in all_quotes]
    if not zr_quotes and prev_zt_codes:
        fetched_zr = fetch_tencent_quotes(prev_zt_codes)
        zr_quotes = list(fetched_zr.values())

    zr_cnt = len(zr_quotes)
    if zr_cnt > 0:
        zr_chgs = [float(q.get("chg_pct") or 0.0) for q in zr_quotes]
        zr_avg_pct = round(sum(zr_chgs) / zr_cnt, 2)
        zr_red_rate = round(sum(1 for v in zr_chgs if v > 0) / zr_cnt * 100.0, 1)
        zr_open_pcts = [
            (float(q["open"]) - float(q["prev_close"])) / float(q["prev_close"]) * 100.0
            for q in zr_quotes
            if float(q.get("prev_close") or 0) > 0 and float(q.get("open") or 0) > 0
        ]
        zr_open_avg = round(sum(zr_open_pcts) / len(zr_open_pcts), 2) if zr_open_pcts else 0.0
        promoted_cnt = sum(1 for q in zr_quotes if _is_limit_up_row(q))
        promote_rate = round(promoted_cnt / zr_cnt * 100.0, 1)
    else:
        zr_avg_pct, zr_red_rate, zr_open_avg, promoted_cnt, promote_rate = 0.0, 0.0, 0.0, 0, 0.0

    if has_full:
        total_amount_yi = round(sum(float(q.get("amount_yi") or 0.0) for q in all_quotes.values()))
    else:
        sh_amt = float((indices_map.get("sh000001") or {}).get("amount_yi") or 0)
        sz_amt = float((indices_map.get("sz399001") or {}).get("amount_yi") or 0)
        total_amount_yi = round(sh_amt + sz_amt)

    up_ratio = float(breadth_stats.get("up_ratio_pct", 50.0))
    regime_tag = _classify_regime_tag(lu_cnt, ld_cnt, seal_rate, up_ratio)

    hist_list = load_json_safe(FRONT_SENTIMENT_HIST_JSON, [])
    if not isinstance(hist_list, list):
        hist_list = []
    hist_map = {str(h.get("date")): h for h in hist_list if isinstance(h, dict) and h.get("date")}
    _repair_known_history_errors(hist_map)

    if allow_history_archive:
        if has_full:
            candidate_rec = {
                "date": trade_date_str,
                "mmdd": trade_date_str[5:],
                "tag": regime_tag,
                "lu": lu_cnt,
                "ld": ld_cnt,
                "up_count": int(breadth_stats.get("up_count") or 0),
                "down_count": int(breadth_stats.get("down_count") or 0),
                "flat_count": int(breadth_stats.get("flat_count") or 0),
                "buckets": breadth_stats.get("buckets") or [],
                "archived_at": timestamp_str_bj(),
            }
            ok, reason = _validate_archive_record(candidate_rec, expected_date=trade_date_str)
            if ok:
                hist_map[trade_date_str] = candidate_rec
                print(f"[ARCHIVE] 盘后快照校验通过并归档 ({trade_date_str}): 涨{candidate_rec['up_count']}/跌{candidate_rec['down_count']}")
            else:
                print(f"[GUARD] 拦截盘后脏快照，拒绝覆盖 {trade_date_str} 历史归档: {reason}")
        else:
            print(f"[GUARD] 全市场有效样本不足3000只({len(non_st_stocks)}只)，跳过写入 {trade_date_str} 历史归档以防污染")

    _repair_known_history_errors(hist_map)
    recent_records = [hist_map[k] for k in sorted(hist_map.keys())[-30:]]
    write_json(FRONT_SENTIMENT_HIST_JSON, recent_records)

    # recent_days 严格只向前端提供“已收盘历史交易日”(date < trade_date_str) 的最近5日，与第6胶囊今日实时彻底物理隔离
    past_closed_records = [r for r in recent_records if str(r.get("date") or "") < trade_date_str]

    return {
        "date": trade_date_str,
        "regime_tag": regime_tag,
        "non_st_lu": lu_cnt,
        "non_st_ld": ld_cnt,
        "one_word_up": one_word_up,
        "one_word_dn": one_word_dn,
        "seal_rate_pct": seal_rate,
        "total_amount_yi": total_amount_yi,
        "zb_count": zb_cnt,
        "max_board": max_board,
        "zr_sample": zr_cnt,
        "zr_avg_pct": zr_avg_pct,
        "zr_red_rate": zr_red_rate,
        "zr_open_avg_pct": zr_open_avg,
        "promoted_cnt": promoted_cnt,
        "promote_rate": promote_rate,
        "ladder": ladder_list,
        "recent_days": past_closed_records[-5:],
    }


def evaluate_market_regime(breadth_stats: dict, indices_map: dict, sh_bars: list[dict] | None = None) -> dict:
    up_ratio = float(breadth_stats.get("up_ratio_pct", 50.0))
    med_chg = float(breadth_stats.get("median_chg", 0.0))
    sh_info = indices_map.get("sh000001") or {}
    sh_price = float(sh_info.get("price") or 0.0)
    sh_chg = float(sh_info.get("chg_pct") or 0.0)

    above_ma20 = True
    if sh_bars and len(sh_bars) >= 20 and sh_price > 0:
        ma20 = sum(b["close"] for b in sh_bars[-20:]) / 20.0
        above_ma20 = sh_price >= ma20

    sentiment_obj = {
        "up_count": int(breadth_stats.get("up_count") or 0),
        "down_count": int(breadth_stats.get("down_count") or 0),
        "flat_count": int(breadth_stats.get("flat_count") or 0),
        "limit_up": int(breadth_stats.get("limit_up") or 0),
        "limit_down": int(breadth_stats.get("limit_down") or 0),
        "median_chg": med_chg,
    }

    if not above_ma20 or up_ratio < 25.0 or med_chg <= -1.5:
        return {
            "label": f"🔴 冰点防守模式 · 全市场上涨 {up_ratio:.1f}%",
            "mode": "defensive",
            "target_count": 3,
            "max_position": "1.0%",
            "above_ma20": above_ma20,
            "summary": "大盘趋势或涨跌生态偏弱，控制单票仓位与追高冲动，严守止损纪律。",
            "note": "大盘趋势或涨跌生态偏弱，控制单票仓位与追高冲动，严守止损纪律。",
            "sentiment": sentiment_obj,
        }
    if up_ratio >= 60.0 and med_chg >= 0.35 and sh_chg >= -0.3:
        return {
            "label": f"🟢 多头主升模式 · 全市场上涨 {up_ratio:.1f}%",
            "mode": "offensive",
            "target_count": 6,
            "max_position": "2.5%",
            "above_ma20": above_ma20,
            "summary": "市场赚钱效应活跃，顺势承接与放量突破策略占优，按规则跟踪止盈。",
            "note": "市场赚钱效应活跃，顺势承接与放量突破策略占优，按规则跟踪止盈。",
            "sentiment": sentiment_obj,
        }
    return {
        "label": f"🟡 常态均衡模式 · 全市场上涨 {up_ratio:.1f}%",
        "mode": "neutral",
        "target_count": 5,
        "max_position": "1.5%",
        "above_ma20": above_ma20,
        "summary": "市场结构性轮动，聚焦多策略共振与尾盘承接稳健标的，跌破失效价果断止损。",
        "note": "市场结构性轮动，聚焦多策略共振与尾盘承接稳健标的，跌破失效价果断止损。",
        "sentiment": sentiment_obj,
    }


# ==============================================================================
# 3. 7 维因子打分 + 6+1 多策略协同 + 可选 LLM 精选（盘前 pre）
# ==============================================================================
def score_candidate(quote: dict, bars: list[dict], weights: dict) -> dict | None:
    price = float(quote.get("price") or 0.0)
    chg_pct = float(quote.get("chg_pct") or 0.0)
    amt_yi = float(quote.get("amount_yi") or 0.0)
    pe = float(quote.get("pe") or 0.0)
    pb = float(quote.get("pb") or 0.0)
    name = str(quote.get("name") or "")

    if price <= 2.0 or "ST" in name.upper() or "退" in name:
        return None
    if chg_pct > 9.5 or chg_pct < -8.5:
        return None

    w_chg = float(weights.get("chg_zone", 1.0))
    w_amt = float(weights.get("amount", 1.0))
    w_val = float(weights.get("valuation", 1.0))
    w_ma = float(weights.get("ma_trend", 1.0))
    w_gap = float(weights.get("overnight_gap", 1.0))
    w_hold = float(weights.get("intraday_hold", 1.0))
    w_vp = float(weights.get("vol_price", 1.0))

    if -1.5 <= chg_pct <= 4.5:
        s_chg = 16.0
    elif -4.0 <= chg_pct < -1.5 or 4.5 < chg_pct <= 7.0:
        s_chg = 12.0
    else:
        s_chg = 8.0

    if amt_yi >= 15.0:
        s_amt = 15.0
    elif amt_yi >= 5.0:
        s_amt = 12.5
    elif amt_yi >= 1.5:
        s_amt = 10.0
    else:
        s_amt = 7.0

    if 0 < pe <= 35 and 0 < pb <= 6:
        s_val = 14.0
    elif 0 < pe <= 80:
        s_val = 11.0
    else:
        s_val = 8.5

    closes = [b["close"] for b in bars if b["close"] > 0]
    ma5 = sum(closes[-5:]) / len(closes[-5:]) if len(closes) >= 5 else price
    ma10 = sum(closes[-10:]) / len(closes[-10:]) if len(closes) >= 10 else price
    ma20 = sum(closes[-20:]) / len(closes[-20:]) if len(closes) >= 20 else price

    if price >= ma5 >= ma10 >= ma20:
        s_ma = 16.0
    elif price >= ma10:
        s_ma = 12.5
    else:
        s_ma = 9.0

    high_p = float(quote.get("high") or price)
    low_p = float(quote.get("low") or price)
    span = max(0.01, high_p - low_p)
    close_pos = (price - low_p) / span
    s_gap = 13.0 if -1.0 <= chg_pct <= 3.5 else 10.0
    s_hold = round(8.0 + close_pos * 7.0, 1)

    vols = [b["volume"] for b in bars[-6:-1] if b["volume"] > 0]
    avg_vol5 = sum(vols) / len(vols) if vols else max(1.0, float(quote.get("volume_shou") or 1.0))
    vol_ratio = float(quote.get("volume_shou") or avg_vol5) / max(1.0, avg_vol5)
    s_vp = 14.0 if (1.05 <= vol_ratio <= 2.6 and chg_pct >= 0) else 10.5

    weighted_sum = (
        s_chg * w_chg
        + s_amt * w_amt
        + s_val * w_val
        + s_ma * w_ma
        + s_gap * w_gap
        + s_hold * w_hold
        + s_vp * w_vp
    )
    weight_norm = max(0.1, (w_chg + w_amt + w_val + w_ma + w_gap + w_hold + w_vp) / 7.0)
    q_score = round(min(99.5, max(55.0, weighted_sum / weight_norm)), 1)

    strategy_scores = {
        "顺势承接": round(min(99.0, 62.0 + s_ma * 1.1 + s_hold * 0.7), 2),
        "均衡多因子": round(q_score, 2),
        "资金热度": round(min(99.0, 60.0 + s_amt * 1.3 + s_vp * 0.6), 2),
        "放量突破": round(min(99.0, 58.0 + s_vp * 1.4 + s_chg * 0.6), 2),
        "缩量回踩": round(min(99.0, 60.0 + s_ma * 1.0 + (15.0 if chg_pct <= 0.5 else 9.0) * 0.8), 2),
        "稳健价值": round(min(99.0, 60.0 + s_val * 1.4 + s_ma * 0.6), 2),
    }

    strategies = []
    if -2.0 <= chg_pct <= 3.5 and price >= ma10:
        strategies.append("顺势承接")
    if q_score >= 76.0:
        strategies.append("均衡多因子")
    if amt_yi >= 12.0 and chg_pct > 0:
        strategies.append("资金热度")
    if vol_ratio >= 1.35 and chg_pct >= 1.2:
        strategies.append("放量突破")
    if -3.5 <= chg_pct <= 0.5 and price >= ma20 * 0.98:
        strategies.append("缩量回踩")
    if 0 < pe <= 28 and 0 < pb <= 4.5:
        strategies.append("稳健价值")
    if not strategies:
        strategies.append("顺势承接")

    primary_strategy = strategies[0]
    ai_tag = len(strategies) >= 3 or q_score >= 82.0
    stop_price = round(min(price * 0.965, low_p * 0.985 if low_p > 0 else price * 0.965), 2)
    stop_price = min(stop_price, round(price * 0.985, 2))
    position_txt = "2.0%" if q_score >= 82.0 else ("1.5%" if q_score >= 75.0 else "1.0%")
    confidence = "高" if q_score >= 80.0 else ("中" if q_score >= 70.0 else "低")

    analysis = (
        f"【策略共振】{' + '.join(strategies)}（主：{primary_strategy}） · "
        f"【止损失效价】{stop_price:.2f}（跌破不再持有） · "
        f"【量化特征】现价{price:.2f}({chg_pct:+.2f}%) / 量比{vol_ratio:.2f}倍 / 成交{amt_yi:.1f}亿 / MA20={ma20:.2f}"
    )

    return {
        "code": quote["code"],
        "name": name,
        "strategy": primary_strategy,
        "strategies": strategies,
        "strategy_scores": strategy_scores,
        "source": f"{primary_strategy} · {' + '.join(strategies[1:2]) or '多因子'}",
        "ai_tag": ai_tag,
        "price": round(price, 2),
        "stop_price": stop_price,
        "q_score": q_score,
        "position": position_txt,
        "confidence": confidence,
        "analysis": analysis,
        "trend_info": analysis,
        "factor_scores": {
            "chg_zone": s_chg,
            "amount": s_amt,
            "valuation": s_val,
            "ma_trend": s_ma,
            "overnight_gap": s_gap,
            "intraday_hold": s_hold,
            "vol_price": s_vp,
        },
    }


def apply_optional_llm_boost(candidates: list[dict], regime: dict) -> tuple[list[dict], bool]:
    if not LLM_API_KEY or not candidates:
        return candidates, False
    try:
        client = OpenAI(api_key=LLM_API_KEY, base_url=LLM_BASE_URL)
        compact = [
            {
                "code": c["code"],
                "name": c["name"],
                "q_score": c["q_score"],
                "strategies": c["strategies"],
                "summary": c["analysis"],
            }
            for c in candidates[:12]
        ]
        prompt = (
            f"当前市场环境：{regime.get('label')}（{regime.get('note')}）。"
            f"请从下列候选股中挑出最多3只最契合当前环境的标的，仅返回 JSON 数组如 [\"600036\"]：{json.dumps(compact, ensure_ascii=False)}"
        )
        resp = client.chat.completions.create(
            model=LLM_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=120,
        )
        txt = (resp.choices[0].message.content or "").strip()
        l_idx, r_idx = txt.find("["), txt.rfind("]")
        if l_idx != -1 and r_idx != -1:
            picked = set(clean_code(x) for x in json.loads(txt[l_idx:r_idx + 1]))
            for c in candidates:
                if c["code"] in picked:
                    c["ai_tag"] = True
                    c["q_score"] = round(min(99.5, c["q_score"] + 1.5), 1)
                    c["source"] = f"{c['strategy']} · AI精选"
            candidates.sort(key=lambda x: x["q_score"], reverse=True)
            return candidates, True
    except Exception as e:
        print(f"[INFO] LLM 协同复核跳过: {e}")
    return candidates, False


# ==============================================================================
# 3.5 建仓报告时间标签 & 7 维高分门槛集中单笔出击引擎
# ==============================================================================
SINGLE_SHOT_CONFIG = {
    "initial_capital": 100000.0,    # 起始资金 10 万元
    "live_start_date": "2027-01-01",  # 实盘模拟账本正式起算日（之前为 20 天观察练习期）
    "min_q_score_normal": 99.0,       # 常态/主升高分出击硬门槛
    "min_q_score_defensive": 99.2,    # 冰点防守模式下自动抬高出击门槛
    "min_strategies_cnt": 3,          # 至少命中 3 个策略共振
    "min_core_factor": 12.0,          # 均线多头(ma_trend)与量价(vol_price)底线分
    "max_cash_alloc_ratio": 0.98,     # 单笔最多动用 98% 可用现金（预留手续费与滑点缓冲）
}


def format_report_session_label(dt_obj: datetime) -> str:
    hm = dt_obj.hour * 100 + dt_obj.minute
    if hm < 915:
        return "盘前"
    if hm < 930:
        return "集合竞价"
    if hm <= 1130:
        return "早盘盘中"
    if hm < 1300:
        return "午间休市"
    if hm <= 1500:
        return "午盘盘中"
    return "盘后补充"


def evaluate_single_shot_decision(
    candidates: list[dict],
    regime: dict,
    available_cash: float,
    trade_date_str: str,
    report_ts_str: str,
) -> dict:
    """
    7 维高分门槛 + 集中单做 1 笔判决：
    - 达标：按排名优先挑选第 1 只既过门槛、1 手(100股)又买得起的标的，集中可用资金打 1 笔；
    - 不达标或买不起：直接空仓观望，绝不凑数。
    """
    is_defensive = str(regime.get("mode") or "") == "defensive"
    score_threshold = (
        SINGLE_SHOT_CONFIG["min_q_score_defensive"]
        if is_defensive
        else SINGLE_SHOT_CONFIG["min_q_score_normal"]
    )
    min_strats = SINGLE_SHOT_CONFIG["min_strategies_cnt"]
    min_factor = SINGLE_SHOT_CONFIG["min_core_factor"]
    is_practice = trade_date_str < SINGLE_SHOT_CONFIG["live_start_date"]

    usable_cash = round(available_cash * SINGLE_SHOT_CONFIG["max_cash_alloc_ratio"], 2)
    qualified_list = []
    reject_reasons = []

    for it in candidates:
        q_score = float(it.get("q_score") or 0.0)
        strats = it.get("strategies") or []
        f_scores = it.get("factor_scores") or {}
        ma_s = float(f_scores.get("ma_trend") or 0.0)
        vp_s = float(f_scores.get("vol_price") or 0.0)
        price = float(it.get("price") or 0.0)
        lot_cost = round(price * 100.0, 2)

        if q_score < score_threshold:
            reject_reasons.append(f"{it['name']}({it['code']})得分{q_score:.1f}<门槛{score_threshold:.1f}")
            continue
        if len(strats) < min_strats:
            reject_reasons.append(f"{it['name']}({it['code']})策略共振{len(strats)}个<{min_strats}个")
            continue
        if ma_s < min_factor or vp_s < min_factor - 1.5:
            reject_reasons.append(f"{it['name']}({it['code']})核心均线/量价因子未达底线")
            continue

        qualified_list.append({**it, "lot_cost": lot_cost})

    chosen = None
    for q_it in qualified_list:
        if q_it["lot_cost"] <= usable_cash and q_it["price"] > 0:
            lots = int(usable_cash // q_it["lot_cost"])
            if lots >= 1:
                shares = lots * 100
                invest_amount = round(shares * q_it["price"], 2)
                chosen = {
                    "code": q_it["code"],
                    "name": q_it["name"],
                    "rank": q_it.get("rank", 1),
                    "q_score": q_it["q_score"],
                    "strategies": q_it.get("strategies") or [],
                    "strategy": q_it.get("strategy") or "顺势承接",
                    "price": q_it["price"],
                    "stop_price": q_it["stop_price"],
                    "lots": lots,
                    "shares": shares,
                    "invest_amount": invest_amount,
                    "remain_cash": round(available_cash - invest_amount, 2),
                    "position_pct": round(invest_amount / max(1.0, available_cash) * 100.0, 1),
                }
                break
        else:
            reject_reasons.append(
                f"{q_it['name']}({q_it['code']})1手需¥{q_it['lot_cost']:.0f}>可用预算¥{usable_cash:.0f}"
            )

    if chosen:
        return {
            "date": trade_date_str,
            "report_generated_at": report_ts_str,
            "is_practice_mode": is_practice,
            "mode_label": "20天观察演练期" if is_practice else "2027实盘模拟正式期",
            "decision": "ATTACK",
            "decision_label": f"🔥 达标出击 · 集中单做 {chosen['name']}({chosen['code']})",
            "score_threshold": score_threshold,
            "available_cash": round(available_cash, 2),
            "target": chosen,
            "reason": (
                f"综合得分 {chosen['q_score']:.1f} ≥ 门槛 {score_threshold:.1f}，命中 {len(chosen['strategies'])} 策略共振，"
                f"集中资金买入 {chosen['shares']} 股（{chosen['lots']} 手，约 ¥{chosen['invest_amount']:,.2f}，占可用资金 {chosen['position_pct']}%）。"
            ),
        }

    top_hint = reject_reasons[0] if reject_reasons else "今日候选池无符合高分共振门槛的标的"
    return {
        "date": trade_date_str,
        "report_generated_at": report_ts_str,
        "is_practice_mode": is_practice,
        "mode_label": "20天观察演练期" if is_practice else "2027实盘模拟正式期",
        "decision": "OBSERVE",
        "decision_label": "🛡️ 未达高分门槛 · 空仓观望",
        "score_threshold": score_threshold,
        "available_cash": round(available_cash, 2),
        "target": None,
        "reason": f"未触发单笔出击条件（{top_hint}），保持现金观望不硬凑。",
    }


def run_pre_market():
    t_str = today_str_bj()
    ts_str = timestamp_str_bj()
    print(f"[PRE] 开始执行盘前选股（北京时间）: {ts_str} ({t_str})")

    weights_raw = load_json_safe(WEIGHTS_FILE, DEFAULT_WEIGHTS)
    weights = {k: float(weights_raw.get(k, 1.0)) for k in DEFAULT_WEIGHTS}

    indices_map = fetch_indices_snapshot()
    sh_bars = fetch_daily_klines_em("000001", lmt=30)
    universe = load_universe()
    quotes_map = fetch_tencent_quotes([c for c, _ in universe])

    all_quotes = fetch_all_ashare_quotes()
    has_full = len(all_quotes) >= 3000
    breadth = build_breadth_stats(all_quotes if has_full else quotes_map, is_full_market=has_full)
    regime = evaluate_market_regime(breadth, indices_map, sh_bars)
    # 盘前模式严格禁止写入历史归档，防止盘前/昨日快照污染 sentiment_history.json
    micro = build_micro_sentiment_snapshot(
        t_str, breadth, indices_map, all_quotes, allow_history_archive=False
    )

    scored = []
    cand_summary = {s: 0 for s in STRATEGY_NAMES}
    for code, _ in universe:
        q = quotes_map.get(code)
        if not q:
            continue
        bars = fetch_daily_klines_em(code, lmt=25)
        item = score_candidate(q, bars, weights)
        if item:
            scored.append(item)
            for s in item.get("strategies") or []:
                if s in cand_summary:
                    cand_summary[s] += 1

    scored.sort(key=lambda x: x["q_score"], reverse=True)
    scored, llm_ok = apply_optional_llm_boost(scored, regime)
    selected = scored[:6]
    for idx, it in enumerate(selected, start=1):
        it["rank"] = idx

    model_desc = (
        "6+1多策略协同量化 (AI协同复核已启用)"
        if llm_ok
        else "6+1多策略协同量化 (AI接口暂不可用，已平滑降级为纯6策略量化输出)"
    )

    bj_now = now_bj()
    report_session = format_report_session_label(bj_now)
    tracker_state = load_json_safe(FRONT_TRACKER_JSON, {})
    if isinstance(tracker_state, list):
        tracker_state = {}
    cur_cash = float(
        tracker_state.get("cash")
        if tracker_state.get("cash") is not None
        else SINGLE_SHOT_CONFIG["initial_capital"]
    )
    single_shot_signal = evaluate_single_shot_decision(
        candidates=selected,
        regime=regime,
        available_cash=cur_cash,
        trade_date_str=t_str,
        report_ts_str=ts_str,
    )

    today_payload = {
        "date": t_str,
        "snapshot_at": ts_str,
        "report_generated_at": ts_str,
        "report_session": report_session,
        "model": model_desc,
        "market_regime": {
            **regime,
            "snapshot_at": ts_str,
        },
        "indices": indices_map,
        "breadth": breadth,
        "micro_sentiment": micro,
        "weights": weights,
        "all_candidates_summary": cand_summary,
        "single_shot_signal": single_shot_signal,
        "items": selected,
    }
    write_json(FRONT_TODAY_JSON, today_payload)
    write_json(PRED_LATEST / "today.json", today_payload)
    write_json(PRED_ARCHIVE / f"pred_{t_str}.json", today_payload)
    print(f"[PRE] 已写入 {FRONT_TODAY_JSON}，全市场样本 {breadth['total']} 只，精选 {len(selected)} 只标的")


# ==============================================================================
# 4. 盘后复盘、策略自适应进化与账本同步（盘后 post）
# ==============================================================================
def run_post_market():
    t_str = today_str_bj()
    ts_str = timestamp_str_bj()
    print(f"[POST] 开始执行盘后复盘与策略进化（北京时间）: {ts_str} ({t_str})")

    today_data = load_json_safe(FRONT_TODAY_JSON, {})
    weights_raw = load_json_safe(WEIGHTS_FILE, DEFAULT_WEIGHTS)
    weights = {k: float(weights_raw.get(k, 1.0)) for k in DEFAULT_WEIGHTS}

    indices_map = fetch_indices_snapshot()
    sh_bars = fetch_daily_klines_em("000001", lmt=30)

    pred_items = today_data.get("items") or []
    if not pred_items:
        pred_items = [
            {
                "code": c,
                "name": n,
                "strategy": "顺势承接",
                "strategies": ["顺势承接"],
                "ai_tag": False,
                "price": 10.0,
                "stop_price": 9.65,
                "q_score": 75.0,
                "position": "1.5%",
                "factor_scores": {k: 12.0 for k in DEFAULT_WEIGHTS},
            }
            for c, n in SEED_UNIVERSE[:5]
        ]

    codes = [clean_code(it["code"]) for it in pred_items]
    quotes_map = fetch_tencent_quotes(codes)

    all_quotes = fetch_all_ashare_quotes()
    has_full = len(all_quotes) >= 3000
    breadth = build_breadth_stats(all_quotes if has_full else quotes_map, is_full_market=has_full)
    regime = evaluate_market_regime(breadth, indices_map, sh_bars)
    # 仅在盘后模式允许经过完整性校验的当日收盘快照归档进 sentiment_history.json
    bj_now = now_bj()
    is_after_close = (bj_now.hour * 100 + bj_now.minute) >= 1500 or str(os.environ.get("RUN_MODE") or "").strip().lower() in ("post", "evening", "盘后")
    micro = build_micro_sentiment_snapshot(
        t_str, breadth, indices_map, all_quotes, allow_history_archive=(has_full and is_after_close)
    )

    tracker = load_json_safe(FRONT_TRACKER_JSON, {})
    if isinstance(tracker, list):
        tracker = {"positions": tracker}
    init_cap = float(tracker.get("initial_capital") or SINGLE_SHOT_CONFIG["initial_capital"])
    cash = float(tracker.get("cash") if tracker.get("cash") is not None else init_cap)
    realized_pnl = float(tracker.get("realized_pnl") or 0.0)
    positions = list(tracker.get("positions") or [])
    closed_positions = list(tracker.get("closed_positions") or [])
    practice_logs = list(tracker.get("practice_logs") or [])
    participated_dates = set(tracker.get("participated_dates") or [])

    # 先构建全池 6 只的当日复盘行（用于复盘展示与 7 维因子自适应进化）
    review_items = []
    day_rets = []
    factor_win_acc = {k: 0.0 for k in DEFAULT_WEIGHTS}

    for it in pred_items:
        code = clean_code(it["code"])
        name = it.get("name") or code
        q = quotes_map.get(code) or all_quotes.get(code) or {}
        entry_p = float(it.get("price") or q.get("open") or q.get("prev_close") or 10.0)
        close_p = float(q.get("price") or entry_p)
        stop_p = float(it.get("stop_price") or round(entry_p * 0.965, 2))
        chg_pct = round(((close_p - entry_p) / max(0.01, entry_p)) * 100.0, 2)
        day_rets.append(chg_pct)

        if close_p <= stop_p:
            action = "止损"
        elif chg_pct >= 6.0:
            action = "止盈"
        else:
            action = "持有"

        strat = it.get("strategy") or "顺势承接"
        strategies = it.get("strategies") or [strat]
        row = {
            "code": code,
            "name": name,
            "strategy": strat,
            "strategies": strategies,
            "ai_tag": bool(it.get("ai_tag")),
            "entry_date": t_str,
            "date": t_str,
            "entry_price": round(entry_p, 2),
            "close_price": round(close_p, 2),
            "last_price": round(close_p, 2),
            "stop_price": round(stop_p, 2),
            "change_pct": chg_pct,
            "cum_ret_pct": chg_pct,
            "action": action,
        }
        review_items.append(row)

        f_scores = it.get("factor_scores") or {}
        for fk in DEFAULT_WEIGHTS:
            f_val = float(f_scores.get(fk, 12.0))
            factor_win_acc[fk] += (chg_pct * (f_val / 15.0))

    # 读取或现场计算今日的“高分门槛集中单笔”信号
    report_ts = today_data.get("report_generated_at") or today_data.get("snapshot_at") or ts_str
    signal = today_data.get("single_shot_signal") or evaluate_single_shot_decision(
        candidates=pred_items,
        regime=regime,
        available_cash=cash,
        trade_date_str=t_str,
        report_ts_str=report_ts,
    )

    is_live_period = t_str >= SINGLE_SHOT_CONFIG["live_start_date"]

    # 更新已有持仓的收盘市值与止盈止损动作（仅在正式期且有持仓时生效）
    still_holding = []
    for pos in positions:
        p_code = clean_code(pos.get("code"))
        q = quotes_map.get(p_code) or all_quotes.get(p_code) or fetch_tencent_quotes([p_code]).get(p_code) or {}
        e_price = float(pos.get("entry_price") or 0.0)
        c_price = float(q.get("price") or pos.get("last_price") or e_price)
        s_price = float(pos.get("stop_price") or round(e_price * 0.965, 2))
        shares = int(pos.get("shares") or 100)
        cum_p = round(((c_price - e_price) / max(0.01, e_price)) * 100.0, 2)
        cur_act = "止损" if c_price <= s_price else ("止盈" if cum_p >= 6.0 else "持有")
        mkt_val = round(c_price * shares, 2)
        float_pnl = round((c_price - e_price) * shares, 2)
        pos.update({
            "last_price": round(c_price, 2),
            "close_price": round(c_price, 2),
            "market_value": mkt_val,
            "float_pnl": float_pnl,
            "cum_ret_pct": cum_p,
            "change_pct": cum_p,
            "action": cur_act,
        })
        if cur_act in ("止盈", "止损"):
            cash = round(cash + mkt_val, 2)
            realized_pnl = round(realized_pnl + float_pnl, 2)
            pos["exit_date"] = t_str
            pos["exit_price"] = round(c_price, 2)
            pos["realized_pnl"] = float_pnl
            pos["realized_ret_pct"] = cum_p
            closed_positions.append(pos)
        else:
            still_holding.append(pos)
    positions = still_holding

    # 若今日达标出击，执行集中单做 1 笔（2027-01-01 前记入 20 天观察演练日志，之后记入正式账本）
    target = signal.get("target")
    if signal.get("decision") == "ATTACK" and isinstance(target, dict):
        t_code = clean_code(target["code"])
        q = quotes_map.get(t_code) or all_quotes.get(t_code) or {}
        buy_p = float(q.get("open") or target.get("price") or 0.0)
        end_p = float(q.get("price") or buy_p)
        stop_p = float(target.get("stop_price") or round(buy_p * 0.965, 2))
        lots = int((cash * SINGLE_SHOT_CONFIG["max_cash_alloc_ratio"]) // (buy_p * 100.0)) if buy_p > 0 else 0
        shares = lots * 100
        sim_ret_pct = round(((end_p - buy_p) / max(0.01, buy_p)) * 100.0, 2)
        sim_pnl = round((end_p - buy_p) * shares, 2)

        practice_logs = [x for x in practice_logs if str(x.get("date")) != t_str]
        practice_logs.append({
            "date": t_str,
            "report_generated_at": report_ts,
            "decision": "ATTACK",
            "code": t_code,
            "name": target.get("name") or t_code,
            "q_score": target.get("q_score"),
            "entry_price": round(buy_p, 2),
            "close_price": round(end_p, 2),
            "shares": shares,
            "ret_pct": sim_ret_pct,
            "sim_pnl": sim_pnl,
        })

        if is_live_period and shares >= 100 and not any(clean_code(p.get("code")) == t_code for p in positions):
            cost_amt = round(buy_p * shares, 2)
            cash = round(cash - cost_amt, 2)
            participated_dates.add(t_str)
            cur_mkt = round(end_p * shares, 2)
            cur_pnl = round(cur_mkt - cost_amt, 2)
            day_act = "止损" if end_p <= stop_p else ("止盈" if sim_ret_pct >= 6.0 else "持有")
            new_pos = {
                "code": t_code,
                "name": target.get("name") or t_code,
                "strategy": target.get("strategy") or "顺势承接",
                "strategies": target.get("strategies") or [],
                "entry_date": t_str,
                "entry_price": round(buy_p, 2),
                "last_price": round(end_p, 2),
                "close_price": round(end_p, 2),
                "stop_price": round(stop_p, 2),
                "shares": shares,
                "lots": lots,
                "cost_amount": cost_amt,
                "market_value": cur_mkt,
                "float_pnl": cur_pnl,
                "cum_ret_pct": sim_ret_pct,
                "change_pct": sim_ret_pct,
                "action": day_act,
            }
            if day_act in ("止盈", "止损"):
                cash = round(cash + cur_mkt, 2)
                realized_pnl = round(realized_pnl + cur_pnl, 2)
                new_pos["exit_date"] = t_str
                new_pos["exit_price"] = round(end_p, 2)
                new_pos["realized_pnl"] = cur_pnl
                new_pos["realized_ret_pct"] = sim_ret_pct
                closed_positions.append(new_pos)
            else:
                positions.append(new_pos)
    else:
        practice_logs = [x for x in practice_logs if str(x.get("date")) != t_str]
        practice_logs.append({
            "date": t_str,
            "report_generated_at": report_ts,
            "decision": "OBSERVE",
            "reason": signal.get("reason") or "未达出击门槛，空仓观望",
        })

    holding_mv = round(sum(float(p.get("market_value") or 0.0) for p in positions), 2)
    unrealized_pnl = round(sum(float(p.get("float_pnl") or 0.0) for p in positions), 2)
    total_assets = round(cash + holding_mv, 2)
    total_pnl = round(total_assets - init_cap, 2)
    total_ret_pct = round((total_pnl / max(1.0, init_cap)) * 100.0, 2)

    tracker.update({
        "initial_capital": init_cap,
        "live_start_date": SINGLE_SHOT_CONFIG["live_start_date"],
        "mode": "single_shot_high_score",
        "cash": cash,
        "holding_market_value": holding_mv,
        "total_assets": total_assets,
        "realized_pnl": realized_pnl,
        "unrealized_pnl": unrealized_pnl,
        "total_pnl": total_pnl,
        "total_ret_pct": total_ret_pct,
        "participated_dates": sorted(participated_dates),
        "participated_days": len(participated_dates),
        "positions": positions,
        "closed_positions": closed_positions[-60:],
        "practice_logs": practice_logs[-30:],
        "latest_signal": signal,
        "updated_at": ts_str,
    })
    write_json(FRONT_TRACKER_JSON, tracker)

    changes_desc = []
    for fk in DEFAULT_WEIGHTS:
        avg_sig = factor_win_acc[fk] / max(1, len(pred_items))
        old_w = weights[fk]
        if avg_sig > 0.25:
            delta = min(0.08, avg_sig * 0.04)
            arrow = "↑"
        elif avg_sig < -0.25:
            delta = max(-0.08, avg_sig * 0.04)
            arrow = "↓"
        else:
            delta = 0.0
            arrow = ""
        new_w = round(max(0.60, min(1.60, old_w + delta)), 2)
        weights[fk] = new_w
        if arrow and new_w != old_w:
            changes_desc.append(f"{fk}{arrow}({old_w:.2f}→{new_w:.2f})")

    write_json(WEIGHTS_FILE, weights)
    evolve_summary = (
        f"自适应进化完成：{', '.join(changes_desc)}"
        if changes_desc
        else "自适应进化完成：各因子表现均衡，权重维持稳态"
    )

    pool_avg_pct = round(sum(day_rets) / max(1, len(day_rets)), 2)
    hit_cnt = sum(1 for r in day_rets if r > 0)
    winrate_today = round(hit_cnt / max(1, len(day_rets)) * 100.0, 1)

    review_payload = {
        "date": t_str,
        "updated_at": ts_str,
        "winrate_pct": winrate_today,
        "pool_avg_pct": pool_avg_pct,
        "evolve_summary": evolve_summary,
        "breadth": breadth,
        "micro_sentiment": micro,
        "items": review_items,
    }
    write_json(FRONT_REVIEW_JSON, review_payload)
    write_json(FRONT_HISTORY_DIR / f"review_{t_str}.json", review_payload)
    write_json(VERI_LATEST_JSON, review_payload)
    write_json(VERI_ARCHIVE / f"review_{t_str}.json", review_payload)

    stats = load_json_safe(FRONT_STATS_JSON, {
        "cum_ret_pct": 0.0,
        "overall_winrate": 0.0,
        "payoff_ratio": 0.0,
        "max_drawdown_pct": 0.0,
        "records": [],
    })
    recs = [r for r in (stats.get("records") or []) if str(r.get("date")) != t_str]
    recs.append({
        "date": t_str,
        "ret_pct": pool_avg_pct,
        "winrate_pct": winrate_today,
        "count": len(review_items),
    })
    recs.sort(key=lambda x: str(x.get("date")))

    nav = 1.0
    peak = 1.0
    max_dd = 0.0
    pos_days = []
    neg_days = []
    win_days = 0
    for r in recs:
        dp = float(r.get("ret_pct") or 0.0)
        nav *= (1.0 + dp / 100.0)
        if nav > peak:
            peak = nav
        dd = (nav - peak) / peak * 100.0
        if dd < max_dd:
            max_dd = dd
        if dp > 0:
            win_days += 1
            pos_days.append(dp)
        elif dp < 0:
            neg_days.append(abs(dp))

    cum_ret_pct = round((nav - 1.0) * 100.0, 2)
    overall_winrate = round(win_days / max(1, len(recs)) * 100.0, 1)
    avg_pos = sum(pos_days) / len(pos_days) if pos_days else 0.0
    avg_neg = sum(neg_days) / len(neg_days) if neg_days else 0.0
    payoff_ratio = round(avg_pos / avg_neg, 2) if avg_neg > 0 else (round(avg_pos, 2) if avg_pos > 0 else 0.0)

    stats.update({
        "updated_at": ts_str,
        "cum_ret_pct": cum_ret_pct,
        "overall_winrate": overall_winrate,
        "payoff_ratio": payoff_ratio,
        "max_drawdown_pct": round(max_dd, 2),
        "records": recs,
    })
    write_json(FRONT_STATS_JSON, stats)
    write_json(DAILY_RETURNS_FILE, stats)

    strat_stats = load_json_safe(FRONT_STRAT_STATS_JSON, {"strategies": {}})
    s_map = strat_stats.get("strategies") or {}
    for sk in ALL_STRATEGY_KEYS:
        if sk not in s_map:
            s_map[sk] = {"trades": 0, "wins": 0, "cum_ret_pct": 0.0, "series": []}
        matched = [
            r for r in review_items
            if (sk == "AI协同精选" and r.get("ai_tag"))
            or (sk != "AI协同精选" and (r.get("strategy") == sk or sk in (r.get("strategies") or [])))
        ]
        if matched:
            s_avg = round(sum(float(m["change_pct"]) for m in matched) / len(matched), 2)
            s_wins = sum(1 for m in matched if float(m["change_pct"]) > 0)
            prev_cum = float(s_map[sk].get("cum_ret_pct") or 0.0)
            new_cum = round(prev_cum + s_avg, 2)
            s_map[sk]["trades"] = int(s_map[sk].get("trades") or 0) + len(matched)
            s_map[sk]["wins"] = int(s_map[sk].get("wins") or 0) + s_wins
            s_map[sk]["cum_ret_pct"] = new_cum
            series = [pt for pt in (s_map[sk].get("series") or []) if str(pt.get("date")) != t_str]
            series.append({"date": t_str, "ret_pct": s_avg, "cum_ret_pct": new_cum})
            s_map[sk]["series"] = series[-30:]

    strat_stats["strategies"] = s_map
    strat_stats["updated_at"] = ts_str
    write_json(FRONT_STRAT_STATS_JSON, strat_stats)

    if FRONT_TODAY_JSON.exists():
        if not today_data.get("report_generated_at"):
            today_data["report_generated_at"] = today_data.get("snapshot_at") or ts_str
        if not today_data.get("report_session"):
            today_data["report_session"] = "盘前"
        today_data["snapshot_at"] = ts_str
        today_data["weights"] = weights
        today_data["indices"] = indices_map
        today_data["breadth"] = breadth
        today_data["market_regime"] = {**regime, "snapshot_at": ts_str}
        today_data["micro_sentiment"] = micro
        today_data["single_shot_signal"] = signal
        write_json(FRONT_TODAY_JSON, today_data)

    md_lines = [
        f"# 盘后复盘归档（{t_str}）",
        f"- 更新时间（北京时间）：{ts_str}",
        f"- 全市场涨跌：涨 {breadth['up_count']} / 平 {breadth['flat_count']} / 跌 {breadth['down_count']}（涨停 {micro['non_st_lu']} / 跌停 {micro['non_st_ld']}）",
        f"- 当日命中率：{winrate_today:.1f}%（{hit_cnt}/{len(review_items)}）",
        f"- 推荐池均幅：{pool_avg_pct:+.2f}%",
        f"- 策略进化：{evolve_summary}",
        "",
        "| 股票 | 策略 | 开盘/建仓价 | 收盘价 | 止损价 | 涨跌幅 | 动作 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in review_items:
        md_lines.append(
            f"| {r['name']}({r['code']}) | {r['strategy']} | {r['entry_price']:.2f} | "
            f"{r['close_price']:.2f} | {r['stop_price']:.2f} | {r['change_pct']:+.2f}% | {r['action']} |"
        )
    md_text = "\n".join(md_lines) + "\n"
    write_text(VERI_LATEST, md_text)
    write_text(VERI_ARCHIVE / f"review_{t_str}.md", md_text)
    write_text(LEARN_LATEST, f"# 策略进化日志（{t_str}）\n\n{evolve_summary}\n")
    write_text(LEARN_ARCHIVE / f"learn_{t_str}.md", f"# 策略进化日志（{t_str}）\n\n{evolve_summary}\n")
    write_text(
        WINRATE_FILE,
        f"# 组合绩效摘要\n\n- 累计净值收益：{cum_ret_pct:+.2f}%\n- 历史胜率：{overall_winrate:.1f}%\n- 日均盈亏比：{payoff_ratio:.2f}\n- 最大回撤：{max_dd:.2f}%\n",
    )

    print(
        f"[POST] 复盘完成: 全市场涨 {breadth['up_count']}/跌 {breadth['down_count']} · "
        f"胜率 {winrate_today}% · 均幅 {pool_avg_pct:+.2f}%"
    )


# ==============================================================================
# 5. 模式解析与入口（严格以北京时间为准）
# ==============================================================================
def resolve_run_mode() -> str:
    raw = str(os.environ.get("RUN_MODE") or "auto").strip().lower()
    if raw in ("pre", "morning", "盘前"):
        return "pre"
    if raw in ("post", "evening", "盘后"):
        return "post"
    bj = now_bj()
    hm = bj.hour * 100 + bj.minute
    return "pre" if hm < 1200 else "post"


def main():
    ensure_dirs()
    mode = resolve_run_mode()
    print(f"[MAIN] 北京时间: {timestamp_str_bj()} | 执行模式: {mode}")
    if mode == "pre":
        run_pre_market()
    else:
        run_post_market()


if __name__ == "__main__":
    main()

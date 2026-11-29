# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""data/fetcher_fuyao.py — 同花顺金融数据 API 获取器（fuyao.aicubes.cn · 全市场批量通道）

★2026-08-21 接入（方案②：日线增量从"5545 次逐股请求"改为"1 次全市场文件下载"）：
  - market-dumps：A 股全市场日 K / 复权因子 Parquet 整库下载（预签名链接，5 分钟有效）
      daily-k-10d          最近 10 交易日全市场日 K（未复权 OHLCV）
      daily-k              最近约 10 年全量日 K
      adjustment-factors   全历史除权除息事件流（分红/送转/配股）
  - 鉴权：请求头 X-api-key（config/params.yaml data.fuyao_api_key）
  - 时区：date_ms 为 Asia/Shanghai 零点毫秒 → 必须按东八区转日期（UTC 直转会差一天）

接口（与 M1 数据管道契约一致）：
- configured()             : 是否已配置可用 Key
- download_url(kind)       : 取预签名下载链接
- fetch_parquet(kind, out) : 下载 Parquet 到本地
- load_daily_k(path)       : 日 K → [code,date,open,high,low,close,volume,amount]
- load_events(path)        : 复权事件 → [code,ex_date,div,bonus,allot_ratio,allot_price]
- fetch_ticker_names()     : 全市场 {code: name}（ST 判定用，分页 1000/次）
"""
import json
import urllib.request
from pathlib import Path

import pandas as pd

BASE = Path(__file__).resolve().parent.parent


def _cfg():
    import yaml
    c = yaml.safe_load((BASE / "config" / "params.yaml").read_text(encoding="utf-8"))["data"]
    return (str(c.get("fuyao_api_key") or "").strip(),
            str(c.get("fuyao_api_url") or "https://fuyao.aicubes.cn").strip())


def configured() -> bool:
    key, _ = _cfg()
    return bool(key and "<your-config>" not in key)


def _get_json(path: str) -> dict:
    key, base = _cfg()
    if not key:
        raise RuntimeError("fuyao_api_key 未配置（config/params.yaml data.fuyao_api_key）")
    req = urllib.request.Request(f"{base}{path}", headers={"X-api-key": key})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def download_url(kind: str) -> str:
    """market-dumps 预签名下载链接（短时有效，需即时下载）"""
    d = _get_json(f"/api/dump/market-dumps/{kind}/download-url")
    if d.get("code") != 0:
        raise RuntimeError(f"market-dumps({kind}) 失败: code={d.get('code')} {d.get('message')}")
    return d["data"]["presigned_url"]


def fetch_parquet(kind: str, out: Path):
    """下载指定 dump 到本地 Parquet 文件"""
    url = download_url(kind)
    urllib.request.urlretrieve(url, str(out))


def _shanghai_date(ms_series) -> pd.Series:
    """毫秒时间戳（Asia/Shanghai 零点）→ 'YYYY-MM-DD'（★必须东八区，UTC 直转会差一天）"""
    return (pd.to_datetime(ms_series, unit="ms", utc=True)
            .dt.tz_convert("Asia/Shanghai").dt.strftime("%Y-%m-%d"))


def load_daily_k(path) -> pd.DataFrame:
    """日 K dump → 标准列 [code, date, open, high, low, close, volume, amount]"""
    df = pd.read_parquet(path)
    df["date"] = _shanghai_date(df["date_ms"])
    df = df.rename(columns={"thscode": "code", "open_price": "open", "high_price": "high",
                            "low_price": "low", "close_price": "close", "turnover": "amount"})
    return df[["code", "date", "open", "high", "low", "close", "volume", "amount"]]


def load_events(path) -> pd.DataFrame:
    """复权因子 dump（事件流）→ [code, ex_date, div, bonus, allot_ratio, allot_price]"""
    af = pd.read_parquet(path)
    af["ex_date"] = _shanghai_date(af["ex_date_ms"])
    af = af.rename(columns={"thscode": "code", "dividend_per_share": "div",
                            "per_share_bonus": "bonus", "allotment_ratio": "allot_ratio",
                            "allotment_price": "allot_price"})
    return af[["code", "ex_date", "div", "bonus", "allot_ratio", "allot_price"]]


def fetch_ticker_names() -> dict:
    """全市场 A 股 {code: name}（分页 1000/次；失败返回 {} 由调用方回退 stock_basic）"""
    out = {}
    offset = 0
    while True:
        d = _get_json(f"/api/meta/tickers/list?asset_type=a-share&limit=1000&offset={offset}")
        if d.get("code") != 0:
            return out if out else {}
        items = (d.get("data") or {}).get("item") or []
        if not items:
            break
        for it in items:
            c = str(it.get("thscode") or "").upper()
            if c and it.get("name"):
                out[c] = str(it["name"])
        if len(items) < 1000:
            break
        offset += 1000
        if offset > 20000:          # 防异常死循环
            break
    return out


def is_st_name(name: str) -> int:
    """按名称判定 ST（*ST/ST 前缀）：1=是 0=否"""
    n = str(name or "").upper()
    return 1 if ("ST" in n or "PT" in n) else 0

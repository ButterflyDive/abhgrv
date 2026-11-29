# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""data/incremental_daily_fuyao.py — 日线增量（同花顺全市场批量下载通道）· 2026-08-21

★定位：日线增量第一通道（方案②）。在 config/params.yaml 配置 data.fuyao_api_key 后，
  daily_pipeline 18:30 链 / 手动更新按钮优先走本通道：全市场日线从「5545 次逐股请求
  （baostock 串行 20min / 并行 6min）」改为「2 次 Parquet 整库下载 + 换算」（约 30-60s）。

数据与口径（★与现有 bars.db baostock qfq 保持连续）：
  1. 价格：daily-k-10d dump（未复权 OHLCV）→ 与 baostock 未复权价逐分一致（已对账）。
     无除权事件的股票 qfq==未复权价 → 直接入库（日期按 Asia/Shanghai 转换）。
  2. 除权股（窗口内有 ex_date 事件）：换手/复权口径与 baostock 有 ±0.1% 差异
     （同花顺红利为税后、baostock 用税前）→ 这类股票逐只走 baostock fetch_daily(qfq)
     保证与既有历史完全一致（每日通常只有个位数~几十只，秒级）。
  3. 换手率 turn：dump 不含 → 用「上一已存 bar 的 turn × 本日成交量/上日成交量」近似
     （流通股本日内视为不变；对非除权股误差极小）。turn_low 等消费端按 turn IS NOT NULL
     过滤，近似值不产生 NaN。
  4. is_st：用同花顺最新名称判定（含 ST 即 1）。
  5. preclose/pct_chg：由相邻收盘价计算。

退出码（供 daily_pipeline.run_daily_increment 分流）：
  0 = 已写入新数据（通道成功，跳过免费源兜底）
  3 = 无新增（dump 未比本地新，如发布滞后/周末）→ 调用方继续走免费源兜底
  2 = 失败（未配置/API 异常）→ 调用方继续走免费源兜底

用法：
  python data/incremental_daily_fuyao.py
"""
import sqlite3
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import pandas as pd

from data import fetcher_fuyao as ff
from data.cache import DailyCache

BASIC_DB = "data/cache/stock_basic.db"

_COLS = ["code", "date", "open", "high", "low", "close", "preclose",
         "volume", "amount", "turn", "pct_chg", "is_st"]


def log(msg):
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def _load_codes() -> set:
    con = sqlite3.connect(BASIC_DB)
    codes = {r[0].upper() for r in con.execute("SELECT code FROM stock_basic").fetchall()}
    con.close()
    return codes


def _prev_bars(cache, codes, prev_date: str) -> dict:
    """各 code 在 prev_date 及之前最近一 bar 的 (close, volume, turn, date) —— preclose/换手近似基准
    与 dump 缺失股回退判据。双库合并（主库 immutable 只读 + 增量库），IN 子句按 500 分块
    （绕 SQLite 变量上限 999）。"""
    out = {}
    codes = list(dict.fromkeys(codes))
    for i in range(0, len(codes), 500):
        chunk = codes[i:i + 500]
        sql = ("SELECT b.code, b.close, b.volume, b.turn, b.date FROM daily_bar b JOIN "
               "(SELECT code, MAX(date) d FROM daily_bar WHERE adjust='qfq' AND date<=? AND code IN ("
               + ",".join("?" * len(chunk)) + ") GROUP BY code) m "
               "ON b.code=m.code AND b.date=m.d AND b.adjust='qfq'")
        args = [prev_date] + list(chunk)
        for p in cache._inc_paths() + [cache.db_path]:
            if not Path(p).exists():
                continue
            try:
                if p == str(cache.db_path) or p != str(cache.inc_path):
                    con = sqlite3.connect(cache._ro_uri(p), uri=True, timeout=3)
                else:
                    con = sqlite3.connect(p, timeout=3)
                try:
                    for code, close, vol, turn, date in con.execute(sql, args).fetchall():
                        out[str(code).upper()] = (close, vol, turn, date)
                finally:
                    con.close()
            except Exception:
                continue
    return out


def _build_rows(daily, codes, prev_bars, event_codes, names) -> list:
    """非除权股：dump 未复权价 + 计算 preclose/pct_chg(百分数) + 近似 turn + 名称判 ST。
    返回标准 12 列行元组列表（不含除权股/缺源股，它们由 baostock 逐只补齐）。"""
    rows = []
    prev_close = {c: pb[0] for c, pb in prev_bars.items()}
    prev_vol = {c: pb[1] for c, pb in prev_bars.items()}
    prev_turn = {c: pb[2] for c, pb in prev_bars.items()}
    for _, r in daily.sort_values("date").iterrows():
        c = str(r["code"]).upper()
        if c not in codes or c in event_codes:
            continue
        d = r["date"]
        close = float(r["close"])
        pre = prev_close.get(c)          # 首日=本地 prev bar 收盘；后续日=前一新日收盘（循环尾部已更新）
        vol = float(r["volume"]) if pd.notna(r["volume"]) else None
        pct = (close / pre - 1.0) * 100.0 if pre else None   # ★baostock 口径：百分数
        turn = None
        if prev_turn.get(c) is not None and prev_vol.get(c):
            turn = float(prev_turn[c]) * (vol / prev_vol[c]) if vol else None
        is_st = ff.is_st_name(names.get(c, ""))
        rows.append((c, d, _f(r["open"]), _f(r["high"]), _f(r["low"]), close,
                     pre, vol, _f(r["amount"]), turn, pct, is_st))
        prev_close[c] = close            # 链式：下一天 preclose = 本日收盘
        prev_vol[c] = vol
        if turn is not None:
            prev_turn[c] = turn
    return rows


def _f(x):
    if x is None or (isinstance(x, float) and x != x):
        return None
    try:
        v = float(x)
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def _cleanup(tmp: Path):
    import shutil
    try:
        shutil.rmtree(str(tmp), ignore_errors=True)
    except Exception:
        pass


def main():
    if not ff.configured():
        print("同花顺通道未配置（params.yaml data.fuyao_api_key 为空/占位）→ 返回码 2，走免费源兜底")
        return 2
    codes = _load_codes()
    cache = DailyCache()
    prev = cache.latest_trade_date()
    log(f"本地 bars 最新: {prev}（{len(codes)} 只代码）")

    tmp = Path(tempfile.mkdtemp(prefix="fuyao_"))
    try:
        t0 = time.time()
        dk = tmp / "daily_k_10d.parquet"
        af = tmp / "adj_factors.parquet"
        log("下载 daily-k-10d + 复权因子 ...")
        ff.fetch_parquet("daily-k-10d", dk)
        ff.fetch_parquet("adjustment-factors", af)
        daily = ff.load_daily_k(dk)
        events = ff.load_events(af)
        log(f"下载+解析完成（{time.time()-t0:.0f}s）| dump 日期 {daily['date'].min()} ~ {daily['date'].max()} | "
            f"{daily['code'].nunique()} 只 | 事件 {len(events)} 条")
    except Exception as e:
        log(f"同花顺通道失败: {str(e)[:120]} → 返回码 2，走免费源兜底")
        _cleanup(tmp)
        return 2

    dump_max = daily["date"].max()
    if prev and dump_max <= prev:
        log(f"无新增: dump 最新 {dump_max} ≤ 本地 {prev}（发布未超前）→ 返回码 3，走免费源兜底")
        _cleanup(tmp)
        return 3

    new_dates = sorted(d for d in daily["date"].unique() if not prev or d > prev)
    if not new_dates:
        log(f"无新增日期 → 返回码 3")
        _cleanup(tmp)
        return 3
    daily_new = daily[daily["date"].isin(new_dates)]
    daily_new = daily_new[daily_new["code"].str.upper().isin(codes)]
    log(f"待写入: 新增交易日 {new_dates}（{len(new_dates)} 天 / {daily_new['code'].nunique()} 只）")

    # 除权股：窗口内 (prev, dump_max] 有 ex_date 事件 → 走 baostock 逐只 qfq（口径一致）
    gap_events = events[(events["ex_date"] > (prev or "0000-00-00")) & (events["ex_date"] <= dump_max)]
    event_codes = set(gap_events["code"].str.upper())
    event_codes &= set(daily_new["code"].str.upper())
    log(f"除权事件股 {len(event_codes)} 只 → baostock 逐只补拉（保口径）")

    # 名称（ST 判定）：同花顺最新名称，失败回退 stock_basic
    try:
        names = ff.fetch_ticker_names()
        log(f"标的名称拉取: {len(names)} 只")
    except Exception as e:
        names = {}
        log(f"名称拉取失败（回退 stock_basic）: {str(e)[:60]}")
    if not names:
        con = sqlite3.connect(BASIC_DB)
        names = {r[0].upper(): r[1] or "" for r in con.execute("SELECT code, name FROM stock_basic").fetchall()}
        con.close()

    prev_bars = _prev_bars(cache, list(codes), prev or "0000-00-00")
    rows = _build_rows(daily_new, codes, prev_bars, event_codes, names)

    # 缺源股回退：有近期历史（最后 bar 在 dump 窗口内）但 dump 未覆盖全部新交易日的股票
    #   （dump 个别股票缺日/缺段，如 002084 只到 08-14、002155 缺 08-20）→ baostock 逐只补
    #   全窗口（已覆盖的日被 baostock 同值替换，turn/pct 顺带升级为精确值）；
    #   长期停牌/退市股最后 bar 早于窗口 → 跳过（与 baostock 通道的"空"口径一致）。
    new_codes = set(daily_new["code"].str.upper())
    dump_min = daily["date"].min()
    by_code = daily_new.assign(_c=daily_new["code"].str.upper()).groupby("_c")["date"].apply(set).to_dict()
    missing_codes = sorted(
        c for c, pb in prev_bars.items()
        if c in codes and c not in event_codes
        and pb[3] and pb[3] >= dump_min
        and len(by_code.get(c, set())) < len(new_dates))     # 未覆盖全部新日
    if missing_codes:
        log(f"dump 缺源股 {len(missing_codes)} 只 → baostock 逐只补拉")

    # 除权股 + 缺源股：baostock fetch_daily(qfq) 全窗口（含 preclose/turn/is_st 原始字段）
    n_event = 0
    n_missing = 0
    if event_codes or missing_codes:
        from data.fetcher_baostock import fetch_daily as bs_fetch
        for c in sorted(event_codes) + missing_codes:
            try:
                df = bs_fetch(c, new_dates[0], dump_max, "qfq")
                if df is None or df.empty:
                    continue
                sub = df.copy()
                sub["code"] = c
                sub["is_st"] = sub["is_st"].fillna(0).astype(int)
                rows.extend(list(sub[_COLS].itertuples(index=False, name=None)))
                if c in event_codes:
                    n_event += 1
                else:
                    n_missing += 1
            except Exception as e:
                log(f"  [补拉失败] {c}: {str(e)[:60]}（该股本次跳过，免费源兜底再补）")

    if not rows:
        log("无任何可写入行 → 返回码 3")
        _cleanup(tmp)
        return 3
    df_all = pd.DataFrame(rows, columns=_COLS)
    n = cache.put_daily_batch(df_all, adjust="qfq", source="fuyao", update_meta=True)
    el = time.time() - t0
    log(f"完成: 同花顺写入 {n} 行（新增 {len(new_dates)} 天 / {df_all['code'].nunique()} 只，"
        f"事件股 {n_event} 只 + 缺源股 {n_missing} 只走 baostock），耗时 {el:.0f}s → 返回码 0")
    _cleanup(tmp)
    return 0


if __name__ == "__main__":
    sys.exit(main())

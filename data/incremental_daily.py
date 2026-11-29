# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""data/incremental_daily.py — 每日行情增量补拉（★2026-08-21 并行化 v3）

用途：bars.db qfq 主行情缺口补齐（如 baostock 收盘后数据未及时更新导致缺最近交易日）。
只拉指定起止区间，幂等（covers 全覆盖的股票直接跳过）。

★v3 并行化（2026-08-21，解决"更新一次要 1 小时"的根因）：
  - 旧版串行遍历全市场 5545 只，每只一次网络往返 → 实测 20 分钟/天；
    网络差的日子 30 只×15s 超时×3 次重试，光判定"网络死了"就要 40+ 分钟。
  - v3 改为多进程并行（默认 6 worker，可用 config/params.yaml data.sources.daily_workers 覆盖）：
    worker 只负责网络拉取并返回行数据，主进程统一批量写库（单写者，避免 SQLite 多进程写争用），
    实测全市场 5545 只 20.1 分钟 → 5.8 分钟（6 worker）。
  - baostock 客户端是全局 socket（非线程安全）→ 用进程池隔离，每 worker 独立 login；
    akshare（新浪 HTTP）进程池同样安全，两源共用同一套并行骨架。
  - 坏网快速失败：预检前 3 只，全失败立即熔断退出（不再等 40 分钟）；
    运行中滚动窗口（最近 30 只失败 ≥18）触发熔断。
  - 限速：worker 内 baostock 单次调用最小间隔可用环境变量 BS_MIN_INTERVAL 覆盖
    （默认 0.12s；6 worker ≈ 40 req/s，如遇服务端限流调大间隔或调低 --workers）。

用法：
  python data/incremental_daily.py --start 2026-08-01 --end 2026-08-09   # 全市场补拉（并行）
  python data/incremental_daily.py --limit 20                             # 抽 20 只验证
  python data/incremental_daily.py --source akshare --workers 4           # 备源 + 自定义并发
  python data/incremental_daily.py --workers 1                            # 退回串行（调试/极慢网络）

★2026-08-19 免费源切换：--source baostock|akshare（默认 auto=按 config/params.yaml
  data.sources.daily_primary 解析）；两源接口同构（code,start,end,adjust）。
"""
import argparse
import os
import sqlite3
import sys
import time
from collections import deque
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from data.cache import DailyCache

BASIC_DB = "data/cache/stock_basic.db"
# 写入列顺序（与 daily_bar 表一致；code 由主进程补充）
_COLS = ["date", "open", "high", "low", "close", "preclose",
         "volume", "amount", "turn", "pct_chg", "is_st"]


def load_codes():
    """全市场代码（stock_basic → 标准格式 600519.SH）
    ★2026-08-09 修复：此前转成 sh.600519 传入 → put_daily 大写为 SH.600519 与主库
    600519.SH 不一致 → 双格式重复。直接传标准格式即可。"""
    con = sqlite3.connect(BASIC_DB)
    codes = [r[0] for r in con.execute("SELECT code FROM stock_basic").fetchall()]
    con.close()
    return codes


def _covered_codes(cache, start, end, adjust="qfq") -> set:
    """一次 SQL 取 [start,end] 已全覆盖的代码集合（等价于逐只 covers()，快两个数量级）。
    双库合并：主库 + 增量库（与 get_daily 相同的读写保护路由）。"""
    covered = set()
    sql = ("SELECT code FROM bar_meta WHERE adjust=? AND start_date<=? AND end_date>=?")
    for p in cache._inc_paths() + [cache.db_path]:
        if not Path(p).exists():
            continue
        try:
            if p == str(cache.db_path) or p != str(cache.inc_path):
                con = sqlite3.connect(cache._ro_uri(p), uri=True, timeout=3)
            else:
                con = sqlite3.connect(p, timeout=3)
            try:
                for (code,) in con.execute(sql, (adjust, start, end)).fetchall():
                    covered.add(str(code).upper())
            finally:
                con.close()
        except Exception:
            continue
    return covered


def _worker_fetch(args):
    """子进程 worker：网络拉取单只日线，返回轻量行数据（不经缓存，主进程统一批量写）。

    返回 (code, rows|None, err|None)：
      - rows: list[tuple]，标准 12 列（code,date,open,...,is_st），供主进程批量入库
      - err:  失败原因字符串；空数据返回 (code, None, None) 由主进程计为"空"
    ★worker 内延迟 import fetcher：每个子进程独立模块状态（baostock 全局 socket 隔离）。
    """
    src, code, start, end = args
    try:
        if src == "akshare":
            from data.fetcher_akshare import fetch_daily
            df = fetch_daily(code, start, end, "qfq")
        else:
            from data.fetcher_baostock import fetch_daily
            df = fetch_daily(code, start, end, "qfq")
        if df is None or df.empty:
            return (code, None, None)
        sub = df[_COLS].copy()
        sub["date"] = sub["date"].astype(str)          # 统一 'YYYY-MM-DD' 字符串入库
        sub["is_st"] = sub["is_st"].fillna(0).astype(int)
        rows = list(sub.itertuples(index=False, name=None))
        return (code, rows, None)
    except Exception as e:
        return (code, None, f"{type(e).__name__}: {str(e)[:80]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2026-08-01")
    ap.add_argument("--end", default=None)
    ap.add_argument("--limit", type=int, default=None, help="只拉前 N 只（调试）")
    ap.add_argument("--source", default="auto", choices=["auto", "baostock", "akshare"],
                    help="免费数据源：baostock(主)/akshare(备)；auto=按 params.yaml data.sources.daily_primary（默认）")
    ap.add_argument("--workers", type=int, default=None,
                    help="并行进程数（默认读 config/params.yaml data.sources.daily_workers，缺省 6；"
                         "网络差/被限流时调低，--workers 1 = 串行）")
    args = ap.parse_args()
    end = args.end or datetime.now().strftime("%Y-%m-%d")

    # ★2026-08-19 免费源解析：auto → 读 config 的 daily_primary；读不到/非法 → baostock
    src = args.source
    if src == "auto":
        src = "baostock"
        try:
            import yaml
            _p = BASE / "config" / "params.yaml"
            if _p.exists():
                _c = yaml.safe_load(_p.read_text(encoding="utf-8"))["data"]["sources"]
                _v = str(_c.get("daily_primary") or "").strip().lower()
                if _v in ("baostock", "akshare"):
                    src = _v
        except Exception:
            pass

    codes = load_codes()
    if args.limit:
        codes = codes[:args.limit]
    cache = DailyCache()

    # 1) 覆盖集合：meta 已覆盖 [start,end] 的股票零网络跳过（幂等核心）
    covered = _covered_codes(cache, args.start, end)
    todo = [c for c in codes if str(c).upper() not in covered]
    skipped = len(codes) - len(todo)
    print(f"增量补拉: {len(codes)} 只, {args.start} ~ {end}（源: {src}, 已覆盖跳过 {skipped}, 待拉 {len(todo)}）")
    if not todo:
        print("完成: 全部已覆盖，无网络请求")
        return 0

    # 2) 并行拉取
    #     worker 数优先级：--workers > config data.sources.daily_workers > 6（配置驱动，★AGENTS 铁律）
    workers = None
    if args.workers:
        workers = args.workers
    else:
        try:
            import yaml
            _c = yaml.safe_load((BASE / "config" / "params.yaml").read_text(encoding="utf-8"))
            workers = int(_c["data"]["sources"].get("daily_workers") or 6)
        except Exception:
            workers = 6
    workers = max(1, min(workers, len(todo)))
    if args.limit and args.limit <= 8:
        workers = 1                      # 小样本调试不退化为并发
    # baostock 限速间隔可调（并行时防服务端限流；子进程继承环境变量）
    if src == "baostock":
        os.environ.setdefault("BS_MIN_INTERVAL", "0.15")
    print(f"并行拉取: {workers} worker × {len(todo)} 只")
    t0 = time.time()
    ok = fail = empty = 0
    rows_all = []
    recent = deque(maxlen=30)            # 滚动失败窗口（熔断判定）
    aborted = False

    try:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(_worker_fetch, (src, c, args.start, end)): c for c in todo}
            # 2.1) 预检前 3 只：全失败 → 网络不可用，立即熔断（原版最坏 40+ 分钟才判定）
            preflight = list(futs)[:3]
            pf_ok = 0
            for f in preflight:
                code, rows, err = f.result()
                if rows is not None:
                    pf_ok += 1
                    ok += 1
                    rows_all.extend((code.upper(),) + r for r in rows)
                elif err is None:
                    pf_ok += 1                    # 空数据 = 服务端正常响应（如停牌股）
                    empty += 1
                else:
                    fail += 1
                    recent.append(False)
            if pf_ok == 0 and len(preflight) >= 3:
                print(f"熔断: 预检 {len(preflight)} 只全部失败（网络不可用或供应商故障）→ 退出，返回码 2")
                aborted = True

            # 2.2) 其余并行消费，滚动失败窗口熔断（预检已熔断则直接跳过）
            rest = [] if aborted else [f for f in futs if f not in preflight]
            done = 0
            for f in as_completed(rest):
                code, rows, err = f.result()
                done += 1
                if rows is not None:
                    ok += 1
                    rows_all.extend((code.upper(),) + r for r in rows)
                    recent.append(True)
                elif err is None:
                    empty += 1
                    recent.append(True)
                else:
                    fail += 1
                    recent.append(False)
                # 最近 30 只里失败 ≥18 → 网络劣化，熔断止损
                if len(recent) == 30 and sum(1 for x in recent if not x) >= 18:
                    print(f"熔断: 最近 30 只失败 {sum(1 for x in recent if not x)} 只（网络不可用或供应商故障）→ 退出，返回码 2")
                    aborted = True
                    break
                if fail >= 60:
                    print(f"熔断: 累计失败 {fail} 只（网络不可用或供应商故障）→ 退出，返回码 2")
                    aborted = True
                    break
                if done % 500 == 0:
                    el = time.time() - t0
                    print(f"  进度 {done}/{len(rest)} ({el:.0f}s, 成功 {ok}, 失败 {fail}, 空 {empty}, 均 {el/done:.2f}s/只)")
    except KeyboardInterrupt:
        print("中断 → 已拉取数据不写库")
        return 130

    if aborted:
        for f in futs:
            f.cancel()
        sys.exit(2)

    # 3) 主进程统一批量写库（单写者，含 bar_meta 维护 → 下次运行幂等跳过）
    if rows_all:
        import pandas as pd
        df_all = pd.DataFrame(rows_all, columns=["code"] + _COLS)
        n = cache.put_daily_batch(df_all, adjust="qfq", source=src, update_meta=True)
    else:
        n = 0
    el = time.time() - t0
    print(f"完成: 成功 {ok} / 失败 {fail} / 空 {empty}, 写入 {n} 行, 总耗时 {el:.0f}s ({el/60:.1f} 分钟)")
    # 个别股票失败不视为通道失败（与旧版语义一致：只有熔断才 exit 2 切换下一源）
    return 0


if __name__ == "__main__":
    sys.exit(main())

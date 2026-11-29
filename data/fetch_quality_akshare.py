# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""data/fetch_quality_akshare.py — 财务质量补拉器（AkShare 同花顺源 · 2026-08-17）

★背景：baostock 版 fetch_quality.py 在 mac 上 6 进程并发触发了 baostock
  反滥用黑名单（10001011），600 沪市段全部 login fail。本模块改用 AkShare
  同花顺财务摘要接口（与 fetcher_finance.py 同源，网页接口无黑名单），
  补拉 finance_quality.db / quality 表缺失的股票。

字段映射（quality 表口径，与 baostock 版一致）：
  roe_avg        ← 净资产收益率（百分数 → /100）
  gp_margin      ← 销售毛利率（/100）
  np_margin      ← 销售净利率（/100）
  current_ratio  ← 流动比率
  liability_to_asset ← 资产负债率（/100）
  cfo_to_np      ← ocps/eps（现金流/净利近似比，与 tushare 版同口径；eps 缺失时置 None）
  cfo_to_or      ← ocps/revenue_ps（现金流/营收近似比；无每股营收时置 None）
  pub_date       ← None（同花顺摘要无公告日；写报告期会造成 PIT 前视，宁可缺失，
                    下游 backtest_winrate 已 fillna(period) 兜底）

用法：
  python data/fetch_quality_akshare.py              # 补拉全部缺失股票
  python data/fetch_quality_akshare.py --limit 50   # 小样本测试
  python data/fetch_quality_akshare.py --status     # 查看缺口
"""
import argparse
import os
import sqlite3
import sys
import time
import warnings
from datetime import datetime
from pathlib import Path

warnings.filterwarnings("ignore")
for k in ["HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"]:
    os.environ.pop(k, None)

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

QD_DB = Path(BASE) / "data" / "cache" / "finance_quality.db"
FIN_DB = Path(BASE) / "data" / "cache" / "finance.db"
PROGRESS = BASE / "logs" / "quality_akshare_progress.txt"
FAILED = BASE / "logs" / "quality_akshare_failed.csv"


def _f(v):
    """数值清洗：兼容 '17.89%' 百分号字符串（同花顺摘要格式）与纯数字"""
    try:
        if v is None or str(v).strip() in ("", "None", "nan", "NaN", "-"):
            return None
        s = str(v).replace("%", "").replace(",", "").strip()
        return float(s)
    except Exception:
        return None


def _conn():
    con = sqlite3.connect(str(QD_DB))
    con.execute("""CREATE TABLE IF NOT EXISTS quality (
        code TEXT, period TEXT, roe_avg REAL, gp_margin REAL, np_margin REAL,
        current_ratio REAL, liability_to_asset REAL, cfo_to_np REAL, cfo_to_or REAL,
        pub_date TEXT, PRIMARY KEY (code, period))""")
    return con


def load_codes():
    """从 finance.db 取全市场代码（code 为 6 位无后缀 → 补 .SH/.SZ）
    ★2026-08-17 修复：finance.db 存 6 位 code（000001），原 LIKE '%.SH' 匹配不到"""
    con = sqlite3.connect(str(FIN_DB), timeout=5)
    raw = [r[0] for r in con.execute("SELECT DISTINCT code FROM finance_report").fetchall()]
    con.close()
    codes = []
    for c in raw:
        c = str(c).strip()
        if not c:
            continue
        if "." in c:
            codes.append(c)
        elif c.startswith(("6", "9")):
            codes.append(c + ".SH")
        else:
            codes.append(c + ".SZ")
    return codes


def existing_codes():
    con = _conn()
    done = {r[0] for r in con.execute("SELECT DISTINCT code FROM quality").fetchall()}
    con.close()
    return done


def fetch_one(code6: str):
    """拉单只同花顺财务摘要 → quality 行列表（近 5 个报告期）"""
    import akshare as ak
    df = ak.stock_financial_abstract_ths(symbol=code6, indicator="按报告期")
    if df is None or df.empty:
        return []
    rows = []
    for _, r in df.iterrows():
        period = str(r.get("报告期", ""))[:10]
        if period < "2025-06-30":
            continue
        if not period or len(period) != 10:
            continue
        roe = _f(r.get("净资产收益率"))
        gp = _f(r.get("销售毛利率"))
        np_m = _f(r.get("销售净利率"))
        cr = _f(r.get("流动比率"))
        liab = _f(r.get("资产负债率"))
        ocps = _f(r.get("每股经营现金流"))
        eps = _f(r.get("每股收益"))
        rev_ps = _f(r.get("每股营业收入"))
        # 口径与 tushare 版一致：cfo_to_np=ocfps/eps、cfo_to_or=ocfps/revenue_ps（比值），
        # 每股字段缺失时置 None（缺数据优于错误数据，避免 F-Score 按比值消费时被绝对值污染）
        cfo_np = (ocps / eps) if (ocps is not None and eps and eps > 0) else None
        cfo_or = (ocps / rev_ps) if (ocps is not None and rev_ps and rev_ps > 0) else None
        if roe is None and gp is None and cr is None:
            continue
        rows.append((code6, period,
                     roe / 100.0 if roe is not None else None,
                     gp / 100.0 if gp is not None else None,
                     np_m / 100.0 if np_m is not None else None,
                     cr,
                     liab / 100.0 if liab is not None else None,
                     cfo_np, cfo_or, None))
    return rows


def run(limit=None):
    codes = load_codes()
    done = existing_codes()
    todo = [c for c in codes if c not in done]
    print(f"quality 缺口: {len(todo)} 只（已入库 {len(done)}）", flush=True)
    if limit:
        todo = todo[:limit]
    if not todo:
        print("无缺口，全部完成")
        return
    con = _conn()
    n_ok = n_rows = 0
    failed = []
    for i, code in enumerate(todo):
        code6 = code.split(".")[0]
        try:
            rows = fetch_one(code6)
            if not rows:
                failed.append((code, "empty"))
                continue
            con.executemany("INSERT OR REPLACE INTO quality VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
            con.commit()
            n_ok += 1
            n_rows += len(rows)
            with open(PROGRESS, "a", encoding="utf-8") as pf:
                pf.write(code + "\n")
            if (i + 1) % 100 == 0:
                print(f"进度 {i+1}/{len(todo)} 成功{n_ok} 行{n_rows}（{code}）", flush=True)
        except Exception as e:
            failed.append((code, str(e)[:80]))
        if (i + 1) % 20 == 0:
            time.sleep(0.3)   # 温和限速，防同花顺风控
    if failed:
        import csv
        with open(FAILED, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["code", "reason"])
            w.writerows(failed)
        print(f"失败清单: {FAILED}（{len(failed)} 只）", flush=True)
    total = con.execute("SELECT COUNT(*) FROM quality").fetchone()[0]
    nstk = con.execute("SELECT COUNT(DISTINCT code) FROM quality").fetchone()[0]
    con.close()
    print(f"完成: 新增 {n_ok} 只 / {n_rows} 行 | 累计 {nstk} 只 / {total} 行", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()
    if args.status:
        done = existing_codes()
        total = len(load_codes())
        print(f"quality 已入库: {len(done)} 只 / {total}")
    else:
        run(limit=args.limit)

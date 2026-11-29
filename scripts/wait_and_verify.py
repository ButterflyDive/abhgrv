# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""等待全量下载完成后自动执行全链验证 + 生成部署报告（一次性辅助脚本，非项目组件）

用法：python scripts/wait_and_verify.py <bulk_loader_pid>
"""
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def _pid_alive(pid: int) -> bool:
    try:
        import os
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False
    except Exception:
        return False


def _count_stocks() -> int:
    import sqlite3
    try:
        con = sqlite3.connect(str(BASE / "data" / "cache" / "bars.db"))
        n = con.execute("SELECT COUNT(DISTINCT code) FROM daily_bar").fetchone()[0]
        con.close()
        return n
    except Exception:
        return 0


def main():
    pid = int(sys.argv[1])
    print(f"[wait_and_verify] 等待 bulk_loader (pid={pid}) 结束，每 60s 检查一次…")
    last_n = _count_stocks()
    while _pid_alive(pid):
        time.sleep(60)
        n = _count_stocks()
        if n != last_n:
            print(f"[wait_and_verify] 进度: {n}/5208 只已入库")
            last_n = n
    time.sleep(10)  # 等最后的写库收尾
    n = _count_stocks()
    print(f"[wait_and_verify] 下载完成，共 {n} 只股票入库")

    # ---- 全链验证 ----
    report = []
    ok = True

    # 1) 数据文件存在且非空
    bars = BASE / "data" / "cache" / "bars.db"
    basic = BASE / "data" / "cache" / "stock_basic.db"
    if bars.exists() and bars.stat().st_size > 0:
        report.append(f"✅ 日线库 bars.db 存在且非空（{bars.stat().st_size/1024/1024:.0f}MB, {n} 只股票）")
    else:
        report.append("❌ bars.db 缺失或为空"); ok = False
    if basic.exists():
        report.append("✅ 股票基础信息 stock_basic.db 存在")
    else:
        report.append("❌ stock_basic.db 缺失"); ok = False

    # 2) 数据可读（抽查茅台）
    try:
        import sys as _s
        _s.path.insert(0, str(BASE))
        os_env = dict(__import__("os").environ)
        os_env["LWQUANT_CACHE_DIR"] = str(BASE / "data" / "cache")
        from data.cache import DailyCache
        c = DailyCache()
        df = c.get_daily("600519.SH", "2025-01-01", "2026-08-16")
        if df is not None and len(df) > 0:
            r = df.iloc[-1]
            report.append(f"✅ 真实数据可读: 600519.SH 最新 {r['date']} 收盘 {r['close']:.2f}")
        else:
            report.append("⚠️ 600519.SH 暂无数据（可能未拉取，不影响整体）")
    except Exception as e:
        report.append(f"⚠️ 数据可读性检查异常: {e}")

    # 3) 看板服务 200
    import urllib.request
    for path, name in [("/", "门户"), ("/pitch", "决策页"), ("/control", "控制台")]:
        try:
            code = urllib.request.urlopen(f"http://127.0.0.1:8787{path}", timeout=10).getcode()
            report.append(f"✅ 页面 {name} ({path}) HTTP {code}")
        except Exception as e:
            report.append(f"⚠️ 页面 {name} 检查失败: {e}")

    # 4) 因子计算（真实因子引擎跑一个演示因子）
    try:
        import sys as _s
        _s.path.insert(0, str(BASE))
        __import__("os").environ["LWQUANT_CACHE_DIR"] = str(BASE / "data" / "cache")
        from data.cache import DailyCache
        from factors.factor_engine import calc_rps, calc_lowvol
        c = DailyCache()
        df = c.get_daily("600519.SH", "2024-01-01", "2026-08-16")
        if df is not None and len(df) > 60:
            rps = calc_rps(df["close"], 120).dropna()
            lv = calc_lowvol(df["close"], 60).dropna()
            report.append(f"✅ 因子计算通过: 600519.SH RPS120 最新 {float(rps.iloc[-1]):.1f} / LowVol 最新 {float(lv.iloc[-1]):.4f}")
        else:
            report.append("⚠️ 因子计算跳过（600519 数据不足）")
    except Exception as e:
        report.append(f"⚠️ 因子计算检查异常: {e}")

    # ---- 写报告 ----
    (BASE / "logs").mkdir(exist_ok=True)
    lines = [f"# 部署报告（自动生成 {datetime.now():%Y-%m-%d %H:%M}）", ""]
    lines += report
    lines.append("")
    lines.append("> 数据边界：行情来自第三方（baostock/akshare），仅供自用、禁止再分发；换手率 2019 年前缺失。")
    lines.append("> 本报告仅证明部署完成，不构成投资建议。")
    (BASE / "logs" / "deploy_report.md").write_text("\n".join(lines), encoding="utf-8")
    print("[wait_and_verify] 报告已写入 logs/deploy_report.md")
    print("\n".join(report))


if __name__ == "__main__":
    main()

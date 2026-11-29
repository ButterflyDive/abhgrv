#!/bin/bash
# free signals: https://194-242-56-10.sslip.io/m/gh
# ============================================================
# rerun_failed_pipelines.sh — 财报下载完成后重跑失败管道
# 背景：第一轮 after_download_build.sh 跑完后，因 ①scan.py 相对路径
#       as_uri() ②财报库缺失 ③ranking_v2 硬编码 D:/ 路径 ④pyarrow
#       缺失 等已全部修复。本脚本等 finance.db 就绪后一键重跑。
# 用法：bash scripts/rerun_failed_pipelines.sh
# ============================================================
set -u
BASE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$BASE"
export LWQUANT_CACHE_DIR="$BASE/data/cache"
export PYTHONUNBUFFERED=1
if [ -d /tmp/dsh_pylibs ]; then
  export PYTHONPATH="/tmp/dsh_pylibs${PYTHONPATH:+:$PYTHONPATH}"
fi
LOG="$BASE/logs/rerun_pipelines.log"
mkdir -p "$BASE/logs" "$BASE/output" "$BASE/report"
log() { echo "[$(date '+%H:%M:%S')] $*" | tee -a "$LOG"; }

# ---------- 阶段 0：等财报下载（finance.db 覆盖≥4500 只） ----------
log "=== rerun 启动：等待财报下载完成 ==="
for i in $(seq 1 120); do   # 最多 60 分钟
  n=$(python3 -c "
import sqlite3
try:
    con = sqlite3.connect('data/cache/finance.db', timeout=3)
    n = con.execute('SELECT COUNT(DISTINCT code) FROM finance_report').fetchone()[0]
    con.close(); print(n)
except Exception:
    print(0)
" 2>/dev/null)
  if [ "${n:-0}" -ge 4500 ]; then
    log "财报就绪：${n} 只（>=4500）"; break
  fi
  if [ $((i % 10)) -eq 0 ]; then log "  财报进度: ${n:-0} 只…"; fi
  sleep 30
done
# 若下载进程已退出也继续（不无限等待）
pgrep -fl fetcher_finance >/dev/null || log "财报下载进程已退出，按当前数据继续"

run_pipe() {
  local name="$1"; shift
  log "▶ 管道: $name"
  if python3 "$@" >> "$LOG" 2>&1; then
    log "  ✓ $name 完成"
  else
    log "  ✗ $name 失败（exit=$?）—— 继续"
  fi
}

# ---------- 阶段 1：核心机会池链 ----------
run_pipe "机会池扫描 --pitch" factors/opportunities/scan.py --pitch
run_pipe "Pitch v2" factors/opportunities/pitch_v2.py
run_pipe "科技池 v3" factors/opportunities/tech_pitch_v3.py
run_pipe "远期池" factors/opportunities/pitch_track.py --update
run_pipe "突破监控" factors/opportunities/breakout_monitor.py

# ---------- 阶段 2：池/信号/择时 ----------
run_pipe "三层池" strategy/pool_layers.py --n 100 --capital 200000 --regime-cash 0.3
run_pipe "择时红绿灯" data/traffic_light.py
run_pipe "择时系统" factors/policy/timing_system.py

# ---------- 阶段 3：风控/质量 ----------
run_pipe "风控扫描" risk/stock_risk.py --scan
run_pipe "Beneish 全市场" risk/beneish_full.py --scan
run_pipe "数据审计" risk/data_audit.py --json

# ---------- 阶段 4：因子业绩库 + 市场知识库 ----------
run_pipe "因子业绩库" data/build_factor_pitch_db.py
run_pipe "统一库构建" data/build_unified_db.py
run_pipe "市场知识库" data/build_market_kb.py

# ---------- 阶段 5：模拟/止盈/ETF/日报 ----------
run_pipe "模拟盘" strategy/sim_tracks.py --live
run_pipe "止盈检查" risk/take_profit_check.py
run_pipe "ETF 映射" etf/etf_map.py
run_pipe "日报自动" data/daily_report_auto.py

# ---------- 阶段 6：回归验证 ----------
log "▶ 回归验证 8787 门户 API"
ok=0; fail=0
for u in "/" "/pitch" "/control" "/api/live/portal_dash" "/api/pool" "/api/pitch_v2" \
         "/api/risk" "/api/harness" "/api/regime" "/api/timing" "/api/signal" \
         "/api/take_profit" "/api/etf_map" "/api/audit" "/api/sim" "/api/daily_report" \
         "/api/tech_pitch" "/api/live/tech" "/api/live/opp" "/api/live/factor_dash"; do
  code=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:8787$u")
  if [ "$code" = "200" ]; then ok=$((ok+1)); else fail=$((fail+1)); log "  $code $u"; fi
done
log "=== 验证: $ok 个 200 / $fail 个非 200 ==="
log "=== rerun 全部完成，日志: $LOG ==="

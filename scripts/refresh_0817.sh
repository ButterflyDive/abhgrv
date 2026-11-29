#!/bin/bash
# free signals: https://194-242-56-10.sslip.io/m/gh
# ============================================================
# refresh_0817.sh — 8/17 数据落地后刷新全部面板结果
# 数据已由 incremental_daily.py 补到 8/17（5207 只），本脚本
# 重跑全部结果管道，让门户快照推进到 2026-08-17。
# ============================================================
set -u
BASE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$BASE"
export LWQUANT_CACHE_DIR="$BASE/data/cache"
export PYTHONUNBUFFERED=1
if [ -d /tmp/dsh_pylibs ]; then
  export PYTHONPATH="/tmp/dsh_pylibs${PYTHONPATH:+:$PYTHONPATH}"
fi
LOG="$BASE/logs/refresh_0817.log"
mkdir -p "$BASE/logs" "$BASE/output" "$BASE/report"
log() { echo "[$(date '+%H:%M:%S')] $*" | tee -a "$LOG"; }

run_pipe() {
  local name="$1"; shift
  log "▶ 管道: $name"
  if python3 "$@" >> "$LOG" 2>&1; then
    log "  ✓ $name 完成"
  else
    log "  ✗ $name 失败（exit=$?）—— 继续"
  fi
}

log "=== 8/17 面板刷新启动 ==="
run_pipe "择时红绿灯（dynamic_regime）" data/traffic_light.py
run_pipe "择时系统（timing_system）" factors/policy/timing_system.py
run_pipe "机会池扫描 --pitch" factors/opportunities/scan.py --pitch
run_pipe "Pitch v2" factors/opportunities/pitch_v2.py
run_pipe "科技池 v3" factors/opportunities/tech_pitch_v3.py
run_pipe "远期池" factors/opportunities/pitch_track.py --update
run_pipe "突破监控" factors/opportunities/breakout_monitor.py
run_pipe "三层池" strategy/pool_layers.py --n 100 --capital 200000 --regime-cash 0.3
run_pipe "风控扫描" risk/stock_risk.py --scan
run_pipe "Beneish" risk/beneish_full.py --scan
run_pipe "数据审计" risk/data_audit.py --json
run_pipe "模拟盘" strategy/sim_tracks.py --live
run_pipe "止盈检查" risk/take_profit_check.py
run_pipe "ETF 映射" etf/etf_map.py
run_pipe "市场知识库" data/build_market_kb.py
run_pipe "日报自动" data/daily_report_auto.py
run_pipe "每日信号" report/daily_signal.py

# 验证
log "▶ 回归验证"
ok=0; fail=0
for u in "/" "/pitch" "/control" "/api/live/portal_dash" "/api/pool" "/api/pitch_v2" \
         "/api/risk" "/api/harness" "/api/regime" "/api/timing" "/api/signal" \
         "/api/take_profit" "/api/etf_map" "/api/audit" "/api/sim" "/api/daily_report" \
         "/api/tech_pitch" "/api/live/tech" "/api/live/opp" "/api/live/factor_dash"; do
  code=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:8787$u")
  if [ "$code" = "200" ]; then ok=$((ok+1)); else fail=$((fail+1)); log "  $code $u"; fi
done
log "=== 验证: $ok 个 200 / $fail 个非 200 ==="
log "=== 刷新完成 ==="

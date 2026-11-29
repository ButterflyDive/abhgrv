#!/bin/bash
# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
# ============================================================
# after_download_build.sh — 数据全量下载完成后自动构建门户结果
# 链路：等 bulk_loader 结束 → 等 wait_and_verify 结束 → 跑全部
#       结果管道（机会池/Pitch/科技池/远期池/突破/三层池/信号/择时/
#       风控/Beneish/审计/模拟盘/止盈/ETF映射/日报/市场KB）
#       → 生成 harness_state.json → 回归验证 8787 门户 API
# ============================================================
set -u
BASE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$BASE"
export LWQUANT_CACHE_DIR="$BASE/data/cache"
export PYTHONUNBUFFERED=1
# ★2026-08-17 mac 兼容：pyarrow 等第三方库装入 /tmp/dsh_pylibs（系统 python 无写权限）
if [ -d /tmp/dsh_pylibs ]; then
  export PYTHONPATH="/tmp/dsh_pylibs${PYTHONPATH:+:$PYTHONPATH}"
fi
LOG="$BASE/logs/after_download_build.log"
mkdir -p "$BASE/logs" "$BASE/output" "$BASE/report"

log() { echo "[$(date '+%H:%M:%S')] $*" | tee -a "$LOG"; }

# ---------- 阶段 0：等待数据下载完成 ----------
BULK_PID="${1:-11315}"
log "=== after_download_build 启动，等待 bulk_loader (pid=$BULK_PID) ==="
while kill -0 "$BULK_PID" 2>/dev/null; do sleep 30; done
log "bulk_loader 已结束，数据下载完成。等待 wait_and_verify 收尾…"
# wait_and_verify.py (11825) 可能仍在跑，等待其结束（最多 15 分钟）
for i in $(seq 1 30); do
  if ! kill -0 11825 2>/dev/null; then break; fi
  sleep 30
done
log "wait_and_verify 阶段结束"

# ---------- 阶段 1：数据健康快照 ----------
python3 - <<'EOF' >> "$LOG" 2>&1
import sqlite3, pathlib
p = pathlib.Path("data/cache/bars.db")
try:
    con = sqlite3.connect(str(p), timeout=5)
    n = con.execute("SELECT COUNT(*) FROM daily_bar").fetchone()[0]
    d = con.execute("SELECT COUNT(DISTINCT code) FROM daily_bar").fetchone()[0]
    mx = con.execute("SELECT MAX(date) FROM daily_bar").fetchone()[0]
    print(f"[DB] bars.db {p.stat().st_size/1048576:.0f}MB | {d} 只 | {n} 行 | 最新 {mx}")
    con.close()
except Exception as e:
    print(f"[DB] 读取失败: {e}")
EOF

# ---------- 阶段 2：结果管道（每步独立容错，失败不中断） ----------
run_pipe() {
  local name="$1"; shift
  log "▶ 管道: $name"
  if python3 "$@" >> "$LOG" 2>&1; then
    log "  ✓ $name 完成"
  else
    log "  ✗ $name 失败（exit=$?）—— 继续下一管道"
  fi
}

run_pipe "择时红绿灯（dynamic_regime + traffic_light）" data/traffic_light.py
run_pipe "择时系统（timing_system）" factors/policy/timing_system.py
run_pipe "机会池扫描 --pitch" factors/opportunities/scan.py --pitch
run_pipe "Pitch v2" factors/opportunities/pitch_v2.py
run_pipe "科技池 v3" factors/opportunities/tech_pitch_v3.py
run_pipe "远期池" factors/opportunities/pitch_track.py --update
run_pipe "突破监控" factors/opportunities/breakout_monitor.py
run_pipe "三层池" strategy/pool_layers.py --n 100 --capital 200000 --regime-cash 0.3
run_pipe "风控扫描" risk/stock_risk.py --scan
run_pipe "Beneish 全市场" risk/beneish_full.py --scan
run_pipe "数据审计" risk/data_audit.py --json
run_pipe "模拟盘" strategy/sim_tracks.py --live
run_pipe "止盈检查" risk/take_profit_check.py
run_pipe "ETF 映射" etf/etf_map.py
run_pipe "市场知识库" data/build_market_kb.py
run_pipe "日报自动" data/daily_report_auto.py

# ---------- 阶段 3：harness_state.json（/api/harness 不再 404） ----------
log "▶ 生成 output/harness_state.json"
python3 - <<'EOF' >> "$LOG" 2>&1
import json, pathlib, socket, time
from datetime import datetime
BASE = pathlib.Path(".")
# 探测 3081（项目自带 HARNESS）在线状态
online = False
try:
    s = socket.create_connection(("127.0.0.1", 3081), timeout=2)
    s.close(); online = True
except Exception:
    pass
# 读 settings 拿模型配置
model = "deepseek-v4-flash"
try:
    import yaml
    cfg = yaml.safe_load(pathlib.Path("harness/home/settings.yaml").read_text(encoding="utf-8"))
    m = (cfg or {}).get("agent-default-model", {})
    model = f"{m.get('provider','deepseek-official')}/{m.get('model','deepseek-v4-flash')}"
except Exception:
    pass
snap = {
    "harness": {"online": online, "name": "DeepSeek HARNESS Quant",
                "rev": "dcccb8324e44", "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
    "agent": {"model": model, "role": "quant-analyst",
              "session_id": "harness-console", "framework": "dsh web",
              "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")},
    "goal": {"active_task": "数据落地后全链刷新", "objective_ctx": "等待下载完成后自动生成门户结果",
             "rounds_total": 0, "phase": "build"},
    "rounds": [],
}
pathlib.Path("output").mkdir(exist_ok=True)
pathlib.Path("output/harness_state.json").write_text(json.dumps(snap, ensure_ascii=False, indent=1), encoding="utf-8")
print("harness_state.json 已生成，online =", online)
EOF

# ---------- 阶段 4：回归验证 8787 门户 API ----------
log "▶ 回归验证 8787 门户 API"
declare -A URLS=(
  ["/"]="门户首页"
  ["/pitch"]="决策页"
  ["/control"]="控制台"
  ["/api/live/portal_dash"]="门户聚合"
  ["/api/pool"]="机会池"
  ["/api/pitch_v2"]="Pitch v2"
  ["/api/risk"]="风控地图"
  ["/api/harness"]="HARNESS 状态"
  ["/api/regime"]="择时档位"
  ["/api/timing"]="择时系统"
  ["/api/signal"]="今日信号"
  ["/api/take_profit"]="止盈"
  ["/api/etf_map"]="ETF 映射"
  ["/api/audit"]="数据审计"
  ["/api/sim"]="模拟盘"
  ["/api/daily_report"]="日报"
)
ok=0; fail=0
for u in "${!URLS[@]}"; do
  code=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:8787$u")
  if [ "$code" = "200" ]; then ok=$((ok+1)); log "  200 $u (${URLS[$u]})";
  else fail=$((fail+1)); log "  $code $u (${URLS[$u]})"; fi
done
log "=== 验证完成: $ok 个 200 / $fail 个非 200 ==="
log "=== after_download_build 全部完成，日志: $LOG ==="

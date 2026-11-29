#!/bin/bash
# free signals: https://194-242-56-10.sslip.io/m/gh
# dsh-web-tailscale.sh — 让 HARNESS Web (:3080) 进入/维持 Tailscale 加密专线模式（可重复执行）。
#
# 背景：DSH 0.1.0-rc.7 的 webserver schema 只允许 host = 127.0.0.1 | 0.0.0.0，
# 无法让 HARNESS 原生绑定专线 IP；因此 HARNESS 恒绑 127.0.0.1，专线入口由
# dsh-tailscale-proxy.py（LaunchAgent 默认 com.dshquant.tailscale-proxy，可用 DSH_TS_PROXY_AGENT 覆盖）在
# 100.x.y.z:3080 转发到本机端口，本脚本只负责补上 --trusted-host 白名单并确保代理在跑。
#
# 行为：
#   1) 解析 Tailscale IPv4（ifconfig，不依赖 CLI/GUI 环境）
#   2) 确保专线代理（LaunchAgent）在运行
#   3) 用 --trusted-host <专线IP> 重启 3080 实例（DSH_HOME=~/.dsh，会话不丢）
#   4) 健康检查：本机 127.0.0.1:3080 与专线 100.x.y.z:3080 均 HTTP 200
#   Tailscale 未连接 → 仅重启回纯本机模式，说明原因。
#
# 日志：logs/dsh-web-tailscale.log；HARNESS 输出：logs/dsh-web.log
BASE_DIR="$(cd "$(dirname "$0")/.." && pwd)"
LOG="$BASE_DIR/logs/dsh-web-tailscale.log"
HARNESS_LOG="$BASE_DIR/logs/dsh-web.log"
exec >>"$LOG" 2>&1
echo "=== $(date '+%F %T') dsh-web-tailscale 启动 ==="

# 可执行文件路径（均可被环境变量覆盖；默认自动发现，避免硬编码个人目录）
#   DSH_NODE：node 可执行文件；DSH_BIN：dsh 的 bin.js；DSH_TS_PROXY_AGENT：LaunchAgent 标签
NODE="${DSH_NODE:-$(command -v node 2>/dev/null || command -v node24 2>/dev/null || echo /usr/local/bin/node)}"
if [ -z "${DSH_BIN:-}" ]; then
  DSH_BIN="$(ls -d "$HOME"/.npm/_npx/*/node_modules/@deepseek-ai/dsh/lib/bin.js 2>/dev/null | head -1)"
fi
if [ -z "$DSH_BIN" ] || [ ! -x "$NODE" ]; then
  echo "$(date '+%T') 找不到 node 或 dsh bin.js（请设置 DSH_NODE / DSH_BIN 环境变量）" >&2
  exit 1
fi
PORT=3080
WORKDIR="$BASE_DIR"
LAUNCH_AGENT="${DSH_TS_PROXY_AGENT:-com.dshquant.tailscale-proxy}"

# 给正在回复的页面留出落盘时间（本脚本可能由被迁移的实例自身拉起）
sleep 15

# 1) 解析专线 IP（ifconfig；最多 3 分钟）
ts_ip=""
for _ in $(seq 1 36); do
  ip=$( /sbin/ifconfig 2>/dev/null | awk '/^[[:space:]]*inet 100\./{print $2; exit}' )
  if [ -n "$ip" ]; then
    ts_ip="$ip"
    break
  fi
  sleep 5
done

if [ -z "$ts_ip" ]; then
  echo "$(date '+%T') Tailscale 未连接 → 纯本机模式 127.0.0.1:$PORT（手机不可达）"
  trusted=()
else
  echo "$(date '+%T') Tailscale 已就绪: $ts_ip"
  trusted=(--trusted-host "$ts_ip")
fi

# 2) 确保专线代理在跑（LaunchAgent；kickstart -k 幂等，会重启服务）
if [ -n "$ts_ip" ]; then
  launchctl kickstart -k "gui/$(id -u)/$LAUNCH_AGENT" 2>/dev/null \
    && echo "$(date '+%T') 专线代理已确保运行（$LAUNCH_AGENT）" \
    || echo "$(date '+%T') 警告：专线代理未就绪（LaunchAgent 未加载？）"
fi

# 3) 停止当前 3080 监听实例并重启（补 --trusted-host）
#    只停 127.0.0.1 上的 HARNESS；专线代理监听 100.x.y.z:3080，不能误杀。
old_pid=$(lsof -nP -iTCP@127.0.0.1:"$PORT" -sTCP:LISTEN -t 2>/dev/null | head -1)
if [ -n "$old_pid" ]; then
  echo "$(date '+%T') 停止旧实例 PID=$old_pid"
  kill "$old_pid" 2>/dev/null
  for _ in $(seq 1 20); do
    lsof -nP -iTCP@127.0.0.1:"$PORT" -sTCP:LISTEN -t >/dev/null 2>&1 || break
    sleep 0.5
  done
fi

echo "$(date '+%T') 启动新实例: --port $PORT ${trusted[*]}"
cd "$WORKDIR" || exit 1
nohup "$NODE" "$DSH_BIN" web --port "$PORT" "${trusted[@]}" >>"$HARNESS_LOG" 2>&1 &
new_pid=$!
echo "$(date '+%T') 新实例 PID=$new_pid"

# 4) 健康检查（本机 + 专线）
for _ in $(seq 1 15); do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 "http://127.0.0.1:$PORT/" 2>/dev/null)
  [ "$code" = "200" ] && break
  sleep 1
done
echo "$(date '+%T') 健康检查 127.0.0.1:$PORT → HTTP $code"
if [ -n "$ts_ip" ]; then
  for _ in $(seq 1 10); do
    tscode=$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 "http://$ts_ip:$PORT/" 2>/dev/null)
    [ "$tscode" = "200" ] && break
    sleep 1
  done
  echo "$(date '+%T') 健康检查 $ts_ip:$PORT → HTTP $tscode"
  apicode=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://$ts_ip:$PORT/api/client/modules" 2>/dev/null)
  echo "$(date '+%T') 信任栅栏检查 $ts_ip:$PORT/api → HTTP $apicode（200=白名单生效）"
fi

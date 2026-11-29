#!/usr/bin/env bash
# ============================================================================
# sync-claude-theme.sh — 把 Claude 风格主题层注入 DeepSeek Harness 前端 dist
# ----------------------------------------------------------------------------
# 用法:  ./scripts/sync-claude-theme.sh [dist_root ...]
#   · 不传参数 = 默认注入所有已知 dist（npx 运行时 + 工作区 harness 运行时）
#   · 幂等：重复执行会先移除旧的注入块再写入新的
# 说明:  npx 运行时在 ~/.npm/_npx 下，属于工作区之外；脚本对其写入时若被
#        沙箱拦截，需要以更宽权限重跑（审批后执行）。
# ============================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MASTER="$ROOT/assets/claude-theme.css"

DISTS=(
  "$HOME/.npm/_npx/1e7f6d9597241db0/node_modules/@deepseek-ai/dsh-web-frontend/dist"
  "$ROOT/harness/node_modules/@deepseek-ai/dsh-web-frontend/dist"
)

if [[ $# -gt 0 ]]; then
  DISTS=("$@")
fi

[[ -f "$MASTER" ]] || { echo "[sync] 缺少主样式文件: $MASTER" >&2; exit 1; }

for dist in "${DISTS[@]}"; do
  html="$dist/index.html"
  if [[ ! -f "$html" ]]; then
    echo "[sync] 跳过（无 index.html）: $dist"
    continue
  fi
  echo "[sync] 注入主题 → $html"
  python3 - "$MASTER" "$html" <<'PY'
import re, sys

master, html = sys.argv[1], sys.argv[2]
css = open(master, encoding="utf-8").read()

START = "<!-- dsh-claude-theme:start -->"
END = "<!-- dsh-claude-theme:end -->"
block = f"{START}\n<style id=\"dsh-claude-theme\">\n{css}\n</style>\n{END}"

src = open(html, encoding="utf-8").read()

# 移除旧注入块（幂等）
pat = re.compile(r"<!-- dsh-claude-theme:start -->.*?<!-- dsh-claude-theme:end -->", re.S)
src = pat.sub("", src)

# 注入到 </body> 前
if "</body>" in src:
    src = src.replace("</body>", f"{block}\n</body>", 1)
else:
    src += block

open(html, "w", encoding="utf-8").write(src)

# favicon 换珊瑚色（幂等）
fav = html.rsplit("/", 1)[0] + "/favicon.svg"
if __name__ == "__main__" and False:
    pass
try:
    s = open(fav, encoding="utf-8").read()
    orig = s
    s = s.replace('fill="#000"', 'fill="#d97757"').replace("path { fill: #fff; }", "path { fill: #e8826a; }")
    if s != orig:
        open(fav, "w", encoding="utf-8").write(s)
        print("[sync]   favicon → 珊瑚橙")
except FileNotFoundError:
    print("[sync]   （无 favicon.svg，跳过）")
PY
done

echo "[sync] 完成。请刷新浏览器（可能需要强刷 Ctrl/Cmd+Shift+R）。"

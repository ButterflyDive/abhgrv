#!/usr/bin/env bash
# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
# scripts/install_launchd.sh — macOS 计划任务安装（对应 Windows LWQuant-* 计划任务）
#
# 迁移自 Windows 计划任务时刻表：
#   LWQuant-TushareInc   17:30  → 并入 daily_pipeline（内部双通道处理，无独立任务）
#   LWQuant-AfterClose   17:35  → after_close_scan.py
#   LWQuant-FactorArchive 17:40 → factor_archive_chain.py
#   LWQuant-DailyPipeline 18:30 → daily_pipeline.py（每日全链主入口）
#   LWQuant-DevDriver    22/02/06/10/14/18 → dev_auto.py --sched
#   LWQuant-DeckGuard    每 30min → ensure_deck.py
#
# 用法：
#   bash scripts/install_launchd.sh           # 安装/更新全部任务
#   bash scripts/install_launchd.sh --unload  # 卸载全部任务
#   bash scripts/install_launchd.sh --status  # 查看任务状态
set -euo pipefail

PROJ="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PROJ}/.venv/bin/python"
LAUNCH_AGENTS="$HOME/Library/LaunchAgents"
LABELS=(com.dshquant.afterclose com.dshquant.factorarchive com.dshquant.dailypipeline com.dshquant.devdriver com.dshquant.deckguard)

if [ ! -x "$PY" ]; then
  echo "✗ 未找到 venv python: $PY（先运行: /opt/miniconda3/bin/python3.12 -m venv $PROJ/.venv && $PROJ/.venv/bin/pip install -r $PROJ/requirements.txt ...）" >&2
  exit 1
fi

mkdir -p "$LAUNCH_AGENTS"

plist_header() { cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$1</string>
    <key>ProgramArguments</key>
    <array>
        <string>${PY}</string>
        <string>${PROJ}/$2</string>
    </array>
EOF
}

plist_footer() { cat <<EOF
    <key>WorkingDirectory</key>
    <string>${PROJ}</string>
    <key>StandardOutPath</key>
    <string>${PROJ}/logs/launchd_$1.out</string>
    <key>StandardErrorPath</key>
    <string>${PROJ}/logs/launchd_$1.err</string>
</dict>
</plist>
EOF
}

# 1) com.dshquant.afterclose — 17:35 盘后机会扫描
{
  plist_header com.dshquant.afterclose "data/after_close_scan.py"
  cat <<EOF
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key><integer>17</integer>
        <key>Minute</key><integer>35</integer>
    </dict>
EOF
  plist_footer afterclose
} > "$LAUNCH_AGENTS/com.dshquant.afterclose.plist"

# 2) com.dshquant.factorarchive — 17:40 因子档案刷新链
{
  plist_header com.dshquant.factorarchive "data/factor_archive_chain.py"
  cat <<EOF
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key><integer>17</integer>
        <key>Minute</key><integer>40</integer>
    </dict>
EOF
  plist_footer factorarchive
} > "$LAUNCH_AGENTS/com.dshquant.factorarchive.plist"

# 3) com.dshquant.dailypipeline — 18:30 每日全链（工作日由脚本内判断跳过周末）
{
  plist_header com.dshquant.dailypipeline "data/daily_pipeline.py"
  cat <<EOF
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key><integer>18</integer>
        <key>Minute</key><integer>30</integer>
    </dict>
EOF
  plist_footer dailypipeline
} > "$LAUNCH_AGENTS/com.dshquant.dailypipeline.plist"

# 4) com.dshquant.devdriver — 22/02/06/10/14/18 每 4h（数组=6 个时刻，含 --sched 参数）
{
  cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.dshquant.devdriver</string>
    <key>ProgramArguments</key>
    <array>
        <string>${PY}</string>
        <string>${PROJ}/dev_auto.py</string>
        <string>--sched</string>
    </array>
    <key>WorkingDirectory</key>
    <string>${PROJ}</string>
    <key>StartCalendarInterval</key>
    <array>
        <dict><key>Hour</key><integer>22</integer><key>Minute</key><integer>0</integer></dict>
        <dict><key>Hour</key><integer>2</integer><key>Minute</key><integer>0</integer></dict>
        <dict><key>Hour</key><integer>6</integer><key>Minute</key><integer>0</integer></dict>
        <dict><key>Hour</key><integer>10</integer><key>Minute</key><integer>0</integer></dict>
        <dict><key>Hour</key><integer>14</integer><key>Minute</key><integer>0</integer></dict>
        <dict><key>Hour</key><integer>18</integer><key>Minute</key><integer>0</integer></dict>
    </array>
    <key>StandardOutPath</key>
    <string>${PROJ}/logs/launchd_devdriver.out</string>
    <key>StandardErrorPath</key>
    <string>${PROJ}/logs/launchd_devdriver.err</string>
</dict>
</plist>
EOF
} > "$LAUNCH_AGENTS/com.dshquant.devdriver.plist"

# 5) com.dshquant.deckguard — 每 30 分钟守护 Deck（8787）
{
  plist_header com.dshquant.deckguard "deck/ensure_deck.py"
  cat <<EOF
    <key>StartInterval</key>
    <integer>1800</integer>
EOF
  plist_footer deckguard
} > "$LAUNCH_AGENTS/com.dshquant.deckguard.plist"

chmod 644 "$LAUNCH_AGENTS"/com.dshquant.*.plist
echo "✓ 已生成 5 个 plist → $LAUNCH_AGENTS"

case "${1:-}" in
  --unload)
    for l in "${LABELS[@]}"; do launchctl bootout "gui/$(id -u)/$l" 2>/dev/null || true; done
    echo "✓ 已卸载全部任务"; exit 0 ;;
  --status)
    launchctl list | grep dshquant || echo "（无 dshquant 任务加载）"; exit 0 ;;
esac

# 加载（幂等：已加载则先 bootout 再 bootstrap）
for l in "${LABELS[@]}"; do
  launchctl bootout "gui/$(id -u)/$l" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$LAUNCH_AGENTS/$l.plist" 2>/dev/null \
    || echo "⚠ bootstrap $l 失败（可能已加载）" || true
done

echo "=== 加载结果 ==="
launchctl list | grep dshquant || echo "（无任务）"
echo "=== 验证 plist 语法 ==="
for p in "$LAUNCH_AGENTS"/com.dshquant.*.plist; do plutil -lint "$p" >/dev/null && echo "✓ $(basename "$p")"; done

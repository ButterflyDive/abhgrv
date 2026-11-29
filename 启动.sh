#!/usr/bin/env bash
# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
# 启动.sh — DSHQuant 一键启动（macOS 版，对应 Windows 启动.cmd）
# 优先使用项目 venv（.venv），否则提示安装
set -euo pipefail
cd "$(dirname "$0")"

PY=".venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "✗ 未找到 .venv（先安装依赖，见 docs/迁移到macOS.md）" >&2
  exit 1
fi

exec "$PY" launcher.py

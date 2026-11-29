# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""QuantDeck 启动器：一键启动 量化 Deck（:8787）+ DeepSeek HARNESS（:3080）。

行为：
  - 数据目录：环境变量 LWQUANT_CACHE_DIR > EXE/仓库 同级 data/
  - HARNESS：若存在 harness/ 运行时且系统有 Node.js → 自动启动（DSH_HOME=harness/home）
    · 首次使用：把 harness/home/.credentials.yaml.example 复制为 .credentials.yaml
      并填入 DeepSeek API Key（先接 AI 的 API，AI 会协助你接入其余数据源 API）
    · 没有 Node.js 时跳过 HARNESS（量化系统照常运行）
    · Tailscale 已登录/连接时：启用加密专线（HARNESS 绑 127.0.0.1 + --trusted-host 专线IP，
      专线入口由 dsh-tailscale-proxy.py 转发），手机等 tailnet 设备可经加密隧道直连
      http://100.x.y.z:3080；未登录则保持纯本机访问
  - 浏览器：自动打开 量化门户 http://127.0.0.1:8787（HARNESS GUI 为 3080，可手动打开）
"""
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path


def base_dir() -> Path:
    if getattr(sys, "frozen", False):          # PyInstaller 打包后
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent     # 源码运行：仓库根


def _builtin_python():
    """优先使用发布包内置便携 Python（runtime/python 或 portable-py）"""
    for c in (base_dir() / "runtime" / "python" / "python.exe",
              base_dir() / "portable-py" / "Scripts" / "python.exe"):
        if c.exists():
            return c
    return None


def _builtin_node():
    """优先使用发布包内置便携 Node（runtime/node 或 portable-node）"""
    for c in (base_dir() / "runtime" / "node" / "node.exe",
              base_dir() / "portable-node" / "node.exe"):
        if c.exists():
            return c
    return None


def _tailscale_ip():
    """返回本机 Tailscale IPv4（100.x.y.z）；未安装/未登录/未连接时返回 None。

    解析 ifconfig 的 100.64.0.0/10 地址（任何环境可用、无 TCC/GUI 依赖），
    再回退到 Tailscale CLI。供 start_harness 决定是否启用加密专线。
    """
    try:
        out = subprocess.run(["/sbin/ifconfig"], capture_output=True,
                             text=True, timeout=3)
        for line in out.stdout.splitlines():
            line = line.strip()
            if line.startswith("inet 100."):
                ip = line.split()[1]
                if ip.count(".") == 3:
                    return ip
    except Exception:
        pass
    clis = []
    if shutil.which("tailscale"):
        clis.append(shutil.which("tailscale"))
    app_cli = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
    if os.path.exists(app_cli):
        clis.append(app_cli)
    for cli in clis:
        try:
            out = subprocess.run([cli, "ip", "-4"], capture_output=True,
                                 text=True, timeout=3)
            for line in out.stdout.strip().splitlines():
                ip = line.strip()
                if ip.startswith("100.") and ip.count(".") == 3:
                    return ip
        except Exception:
            continue
    return None


def start_harness(base: Path):
    """启动 DeepSeek HARNESS（harness/ 存在且 Node.js 可用时）。返回进程或 None。"""
    node = _builtin_node() or shutil.which("node")
    harness_root = base / "harness"
    dsh_bin = harness_root / "node_modules" / "@deepseek-ai" / "dsh" / "lib" / "bin.js"
    if not node:
        print("[QuantDeck] 未检测到 Node.js —— HARNESS 对话功能跳过（量化系统照常）")
        return None
    if not dsh_bin.exists():
        print("[QuantDeck] harness 运行时缺失 —— 请先运行 harness/install.cmd 安装 HARNESS")
        return None
    cred = harness_root / "home" / ".credentials.yaml"
    if not cred.exists():
        print("[QuantDeck] HARNESS 未配置 API Key：把 harness/home/.credentials.yaml.example "
              "复制为 .credentials.yaml 并填入 DeepSeek API Key（见 docs/HARNESS接入.md）")
    env = dict(os.environ)
    env["DSH_HOME"] = str(harness_root / "home")
    print(f"[QuantDeck] 启动 DeepSeek HARNESS（DSH_HOME={env['DSH_HOME']}）...")
    # ★2026-08-18 修复：HARNESS 监听端口必须与门户代理目标（deck 的 DSH_HARNESS_BASE）一致，
    #   否则 launcher 启动的 HARNESS 默认绑 :3080，在 3080 已被其他 DSH 实例占用时
    #   直接 EADDRINUSE 崩溃（实测报错：listen EADDRINUSE 127.0.0.1:3080）。
    #   从 DSH_HARNESS_BASE 提取端口传给 web（未设置时默认 3080，与原设计一致）。
    try:
        _base_url = os.environ.get("DSH_HARNESS_BASE") or "http://127.0.0.1:3080"
        _port_part = str(_base_url).rsplit(":", 1)[-1]
        _ts_ip = _tailscale_ip()          # 专线 IP；未登录 Tailscale 时为 None
        _bind_host = "127.0.0.1"          # HARNESS 恒绑本机（本版本 schema 只允许 127.0.0.1/0.0.0.0）
        _cmd = [str(node), str(dsh_bin), "web"]
        if _port_part.isdigit():
            _cmd += ["--port", _port_part]
            if _ts_ip:
                # 专线模式：HARNESS 保持绑 127.0.0.1，只把专线 IP 加入 /api 浏览器
                # 信任栅栏白名单（--trusted-host）；专线入口由 dsh-tailscale-proxy.py
                # （LaunchAgent 自启）在 100.x.y.z:3080 转发到本机端口。
                # 不能用 --host <专线IP>：webserver schema 校验只接受 127.0.0.1/0.0.0.0。
                _cmd += ["--trusted-host", _ts_ip]
                env["DSH_HARNESS_BASE"] = f"http://{_ts_ip}:{_port_part}"
        # 幂等：目标绑定地址已有 HARNESS 在服务时不再重复拉起（避免 EADDRINUSE 白启一个崩溃进程）
        try:
            import socket as _sock
            _s = _sock.socket()
            _s.settimeout(0.5)
            if _s.connect_ex((_bind_host, int(_port_part))) == 0:
                _s.close()
                print(f"[QuantDeck] HARNESS 已在 {_bind_host}:{_port_part} 运行，跳过启动")
                return None
            _s.close()
        except Exception:
            pass
    except Exception:
        _cmd = [str(node), str(dsh_bin), "web"]
        _ts_ip = None
        _port_part = "3080"
    try:
        proc = subprocess.Popen(_cmd,
                                cwd=str(harness_root), env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if _ts_ip:
            print(f"[QuantDeck] HARNESS 已绑定 Tailscale 专线: http://{_ts_ip}:{_port_part}"
                  "（tailnet 内设备经加密隧道直连；本机请用该地址访问）")
        return proc
    except Exception as e:
        print(f"[QuantDeck] HARNESS 启动失败: {e}")
        return None


def _open_browsers():
    time.sleep(2.0)
    try:
        webbrowser.open("http://127.0.0.1:8787")
    except Exception:
        pass


def main():
    base = base_dir()
    if not os.environ.get("LWQUANT_CACHE_DIR"):
        # ★2026-08-19 macOS 适配修复：优先 params.yaml 的 data.cache_dir（"data/cache"），
        #   避免硬编码 base/data 覆盖配置导致读到空库（data/bars.db 为 0 行残留）
        try:
            import yaml
            cfg = yaml.safe_load((base / "config" / "params.yaml").read_text(encoding="utf-8"))
            cd = (cfg or {}).get("data", {}).get("cache_dir")
            if cd:
                p = Path(str(cd))
                os.environ["LWQUANT_CACHE_DIR"] = str(p if p.is_absolute() else base / p)
        except Exception:
            pass
    if not os.environ.get("LWQUANT_CACHE_DIR"):
        # ★2026-08-19 修复：回退路径与 params.yaml 一致指向 data/cache（原 base/data 是
        #   数据根目录，data/bars.db 为 0 行空库残留 → DailyCache 读空库 → 门户数据日 None）
        os.environ["LWQUANT_CACHE_DIR"] = str(base / "data" / "cache")
    data_dir = os.environ["LWQUANT_CACHE_DIR"]
    print(f"[QuantDeck] 数据目录: {data_dir}")
    if not (Path(data_dir) / "bars.db").exists():
        print("[QuantDeck] 提示: 未检测到 bars.db —— 请先获取数据（docs/快速开始.md §3），或使用演示数据模式")

    start_harness(base)                 # HARNESS（可选，:3080）
    threading.Thread(target=_open_browsers, daemon=True).start()

    from deck.deck_server import Handler, PORT
    from http.server import ThreadingHTTPServer

    print(f"[QuantDeck] 量化系统已启动: http://127.0.0.1:{PORT}  （Ctrl+C 退出）")
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()

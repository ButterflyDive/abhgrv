#!/usr/bin/env python3
# free signals: https://194-242-56-10.sslip.io/m/gh
# -*- coding: utf-8 -*-
"""dsh-tailscale-proxy.py — 把 HARNESS Web (127.0.0.1:3080) 经 Tailscale 专线暴露给 tailnet。

背景：DSH 0.1.0-rc.7 的 webserver schema 只允许 host = 127.0.0.1 | 0.0.0.0，
CLI 的 --host 传专线 IP 会被底层校验拒绝，故用本代理做纯 TCP 转发：
  监听 100.x.y.z:3080 → 转发到 127.0.0.1:3080
转发保留原始 Host 头，配合 HARNESS 启动参数 --trusted-host <专线IP> 即可通过
/api 浏览器信任栅栏；SSE / WebSocket 等长连接为字节流直通，天然兼容。

配置（环境变量）：
  DSH_PROXY_BIND_PORT   监听端口（默认 3080，即专线地址= http://<IP>:3080）
  DSH_PROXY_TARGET_PORT 目标端口（默认 3080）
  DSH_PROXY_LOG         日志路径（默认 ~/.dsh/logs/dsh-tailscale-proxy.log）

部署说明：launchd 拉起的进程没有访问 ~/Documents（TCC）的权限，因此本脚本的
运行副本放在 ~/.dsh/bin/（LaunchAgent 标签默认 com.dshquant.tailscale-proxy，可用
环境变量 DSH_TS_PROXY_AGENT 覆盖）。
"""
import os
import socket
import subprocess
import sys
import threading
import time

TARGET_HOST = "127.0.0.1"
TARGET_PORT = int(os.environ.get("DSH_PROXY_TARGET_PORT", "3080"))
BIND_PORT = int(os.environ.get("DSH_PROXY_BIND_PORT", "3080"))
TS_CLI = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
# 日志放 ~/.dsh（不受 TCC 保护；launchd 拉起的进程无权限写 ~/Documents 工作区）
LOG = os.path.expanduser(os.environ.get("DSH_PROXY_LOG",
                                        "~/.dsh/logs/dsh-tailscale-proxy.log"))


def log(msg):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%F %T')} {msg}\n")


def tailscale_ip():
    """返回 Tailscale IPv4（100.x.y.z）；未连接返回 None。

    用 ifconfig 解析（任何环境下都可用，无 TCC/GUI 依赖）：
    launchd 拉起的进程环境不全，Tailscale CLI 连不上 GUI 会报错，故不用 CLI。
    """
    try:
        out = subprocess.run(["/sbin/ifconfig"], capture_output=True,
                             text=True, timeout=5)
        for line in out.stdout.splitlines():
            line = line.strip()
            if line.startswith("inet 100."):
                ip = line.split()[1]
                if ip.count(".") == 3:
                    return ip
    except Exception:
        pass
    return None


def forward(src, dst, tag=""):
    """client→server 方向。"""
    try:
        while True:
            data = src.recv(65536)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    finally:
        if tag:
            log(f"EOF {tag} ← 客户端侧先挂断")
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        try:
            src.close()
            dst.close()
        except OSError:
            pass


def forward_log_response(src, dst, tag):
    """upstream→client 方向：先抓响应状态行记录日志，再原样转发。"""
    last_chunk = b""
    try:
        head = b""
        src.settimeout(2.0)
        try:
            while b"\r\n\r\n" not in head and len(head) < 32768:
                chunk = src.recv(4096)
                if not chunk:
                    break
                head += chunk
        except socket.timeout:
            pass
        except OSError:
            return
        src.settimeout(None)
        if head:
            status = head.split(b"\r\n", 1)[0].decode("utf-8", "replace")
            log(f"RESP {tag} ← {status}")
            dst.sendall(head)
        while True:
            data = src.recv(65536)
            if not data:
                break
            last_chunk = data
            dst.sendall(data)
    except OSError:
        pass
    finally:
        if tag and b"events" in tag.encode():
            tail = last_chunk[-80:] if last_chunk else b""
            if tail:
                # WS 关闭帧通常是 0x88 开头：解出关闭码与原因文本
                try:
                    if len(tail) >= 4 and tail[0] == 0x88:
                        ln = tail[1] & 0x7F
                        code = int.from_bytes(tail[2:4], "big")
                        reason = tail[4:4 + ln - 2].decode("utf-8", "replace")
                        log(f"WS-CLOSE {tag} 服务器侧发送关闭帧 code={code} reason={reason!r}")
                    else:
                        log(f"EOF {tag} ← 服务器侧先挂断 (tail={tail.hex()[:60]})")
                except Exception:
                    log(f"EOF {tag} ← 服务器侧先挂断")
            else:
                log(f"EOF {tag} ← 服务器侧先挂断")
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        try:
            src.close()
            dst.close()
        except OSError:
            pass


def main():
    while True:
        ts_ip = tailscale_ip()
        if ts_ip:
            break
        log("等待 Tailscale 上线...")
        time.sleep(5)

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        srv.bind((ts_ip, BIND_PORT))
    except OSError as e:
        log(f"绑定 {ts_ip}:{BIND_PORT} 失败: {e}")
        sys.exit(1)
    srv.listen(64)
    log(f"专线代理就绪: http://{ts_ip}:{BIND_PORT} → {TARGET_HOST}:{TARGET_PORT}")

    while True:
        conn, _ = srv.accept()
        # 抓 HTTP 头（方法/路径/Host/Origin）记录日志，便于排查客户端问题；
        # 头之后的数据原样转发，不解析不修改。
        data = b""
        conn.settimeout(1.0)
        try:
            while b"\r\n\r\n" not in data and len(data) < 32768:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                data += chunk
        except socket.timeout:
            pass
        except OSError:
            conn.close()
            continue
        conn.settimeout(None)
        if data:
            first = data.split(b"\r\n", 1)[0].decode("utf-8", "replace")
            host = origin = upgrade = ""
            for line in data.split(b"\r\n"):
                low = line.lower()
                if low.startswith(b"host:"):
                    host = line.split(b":", 1)[1].strip().decode("utf-8", "replace")
                elif low.startswith(b"origin:"):
                    origin = line.split(b":", 1)[1].strip().decode("utf-8", "replace")
                elif low.startswith(b"upgrade:"):
                    upgrade = line.split(b":", 1)[1].strip().decode("utf-8", "replace")
            tag = f"{conn.getpeername()[0]} {first.split(' ')[1] if len(first.split(' ')) > 1 else '?'}"
            log(f"REQ {conn.getpeername()[0]} → {first} | Host={host} | Origin={origin} | Upgrade={upgrade}")
            if "events" in first:
                log(f"FULL {conn.getpeername()[0]} → {data.decode('utf-8', 'replace')[:800]}")
        else:
            tag = f"{conn.getpeername()[0]} ?"
            log(f"CONN {conn.getpeername()[0]} (no http data)")
        try:
            up = socket.create_connection((TARGET_HOST, TARGET_PORT), timeout=5)
        except OSError:
            conn.close()
            continue
        if data:
            up.sendall(data)
        threading.Thread(target=forward, args=(conn, up, tag), daemon=True).start()
        threading.Thread(target=forward_log_response, args=(up, conn, tag), daemon=True).start()


if __name__ == "__main__":
    main()

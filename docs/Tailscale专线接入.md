# Tailscale 专线接入（手机远程指挥 HARNESS）

让 iPhone/Mac 等 tailnet 设备经 Tailscale 加密隧道访问本机 DeepSeek HARNESS Web
（127.0.0.1:3080）的完整方案。**2026-08-19 落地，实测手机 Chrome/Safari 可用。**

## 架构

```
手机 ──Tailscale(WireGuard)──▶ https://<your-mac>.tail<your-network>.ts.net
                                  │ Tailscale Serve（官方代理 + TLS 证书）
                                  ▼
                            HARNESS 127.0.0.1:3080
                            （/api 信任栅栏白名单放行专线来源）
```

关键点：
- **必须走 HTTPS**（Tailscale Serve）。`http://<专线IP>:3080` 这条自定义 Python
  代理路径与浏览器 WebSocket 不兼容（握手 101 后浏览器拒绝进入 open，1001
  "closed before established"），已废弃。
- 服务端 /api 有浏览器信任栅栏（DNS-rebinding 防护）：非 loopback 来源必须命中
  `~/.dsh/profiles/web/cordis.patch.yml` 的 `connection.trustedHosts` 白名单，
  否则页面能开但数据全空（403）。
- 本版本（0.1.0-rc.7）存在两个已知缺陷，已打补丁（见下）。

## 访问地址

- **手机/远程**：`https://<your-mac>.tail<your-network>.ts.net`（Tailscale 连接状态下）
- 本机：`http://127.0.0.1:3080` 照常

## 日常操作

- **查看/修改 Serve 配置**：`/Applications/Tailscale.app/Contents/MacOS/Tailscale serve status`
- **关掉专线**：`.../Tailscale serve reset`
- **改动白名单**：编辑 `~/.dsh/profiles/web/cordis.patch.yml` 后**重启 HARNESS** 生效
- **重启 Mac 后**：Tailscale 自连 → Serve 配置持久生效（无需重配）→ 拉起 HARNESS 即可

## 对开源版的补丁（node_modules，重装会丢）

1. `@deepseek-ai/dsh-client-connection/lib/index.js`（npx 副本 + 工作区 harness 副本）：
   特权方法（settings/credentials/llm.discoverModels 等）的信任校验由硬编码 `[]`
   （仅 loopback）改为 `trustedHosts`（尊重白名单），否则手机端前端初始化失败。
   搜索标记 `[dsh-tailscale-patch]`。
2. 本版本 webserver schema 只允许 `127.0.0.1 | 0.0.0.0`，无法原生绑定专线 IP——
   这就是必须用 Serve 而非 `--host` 的原因。

## 已废弃的中间产物

- `scripts/dsh-tailscale-proxy.py`：Python TCP 转发代理（曾用于 http://IP:3080），
  浏览器不兼容已停用；文件保留作参考。
- 对应的 LaunchAgent `com.dshquant.tailscale-proxy` 已卸载。


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
